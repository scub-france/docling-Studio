"""Async Google Drive API v3 + OAuth2 HTTP adapter (`GoogleDriveClient` port).

Implements OAuth2 authorization URL building (with optional PKCE S256), token
code exchange and refresh, metadata-only folder listing, single-entry metadata
lookup, compact `.docling.json` sidecar reads, and zero-full-copy HTTP `Range`
streaming via `httpx`.
"""

from __future__ import annotations

import contextlib
import logging
import re
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit, urlunsplit

import httpx

from domain.google_drive import (
    DOCLING_SISTER_SUFFIX,
    DRIVE_FOLDER_MIME_TYPE,
    PDF_MIME_TYPE,
    ByteRange,
    DriveByteSlice,
    DriveError,
    DriveFileNotFoundError,
    DriveNotConnectedError,
    DriveOAuthError,
    DriveOAuthTokens,
    DriveRawEntry,
    InvalidByteRangeError,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Sequence

logger = logging.getLogger(__name__)

DEFAULT_DRIVE_SCOPES: tuple[str, ...] = ("https://www.googleapis.com/auth/drive.readonly",)
DEFAULT_AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
DEFAULT_TOKEN_URI = "https://oauth2.googleapis.com/token"
DEFAULT_DRIVE_API_BASE = "https://www.googleapis.com/drive/v3"
DEFAULT_USERINFO_URI = "https://openidconnect.googleapis.com/v1/userinfo"

_DEFAULT_HTTP_TIMEOUT_SECONDS = 30.0
_LIST_FIELDS = "nextPageToken,files(id,name,mimeType,parents,size,modifiedTime,md5Checksum)"
_ENTRY_FIELDS = "id,name,mimeType,parents,size,modifiedTime,md5Checksum"
_CONTENT_RANGE_RE = re.compile(r"^bytes\s+(\d+)-(\d+)/(\d+|\*)$", re.IGNORECASE)
_FILENAME_STAR_RE = re.compile(r"filename\*\s*=\s*([^']*)''([^;\s]+)", re.IGNORECASE)
_FILENAME_QUOTED_RE = re.compile(r'filename\s*=\s*"([^"]+)"', re.IGNORECASE)
_FILENAME_TOKEN_RE = re.compile(r"filename\s*=\s*([^;\s]+)", re.IGNORECASE)


def _escape_drive_query_literal(value: str) -> str:
    """Escape backslashes and single quotes for Google Drive `q` literals."""
    return value.replace("\\", "\\\\").replace("'", "\\'")


def _extract_oauth_error_detail(response: httpx.Response) -> str:
    """Extract a concise OAuth error message from a Google token endpoint response."""
    try:
        payload = response.json()
    except ValueError:
        text = response.text.strip()
        return text[:200] if text else f"HTTP {response.status_code}"

    if isinstance(payload, dict):
        error = payload.get("error")
        desc = payload.get("error_description")
        if isinstance(error, dict):
            msg = error.get("message")
            if isinstance(msg, str) and msg.strip():
                return msg.strip()
        if isinstance(error, str) and error.strip():
            if isinstance(desc, str) and desc.strip():
                return f"{error.strip()}: {desc.strip()}"
            return error.strip()
    return f"HTTP {response.status_code}"


def _extract_drive_error_detail(response: httpx.Response) -> str:
    """Extract a concise error detail from a Google Drive API v3 JSON error body."""
    try:
        payload = response.json()
    except ValueError:
        text = response.text.strip()
        return text[:200] if text else f"HTTP {response.status_code}"

    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict):
            message = err.get("message")
            if isinstance(message, str) and message.strip():
                return message.strip()
        if isinstance(err, str) and err.strip():
            return err.strip()
    return f"HTTP {response.status_code}"


def _parse_content_disposition_filename(header_value: str | None) -> str | None:
    """Parse `filename*` or `filename` from a `Content-Disposition` header if present."""
    if not header_value:
        return None
    star_match = _FILENAME_STAR_RE.search(header_value)
    if star_match:
        decoded = unquote(star_match.group(2)).strip()
        if decoded:
            return decoded
    quoted_match = _FILENAME_QUOTED_RE.search(header_value)
    if quoted_match and quoted_match.group(1).strip():
        return quoted_match.group(1).strip()
    token_match = _FILENAME_TOKEN_RE.search(header_value)
    if token_match:
        cleaned = token_match.group(1).strip().strip('"')
        if cleaned:
            return cleaned
    return None


def _parse_size_bytes(raw_size: Any) -> int | None:
    if raw_size is None:
        return None
    if isinstance(raw_size, bool):
        return None
    if isinstance(raw_size, int):
        return raw_size if raw_size >= 0 else None
    if isinstance(raw_size, str) and raw_size.strip().isdigit():
        return int(raw_size.strip())
    return None


def _parse_raw_entry(item: Any, *, default_parent_id: str = "root") -> DriveRawEntry:
    if not isinstance(item, dict):
        raise DriveError("Google Drive file metadata entry must be a JSON object")

    file_id = item.get("id")
    name = item.get("name")
    mime_type = item.get("mimeType")
    if not isinstance(file_id, str) or not file_id.strip():
        raise DriveError("Google Drive file metadata missing 'id'")
    if not isinstance(name, str) or not name.strip():
        raise DriveError(f"Google Drive file metadata for {file_id!r} missing 'name'")
    if not isinstance(mime_type, str) or not mime_type.strip():
        raise DriveError(f"Google Drive file metadata for {file_id!r} missing 'mimeType'")

    parents = item.get("parents")
    parent_id = default_parent_id
    if isinstance(parents, list):
        for candidate in parents:
            if isinstance(candidate, str) and candidate.strip():
                parent_id = candidate.strip()
                break

    modified_raw = item.get("modifiedTime")
    modified_time = (
        modified_raw.strip() if isinstance(modified_raw, str) and modified_raw.strip() else None
    )
    md5_raw = item.get("md5Checksum")
    md5_checksum = md5_raw.strip() if isinstance(md5_raw, str) and md5_raw.strip() else None

    return DriveRawEntry(
        id=file_id.strip(),
        name=name.strip(),
        mime_type=mime_type.strip(),
        parent_id=parent_id,
        size_bytes=_parse_size_bytes(item.get("size")),
        modified_time=modified_time,
        md5_checksum=md5_checksum,
    )


class GoogleDriveHttpClient:
    """Google Drive API v3 + OAuth2 client implementing `GoogleDriveClient`."""

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        scopes: Sequence[str] = DEFAULT_DRIVE_SCOPES,
        auth_uri: str = DEFAULT_AUTH_URI,
        token_uri: str = DEFAULT_TOKEN_URI,
        drive_api_base: str = DEFAULT_DRIVE_API_BASE,
        userinfo_uri: str = DEFAULT_USERINFO_URI,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._client_id = client_id.strip()
        self._client_secret = client_secret.strip()
        normalized_scopes = tuple(s.strip() for s in scopes if s and s.strip())
        self._scopes: tuple[str, ...] = normalized_scopes or DEFAULT_DRIVE_SCOPES
        self._auth_uri = auth_uri.strip()
        self._token_uri = token_uri.strip()
        self._drive_api_base = drive_api_base.strip().rstrip("/")
        self._userinfo_uri = userinfo_uri.strip()
        self._http_client = http_client

    @contextlib.asynccontextmanager
    async def _client(self) -> AsyncIterator[httpx.AsyncClient]:
        if self._http_client is not None:
            yield self._http_client
            return
        async with httpx.AsyncClient(timeout=_DEFAULT_HTTP_TIMEOUT_SECONDS) as client:
            yield client

    @staticmethod
    def _require_access_token(access_token: str) -> str:
        if not access_token or not access_token.strip():
            raise DriveNotConnectedError("Missing Google Drive access token")
        return access_token.strip()

    @staticmethod
    def _require_file_id(file_id: str) -> str:
        if not file_id or not file_id.strip():
            raise DriveFileNotFoundError("Google Drive file_id must not be empty")
        return file_id.strip()

    @staticmethod
    def _raise_for_drive_status(response: httpx.Response, *, context: str) -> None:
        status = response.status_code
        if 200 <= status < 300:
            return
        detail = _extract_drive_error_detail(response)
        if status == 401:
            raise DriveNotConnectedError(
                f"Google Drive authentication failed during {context}: {detail}"
            )
        if status == 404:
            raise DriveFileNotFoundError(f"Google Drive item not found during {context}: {detail}")
        if status == 416:
            raise InvalidByteRangeError(
                f"Unsatisfiable byte range from Google Drive during {context}: {detail}"
            )
        raise DriveError(f"Google Drive API error ({status}) during {context}: {detail}")

    def build_authorization_url(
        self,
        *,
        state: str,
        redirect_uri: str,
        code_challenge: str | None = None,
    ) -> str:
        if not self._client_id:
            raise DriveOAuthError("Google OAuth client_id is not configured")
        if not state or not state.strip():
            raise DriveOAuthError("OAuth state must not be empty")
        if not redirect_uri or not redirect_uri.strip():
            raise DriveOAuthError("OAuth redirect_uri must not be empty")

        split = urlsplit(self._auth_uri)
        query_params = dict(parse_qsl(split.query, keep_blank_values=True))
        query_params.update(
            {
                "client_id": self._client_id,
                "redirect_uri": redirect_uri.strip(),
                "response_type": "code",
                "scope": " ".join(self._scopes),
                "state": state.strip(),
                "access_type": "offline",
                "prompt": "consent",
                "include_granted_scopes": "true",
            }
        )
        if code_challenge is not None and code_challenge.strip():
            query_params["code_challenge"] = code_challenge.strip()
            query_params["code_challenge_method"] = "S256"

        return urlunsplit(
            (split.scheme, split.netloc, split.path, urlencode(query_params), split.fragment)
        )

    async def exchange_code(
        self,
        *,
        code: str,
        redirect_uri: str,
        code_verifier: str | None = None,
    ) -> DriveOAuthTokens:
        if not code or not code.strip():
            raise DriveOAuthError("Authorization code must not be empty")
        if not redirect_uri or not redirect_uri.strip():
            raise DriveOAuthError("OAuth redirect_uri must not be empty")

        form_data: dict[str, str] = {
            "client_id": self._client_id,
            "client_secret": self._client_secret,
            "code": code.strip(),
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri.strip(),
        }
        if code_verifier is not None and code_verifier.strip():
            form_data["code_verifier"] = code_verifier.strip()

        async with self._client() as client:
            token_payload = await self._post_token_form(client, form_data)
            return await self._build_oauth_tokens(
                client,
                token_payload,
                fallback_refresh_token=None,
            )

    async def refresh_access_token(self, refresh_token: str) -> DriveOAuthTokens:
        if not refresh_token or not refresh_token.strip():
            raise DriveOAuthError("Refresh token must not be empty")

        clean_refresh = refresh_token.strip()
        form_data: dict[str, str] = {
            "client_id": self._client_id,
            "client_secret": self._client_secret,
            "refresh_token": clean_refresh,
            "grant_type": "refresh_token",
        }

        async with self._client() as client:
            token_payload = await self._post_token_form(client, form_data)
            return await self._build_oauth_tokens(
                client,
                token_payload,
                fallback_refresh_token=clean_refresh,
            )

    async def _post_token_form(
        self,
        client: httpx.AsyncClient,
        form_data: dict[str, str],
    ) -> dict[str, Any]:
        try:
            response = await client.post(
                self._token_uri,
                data=form_data,
                headers={"Accept": "application/json"},
            )
        except httpx.HTTPError as exc:
            raise DriveOAuthError(f"Google OAuth token request failed: {exc}") from exc

        if response.status_code < 200 or response.status_code >= 300:
            detail = _extract_oauth_error_detail(response)
            raise DriveOAuthError(
                f"Google OAuth token endpoint returned {response.status_code}: {detail}"
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise DriveOAuthError("Google OAuth token response was not valid JSON") from exc

        if not isinstance(payload, dict):
            raise DriveOAuthError("Google OAuth token response must be a JSON object")

        return payload

    async def _build_oauth_tokens(
        self,
        client: httpx.AsyncClient,
        payload: dict[str, Any],
        *,
        fallback_refresh_token: str | None,
    ) -> DriveOAuthTokens:
        access_token_raw = payload.get("access_token")
        if not isinstance(access_token_raw, str) or not access_token_raw.strip():
            raise DriveOAuthError("Google OAuth token response missing 'access_token'")
        access_token = access_token_raw.strip()

        refresh_raw = payload.get("refresh_token")
        refresh_token = (
            refresh_raw.strip()
            if isinstance(refresh_raw, str) and refresh_raw.strip()
            else fallback_refresh_token
        )

        expires_at = self._compute_expires_at(payload)

        scope_raw = payload.get("scope")
        if isinstance(scope_raw, str) and scope_raw.strip():
            scopes = tuple(part for part in scope_raw.split() if part)
        else:
            scopes = self._scopes

        account_email, account_name = await self._fetch_userinfo_if_available(client, access_token)

        return DriveOAuthTokens(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=expires_at,
            scopes=scopes,
            account_email=account_email,
            account_name=account_name,
        )

    @staticmethod
    def _compute_expires_at(payload: dict[str, Any]) -> str | None:
        expires_at_raw = payload.get("expires_at")
        if isinstance(expires_at_raw, str) and expires_at_raw.strip():
            return expires_at_raw.strip()

        expires_in_raw = payload.get("expires_in")
        seconds: float | None = None
        if isinstance(expires_in_raw, int | float) and not isinstance(expires_in_raw, bool):
            seconds = float(expires_in_raw)
        elif isinstance(expires_in_raw, str) and expires_in_raw.strip():
            with contextlib.suppress(ValueError):
                seconds = float(expires_in_raw.strip())

        if seconds is None or seconds <= 0:
            return None
        expires_dt = datetime.now(UTC) + timedelta(seconds=seconds)
        return expires_dt.isoformat().replace("+00:00", "Z")

    async def _fetch_userinfo_if_available(
        self,
        client: httpx.AsyncClient,
        access_token: str,
    ) -> tuple[str | None, str | None]:
        if not self._userinfo_uri:
            return None, None
        try:
            response = await client.get(
                self._userinfo_uri,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Accept": "application/json",
                },
            )
            if response.status_code != 200:
                logger.debug(
                    "Google userinfo endpoint returned status %d; continuing without profile",
                    response.status_code,
                )
                return None, None
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.debug("Google userinfo lookup unavailable: %s", exc)
            return None, None

        if not isinstance(data, dict):
            return None, None

        email_raw = data.get("email")
        name_raw = data.get("name")
        account_email = (
            email_raw.strip() if isinstance(email_raw, str) and email_raw.strip() else None
        )
        account_name = name_raw.strip() if isinstance(name_raw, str) and name_raw.strip() else None
        return account_email, account_name

    async def list_folder_entries(
        self,
        access_token: str,
        *,
        folder_id: str = "root",
        page_token: str | None = None,
    ) -> tuple[list[DriveRawEntry], str | None]:
        token = self._require_access_token(access_token)
        target_folder_id = folder_id.strip() if folder_id and folder_id.strip() else "root"
        escaped_folder_id = _escape_drive_query_literal(target_folder_id)

        query = (
            f"'{escaped_folder_id}' in parents and trashed = false and "
            f"(mimeType = '{DRIVE_FOLDER_MIME_TYPE}' or "
            f"mimeType = '{PDF_MIME_TYPE}' or "
            f"name contains '{DOCLING_SISTER_SUFFIX}')"
        )
        params: dict[str, str | int] = {
            "q": query,
            "fields": _LIST_FIELDS,
            "pageSize": 200,
            "supportsAllDrives": "true",
            "includeItemsFromAllDrives": "true",
        }
        if page_token is not None and page_token.strip():
            params["pageToken"] = page_token.strip()

        url = f"{self._drive_api_base}/files"
        async with self._client() as client:
            try:
                response = await client.get(
                    url,
                    params=params,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/json",
                    },
                )
            except httpx.HTTPError as exc:
                raise DriveError(
                    f"Failed to list Google Drive folder {target_folder_id!r}: {exc}"
                ) from exc

        self._raise_for_drive_status(response, context=f"list_folder_entries({target_folder_id!r})")

        try:
            payload = response.json()
        except ValueError as exc:
            raise DriveError("Google Drive files.list response was not valid JSON") from exc

        if not isinstance(payload, dict):
            raise DriveError("Google Drive files.list response must be a JSON object")

        raw_files = payload.get("files", [])
        if not isinstance(raw_files, list):
            raise DriveError("Google Drive files.list 'files' field must be a list")

        entries = [_parse_raw_entry(item, default_parent_id=target_folder_id) for item in raw_files]
        next_token_raw = payload.get("nextPageToken")
        next_page_token = (
            next_token_raw.strip()
            if isinstance(next_token_raw, str) and next_token_raw.strip()
            else None
        )
        return entries, next_page_token

    async def get_entry_metadata(self, access_token: str, file_id: str) -> DriveRawEntry:
        token = self._require_access_token(access_token)
        clean_file_id = self._require_file_id(file_id)
        url = f"{self._drive_api_base}/files/{quote(clean_file_id, safe='')}"
        params = {
            "fields": _ENTRY_FIELDS,
            "supportsAllDrives": "true",
        }

        async with self._client() as client:
            try:
                response = await client.get(
                    url,
                    params=params,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/json",
                    },
                )
            except httpx.HTTPError as exc:
                raise DriveError(
                    f"Failed to fetch Google Drive metadata for {clean_file_id!r}: {exc}"
                ) from exc

        self._raise_for_drive_status(response, context=f"get_entry_metadata({clean_file_id!r})")

        try:
            payload = response.json()
        except ValueError as exc:
            raise DriveError("Google Drive file metadata response was not valid JSON") from exc

        return _parse_raw_entry(payload, default_parent_id="root")

    async def read_json_object(self, access_token: str, file_id: str) -> dict[str, Any]:
        token = self._require_access_token(access_token)
        clean_file_id = self._require_file_id(file_id)
        url = f"{self._drive_api_base}/files/{quote(clean_file_id, safe='')}"
        params = {
            "alt": "media",
            "supportsAllDrives": "true",
        }

        async with self._client() as client:
            try:
                response = await client.get(
                    url,
                    params=params,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/json",
                    },
                )
            except httpx.HTTPError as exc:
                raise DriveError(
                    f"Failed to download Google Drive JSON file {clean_file_id!r}: {exc}"
                ) from exc

        self._raise_for_drive_status(response, context=f"read_json_object({clean_file_id!r})")

        try:
            payload = response.json()
        except ValueError as exc:
            raise DriveError(
                f"Google Drive sidecar file {clean_file_id!r} is not valid JSON: {exc}"
            ) from exc

        if not isinstance(payload, dict):
            raise DriveError(
                f"Google Drive sidecar file {clean_file_id!r} must contain a JSON object"
            )
        return payload

    async def read_byte_range(
        self,
        access_token: str,
        file_id: str,
        *,
        start: int,
        end: int | None = None,
    ) -> DriveByteSlice:
        token = self._require_access_token(access_token)
        clean_file_id = self._require_file_id(file_id)
        byte_range = ByteRange(start=start, end=end)

        range_header = (
            f"bytes={byte_range.start}-{byte_range.end}"
            if byte_range.end is not None
            else f"bytes={byte_range.start}-"
        )
        url = f"{self._drive_api_base}/files/{quote(clean_file_id, safe='')}"
        params = {
            "alt": "media",
            "supportsAllDrives": "true",
        }

        async with self._client() as client:
            try:
                async with client.stream(
                    "GET",
                    url,
                    params=params,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Range": range_header,
                    },
                ) as response:
                    if response.status_code < 200 or response.status_code >= 300:
                        await response.aread()
                        self._raise_for_drive_status(
                            response, context=f"read_byte_range({clean_file_id!r})"
                        )

                    raw_content_type = response.headers.get("content-type", "")
                    media_type = raw_content_type.split(";", 1)[0].strip() or PDF_MIME_TYPE
                    filename = (
                        _parse_content_disposition_filename(
                            response.headers.get("content-disposition")
                        )
                        or "document.pdf"
                    )

                    if response.status_code == 206:
                        data = await response.aread()
                        status_code = 206
                        content_range = response.headers.get("content-range", "").strip()
                    else:
                        status_code = response.status_code
                        content_range = ""
                        content_length_hdr = response.headers.get("content-length", "").strip()
                        known_total = (
                            int(content_length_hdr) if content_length_hdr.isdigit() else None
                        )
                        if byte_range.end is not None and known_total is not None:
                            # Guard against downloading an entire large PDF if an upstream ignored Range.
                            max_bytes = byte_range.end + 1
                            chunks: list[bytes] = []
                            received = 0
                            async for chunk in response.aiter_bytes():
                                needed = max_bytes - received
                                if needed <= 0:
                                    break
                                chunks.append(chunk[:needed])
                                received += min(len(chunk), needed)
                                if received >= max_bytes:
                                    break
                            body = b"".join(chunks)
                            total_size_200 = known_total
                        else:
                            body = await response.aread()
                            total_size_200 = known_total if known_total is not None else len(body)
            except httpx.HTTPError as exc:
                raise DriveError(
                    f"Failed to stream byte range from Google Drive file {clean_file_id!r}: {exc}"
                ) from exc

            if status_code == 206:
                match = _CONTENT_RANGE_RE.match(content_range)
                if match is None:
                    raise DriveError(
                        f"Missing or malformed Content-Range header on 206 response: {content_range!r}"
                    )
                actual_start = int(match.group(1))
                actual_end = int(match.group(2))
                total_token = match.group(3)
                if total_token == "*":
                    meta = await self._fetch_metadata_with_client(client, token, clean_file_id)
                    total_size = meta.size_bytes if meta.size_bytes is not None else actual_end + 1
                    filename = meta.name or filename
                    media_type = meta.mime_type or media_type
                else:
                    total_size = int(total_token)

                if total_size <= 0 or actual_start >= total_size or actual_end < actual_start:
                    raise InvalidByteRangeError(
                        f"Invalid Content-Range bounds returned by Google Drive: {content_range!r}"
                    )

                return DriveByteSlice(
                    data=data,
                    start=actual_start,
                    end=actual_end,
                    total_size=total_size,
                    mime_type=media_type,
                    filename=filename,
                )

            # Fallback if an upstream server returns 200 OK instead of 206 Partial Content.
            if total_size_200 <= 0 or byte_range.start >= total_size_200:
                raise InvalidByteRangeError(
                    f"Range start {byte_range.start} is out of bounds for size {total_size_200}"
                )
            actual_end = (
                min(byte_range.end, total_size_200 - 1)
                if byte_range.end is not None
                else total_size_200 - 1
            )
            return DriveByteSlice(
                data=body[byte_range.start : actual_end + 1],
                start=byte_range.start,
                end=actual_end,
                total_size=total_size_200,
                mime_type=media_type,
                filename=filename,
            )

    async def _fetch_metadata_with_client(
        self,
        client: httpx.AsyncClient,
        token: str,
        file_id: str,
    ) -> DriveRawEntry:
        url = f"{self._drive_api_base}/files/{quote(file_id, safe='')}"
        try:
            response = await client.get(
                url,
                params={"fields": _ENTRY_FIELDS, "supportsAllDrives": "true"},
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            )
        except httpx.HTTPError as exc:
            raise DriveError(
                f"Failed to fetch Google Drive metadata for {file_id!r}: {exc}"
            ) from exc
        self._raise_for_drive_status(response, context=f"get_entry_metadata({file_id!r})")
        try:
            payload = response.json()
        except ValueError as exc:
            raise DriveError("Google Drive file metadata response was not valid JSON") from exc
        return _parse_raw_entry(payload, default_parent_id="root")

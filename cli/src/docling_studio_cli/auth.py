"""OIDC discovery, Authorization Code + PKCE login, and token caching for Docling Studio."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import html
import json
import os
import secrets
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, Any
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

from docling_studio_cli.models import (
    CachedStudioToken,
    ProviderCheckResult,
    StudioAuthConfig,
    StudioAuthMode,
    StudioPrincipalInfo,
    validate_http_url,
)
from docling_studio_cli.settings import default_tokens_path

if TYPE_CHECKING:
    from pathlib import Path

DEV_PERSONA_GRANT_TYPE = "urn:docling-studio:params:oauth:grant-type:dev-persona"
CLIENT_CREDENTIALS_GRANT_TYPE = "client_credentials"
_EXPIRY_LEEWAY_SECONDS = 60.0
_PKCE_TIMEOUT_SECONDS = 180.0


def _http_get_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: int = 10,
    url_opener: Any = urlopen,
) -> Any:
    req_headers = {"Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = Request(url, headers=req_headers, method="GET")
    with url_opener(req, timeout=timeout) as resp:
        return json.load(resp)


def _http_post_form_json(
    url: str,
    form: dict[str, str],
    *,
    headers: dict[str, str] | None = None,
    timeout: int = 15,
    url_opener: Any = urlopen,
) -> dict[str, Any]:
    encoded = urlencode(form).encode("utf-8")
    req_headers = {
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    if headers:
        req_headers.update(headers)
    req = Request(
        url,
        data=encoded,
        headers=req_headers,
        method="POST",
    )
    with url_opener(req, timeout=timeout) as resp:
        payload = json.load(resp)
    if not isinstance(payload, dict):
        raise ValueError(f"Expected JSON object from token endpoint {url}")
    return payload


def resolve_issuer_url(studio_url: str, issuer_url: str) -> str:
    """Resolve an OIDC issuer URL (which may be path-relative like `/api/fake-oidc`) against `studio_url`."""
    cleaned = issuer_url.strip()
    if cleaned.startswith(("http://", "https://")):
        return cleaned.rstrip("/")
    base = validate_http_url(studio_url)
    return urljoin(f"{base}/", cleaned.lstrip("/")).rstrip("/")


def normalize_same_origin_endpoint(
    endpoint_url: str,
    *,
    studio_url: str,
    raw_issuer_url: str,
) -> str:
    """Rewrite internal reverse-proxy origins (e.g. `document-parser:8000`) back to `studio_url`
    when Studio advertised a same-origin relative issuer path such as `/api/fake-oidc`.
    """
    issuer_trimmed = raw_issuer_url.strip()
    if not issuer_trimmed.startswith("/"):
        return endpoint_url
    studio_parts = urlsplit(validate_http_url(studio_url))
    ep_parts = urlsplit(endpoint_url)
    prefix = issuer_trimmed.rstrip("/")
    if not ep_parts.path.startswith(prefix):
        return endpoint_url
    suffix = f"?{ep_parts.query}" if ep_parts.query else ""
    return f"{studio_parts.scheme}://{studio_parts.netloc}{ep_parts.path}{suffix}"


def fetch_studio_auth_config(
    studio_url: str,
    *,
    timeout: int = 10,
    url_opener: Any = urlopen,
) -> StudioAuthConfig:
    """Fetch `GET /api/auth/config` from Docling Studio; falls back to `disabled` on HTTP 404."""
    base = validate_http_url(studio_url)
    try:
        raw = _http_get_json(f"{base}/api/auth/config", timeout=timeout, url_opener=url_opener)
    except HTTPError as exc:
        if exc.code == 404:
            return StudioAuthConfig(mode=StudioAuthMode.DISABLED)
        raise
    return StudioAuthConfig.model_validate(raw)


def fetch_oidc_discovery(
    issuer_url: str,
    *,
    timeout: int = 10,
    url_opener: Any = urlopen,
) -> dict[str, Any]:
    """Fetch `{issuer}/.well-known/openid-configuration`."""
    resolved = issuer_url.rstrip("/")
    raw = _http_get_json(
        f"{resolved}/.well-known/openid-configuration",
        timeout=timeout,
        url_opener=url_opener,
    )
    if not isinstance(raw, dict):
        raise ValueError("OIDC discovery document must be a JSON object")
    return raw


def fetch_current_principal(
    studio_url: str,
    *,
    bearer_token: str | None = None,
    timeout: int = 10,
    url_opener: Any = urlopen,
) -> StudioPrincipalInfo:
    """Call `GET /api/auth/me` and return the verified caller principal."""
    base = validate_http_url(studio_url)
    headers = {"Authorization": f"Bearer {bearer_token}"} if bearer_token else None
    raw = _http_get_json(
        f"{base}/api/auth/me",
        headers=headers,
        timeout=timeout,
        url_opener=url_opener,
    )
    return StudioPrincipalInfo.model_validate(raw)


def _token_cache_key(
    studio_url: str,
    client_id: str | None,
    persona: str | None,
    *,
    grant_type: str | None = None,
) -> str:
    base = validate_http_url(studio_url)
    if grant_type:
        return f"{base}|{client_id or ''}|{persona or ''}|{grant_type}"
    return f"{base}|{client_id or ''}|{persona or ''}"


def _read_token_store(tokens_path: Path) -> dict[str, dict[str, Any]]:
    if not tokens_path.is_file():
        return {}
    try:
        raw = json.loads(tokens_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): v for k, v in raw.items() if isinstance(v, dict)}


def _write_token_store(tokens_path: Path, store: dict[str, dict[str, Any]]) -> None:
    tokens_path.parent.mkdir(parents=True, exist_ok=True)
    tokens_path.write_text(json.dumps(store, indent=2) + "\n", encoding="utf-8")
    with contextlib.suppress(OSError):
        os.chmod(tokens_path, 0o600)


def load_cached_token(
    studio_url: str,
    *,
    client_id: str | None = None,
    persona: str | None = None,
    grant_type: str | None = None,
    tokens_path: Path | None = None,
) -> CachedStudioToken | None:
    path = (tokens_path or default_tokens_path()).expanduser().resolve()
    store = _read_token_store(path)
    entry = store.get(_token_cache_key(studio_url, client_id, persona, grant_type=grant_type))
    if not entry:
        return None
    try:
        return CachedStudioToken.model_validate(entry)
    except ValueError:
        return None


def save_cached_token(
    token: CachedStudioToken,
    *,
    tokens_path: Path | None = None,
) -> Path:
    path = (tokens_path or default_tokens_path()).expanduser().resolve()
    store = _read_token_store(path)
    key = _token_cache_key(
        token.studio_url,
        token.client_id,
        token.persona,
        grant_type=token.grant_type,
    )
    store[key] = token.model_dump(mode="json")
    _write_token_store(path, store)
    return path


def clear_cached_tokens(
    *,
    studio_url: str | None = None,
    tokens_path: Path | None = None,
) -> int:
    """Remove cached token(s) for `studio_url`, or all entries if `studio_url` is None."""
    path = (tokens_path or default_tokens_path()).expanduser().resolve()
    store = _read_token_store(path)
    if not store:
        return 0
    if studio_url is None:
        removed = len(store)
        if path.is_file():
            path.unlink()
        return removed
    base = validate_http_url(studio_url)
    remaining = {k: v for k, v in store.items() if not k.startswith(f"{base}|")}
    removed = len(store) - len(remaining)
    if removed:
        if remaining:
            _write_token_store(path, remaining)
        elif path.is_file():
            path.unlink()
    return removed


def _is_token_fresh(token: CachedStudioToken, *, now: float | None = None) -> bool:
    if token.expires_at is None:
        return True
    current = time.time() if now is None else now
    return (token.expires_at - _EXPIRY_LEEWAY_SECONDS) > current


def _token_entry_from_bundle(
    *,
    studio_url: str,
    client_id: str | None,
    issuer_url: str | None,
    persona: str | None,
    bundle: dict[str, Any],
    grant_type: str | None = None,
    fallback_refresh_token: str | None = None,
) -> CachedStudioToken:
    access_token = str(bundle.get("access_token") or "").strip()
    if not access_token:
        raise ValueError("OIDC token endpoint response did not contain 'access_token'")
    expires_in = bundle.get("expires_in")
    expires_at: float | None = None
    if isinstance(expires_in, (int, float)) and expires_in > 0:
        expires_at = time.time() + float(expires_in)
    return CachedStudioToken(
        studio_url=validate_http_url(studio_url),
        client_id=client_id,
        issuer_url=issuer_url,
        persona=persona,
        grant_type=grant_type,
        access_token=access_token,
        refresh_token=str(bundle["refresh_token"])
        if bundle.get("refresh_token")
        else fallback_refresh_token,
        token_type=str(bundle.get("token_type") or "Bearer"),
        expires_at=expires_at,
    )


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _select_client_auth_method(discovery: dict[str, Any]) -> str:
    methods = discovery.get("token_endpoint_auth_methods_supported")
    if isinstance(methods, list) and methods:
        normalized = [str(m).strip() for m in methods]
        if "client_secret_basic" in normalized:
            return "client_secret_basic"
        if "client_secret_post" in normalized:
            return "client_secret_post"
    return "client_secret_basic"


def authenticate_with_client_credentials(
    *,
    studio_url: str,
    token_endpoint: str,
    issuer_url: str,
    client_id: str,
    client_secret: str,
    scopes: list[str] | None = None,
    audience: str | None = None,
    auth_method: str = "client_secret_basic",
    url_opener: Any = urlopen,
) -> CachedStudioToken:
    """Authenticate headlessly via OAuth 2.0 `client_credentials` grant (RFC 6749 §4.4)."""
    clean_id = client_id.strip()
    clean_secret = client_secret.strip()
    if not clean_id:
        raise ValueError("client_id must not be empty for client_credentials grant")
    if not clean_secret:
        raise ValueError("client_secret must not be empty for client_credentials grant")
    if auth_method not in {"client_secret_basic", "client_secret_post"}:
        raise ValueError(
            "auth_method must be 'client_secret_basic' or 'client_secret_post' "
            f"(got {auth_method!r})"
        )

    form: dict[str, str] = {"grant_type": CLIENT_CREDENTIALS_GRANT_TYPE}
    clean_scopes = [s.strip() for s in (scopes or []) if s and s.strip()]
    if clean_scopes:
        form["scope"] = " ".join(clean_scopes)
    if audience and audience.strip():
        form["audience"] = audience.strip()

    headers: dict[str, str] | None = None
    if auth_method == "client_secret_basic":
        # RFC 6749 §2.3.1: URL-encode client_id and client_secret before Basic base64 encoding.
        raw_basic = f"{quote(clean_id, safe='')}:{quote(clean_secret, safe='')}"
        encoded_basic = base64.b64encode(raw_basic.encode("utf-8")).decode("ascii")
        headers = {"Authorization": f"Basic {encoded_basic}"}
    else:
        form["client_id"] = clean_id
        form["client_secret"] = clean_secret

    bundle = _http_post_form_json(
        token_endpoint,
        form,
        headers=headers,
        url_opener=url_opener,
    )
    return _token_entry_from_bundle(
        studio_url=studio_url,
        client_id=clean_id,
        issuer_url=issuer_url,
        persona=None,
        grant_type=CLIENT_CREDENTIALS_GRANT_TYPE,
        bundle=bundle,
    )


def authenticate_with_persona(
    *,
    studio_url: str,
    token_endpoint: str,
    issuer_url: str,
    client_id: str | None,
    persona: str,
    url_opener: Any = urlopen,
) -> CachedStudioToken:
    """Authenticate headlessly against `fake-oidc` using its dev-persona grant."""
    form: dict[str, str] = {
        "grant_type": DEV_PERSONA_GRANT_TYPE,
        "persona_id": persona,
    }
    if client_id:
        form["client_id"] = client_id
    bundle = _http_post_form_json(token_endpoint, form, url_opener=url_opener)
    return _token_entry_from_bundle(
        studio_url=studio_url,
        client_id=client_id,
        issuer_url=issuer_url,
        persona=persona,
        bundle=bundle,
    )


def refresh_access_token(
    *,
    studio_url: str,
    token_endpoint: str,
    issuer_url: str,
    cached: CachedStudioToken,
    url_opener: Any = urlopen,
) -> CachedStudioToken:
    """Refresh an expired access token via standard OAuth2 `refresh_token` grant."""
    if not cached.refresh_token:
        raise ValueError("No refresh_token available")
    form: dict[str, str] = {
        "grant_type": "refresh_token",
        "refresh_token": cached.refresh_token,
    }
    if cached.client_id:
        form["client_id"] = cached.client_id
    bundle = _http_post_form_json(token_endpoint, form, url_opener=url_opener)
    return _token_entry_from_bundle(
        studio_url=studio_url,
        client_id=cached.client_id,
        issuer_url=issuer_url,
        persona=cached.persona,
        bundle=bundle,
        fallback_refresh_token=cached.refresh_token,
    )


def authenticate_with_pkce(
    *,
    studio_url: str,
    authorization_endpoint: str,
    token_endpoint: str,
    issuer_url: str,
    client_id: str,
    scopes: list[str],
    callback_port: int = 0,
    open_browser: bool = True,
    timeout_seconds: float = _PKCE_TIMEOUT_SECONDS,
    url_opener: Any = urlopen,
) -> CachedStudioToken:
    """Run OAuth 2.0 Authorization Code + PKCE (S256) against an external or fake OIDC issuer."""
    verifier = secrets.token_urlsafe(64)
    challenge = _pkce_challenge(verifier)
    expected_state = secrets.token_urlsafe(32)
    result: dict[str, str] = {}
    done = threading.Event()

    class _CallbackHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            parsed = urlsplit(self.path)
            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            query = parse_qs(parsed.query, keep_blank_values=True)
            result["state"] = (query.get("state") or [""])[0]
            result["code"] = (query.get("code") or [""])[0]
            result["error"] = (query.get("error") or [""])[0]
            result["error_description"] = (query.get("error_description") or [""])[0]
            done.set()

            ok = bool(result["code"]) and not result["error"]
            title = "Docling Studio signed in" if ok else "Docling Studio login failed"
            detail = (
                "Authentication succeeded. You can close this tab and return to your terminal."
                if ok
                else html.escape(result["error_description"] or result["error"] or "Login failed")
            )
            body = (
                "<!doctype html><html><head><meta charset='utf-8'>"
                f"<title>{title}</title></head>"
                "<body style='font-family:system-ui,sans-serif;max-width:34rem;margin:4rem auto;padding:0 1rem'>"
                f"<h1>{title}</h1><p>{detail}</p></body></html>"
            ).encode()
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", callback_port), _CallbackHandler)
    redirect_uri = f"http://127.0.0.1:{server.server_port}/callback"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        scope_str = " ".join(scopes or ["openid", "profile", "email"])
        params = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": scope_str,
            "state": expected_state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        sep = "&" if "?" in authorization_endpoint else "?"
        auth_url = f"{authorization_endpoint}{sep}{urlencode(params)}"
        print(
            f"Opening Docling Studio login in your browser:\n  {auth_url}",
            file=sys.stderr,
        )
        if open_browser:
            webbrowser.open(auth_url)
        if not done.wait(timeout=timeout_seconds):
            raise TimeoutError(
                f"Timed out after {int(timeout_seconds)}s waiting for OIDC login callback"
            )
    finally:
        server.shutdown()
        server.server_close()

    if result.get("error"):
        desc = result.get("error_description") or result["error"]
        raise RuntimeError(f"OIDC login failed: {desc}")
    if not hmac.compare_digest(result.get("state", ""), expected_state):
        raise RuntimeError("OIDC state mismatch on callback")
    code = result.get("code", "")
    if not code:
        raise RuntimeError("OIDC callback did not include an authorization code")

    bundle = _http_post_form_json(
        token_endpoint,
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "code_verifier": verifier,
        },
        url_opener=url_opener,
    )
    return _token_entry_from_bundle(
        studio_url=studio_url,
        client_id=client_id,
        issuer_url=issuer_url,
        persona=None,
        bundle=bundle,
    )


def resolve_studio_token(
    studio_url: str,
    *,
    explicit_token: str | None = None,
    api_key: str | None = None,
    client_id_override: str | None = None,
    client_secret: str | None = None,
    scopes: list[str] | None = None,
    audience: str | None = None,
    client_auth_method: str | None = None,
    persona: str | None = None,
    callback_port: int = 0,
    open_browser: bool = True,
    interactive_auth: bool = True,
    force_refresh: bool = False,
    tokens_path: Path | None = None,
    auth_config: StudioAuthConfig | None = None,
    url_opener: Any = urlopen,
) -> str | None:
    """Resolve a Bearer credential for `studio_url`.

    Precedence:
    1. Explicit bearer token (`explicit_token`)
    2. Explicit scoped API key (`api_key`, e.g. `dsk_...`)
    3. OAuth 2.0 `client_credentials` grant (when `client_secret` is provided)
    4. `fake-oidc` headless persona grant (when `persona` is provided)
    5. Interactive OAuth 2.0 Authorization Code + PKCE browser login
    """
    if explicit_token and explicit_token.strip():
        return explicit_token.strip()
    if api_key and api_key.strip():
        return api_key.strip()

    config = auth_config or fetch_studio_auth_config(studio_url, url_opener=url_opener)
    if config.mode == StudioAuthMode.DISABLED:
        return None

    if not config.issuer_url:
        raise RuntimeError(
            f"Docling Studio at {studio_url} requires {config.mode.value} auth, "
            "but /api/auth/config returned no issuerUrl"
        )

    raw_issuer = config.issuer_url
    issuer = resolve_issuer_url(studio_url, raw_issuer)
    has_client_credentials = bool(client_secret and client_secret.strip())
    if has_client_credentials:
        m2m_client_id = (client_id_override or config.client_id or "").strip()
        if not m2m_client_id:
            raise ValueError(
                "client_id is required when authenticating with client_credentials "
                "(pass --studio-client-id or DOCLING_STUDIO_CLIENT_ID)"
            )
        if not force_refresh:
            cached_m2m = load_cached_token(
                studio_url,
                client_id=m2m_client_id,
                grant_type=CLIENT_CREDENTIALS_GRANT_TYPE,
                tokens_path=tokens_path,
            )
            if cached_m2m is not None and _is_token_fresh(cached_m2m):
                return cached_m2m.access_token

        discovery = fetch_oidc_discovery(issuer, url_opener=url_opener)
        token_endpoint = normalize_same_origin_endpoint(
            str(discovery.get("token_endpoint") or f"{issuer}/token"),
            studio_url=studio_url,
            raw_issuer_url=raw_issuer,
        )
        effective_auth_method = client_auth_method or _select_client_auth_method(discovery)
        effective_scopes = scopes if scopes is not None else (config.scopes or None)
        assert client_secret is not None
        entry = authenticate_with_client_credentials(
            studio_url=studio_url,
            token_endpoint=token_endpoint,
            issuer_url=issuer,
            client_id=m2m_client_id,
            client_secret=client_secret,
            scopes=effective_scopes,
            audience=audience,
            auth_method=effective_auth_method,
            url_opener=url_opener,
        )
        save_cached_token(entry, tokens_path=tokens_path)
        return entry.access_token

    client_id = client_id_override or config.client_id or "docling-studio"
    effective_persona = persona if config.mode == StudioAuthMode.FAKE_OIDC else None

    if not force_refresh:
        cached = load_cached_token(
            studio_url,
            client_id=client_id,
            persona=effective_persona,
            tokens_path=tokens_path,
        )
        if cached is not None and _is_token_fresh(cached):
            return cached.access_token
        if cached is not None and cached.refresh_token:
            try:
                discovery = fetch_oidc_discovery(issuer, url_opener=url_opener)
                raw_token_ep = str(discovery.get("token_endpoint") or f"{issuer}/token")
                token_endpoint = normalize_same_origin_endpoint(
                    raw_token_ep, studio_url=studio_url, raw_issuer_url=raw_issuer
                )
                refreshed = refresh_access_token(
                    studio_url=studio_url,
                    token_endpoint=token_endpoint,
                    issuer_url=issuer,
                    cached=cached,
                    url_opener=url_opener,
                )
                save_cached_token(refreshed, tokens_path=tokens_path)
                return refreshed.access_token
            except Exception:
                pass

    discovery = fetch_oidc_discovery(issuer, url_opener=url_opener)
    token_endpoint = normalize_same_origin_endpoint(
        str(discovery.get("token_endpoint") or f"{issuer}/token"),
        studio_url=studio_url,
        raw_issuer_url=raw_issuer,
    )

    if config.mode == StudioAuthMode.FAKE_OIDC and effective_persona:
        entry = authenticate_with_persona(
            studio_url=studio_url,
            token_endpoint=token_endpoint,
            issuer_url=issuer,
            client_id=client_id,
            persona=effective_persona,
            url_opener=url_opener,
        )
        save_cached_token(entry, tokens_path=tokens_path)
        return entry.access_token

    if not interactive_auth:
        raise RuntimeError(
            f"Docling Studio at {studio_url} requires OIDC authentication. "
            "Run `docling-studio login --studio-url ...`, pass `--studio-api-key` / `--studio-token`, "
            "or configure `--studio-client-id` + `--studio-client-secret` for client_credentials."
        )

    authorization_endpoint = normalize_same_origin_endpoint(
        str(discovery.get("authorization_endpoint") or f"{issuer}/authorize"),
        studio_url=studio_url,
        raw_issuer_url=raw_issuer,
    )
    entry = authenticate_with_pkce(
        studio_url=studio_url,
        authorization_endpoint=authorization_endpoint,
        token_endpoint=token_endpoint,
        issuer_url=issuer,
        client_id=client_id,
        scopes=scopes or config.scopes or ["openid", "profile", "email"],
        callback_port=callback_port,
        open_browser=open_browser,
        url_opener=url_opener,
    )
    save_cached_token(entry, tokens_path=tokens_path)
    return entry.access_token


def check_studio_auth(
    studio_url: str,
    *,
    explicit_token: str | None = None,
    api_key: str | None = None,
    client_id_override: str | None = None,
    client_secret: str | None = None,
    scopes: list[str] | None = None,
    audience: str | None = None,
    persona: str | None = None,
    callback_port: int = 0,
    open_browser: bool = True,
    interactive_auth: bool = True,
    tokens_path: Path | None = None,
    url_opener: Any = urlopen,
) -> tuple[ProviderCheckResult, StudioPrincipalInfo | None]:
    """Verify Studio auth config and authenticate if required, returning status + principal."""
    try:
        base = validate_http_url(studio_url)
        auth_config = fetch_studio_auth_config(base, url_opener=url_opener)
        has_static_credential = bool(
            (explicit_token and explicit_token.strip()) or (api_key and api_key.strip())
        )
        if auth_config.mode == StudioAuthMode.DISABLED and not has_static_credential:
            return (
                ProviderCheckResult(
                    provider="studio-auth",
                    ok=True,
                    summary="Docling Studio authentication disabled (anonymous access enabled)",
                    details={"studio_url": base, "mode": auth_config.mode.value},
                ),
                None,
            )

        token = resolve_studio_token(
            base,
            explicit_token=explicit_token,
            api_key=api_key,
            client_id_override=client_id_override,
            client_secret=client_secret,
            scopes=scopes,
            audience=audience,
            persona=persona,
            callback_port=callback_port,
            open_browser=open_browser,
            interactive_auth=interactive_auth,
            tokens_path=tokens_path,
            auth_config=auth_config,
            url_opener=url_opener,
        )
        try:
            principal = fetch_current_principal(base, bearer_token=token, url_opener=url_opener)
        except HTTPError as exc:
            if exc.code == 401 and not has_static_credential:
                clear_cached_tokens(studio_url=base, tokens_path=tokens_path)
                token = resolve_studio_token(
                    base,
                    client_id_override=client_id_override,
                    client_secret=client_secret,
                    scopes=scopes,
                    audience=audience,
                    persona=persona,
                    callback_port=callback_port,
                    open_browser=open_browser,
                    interactive_auth=interactive_auth,
                    force_refresh=True,
                    tokens_path=tokens_path,
                    auth_config=auth_config,
                    url_opener=url_opener,
                )
                principal = fetch_current_principal(base, bearer_token=token, url_opener=url_opener)
            else:
                raise
        return (
            ProviderCheckResult(
                provider="studio-auth",
                ok=True,
                summary=(
                    f"Authenticated ({auth_config.mode.value}) as "
                    f"{principal.display_name or principal.user_id} "
                    f"(org={principal.org_id}, roles={','.join(principal.roles) or 'none'})"
                ),
                details={
                    "studio_url": base,
                    "mode": auth_config.mode.value,
                    "user_id": principal.user_id,
                    "org_id": principal.org_id,
                    "roles": principal.roles,
                },
            ),
            principal,
        )
    except Exception as exc:
        return (
            ProviderCheckResult(
                provider="studio-auth",
                ok=False,
                summary=f"Docling Studio OIDC authentication failed at {studio_url}: {exc}",
                details={"studio_url": studio_url},
            ),
            None,
        )

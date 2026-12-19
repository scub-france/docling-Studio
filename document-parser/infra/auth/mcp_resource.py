"""`/mcp` as an OAuth 2.1 protected resource (MCP authorization spec).

Two pieces, both plain ASGI so the streamable-HTTP transport underneath
(POST / GET / DELETE, SSE streams) is untouched once a request is let in:

* `protected_resource_routes` serves the RFC 9728 metadata document that
  tells a client which authorization server to use and which scopes to ask
  for. It needs no token.
* `authorization_server_metadata_route` (optional, on by default in oidc
  mode) answers `/.well-known/oauth-authorization-server` on the MCP host
  with the issuer's own discovery document, for clients written against the
  2025-03-26 MCP spec, which looked for authorization server metadata on the
  MCP server's origin. Current clients follow `authorization_servers` instead.
* `BearerGuard` wraps the MCP app. Every request needs a valid Bearer JWT
  from that authorization server; anything else gets the RFC 6750 challenge
  pointing back at the metadata, which is how claude.ai and Claude Code
  discover where to log in.

Every URL a client sees is derived from `MCP_RESOURCE_URL`, never from the
request's Host header: a forged Host must not redirect a client's login.

Token verification is the app's own `OidcJwksTokenVerifier` (JWKS cache,
RS256/ES256, issuer/audience/expiry) and `ClaimMapper`, so roles read the
same way here as in the web API.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import httpx
from starlette.responses import JSONResponse
from starlette.routing import Route

from domain.identity import AuthenticationError, MissingOrganizationError
from infra.auth.claim_mapper import (
    ZITADEL_ORG_ID_CLAIM,
    ZITADEL_PROJECT_ROLES_CLAIM,
    ClaimMapper,
)

if TYPE_CHECKING:
    from collections.abc import Mapping
    from typing import Any

    from starlette.requests import Request
    from starlette.types import ASGIApp, Receive, Scope, Send

    from domain.identity import Principal
    from domain.ports import TokenVerifier

logger = logging.getLogger(__name__)

WELL_KNOWN_PREFIX = "/.well-known/oauth-protected-resource"
AS_METADATA_PATH = "/.well-known/oauth-authorization-server"

# What every OIDC provider understands; `offline_access` asks for a refresh
# token, so a connector does not send the user back to log in every hour.
# Provider-specific scopes are added by `default_scopes` for the claim preset.
STANDARD_SCOPES: tuple[str, ...] = ("openid", "profile", "email", "offline_access")
# Zitadel: put the project roles and the user's organization in the access
# token, which is where `ClaimMapper(preset="zitadel")` reads them.
ZITADEL_SCOPES: tuple[str, ...] = (
    "urn:zitadel:iam:org:projects:roles",
    "urn:zitadel:iam:user:resourceowner",
)


def default_scopes(preset: str, audience: str | None) -> tuple[str, ...]:
    """The scopes a client should request for `preset`.

    With Zitadel and an expected audience (the project ID), the audience scope
    makes sure the project ID lands in the access token's `aud`.
    """
    if preset != "zitadel":
        return STANDARD_SCOPES
    scopes = [*STANDARD_SCOPES, *ZITADEL_SCOPES]
    if audience:
        scopes.append(f"urn:zitadel:iam:org:project:id:{audience}:aud")
    return tuple(scopes)


@dataclass(frozen=True)
class McpClaimMapper(ClaimMapper):
    """`ClaimMapper` that tolerates a Zitadel token without an org claim.

    Zitadel puts `urn:zitadel:iam:org:id` / `...:user:resourceowner:id` in an
    access token only when the client asked for the matching scope, and not
    every MCP client requests the scopes the metadata advertises. The project
    roles claim still names the granting organization under each role, so
    that organization stands in when the token carries no other.
    """

    def map_claims(self, claims: Mapping[str, Any]) -> Principal:
        try:
            return super().map_claims(claims)
        except MissingOrganizationError:
            org_id = self._org_from_roles(claims) if self.preset == "zitadel" else None
            if org_id is None:
                raise
            return super().map_claims({**claims, ZITADEL_ORG_ID_CLAIM: org_id})

    @staticmethod
    def _org_from_roles(claims: Mapping[str, Any]) -> str | None:
        roles = claims.get(ZITADEL_PROJECT_ROLES_CLAIM)
        if not isinstance(roles, dict):
            return None
        orgs = {org for grant in roles.values() if isinstance(grant, dict) for org in grant}
        # Only an unambiguous answer: roles granted by several organizations
        # leave the token without one, as before.
        return next(iter(orgs)) if len(orgs) == 1 else None


@dataclass(frozen=True)
class McpResourceAuth:
    """Everything the guard and the metadata routes need, fixed at boot."""

    resource_url: str
    issuer_url: str
    verifier: TokenVerifier
    scopes: tuple[str, ...] = STANDARD_SCOPES
    required_role: str | None = None
    _origin: str = field(init=False, repr=False)
    _resource_path: str = field(init=False, repr=False)

    def __post_init__(self) -> None:
        parts = urlsplit(self.resource_url)
        object.__setattr__(self, "_origin", f"{parts.scheme}://{parts.netloc}")
        object.__setattr__(self, "_resource_path", parts.path.rstrip("/"))

    @property
    def metadata_url(self) -> str:
        """Where the 401 challenge points clients (RFC 9728 §5.1)."""
        return f"{self._origin}{WELL_KNOWN_PREFIX}"

    def metadata(self) -> dict[str, object]:
        """The RFC 9728 protected resource metadata document."""
        return {
            "resource": self.resource_url,
            "authorization_servers": [self.issuer_url],
            "bearer_methods_supported": ["header"],
            "scopes_supported": list(self.scopes),
            "resource_name": "Docling Studio MCP server",
        }

    def metadata_paths(self) -> tuple[str, ...]:
        """The root well-known path and the RFC 9728 path-suffixed one."""
        paths = [WELL_KNOWN_PREFIX]
        if self._resource_path:
            paths.append(f"{WELL_KNOWN_PREFIX}{self._resource_path}")
        return tuple(paths)


def protected_resource_routes(auth: McpResourceAuth) -> list[Route]:
    """GET routes serving the metadata document, with no auth."""

    async def metadata(_request: Request) -> JSONResponse:
        return JSONResponse(auth.metadata(), headers={"Cache-Control": "max-age=300"})

    return [
        Route(path, endpoint=metadata, methods=["GET"], include_in_schema=False)
        for path in auth.metadata_paths()
    ]


class IssuerMetadataProxy:
    """Serves the issuer's OIDC discovery document from the MCP host.

    Fetched on first use and cached; a failed fetch answers 502 and is
    retried on the next request. The document is returned as the issuer
    publishes it — its `issuer` and endpoints still name the identity
    provider, which is what a client must talk to.
    """

    def __init__(
        self,
        issuer_url: str,
        *,
        http_client: httpx.AsyncClient | None = None,
        ttl_seconds: float = 300.0,
    ) -> None:
        self._discovery_url = f"{issuer_url.rstrip('/')}/.well-known/openid-configuration"
        self._http_client = http_client
        self._ttl = ttl_seconds
        self._cached: dict[str, object] | None = None
        self._expires_at = 0.0
        self._lock = asyncio.Lock()

    async def document(self) -> dict[str, object] | None:
        if self._cached is not None and time.monotonic() < self._expires_at:
            return self._cached
        async with self._lock:
            if self._cached is not None and time.monotonic() < self._expires_at:
                return self._cached
            try:
                data = await self._fetch()
            except (httpx.HTTPError, ValueError) as exc:
                logger.warning("MCP: could not fetch %s: %s", self._discovery_url, exc)
                return self._cached  # a stale copy beats a 502
            if not isinstance(data, dict):
                logger.warning("MCP: %s is not a JSON object", self._discovery_url)
                return self._cached
            self._cached = data
            self._expires_at = time.monotonic() + self._ttl
            return data

    async def _fetch(self) -> object:
        if self._http_client is not None:
            response = await self._http_client.get(self._discovery_url)
        else:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(self._discovery_url)
        response.raise_for_status()
        return response.json()


def authorization_server_metadata_route(proxy: IssuerMetadataProxy) -> Route:
    """GET `/.well-known/oauth-authorization-server` → the issuer's metadata."""

    async def as_metadata(_request: Request) -> JSONResponse:
        document = await proxy.document()
        if document is None:
            return JSONResponse(
                {"error": "authorization server metadata unavailable"}, status_code=502
            )
        return JSONResponse(document, headers={"Cache-Control": "max-age=300"})

    return Route(AS_METADATA_PATH, endpoint=as_metadata, methods=["GET"], include_in_schema=False)


def _quote(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _bearer_token(scope: Scope) -> str | None:
    for name, value in scope.get("headers", ()):
        if name == b"authorization":
            scheme, _, token = value.decode("latin-1").partition(" ")
            if scheme.lower() == "bearer" and token.strip():
                return token.strip()
            return None
    return None


def _looks_like_jwt(token: str) -> bool:
    return token.count(".") == 2


class BearerGuard:
    """ASGI wrapper: lets a request through only with a valid Bearer JWT.

    CORS preflights (`OPTIONS`) pass untouched: a browser never sends
    credentials on them, and the app's CORS middleware answers them anyway.
    """

    def __init__(self, app: ASGIApp, auth: McpResourceAuth) -> None:
        self._app = app
        self._auth = auth

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("method") == "OPTIONS":
            await self._app(scope, receive, send)
            return

        token = _bearer_token(scope)
        if token is None:
            await self._challenge(scope, receive, send, status=401)
            return
        if not _looks_like_jwt(token):
            logger.warning(
                "MCP: rejected an opaque (non-JWT) access token. /mcp only verifies JWT "
                "access tokens: set the client application's access token type to JWT on "
                "the identity provider (Zitadel: Token Settings > Access Token Type: JWT)."
            )
            await self._challenge(
                scope,
                receive,
                send,
                status=401,
                error="invalid_token",
                description="The access token is not a JWT",
            )
            return

        try:
            principal = await self._auth.verifier.verify_token(token)
        except MissingOrganizationError as exc:
            # Signature, issuer, audience and expiry all checked out; only the
            # tenant claim is missing. The MCP surface is not tenant-scoped, so
            # that is fine — unless a role is required, which is read per org.
            if self._auth.required_role:
                logger.info("MCP: token has no organization claim, so no roles: %s", exc)
                await self._forbidden(scope, receive, send)
                return
            principal = None
        except AuthenticationError as exc:
            logger.info("MCP: rejected access token: %s", exc)
            await self._challenge(
                scope,
                receive,
                send,
                status=401,
                error="invalid_token",
                description="The access token is invalid or expired",
            )
            return

        role = self._auth.required_role
        if role and (principal is None or role not in principal.roles):
            logger.info(
                "MCP: user %s lacks the required role %r",
                principal.user_id if principal else "?",
                role,
            )
            await self._forbidden(scope, receive, send)
            return

        scope.setdefault("state", {})["mcp_principal"] = principal
        await self._app(scope, receive, send)

    async def _forbidden(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self._challenge(
            scope,
            receive,
            send,
            status=403,
            error="insufficient_scope",
            description=f"The '{self._auth.required_role}' role is required",
        )

    async def _challenge(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        *,
        status: int,
        error: str | None = None,
        description: str | None = None,
    ) -> None:
        params = [f'resource_metadata="{_quote(self._auth.metadata_url)}"']
        if self._auth.scopes:
            params.append(f'scope="{_quote(" ".join(self._auth.scopes))}"')
        if error:
            params.append(f'error="{error}"')
        if description:
            params.append(f'error_description="{_quote(description)}"')
        body: dict[str, str] = {"error": error or "unauthorized"}
        if description:
            body["error_description"] = description
        response = JSONResponse(
            body,
            status_code=status,
            headers={"WWW-Authenticate": "Bearer " + ", ".join(params)},
        )
        await response(scope, receive, send)

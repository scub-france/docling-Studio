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
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import httpx
from starlette.responses import JSONResponse
from starlette.routing import Route

from domain.access_context import bind_access_scope
from domain.authorization import Action, RbacAuthorizer, Resource
from domain.identity import (
    AuthenticationError,
    MissingOrganizationError,
    RequestCredentials,
    is_api_key_token,
)
from infra.auth.claim_mapper import (
    DEFAULT_ROLES_CLAIMS,
    ClaimMapper,
    lookup_claim,
    parse_claim_keys,
)

if TYPE_CHECKING:
    from collections.abc import Sequence
    from typing import Any

    from starlette.requests import Request
    from starlette.types import ASGIApp, Receive, Scope, Send

    from domain.identity import Principal
    from domain.ports import Authorizer, RequestAuthenticator, TokenVerifier

logger = logging.getLogger(__name__)

WELL_KNOWN_PREFIX = "/.well-known/oauth-protected-resource"
AS_METADATA_PATH = "/.well-known/oauth-authorization-server"

# What every OIDC provider understands; `offline_access` asks for a refresh
# token, so a connector does not send the user back to log in every hour.
STANDARD_SCOPES: tuple[str, ...] = ("openid", "profile", "email", "offline_access")


def resolve_mcp_scopes(
    oidc_scopes: Sequence[str] = (),
    mcp_oidc_scopes: Sequence[str] = (),
) -> tuple[str, ...]:
    """Return the OAuth scopes advertised in RFC 9728 metadata and 401 challenges.

    Uses `mcp_oidc_scopes` verbatim (deduplicated) when set; otherwise merges
    `STANDARD_SCOPES` with any additional `oidc_scopes`.
    """
    if mcp_oidc_scopes:
        return tuple(dict.fromkeys(scope for scope in mcp_oidc_scopes if scope))
    return tuple(dict.fromkeys([*STANDARD_SCOPES, *(scope for scope in oidc_scopes if scope)]))


@dataclass(frozen=True)
class McpClaimMapper(ClaimMapper):
    """`ClaimMapper` that falls back to an unambiguous org inside a role-grant map.

    Some identity providers omit an explicit organization claim unless the
    client requests the corresponding scope, while still naming the granting
    organization as keys under each role entry (`{role: {org_id: ...}}`). When
    all role grants point to exactly one organization, it stands in as `org_id`.

    When `single_tenant_org_id` is explicitly configured by the operator, a
    token with neither an org claim nor an unambiguous role-grant org falls
    back to that organization instead of failing closed.
    """

    single_tenant_org_id: str | None = None

    def map_claims(self, claims: Mapping[str, Any]) -> Principal:
        try:
            return super().map_claims(claims)
        except MissingOrganizationError:
            org_id = self._org_from_roles(claims) or self._single_tenant_org_id()
            if org_id is None:
                raise
            return ClaimMapper(
                org_id_claim="__resolved_org_id__",
                roles_claim=self.roles_claim,
                user_id_claim=self.user_id_claim,
                role_map=self.role_map,
            ).map_claims({**claims, "__resolved_org_id__": org_id})

    def _single_tenant_org_id(self) -> str | None:
        if not self.single_tenant_org_id:
            return None
        cleaned = self.single_tenant_org_id.strip()
        return cleaned or None

    def _org_from_roles(self, claims: Mapping[str, Any]) -> str | None:
        for key in parse_claim_keys(self.roles_claim, DEFAULT_ROLES_CLAIMS):
            roles = lookup_claim(claims, key)
            if not isinstance(roles, Mapping):
                continue
            orgs = {
                org.strip()
                for grant in roles.values()
                if isinstance(grant, Mapping)
                for org in grant
                if isinstance(org, str) and org.strip()
            }
            # Only an unambiguous answer: roles granted by several organizations
            # leave the token without one, as before.
            if len(orgs) == 1:
                return next(iter(orgs))
        return None


@dataclass(frozen=True)
class McpResourceAuth:
    """Everything the guard and the metadata routes need, fixed at boot."""

    resource_url: str
    issuer_url: str
    verifier: TokenVerifier
    authorizer: Authorizer = field(default_factory=lambda: RbacAuthorizer(auth_mode="oidc"))
    scopes: tuple[str, ...] = STANDARD_SCOPES
    required_role: str | None = None
    api_key_authenticator: RequestAuthenticator | None = None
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


def _headers_map(scope: Scope) -> dict[str, str]:
    headers: dict[str, str] = {}
    for raw_name, raw_value in scope.get("headers", ()):
        name = raw_name.decode("latin-1").lower()
        value = raw_value.decode("latin-1")
        if name in headers:
            headers[name] = f"{headers[name]}, {value}"
        else:
            headers[name] = value
    return headers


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
    """ASGI wrapper: lets a request through only with a valid Bearer JWT or scoped API key.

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

        headers = _headers_map(scope)
        token = _bearer_token(scope)
        api_key_header = headers.get("x-api-key")
        is_api_key_attempt = self._auth.api_key_authenticator is not None and (
            api_key_header is not None or is_api_key_token(token)
        )

        if is_api_key_attempt:
            assert self._auth.api_key_authenticator is not None
            credentials = RequestCredentials(bearer_token=token, headers=headers)
            try:
                principal = await self._auth.api_key_authenticator.authenticate(credentials)
            except MissingOrganizationError as exc:
                logger.info("MCP: API key missing organization claim: %s", exc)
                await self._challenge(
                    scope,
                    receive,
                    send,
                    status=403,
                    error="insufficient_scope",
                    description="The API key is missing an organization context",
                )
                return
            except AuthenticationError as exc:
                logger.info("MCP: rejected API key: %s", exc)
                await self._challenge(
                    scope,
                    receive,
                    send,
                    status=401,
                    error="invalid_token",
                    description=str(exc),
                )
                return

            access_scope = self._auth.authorizer.resolve_scope(principal)
            if not access_scope.can(Action.READ, Resource.DOCUMENT):
                await self._challenge(
                    scope,
                    receive,
                    send,
                    status=403,
                    error="insufficient_scope",
                    description="API key lacks required permission: document:read",
                )
                return
        else:
            if token is None:
                await self._challenge(scope, receive, send, status=401)
                return
            if not _looks_like_jwt(token):
                logger.warning(
                    "MCP: rejected an opaque (non-JWT) access token. /mcp only verifies JWT "
                    "access tokens: set the client application's access token type to JWT on "
                    "the identity provider (e.g. Token Settings > Access Token Type: JWT)."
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
                logger.info("MCP: token is missing required organization claim: %s", exc)
                await self._challenge(
                    scope,
                    receive,
                    send,
                    status=403,
                    error="insufficient_scope",
                    description="The access token is missing an organization claim",
                )
                return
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

            access_scope = self._auth.authorizer.resolve_scope(principal)

            role = self._auth.required_role
            if role and role not in access_scope.roles and role not in principal.roles:
                logger.info(
                    "MCP: user %s lacks the required role %r",
                    principal.user_id,
                    role,
                )
                await self._forbidden(scope, receive, send)
                return

        requested_ws = (headers.get("x-docling-workspace") or "").strip()
        if requested_ws:
            if access_scope.workspace_id is not None and access_scope.workspace_id != requested_ws:
                await self._challenge(
                    scope,
                    receive,
                    send,
                    status=403,
                    error="insufficient_scope",
                    description="X-Docling-Workspace header conflicts with pinned workspace scope",
                )
                return
            access_scope = replace(access_scope, workspace_id=requested_ws)

        state = scope.setdefault("state", {})
        state["mcp_principal"] = principal
        state["mcp_access_scope"] = access_scope
        with bind_access_scope(access_scope):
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

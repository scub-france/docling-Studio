"""Mount the MCP document server on the FastAPI app (composition root).

Kept in `bootstrap/` for the same reason the rest of the wiring is: it binds
a setting to a concrete adapter and reaches across layers. `main.py` calls one
function and enters one context.

Two ordering constraints drive the shape of this module:

1. The SDK creates the streamable-HTTP session manager inside
   `streamable_http_app()`, and `session_manager.run()` must be entered by the
   *parent* app's lifespan — Starlette does not propagate lifespan into
   mounted sub-apps. So the app is built at import time and the returned
   context manager is entered by `main.lifespan`.
2. The tools therefore exist before the container is wired. They resolve the
   navigation service per call through `_navigation_from`, which raises a
   clear error if a request somehow lands before boot finished.

The returned session is single-use, like the SDK's own session manager: one
mount, one lifespan, which is how uvicorn runs an app. A test (or anything
else) that enters the same app's lifespan twice must mount again. The server
comes back with it so the admin panel can say what it publishes (#364):
`describe_mcp_server` maps it onto a domain value object, which keeps the SDK
out of the service that reports it.

The route is appended to the app's own router rather than `app.mount()`ed:
mounting a sub-app at `/mcp` makes Starlette redirect `POST /mcp` to
`/mcp/` (307), and not every MCP client follows a redirect on a POST.

Each route answers through `_ServingGate`: when Settings has turned the
server off, `/mcp` answers 503 with a JSON-RPC error saying so, and the
server underneath is never reached. Turning it back on needs no restart,
because the route stays mounted.

With `MCP_AUTH_MODE=oidc` the gate sits inside a `BearerGuard`
(`infra/auth/mcp_resource.py`): `/mcp` becomes an OAuth protected resource
and the RFC 9728 metadata routes are mounted next to it. The guard is
outermost, so an unauthenticated caller learns nothing — not even whether the
server is switched off.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from starlette.responses import JSONResponse
from starlette.routing import Route

from domain.access_context import system_access_scope
from domain.authorization import RbacAuthorizer
from domain.mcp_config import McpServerStatus, McpToolInfo
from infra.auth.mcp_resource import (
    BearerGuard,
    IssuerMetadataProxy,
    McpResourceAuth,
    authorization_server_metadata_route,
    protected_resource_routes,
    resolve_mcp_scopes,
)
from infra.settings import settings
from services.navigation_errors import NavigationUnavailableError

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractAsyncContextManager

    import httpx
    from fastapi import FastAPI
    from mcp.server.mcpserver import MCPServer
    from mcp.types import Tool
    from starlette.types import ASGIApp, Receive, Scope, Send

    from api.state import AppState
    from domain.ports import RequestAuthenticator, TokenVerifier
    from infra.settings import Settings
    from services.document_tools import DocumentTools

logger = logging.getLogger(__name__)

MCP_PATH = "/mcp"

# MCP Apps: a tool with no `visibility` is offered to both the model and the
# card it belongs to.
_DEFAULT_VISIBILITY = ("model", "app")

# What a client reads while Settings has the server turned off.
SERVER_OFF_MESSAGE = (
    "The Docling Studio MCP server is turned off in Studio's settings. "
    "Turn it back on there: no restart is needed."
)


@dataclass(frozen=True)
class MountedMcpServer:
    """What a mount leaves behind: the server, and the session its lifespan enters."""

    server: MCPServer
    session: AbstractAsyncContextManager[None]


def mount_mcp_server(
    app: FastAPI,
    *,
    token_verifier: TokenVerifier | None = None,
    idp_http_client: httpx.AsyncClient | None = None,
    active_settings: Settings | None = None,
    api_key_authenticator: RequestAuthenticator | None = None,
) -> MountedMcpServer | None:
    """Attach `POST /mcp` to `app`; return the server and the session to enter.

    Returns `None` — and mounts nothing — when the surface is disabled.
    `token_verifier` overrides the JWKS verifier built from settings in oidc
    mode, and `idp_http_client` the client that fetches the issuer's
    metadata (tests hand in ones wired to a local key set).
    """
    s = active_settings if active_settings is not None else settings
    if not s.mcp_enabled:
        logger.info("MCP document server not mounted (MCP_ENABLED=false)")
        return None

    server = _build_server(app, active_settings=s)
    auth = (
        build_mcp_resource_auth(
            token_verifier,
            active_settings=s,
            api_key_authenticator=api_key_authenticator,
        )
        if s.mcp_auth_mode == "oidc"
        else None
    )
    if auth is not None:
        app.router.routes.extend(protected_resource_routes(auth))
        proxy = IssuerMetadataProxy(auth.issuer_url, http_client=idp_http_client)
        app.router.routes.append(authorization_server_metadata_route(proxy))
    _mount_gated_routes(app, server, auth, active_settings=s)

    if auth is None:
        logger.warning(
            "MCP document server mounted at %s — UNAUTHENTICATED: it reads every document. "
            "Keep it on localhost or behind an authenticating proxy, or set MCP_AUTH_MODE=oidc.",
            MCP_PATH,
        )
    else:
        logger.info(
            "MCP document server mounted at %s — OAuth protected resource %s, "
            "authorization server %s%s",
            MCP_PATH,
            auth.resource_url,
            auth.issuer_url,
            f", required role {auth.required_role!r}" if auth.required_role else "",
        )
    return MountedMcpServer(server=server, session=server.session_manager.run())


def _build_server(app: FastAPI, *, active_settings: Settings | None = None) -> MCPServer:
    """The document server, over the tools `app` publishes once it is wired."""
    # Imported here, not at module level: the SDK loads only when a server is built.
    from mcp_adapter.server import McpSurface, build_mcp_server

    s = active_settings if active_settings is not None else settings
    surface = McpSurface(
        version=s.app_version,
        apps=s.mcp_apps_enabled,
        citation_card=s.mcp_citation_card,
        # The instructions are built once, here, before the database is open:
        # they state the env cap. The prompt and the sources card read the
        # effective one on every call (#364).
        max_rounds=s.mcp_max_rounds,
    )
    return build_mcp_server(lambda: _resolve_tools(app), surface=surface)


def _mount_gated_routes(
    app: FastAPI,
    server: MCPServer,
    auth: McpResourceAuth | None = None,
    *,
    active_settings: Settings | None = None,
) -> None:
    """Append the server's streamable-HTTP routes to `app`, each behind the
    serving gate — and behind the Bearer guard when `auth` is set."""
    mcp_app = server.streamable_http_app(
        streamable_http_path=MCP_PATH,
        # Stateless: every request stands alone, so the surface survives a
        # reload or a second worker without sticky sessions. The tools need no
        # continuity between calls — but note what it costs, because it is not
        # nothing: on the 2025-era protocol path the SDK serves each request
        # from a fresh `Connection.from_envelope(pv, None, None)`, so
        # `ctx.client_capabilities` is None and anything derived from the
        # client's `initialize` — `client_supports_apps` above all — reads as
        # "not supported" for every HTTP caller. Nothing here consults it (see
        # `mcp_adapter/apps.py`); a future branch on negotiated capabilities
        # would have to go stateful, and pay for session affinity, first.
        stateless_http=True,
        transport_security=_build_transport_security(active_settings),
    )
    app.router.routes.extend(
        _gate_route(route, lambda: _is_serving(app), auth) for route in mcp_app.routes
    )


async def describe_mcp_server(mounted: MountedMcpServer | None) -> McpServerStatus:
    """The mounted surface as the admin panel shows it — read from the built
    server, so a tool the flags would predict but the server lacks never shows."""
    status = McpServerStatus(
        enabled=mounted is not None,
        path=MCP_PATH,
        allowed_hosts=tuple(settings.mcp_allowed_hosts),
        apps_enabled=settings.mcp_apps_enabled,
        citation_card=settings.mcp_citation_card,
        auth_mode=settings.mcp_auth_mode,
        resource_url=settings.mcp_resource_url if settings.mcp_auth_mode == "oidc" else "",
    )
    if mounted is None:
        return status
    tools = tuple(_to_tool_info(tool) for tool in await mounted.server.list_tools())
    prompts = tuple(prompt.name for prompt in await mounted.server.list_prompts())
    return replace(status, tools=tools, prompts=prompts)


def _to_tool_info(tool: Tool) -> McpToolInfo:
    ui = (tool.meta or {}).get("ui") or {}
    visibility = tuple(ui.get("visibility") or _DEFAULT_VISIBILITY)
    return McpToolInfo(name=tool.name, visibility=visibility, card="resourceUri" in ui)


class _ServingGate:
    """An ASGI app that answers 503 while the server is turned off.

    Off, nothing reaches the MCP server underneath: no session, no tool call.
    The body is a JSON-RPC error, so a client shows the message instead of a
    bare transport failure.
    """

    def __init__(self, app: ASGIApp, serving: Callable[[], bool]) -> None:
        self._app = app
        self._serving = serving

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not self._serving():
            error = {"code": -32000, "message": SERVER_OFF_MESSAGE}
            response = JSONResponse({"jsonrpc": "2.0", "id": None, "error": error}, 503)
            await response(scope, receive, send)
            return
        await self._app(scope, receive, send)


class _DefaultScopeGuard:
    """Pure ASGI wrapper binding `system_access_scope()` when `MCP_AUTH_MODE=none`."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        requested_ws: str | None = None
        for raw_name, raw_value in scope.get("headers", ()):
            if raw_name == b"x-docling-workspace":
                cleaned = raw_value.decode("latin-1").strip()
                if cleaned:
                    requested_ws = cleaned
                break
        with system_access_scope(workspace_id=requested_ws) as access_scope:
            scope.setdefault("state", {})["mcp_access_scope"] = access_scope
            await self._app(scope, receive, send)


def _gate_route(route, serving: Callable[[], bool], auth: McpResourceAuth | None = None):
    """`route` behind the serving gate, itself behind the Bearer guard when
    `auth` is set (or the system-default scope guard in `none` mode). The SDK
    mounts one `Route` around an ASGI app; anything else passes through untouched."""
    if not isinstance(route, Route):
        return route
    endpoint: ASGIApp = _ServingGate(route.app, serving)
    endpoint = BearerGuard(endpoint, auth) if auth is not None else _DefaultScopeGuard(endpoint)
    return Route(
        route.path,
        endpoint=endpoint,
        methods=list(route.methods) if route.methods else None,
        name=route.name,
    )


def build_mcp_resource_auth(
    token_verifier: TokenVerifier | None = None,
    *,
    active_settings: Settings | None = None,
    api_key_authenticator: RequestAuthenticator | None = None,
) -> McpResourceAuth:
    """The oidc-mode configuration: resource URL, issuer, scopes, verifier, authorizer.

    The verifier is the app's own JWKS verifier and claim mapper, pointed at
    the MCP issuer and audience — independent of `AUTH_MODE`, so `/mcp` can
    be protected while the web UI is gated elsewhere.
    """
    from infra.auth import ApiKeyAuthenticator, OidcJwksTokenVerifier
    from infra.auth.mcp_resource import McpClaimMapper
    from persistence.api_key_repo import SqliteApiKeyRepository

    s = active_settings if active_settings is not None else settings
    issuer = s.mcp_effective_issuer_url.rstrip("/")
    audience = s.mcp_oidc_audience or None
    fallback_org = s.mcp_effective_single_tenant_org_id
    if fallback_org and not s.mcp_required_role:
        logger.warning(
            "/mcp places tokens without an organization claim in %s (MCP_SINGLE_TENANT_ORG_ID "
            "or DEFAULT_ORG_ID) and MCP_REQUIRED_ROLE is empty: anyone %s signs in can read "
            "that organization over /mcp. Set MCP_REQUIRED_ROLE, and MCP_OIDC_AUDIENCE or "
            "OIDC_AUDIENCE.",
            fallback_org,
            issuer or "the issuer",
        )
    if token_verifier is None:
        token_verifier = OidcJwksTokenVerifier(
            issuer_url=issuer,
            claim_mapper=McpClaimMapper(
                org_id_claim=s.oidc_org_id_claim,
                roles_claim=s.oidc_roles_claim,
                role_map=s.oidc_role_map,
                single_tenant_org_id=s.mcp_effective_single_tenant_org_id or None,
            ),
            audience=audience,
        )
    if api_key_authenticator is None:
        api_key_authenticator = ApiKeyAuthenticator(SqliteApiKeyRepository())
    authorizer = RbacAuthorizer(
        read_only=s.read_only,
        role_map=s.oidc_role_map,
        allow_org_admin_settings=not s.oidc_settings_require_superadmin,
        auth_mode="oidc",
    )
    return McpResourceAuth(
        resource_url=s.mcp_resource_url.strip(),
        issuer_url=issuer,
        verifier=token_verifier,
        authorizer=authorizer,
        scopes=resolve_mcp_scopes(s.oidc_scopes, s.mcp_oidc_scopes),
        required_role=s.mcp_required_role or None,
        api_key_authenticator=api_key_authenticator,
    )


def _is_serving(app: FastAPI) -> bool:
    """Whether `/mcp` answers now. Before the container is published the
    gate lets requests through, and the tools say the backend is starting."""
    container: AppState | None = getattr(app.state, "container", None)
    return container is None or container.mcp_serving


def _resolve_tools(app: FastAPI) -> DocumentTools:
    """Resolve the wired service, typed — `app.state` itself stays untyped.

    The one `getattr` is the same read `api.state.get_app_state` does, and for
    the same reason: `app.state` is a namespace, and the container is absent
    until the lifespan publishes it. Everything after it goes through the
    typed `AppState`, so a renamed slot is a checker error rather than a
    silently missing tool at request time.
    """
    container: AppState | None = getattr(app.state, "container", None)
    if container is None or container.document_tools is None:
        raise NavigationUnavailableError(
            "Docling Studio is still starting up — no document navigation available yet. "
            "Retry in a moment."
        )
    return container.document_tools


def _build_transport_security(active_settings: Settings | None = None):
    """DNS-rebinding protection for the streamable-HTTP transport.

    The SDK's own default only trusts localhost, which silently 421s a
    containerised deployment. Making the allow-list an explicit setting turns
    that into a decision an operator takes, and `MCP_ALLOWED_HOSTS=*` is the
    documented way to delegate the check to a fronting proxy.
    """
    from mcp.server.transport_security import TransportSecuritySettings

    s = active_settings if active_settings is not None else settings
    hosts = list(s.mcp_allowed_hosts)
    if "*" in hosts:
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)

    origins: list[str] = []
    for host in hosts:
        origins.extend([f"http://{host}", f"https://{host}"])
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=hosts,
        allowed_origins=origins,
    )

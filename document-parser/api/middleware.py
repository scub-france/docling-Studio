"""Pure ASGI middleware enforcing `/api/*` RBAC and binding `AccessScope`.

Implemented as a raw ASGI callable (never `BaseHTTPMiddleware`) so the bound
`ContextVar` `AccessScope` remains active across the entire downstream request
lifecycle — including `StreamingResponse` SSE generators and `BackgroundTasks`.
Zero imports from `infra` or `persistence`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi.routing import APIRoute, iter_route_contexts
from starlette.responses import JSONResponse
from starlette.routing import Match

from api.access_policy import (
    API_ROUTE_POLICIES,
    PermissionRoutePolicy,
    PublicRoutePolicy,
)
from api.deps import _is_admin_token_valid, _resolve_authorizer, is_public_endpoint
from api.errors import to_http_error
from api.state import AppState, get_app_state
from domain.access_context import bind_access_scope, unbind_access_scope
from domain.authorization import AuthorizationError
from domain.identity import AuthenticationError, Principal, RequestCredentials

if TYPE_CHECKING:
    from fastapi import FastAPI
    from fastapi.routing import RouteContext
    from starlette.types import ASGIApp, Receive, Scope, Send


def _resolve_app_state(fastapi_app: FastAPI | None) -> AppState:
    if fastapi_app is None:
        return AppState()
    override = fastapi_app.dependency_overrides.get(get_app_state)
    if override is not None:
        return override()
    return getattr(fastapi_app.state, "container", None) or AppState()


def _match_api_route(
    fastapi_app: FastAPI | None,
    scope: Scope,
    method: str,
) -> RouteContext | None:
    """Return the first `APIRoute` context with `Match.FULL` (ignoring `Match.PARTIAL`).

    Uses `iter_route_contexts` so routes inside included sub-routers (and routers
    mounted dynamically during lifespan) resolve with their full prefixed `path`.
    """
    if fastapi_app is None:
        return None
    for ctx in iter_route_contexts(fastapi_app.router.routes):
        if not isinstance(ctx.original_route, APIRoute):
            continue
        match, _ = ctx.matches(scope)
        if match is Match.FULL:
            return ctx
    if method == "HEAD":
        get_scope: Scope = {**scope, "method": "GET"}
        for ctx in iter_route_contexts(fastapi_app.router.routes):
            if not isinstance(ctx.original_route, APIRoute):
                continue
            match, _ = ctx.matches(get_scope)
            if match is Match.FULL:
                return ctx
    return None


def _extract_credentials(scope: Scope) -> tuple[RequestCredentials, str | None]:
    """Decode ASGI headers into `RequestCredentials` and optional `X-Admin-Token`."""
    headers: dict[str, str] = {}
    for raw_name, raw_value in scope.get("headers") or ():
        name = raw_name.decode("latin-1").lower()
        value = raw_value.decode("latin-1")
        if name in headers:
            headers[name] = f"{headers[name]}, {value}"
        else:
            headers[name] = value

    bearer_token: str | None = None
    auth_header = headers.get("authorization")
    if auth_header:
        scheme, sep, credentials = auth_header.strip().partition(" ")
        if sep and scheme.lower() == "bearer":
            token = credentials.strip()
            if token:
                bearer_token = token

    admin_token = headers.get("x-admin-token")
    return RequestCredentials(bearer_token=bearer_token, headers=headers), admin_token


async def _authenticate_principal(
    state: AppState,
    credentials: RequestCredentials,
) -> Principal:
    if state.request_authenticator is not None:
        return await state.request_authenticator.authenticate(credentials)
    if state.token_verifier is not None:
        return await state.token_verifier.verify_token(credentials.bearer_token)
    return Principal.system_default()


async def _send_auth_error(
    exc: AuthenticationError | AuthorizationError,
    scope: Scope,
    receive: Receive,
    send: Send,
) -> None:
    http_err = to_http_error(exc)
    response = JSONResponse(
        {"detail": http_err.detail},
        status_code=http_err.status_code,
        headers=http_err.headers,
    )
    await response(scope, receive, send)


class AccessPolicyMiddleware:
    """Enforce `/api/*` authentication + RBAC policy and bind `AccessScope` for the request."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        path: str = scope.get("path", "")
        if not (path == "/api" or path.startswith("/api/")):
            await self._app(scope, receive, send)
            return

        method = (scope.get("method") or "GET").upper()
        if method == "OPTIONS":
            with unbind_access_scope():
                await self._app(scope, receive, send)
            return

        fastapi_app = scope.get("app")
        state = _resolve_app_state(fastapi_app)
        matched_route = _match_api_route(fastapi_app, scope, method)

        effective_method = "GET" if method == "HEAD" else method

        if matched_route is None:
            unmounted_policy = API_ROUTE_POLICIES.get((effective_method, path))
            if not isinstance(unmounted_policy, PublicRoutePolicy) and (
                state.request_authenticator is not None or state.token_verifier is not None
            ):
                credentials, _ = _extract_credentials(scope)
                try:
                    await _authenticate_principal(state, credentials)
                except (AuthenticationError, AuthorizationError) as exc:
                    await _send_auth_error(exc, scope, receive, send)
                    return
            with unbind_access_scope():
                await self._app(scope, receive, send)
            return

        route_path = matched_route.path or ""
        policy = API_ROUTE_POLICIES.get((effective_method, route_path))
        if policy is None and is_public_endpoint(matched_route.endpoint):
            policy = PublicRoutePolicy()

        if isinstance(policy, PublicRoutePolicy):
            with unbind_access_scope():
                await self._app(scope, receive, send)
            return

        credentials, admin_token = _extract_credentials(scope)
        try:
            principal = await _authenticate_principal(state, credentials)
            if policy is None:
                raise AuthorizationError(
                    f"No access policy registered for {effective_method} {route_path}"
                )
            authorizer = _resolve_authorizer(state)
            access_scope = authorizer.resolve_scope(
                principal,
                admin_token_valid=_is_admin_token_valid(state, admin_token),
            )
            state_dict = scope.setdefault("state", {})
            state_dict["principal"] = principal
            state_dict["access_scope"] = access_scope
            if isinstance(policy, PermissionRoutePolicy):
                authorizer.authorize(
                    access_scope,
                    policy.permission.action,
                    policy.permission.resource,
                )
        except (AuthenticationError, AuthorizationError) as exc:
            await _send_auth_error(exc, scope, receive, send)
            return

        with bind_access_scope(access_scope):
            await self._app(scope, receive, send)

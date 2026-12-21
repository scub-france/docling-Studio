"""Pure ASGI middleware enforcing `/api/*` RBAC and binding `AccessScope`.

Implemented as a raw ASGI callable (never `BaseHTTPMiddleware`) so the bound
`ContextVar` `AccessScope` remains active across the entire downstream request
lifecycle — including `StreamingResponse` SSE generators and `BackgroundTasks`.
Zero imports from `infra` or `persistence`.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs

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
from domain.authorization import Action, AuthorizationError, Resource
from domain.identity import AuthenticationError, Principal, RequestCredentials
from domain.ports import ResourceTarget, ResourceTargetKind

if TYPE_CHECKING:
    from collections.abc import Mapping

    from fastapi import FastAPI
    from fastapi.routing import RouteContext
    from starlette.types import ASGIApp, Receive, Scope, Send

_WORKSPACE_HEADER = "x-docling-workspace"
_RETIRED_SKIP_RESOLUTION_PATHS = frozenset({"/api/documents/{document_id}/reasoning"})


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
) -> tuple[RouteContext, dict[str, Any]] | None:
    """Return `(RouteContext, path_params)` for the first `APIRoute` with `Match.FULL`.

    Uses `iter_route_contexts` so routes inside included sub-routers (and routers
    mounted dynamically during lifespan) resolve with their full prefixed `path`.
    """
    if fastapi_app is None:
        return None
    for ctx in iter_route_contexts(fastapi_app.router.routes):
        if not isinstance(ctx.original_route, APIRoute):
            continue
        match, child_scope = ctx.matches(scope)
        if match is Match.FULL:
            return ctx, dict(child_scope.get("path_params") or {})
    if method == "HEAD":
        get_scope: Scope = {**scope, "method": "GET"}
        for ctx in iter_route_contexts(fastapi_app.router.routes):
            if not isinstance(ctx.original_route, APIRoute):
                continue
            match, child_scope = ctx.matches(get_scope)
            if match is Match.FULL:
                return ctx, dict(child_scope.get("path_params") or {})
    return None


def _resolve_resource_target(
    route_path: str,
    method: str,
    path_params: Mapping[str, Any],
    scope: Scope,
) -> ResourceTarget | None:
    """Extract the target resource (document, analysis, or workspace) from route params or query."""
    if route_path in _RETIRED_SKIP_RESOLUTION_PATHS:
        return None
    if route_path == "/api/documents/upload" and method == "POST":
        raw_qs = scope.get("query_string") or b""
        if raw_qs:
            parsed = parse_qs(raw_qs.decode("latin-1"), keep_blank_values=False)
            for key in ("workspaceId", "workspace_id"):
                values = parsed.get(key)
                if values and values[0].strip():
                    return ResourceTarget(ResourceTargetKind.WORKSPACE, values[0].strip())
        return None
    doc_id = path_params.get("doc_id") or path_params.get("document_id")
    if doc_id is not None and str(doc_id).strip():
        if route_path == "/api/documents/{doc_id}/restore" and method == "POST":
            return ResourceTarget(
                ResourceTargetKind.DOCUMENT,
                str(doc_id),
                include_deleted=True,
                trash_only=True,
            )
        if route_path == "/api/documents/{doc_id}" and method == "DELETE":
            raw_qs = scope.get("query_string") or b""
            permanent = False
            if raw_qs:
                parsed = parse_qs(raw_qs.decode("latin-1"), keep_blank_values=False)
                vals = parsed.get("permanent")
                if vals and vals[0].strip().lower() in ("true", "1", "yes", "on", "t", "y"):
                    permanent = True
            return ResourceTarget(
                ResourceTargetKind.DOCUMENT,
                str(doc_id),
                include_deleted=permanent,
            )
        return ResourceTarget(ResourceTargetKind.DOCUMENT, str(doc_id))
    analysis_id = path_params.get("analysis_id")
    if analysis_id is not None and str(analysis_id).strip():
        return ResourceTarget(ResourceTargetKind.ANALYSIS, str(analysis_id))
    workspace_id = path_params.get("workspace_id")
    if workspace_id is not None and str(workspace_id).strip():
        return ResourceTarget(ResourceTargetKind.WORKSPACE, str(workspace_id))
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
        matched = _match_api_route(fastapi_app, scope, method)

        effective_method = "GET" if method == "HEAD" else method

        if matched is None:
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

        matched_route, path_params = matched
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
            requested_ws = credentials.header(_WORKSPACE_HEADER)
            if requested_ws is not None and requested_ws.strip():
                clean_ws = requested_ws.strip()
                if access_scope.workspace_id is not None and access_scope.workspace_id != clean_ws:
                    raise AuthorizationError(
                        "X-Docling-Workspace header conflicts with pinned workspace scope."
                    )
                access_scope = replace(access_scope, workspace_id=clean_ws)

            if (
                state.org_member_repo is not None
                and principal.api_key_id is None
                and access_scope.auth_mode != "disabled"
            ):
                await state.org_member_repo.record_seen(principal)

            state_dict = scope.setdefault("state", {})
            state_dict["principal"] = principal
            state_dict["access_scope"] = access_scope

            target = _resolve_resource_target(route_path, effective_method, path_params, scope)
            if state.resource_access_resolver is not None and target is not None:
                if not access_scope.can(Action.READ, Resource.DOCUMENT) and isinstance(
                    policy, PermissionRoutePolicy
                ):
                    authorizer.authorize(
                        access_scope,
                        policy.permission.action,
                        policy.permission.resource,
                    )
                resolved = await state.resource_access_resolver.resolve(access_scope, target)
                if not resolved.exists_or_visible:
                    if isinstance(policy, PermissionRoutePolicy):
                        authorizer.authorize(
                            access_scope,
                            policy.permission.action,
                            policy.permission.resource,
                        )
                    not_found = JSONResponse(
                        {"detail": f"{target.kind.value.capitalize()} not found"},
                        status_code=404,
                    )
                    await not_found(scope, receive, send)
                    return
                access_scope = resolved.effective_scope
                state_dict["access_scope"] = access_scope

            if isinstance(policy, PermissionRoutePolicy):
                if (
                    policy.deferred_resource_check
                    and state.resource_access_resolver is not None
                    and access_scope.api_key_id is None
                ):
                    authorizer.authorize(access_scope, Action.READ, Resource.DOCUMENT)
                else:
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

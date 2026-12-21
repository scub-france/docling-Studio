"""Declarative access policy table for every `/api/*` FastAPI route.

Pure API-layer policy catalog (zero imports from `infra` or `persistence`) used by
`api.middleware.AccessPolicyMiddleware` to enforce authentication and RBAC in one
centralized place instead of duplicating per-route permission dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

from domain.authorization import Action, Permission, Resource

if TYPE_CHECKING:
    from collections.abc import Mapping


@dataclass(frozen=True)
class PublicRoutePolicy:
    """Route reachable without authentication (always runs with `AccessScope` unbound)."""


@dataclass(frozen=True)
class AuthenticatedOnlyRoutePolicy:
    """Route requiring a verified caller, with no specific RBAC permission check."""


@dataclass(frozen=True)
class PermissionRoutePolicy:
    """Route requiring both a verified caller and a specific `(Resource, Action)` permission."""

    permission: Permission
    deferred_resource_check: bool = False


RouteAccessPolicy = PublicRoutePolicy | AuthenticatedOnlyRoutePolicy | PermissionRoutePolicy


def permit(action: Action, resource: Resource) -> PermissionRoutePolicy:
    """Convenience constructor for `PermissionRoutePolicy(Permission(resource, action))`."""
    return PermissionRoutePolicy(Permission(resource, action))


PUBLIC_API_ROUTES: set[tuple[str, str]] = {
    ("GET", "/api/health"),
    ("GET", "/api/auth/config"),
    ("GET", "/api/fake-oidc/.well-known/openid-configuration"),
    ("GET", "/api/fake-oidc/jwks"),
    ("GET", "/api/fake-oidc/personas"),
    ("GET", "/api/fake-oidc/authorize"),
    ("POST", "/api/fake-oidc/token"),
    ("GET", "/api/fake-oidc/userinfo"),
    ("GET", "/api/fake-oidc/logout"),
}

AUTHENTICATED_ONLY_API_ROUTES: set[tuple[str, str]] = {
    ("GET", "/api/auth/me"),
}

DEFERRED_RESOURCE_CHECK_ROUTES: set[tuple[str, str]] = {
    ("POST", "/api/analyses"),
    ("POST", "/api/analyses/import"),
}

PERMISSION_API_ROUTES: dict[tuple[str, str], Permission] = {
    # api/auth.py
    ("POST", "/api/auth/tokens"): Permission(Resource.ORG, Action.MANAGE),
    ("GET", "/api/auth/tokens"): Permission(Resource.ORG, Action.MANAGE),
    ("DELETE", "/api/auth/tokens/{token_id}"): Permission(Resource.ORG, Action.MANAGE),
    # api/org.py
    ("GET", "/api/org/members"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/org/groups"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/org/groups"): Permission(Resource.ORG, Action.MANAGE),
    ("GET", "/api/org/groups/{group_id}"): Permission(Resource.DOCUMENT, Action.READ),
    ("PATCH", "/api/org/groups/{group_id}"): Permission(Resource.ORG, Action.MANAGE),
    ("DELETE", "/api/org/groups/{group_id}"): Permission(Resource.ORG, Action.MANAGE),
    ("GET", "/api/org/groups/{group_id}/members"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/org/groups/{group_id}/members"): Permission(Resource.ORG, Action.MANAGE),
    ("DELETE", "/api/org/groups/{group_id}/members/{user_id}"): Permission(
        Resource.ORG, Action.MANAGE
    ),
    # api/workspaces.py
    ("GET", "/api/workspaces"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/workspaces"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("GET", "/api/workspaces/{workspace_id}"): Permission(Resource.DOCUMENT, Action.READ),
    ("PATCH", "/api/workspaces/{workspace_id}"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("PATCH", "/api/workspaces/{workspace_id}/owner"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("DELETE", "/api/workspaces/{workspace_id}"): Permission(Resource.DOCUMENT, Action.DELETE),
    ("GET", "/api/workspaces/{workspace_id}/members"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/workspaces/{workspace_id}/members"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("DELETE", "/api/workspaces/{workspace_id}/members/{member_id}"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    # api/document_shares.py
    ("GET", "/api/documents/{doc_id}/shares"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/documents/{doc_id}/shares"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("DELETE", "/api/documents/{doc_id}/shares/{share_id}"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    # api/share_links.py
    ("GET", "/api/documents/{doc_id}/share-links"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/documents/{doc_id}/share-links"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("DELETE", "/api/documents/{doc_id}/share-links/{link_id}"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    ("POST", "/api/share-links/redeem"): Permission(Resource.DOCUMENT, Action.READ),
    # api/access_requests.py (service enforces owner/org-admin for decisions)
    ("GET", "/api/access-requests/documents/{requested_doc_id}/status"): Permission(
        Resource.DOCUMENT, Action.READ
    ),
    ("POST", "/api/access-requests"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/access-requests/mine"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/access-requests/inbox"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/access-requests/{request_id}/approve"): Permission(
        Resource.DOCUMENT, Action.READ
    ),
    ("POST", "/api/access-requests/{request_id}/deny"): Permission(Resource.DOCUMENT, Action.READ),
    # api/documents.py
    ("POST", "/api/documents/upload"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("GET", "/api/documents"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/documents/trash"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/documents/{doc_id}"): Permission(Resource.DOCUMENT, Action.READ),
    ("PATCH", "/api/documents/{doc_id}"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("POST", "/api/documents/{doc_id}/restore"): Permission(Resource.DOCUMENT, Action.DELETE),
    ("PATCH", "/api/documents/{doc_id}/owner"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("DELETE", "/api/documents/{doc_id}"): Permission(Resource.DOCUMENT, Action.DELETE),
    ("GET", "/api/documents/{doc_id}/export"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/documents/{doc_id}/preview"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/documents/{doc_id}/pages"): Permission(Resource.DOCUMENT, Action.READ),
    # api/library.py
    ("GET", "/api/documents/analysis-overview"): Permission(Resource.DOCUMENT, Action.READ),
    ("PUT", "/api/documents/{doc_id}/current-analysis"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    # api/sample_document.py
    ("GET", "/api/sample-document"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/sample-document/thumbnail"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/sample-document"): Permission(Resource.DOCUMENT, Action.WRITE),
    # api/analyses.py
    ("POST", "/api/analyses"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("POST", "/api/analyses/import"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("GET", "/api/analyses"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/analyses/summaries"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/analyses/{analysis_id}"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/analyses/{analysis_id}/reproduce"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("POST", "/api/analyses/{analysis_id}/rechunk"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("PATCH", "/api/analyses/{analysis_id}/chunks/{chunk_index}"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    ("DELETE", "/api/analyses/{analysis_id}/chunks/{chunk_index}"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    ("DELETE", "/api/analyses/{analysis_id}"): Permission(Resource.DOCUMENT, Action.DELETE),
    # api/analysis_edits.py
    ("GET", "/api/documents/{doc_id}/analysis-editor"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/documents/{doc_id}/analysis-edits/preview"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    ("GET", "/api/documents/{doc_id}/analysis-edits/history"): Permission(
        Resource.DOCUMENT, Action.READ
    ),
    (
        "PATCH",
        "/api/documents/{doc_id}/analysis-edits/history/{sequence}",
    ): Permission(Resource.DOCUMENT, Action.WRITE),
    ("POST", "/api/documents/{doc_id}/analysis-edits"): Permission(Resource.DOCUMENT, Action.WRITE),
    # api/page_reviews.py
    ("GET", "/api/analyses/{analysis_id}/page-reviews"): Permission(Resource.DOCUMENT, Action.READ),
    ("PUT", "/api/analyses/{analysis_id}/page-reviews/{page_number}"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    (
        "DELETE",
        "/api/analyses/{analysis_id}/page-reviews/{page_number}",
    ): Permission(Resource.DOCUMENT, Action.WRITE),
    # api/ask.py
    ("POST", "/api/analyses/{analysis_id}/ask"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/analyses/{analysis_id}/ask/thread"): Permission(Resource.DOCUMENT, Action.READ),
    ("DELETE", "/api/analyses/{analysis_id}/ask/thread"): Permission(
        Resource.DOCUMENT, Action.READ
    ),
    ("POST", "/api/documents/{document_id}/reasoning"): Permission(Resource.DOCUMENT, Action.READ),
    # api/document_versions.py
    ("GET", "/api/documents/{doc_id}/versions"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/documents/{doc_id}/versions/{version_id}/restore"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    # api/document_chunks.py
    ("GET", "/api/documents/{doc_id}/chunks"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/documents/{doc_id}/chunks"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("PATCH", "/api/documents/{doc_id}/chunks/{chunk_id}"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    ("DELETE", "/api/documents/{doc_id}/chunks/{chunk_id}"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    ("POST", "/api/documents/{doc_id}/chunks/{chunk_id}/split"): Permission(
        Resource.DOCUMENT, Action.WRITE
    ),
    ("POST", "/api/documents/{doc_id}/chunks/merge"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("POST", "/api/documents/{doc_id}/rechunk"): Permission(Resource.DOCUMENT, Action.WRITE),
    ("GET", "/api/documents/{doc_id}/tree"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/documents/{doc_id}/diff"): Permission(Resource.DOCUMENT, Action.READ),
    ("POST", "/api/documents/{doc_id}/chunks/push"): Permission(Resource.STORE, Action.WRITE),
    ("GET", "/api/documents/{doc_id}/chunks/pushes"): Permission(Resource.DOCUMENT, Action.READ),
    # api/graph.py
    ("GET", "/api/documents/{doc_id}/graph"): Permission(Resource.DOCUMENT, Action.READ),
    # api/ingestion.py (conditionally mounted in lifespan)
    ("POST", "/api/ingestion/{analysis_id}"): Permission(Resource.STORE, Action.WRITE),
    ("DELETE", "/api/ingestion/{doc_id}"): Permission(Resource.STORE, Action.WRITE),
    ("GET", "/api/ingestion/status"): Permission(Resource.DOCUMENT, Action.READ),
    ("GET", "/api/ingestion/search"): Permission(Resource.DOCUMENT, Action.READ),
    # api/stores.py
    ("GET", "/api/stores"): Permission(Resource.STORE, Action.READ),
    ("POST", "/api/stores"): Permission(Resource.STORE, Action.MANAGE),
    ("GET", "/api/stores/{slug}"): Permission(Resource.STORE, Action.READ),
    ("PATCH", "/api/stores/{slug}"): Permission(Resource.STORE, Action.MANAGE),
    ("POST", "/api/stores/{slug}/test-connection"): Permission(Resource.STORE, Action.MANAGE),
    ("DELETE", "/api/stores/{slug}"): Permission(Resource.STORE, Action.MANAGE),
    ("GET", "/api/stores/{slug}/documents"): Permission(Resource.STORE, Action.READ),
    ("DELETE", "/api/stores/{slug}/documents/{doc_id}"): Permission(Resource.STORE, Action.MANAGE),
    # api/config.py
    ("POST", "/api/config/unlock"): Permission(Resource.SETTINGS, Action.MANAGE),
    ("GET", "/api/config/ask"): Permission(Resource.SETTINGS, Action.READ),
    ("PUT", "/api/config/ask"): Permission(Resource.SETTINGS, Action.MANAGE),
    ("DELETE", "/api/config/ask"): Permission(Resource.SETTINGS, Action.MANAGE),
    ("POST", "/api/config/ask/test"): Permission(Resource.SETTINGS, Action.MANAGE),
    ("POST", "/api/config/ask/test-key"): Permission(Resource.SETTINGS, Action.MANAGE),
    ("POST", "/api/config/ask/pull"): Permission(Resource.SETTINGS, Action.MANAGE),
    ("GET", "/api/config/mcp"): Permission(Resource.SETTINGS, Action.READ),
    ("PUT", "/api/config/mcp"): Permission(Resource.SETTINGS, Action.MANAGE),
    ("DELETE", "/api/config/mcp"): Permission(Resource.SETTINGS, Action.MANAGE),
    # api/mcp.py
    ("GET", "/api/mcp/server"): Permission(Resource.SETTINGS, Action.READ),
}


def _build_policy_table() -> Mapping[tuple[str, str], RouteAccessPolicy]:
    policies: dict[tuple[str, str], RouteAccessPolicy] = {}
    for route_key in PUBLIC_API_ROUTES:
        policies[route_key] = PublicRoutePolicy()
    for route_key in AUTHENTICATED_ONLY_API_ROUTES:
        if route_key in policies:
            raise ValueError(f"Duplicate API route policy entry: {route_key}")
        policies[route_key] = AuthenticatedOnlyRoutePolicy()
    for route_key, permission in PERMISSION_API_ROUTES.items():
        if route_key in policies:
            raise ValueError(f"Duplicate API route policy entry: {route_key}")
        policies[route_key] = PermissionRoutePolicy(
            permission,
            deferred_resource_check=route_key in DEFERRED_RESOURCE_CHECK_ROUTES,
        )
    return MappingProxyType(policies)


API_ROUTE_POLICIES: Mapping[tuple[str, str], RouteAccessPolicy] = _build_policy_table()

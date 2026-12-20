"""Domain authorization primitives — permission catalog, access scopes, and authorizer strategies.

Pure standard-library module (zero third-party imports) defining the canonical
`Permission` catalog, the resolved per-request `AccessScope`, domain authorization
errors (`AuthorizationError`, `AdminTokenRequiredError`), and the two strategy
implementations of `domain.ports.Authorizer`:

- `LocalAuthorizer` (`AUTH_MODE=disabled`): preserves single-node and
  `ADMIN_TOKEN` / `read_only` semantics.
- `RbacAuthorizer` (`AUTH_MODE=fake-oidc` / `oidc`): derives effective
  permissions purely from mapped OIDC roles and `read_only`, completely ignoring
  `ADMIN_TOKEN`.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from domain.identity import AuthenticationError, AuthMode

if TYPE_CHECKING:
    from domain.identity import Principal


class Permission(StrEnum):
    """Canonical fine-grained capability catalog across Docling Studio."""

    DOCUMENT_READ = "document:read"
    DOCUMENT_WRITE = "document:write"
    DOCUMENT_DELETE = "document:delete"
    DOCUMENT_EXPORT = "document:export"
    ANALYSIS_READ = "analysis:read"
    ANALYSIS_RUN = "analysis:run"
    ANALYSIS_IMPORT = "analysis:import"
    ANALYSIS_EDIT = "analysis:edit"
    ANALYSIS_DELETE = "analysis:delete"
    PAGE_REVIEW_WRITE = "page_review:write"
    ASK_READ = "ask:read"
    ASK_USE = "ask:use"
    ASK_CLEAR = "ask:clear"
    VERSION_READ = "version:read"
    VERSION_RESTORE = "version:restore"
    CHUNK_WRITE = "chunk:write"
    INGESTION_RUN = "ingestion:run"
    SEARCH_READ = "search:read"
    SETTINGS_READ = "settings:read"
    SETTINGS_WRITE = "settings:write"
    STORE_READ = "store:read"
    STORE_MANAGE = "store:manage"
    MCP_USE = "mcp:use"
    ORG_MANAGE = "org:manage"
    PLATFORM_ADMIN = "platform:admin"


ALL_PERMISSIONS: frozenset[Permission] = frozenset(Permission)

ADMIN_WRITE_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        Permission.SETTINGS_WRITE,
        Permission.STORE_MANAGE,
        Permission.PLATFORM_ADMIN,
    }
)

VIEWER_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        Permission.DOCUMENT_READ,
        Permission.DOCUMENT_EXPORT,
        Permission.ANALYSIS_READ,
        Permission.ASK_READ,
        Permission.ASK_USE,
        Permission.VERSION_READ,
        Permission.SEARCH_READ,
        Permission.SETTINGS_READ,
        Permission.STORE_READ,
    }
)

EDITOR_PERMISSIONS: frozenset[Permission] = VIEWER_PERMISSIONS | frozenset(
    {
        Permission.DOCUMENT_WRITE,
        Permission.DOCUMENT_DELETE,
        Permission.ANALYSIS_RUN,
        Permission.ANALYSIS_IMPORT,
        Permission.ANALYSIS_EDIT,
        Permission.ANALYSIS_DELETE,
        Permission.PAGE_REVIEW_WRITE,
        Permission.ASK_CLEAR,
        Permission.VERSION_RESTORE,
        Permission.CHUNK_WRITE,
        Permission.INGESTION_RUN,
    }
)

MCP_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        Permission.MCP_USE,
        Permission.DOCUMENT_READ,
        Permission.ANALYSIS_READ,
    }
)

SETTINGS_LOCKED_MESSAGE = (
    "Settings are locked: this server has an admin token. Unlock Settings with it to change them."
)
STORES_READ_ONLY_MESSAGE = "Stores are read-only on this deployment."
SETTINGS_READ_ONLY_MESSAGE = "Settings are read-only on this deployment."
DEPLOYMENT_READ_ONLY_MESSAGE = "This deployment is read-only."


class AuthorizationError(Exception):
    """Raised when an authenticated caller lacks permission for an action."""

    http_status: int = 403


class AdminTokenRequiredError(AuthenticationError):
    """Raised in `AUTH_MODE=disabled` when `ADMIN_TOKEN` is configured and missing/invalid.

    Subclasses `AuthenticationError` (HTTP 401) so callers can catch auth failures,
    while allowing the HTTP layer to omit `WWW-Authenticate: Bearer` (preserving the
    `X-Admin-Token` unlock UX).
    """

    http_status: int = 401


@dataclass(frozen=True)
class AccessScope:
    """Resolved tenant, caller identity, roles, and effective permissions for a request."""

    org_id: str
    user_id: str
    subject_key: str
    roles: frozenset[str] = frozenset()
    permissions: frozenset[Permission] = frozenset()
    auth_mode: AuthMode = "disabled"

    def has(self, permission: Permission) -> bool:
        """Return `True` iff this scope holds `permission`."""
        return permission in self.permissions

    def can_access_private(self, owner_user_id: str) -> bool:
        """Return `True` for the resource creator or an org/platform administrator."""
        return (
            (bool(owner_user_id) and self.user_id == owner_user_id)
            or self.has(Permission.ORG_MANAGE)
            or self.has(Permission.PLATFORM_ADMIN)
        )

    @classmethod
    def system_default(
        cls,
        *,
        org_id: str = "default",
        user_id: str = "system",
        permissions: frozenset[Permission] | None = None,
    ) -> AccessScope:
        """Default scope for `AUTH_MODE=disabled` or internal background/CLI tasks."""
        return cls(
            org_id=org_id,
            user_id=user_id,
            subject_key=user_id,
            roles=frozenset(),
            permissions=ALL_PERMISSIONS if permissions is None else permissions,
            auth_mode="disabled",
        )


_MCP_ACCESS_SCOPE: ContextVar[AccessScope | None] = ContextVar("mcp_access_scope", default=None)


def current_mcp_scope() -> AccessScope | None:
    """Return the `AccessScope` bound to the current MCP request/session context, if any."""
    return _MCP_ACCESS_SCOPE.get()


def set_mcp_scope(scope: AccessScope | None) -> Token[AccessScope | None]:
    """Bind `scope` to the current MCP context and return the reset token."""
    return _MCP_ACCESS_SCOPE.set(scope)


def reset_mcp_scope(token: Token[AccessScope | None]) -> None:
    """Restore the previous MCP `AccessScope` binding."""
    _MCP_ACCESS_SCOPE.reset(token)


@contextmanager
def bind_mcp_scope(scope: AccessScope | None) -> Iterator[AccessScope | None]:
    """Bind `scope` to the current MCP context for the duration of the block."""
    token = _MCP_ACCESS_SCOPE.set(scope)
    try:
        yield scope
    finally:
        _MCP_ACCESS_SCOPE.reset(token)


_ORG_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def safe_org_segment(org_id: str) -> str:
    """Map an arbitrary tenant `org_id` to one deterministic, filesystem-safe segment.

    Accepts the strict allowlist `[A-Za-z0-9._-]{1,64}` excluding `.` and `..`;
    any other value (slashes, whitespace, control characters, unicode, overly
    long IDs, or reserved dot segments) falls back to `org_<sha256[:32]>`.
    """
    if org_id not in (".", "..") and _ORG_SEGMENT_RE.fullmatch(org_id):
        return org_id
    digest = hashlib.sha256(org_id.encode("utf-8")).hexdigest()[:32]
    return f"org_{digest}"


def _read_only_message(permission: Permission) -> str:
    if permission is Permission.STORE_MANAGE:
        return STORES_READ_ONLY_MESSAGE
    if permission is Permission.SETTINGS_WRITE:
        return SETTINGS_READ_ONLY_MESSAGE
    return DEPLOYMENT_READ_ONLY_MESSAGE


@dataclass(frozen=True)
class LocalAuthorizer:
    """Authorization strategy for `AUTH_MODE=disabled` (single-node / local deployments)."""

    read_only: bool = False
    admin_token_configured: bool = False

    def resolve_scope(
        self,
        principal: Principal,
        *,
        admin_token_valid: bool = False,
    ) -> AccessScope:
        """Grant all permissions, stripping admin writes when read-only or locked by token."""
        permissions = ALL_PERMISSIONS
        if self.read_only or (self.admin_token_configured and not admin_token_valid):
            permissions = ALL_PERMISSIONS - ADMIN_WRITE_PERMISSIONS
        return AccessScope(
            org_id=principal.org_id,
            user_id=principal.user_id,
            subject_key=principal.subject_key,
            roles=principal.roles,
            permissions=permissions,
            auth_mode="disabled",
        )

    def authorize(self, scope: AccessScope, permission: Permission) -> None:
        """Verify `scope` holds `permission`, raising 403 on read-only or 401 when token-locked."""
        if scope.has(permission):
            return
        if self.read_only and permission in ADMIN_WRITE_PERMISSIONS:
            raise AuthorizationError(_read_only_message(permission))
        if (
            not self.read_only
            and self.admin_token_configured
            and permission in ADMIN_WRITE_PERMISSIONS
        ):
            raise AdminTokenRequiredError(SETTINGS_LOCKED_MESSAGE)
        raise AuthorizationError(f"Missing required permission: {permission.value}")


class RbacAuthorizer:
    """Role-based authorization strategy for `AUTH_MODE=fake-oidc` and `AUTH_MODE=oidc`.

    Maps OIDC roles (via optional `role_map` aliases) to canonical permission sets,
    intersects with `read_only`, and intentionally ignores `admin_token_valid`.
    """

    def __init__(
        self,
        read_only: bool = False,
        role_map: Mapping[str, str] | None = None,
        allow_org_admin_settings: bool = True,
        auth_mode: AuthMode = "oidc",
    ) -> None:
        self._read_only = read_only
        self._role_map: dict[str, str] = {}
        if role_map:
            for raw_key, raw_value in role_map.items():
                clean_key = raw_key.strip()
                clean_value = raw_value.strip()
                if clean_key and clean_value:
                    self._role_map[clean_key] = clean_value
        self._allow_org_admin_settings = allow_org_admin_settings
        self._auth_mode: AuthMode = auth_mode

        admin_permissions = EDITOR_PERMISSIONS | {Permission.ORG_MANAGE}
        if allow_org_admin_settings:
            admin_permissions = admin_permissions | {
                Permission.SETTINGS_WRITE,
                Permission.STORE_MANAGE,
            }
        superadmin_permissions = EDITOR_PERMISSIONS | {
            Permission.ORG_MANAGE,
            Permission.SETTINGS_WRITE,
            Permission.STORE_MANAGE,
            Permission.PLATFORM_ADMIN,
        }
        self._role_permissions: dict[str, frozenset[Permission]] = {
            "viewer": VIEWER_PERMISSIONS,
            "editor": EDITOR_PERMISSIONS,
            "admin": admin_permissions,
            "superadmin": superadmin_permissions,
            "mcp": MCP_PERMISSIONS,
        }

    @property
    def read_only(self) -> bool:
        return self._read_only

    @property
    def role_map(self) -> Mapping[str, str]:
        return dict(self._role_map)

    @property
    def allow_org_admin_settings(self) -> bool:
        return self._allow_org_admin_settings

    @property
    def auth_mode(self) -> AuthMode:
        return self._auth_mode

    def resolve_scope(
        self,
        principal: Principal,
        *,
        admin_token_valid: bool = False,
    ) -> AccessScope:
        """Resolve effective permissions from `principal.roles`; `admin_token_valid` is ignored."""
        del admin_token_valid
        normalized_roles: set[str] = set()
        granted: set[Permission] = set()
        for raw_role in principal.roles:
            clean_role = raw_role.strip()
            if not clean_role:
                continue
            canonical = self._role_map.get(clean_role, clean_role)
            normalized_roles.add(canonical)
            role_perms = self._role_permissions.get(canonical)
            if role_perms is not None:
                granted.update(role_perms)

        if self._read_only:
            granted.difference_update(ADMIN_WRITE_PERMISSIONS)

        return AccessScope(
            org_id=principal.org_id,
            user_id=principal.user_id,
            subject_key=principal.subject_key,
            roles=frozenset(normalized_roles),
            permissions=frozenset(granted),
            auth_mode=self._auth_mode,
        )

    def authorize(self, scope: AccessScope, permission: Permission) -> None:
        """Raise `AuthorizationError` (403) when `scope` lacks `permission`."""
        if scope.has(permission):
            return
        if self._read_only and permission in ADMIN_WRITE_PERMISSIONS:
            raise AuthorizationError(_read_only_message(permission))
        raise AuthorizationError(f"Missing required permission: {permission.value}")

"""Domain authorization primitives — `(Resource, Action)` capabilities, scopes, and strategies.

Pure standard-library module (zero third-party imports) defining the canonical
`Resource` and `Action` enums, structured `Permission(resource, action)` grants,
optional object-level `ResourceContext`, the resolved per-request `AccessScope`,
domain authorization errors (`AuthorizationError`, `AdminTokenRequiredError`),
and the two strategy implementations of `domain.ports.Authorizer`:

- `LocalAuthorizer` (`AUTH_MODE=disabled`): preserves single-node and
  `ADMIN_TOKEN` / `read_only` semantics.
- `RbacAuthorizer` (`AUTH_MODE=fake-oidc` / `oidc`): derives effective
  permissions purely from mapped OIDC roles and `read_only`, completely ignoring
  `ADMIN_TOKEN`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from domain.identity import AuthenticationError, AuthMode

if TYPE_CHECKING:
    from domain.identity import Principal


class Resource(StrEnum):
    """Domain resource families subject to authorization."""

    DOCUMENT = "document"
    STORE = "store"
    SETTINGS = "settings"
    MCP = "mcp"
    ORG = "org"
    PLATFORM = "platform"


class Action(StrEnum):
    """Canonical operations performed on a `Resource`."""

    READ = "read"
    WRITE = "write"
    DELETE = "delete"
    MANAGE = "manage"


@dataclass(frozen=True, order=True)
class Permission:
    """Structured `(resource, action)` capability pair, serialized as `"resource:action"`."""

    resource: Resource
    action: Action

    @property
    def key(self) -> str:
        """Wire representation (`"<resource>:<action>"`)."""
        return f"{self.resource.value}:{self.action.value}"

    def __str__(self) -> str:
        return self.key


@dataclass(frozen=True)
class ResourceContext:
    """Optional object-level context for tenant isolation and private-resource checks."""

    org_id: str | None = None
    owner_user_id: str | None = None
    is_private: bool = False


VIEWER_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        Permission(Resource.DOCUMENT, Action.READ),
        Permission(Resource.STORE, Action.READ),
        Permission(Resource.SETTINGS, Action.READ),
    }
)

EDITOR_PERMISSIONS: frozenset[Permission] = VIEWER_PERMISSIONS | frozenset(
    {
        Permission(Resource.DOCUMENT, Action.WRITE),
        Permission(Resource.DOCUMENT, Action.DELETE),
        Permission(Resource.STORE, Action.WRITE),
    }
)

MCP_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        Permission(Resource.MCP, Action.READ),
        Permission(Resource.DOCUMENT, Action.READ),
    }
)

ADMIN_WRITE_PERMISSIONS: frozenset[Permission] = frozenset(
    {
        Permission(Resource.SETTINGS, Action.MANAGE),
        Permission(Resource.STORE, Action.MANAGE),
        Permission(Resource.PLATFORM, Action.MANAGE),
    }
)

ALL_PERMISSIONS: frozenset[Permission] = (
    EDITOR_PERMISSIONS
    | MCP_PERMISSIONS
    | ADMIN_WRITE_PERMISSIONS
    | frozenset({Permission(Resource.ORG, Action.MANAGE)})
)

_PERMISSIONS_BY_KEY: Mapping[str, Permission] = {p.key: p for p in ALL_PERMISSIONS}


def parse_permission_key(raw: str) -> Permission:
    """Parse a canonical `"<resource>:<action>"` permission key into a `Permission`."""
    permission = _PERMISSIONS_BY_KEY.get(raw)
    if permission is None:
        raise ValueError(f"Unknown permission key: {raw!r}")
    return permission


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
    email: str | None = None
    display_name: str | None = None
    workspace_id: str | None = None
    allowed_permissions: frozenset[Permission] | None = None
    api_key_id: str | None = None
    can_manage_target: bool = False

    @property
    def actor_name(self) -> str | None:
        """Human-readable caller attribution name, or `None` for anonymous/system scopes."""
        return (
            self.display_name
            or self.email
            or (None if self.user_id in ("", "system") else self.user_id)
        )

    def can(self, action: Action, resource: Resource) -> bool:
        """Return `True` iff this scope may perform `action` on `resource`."""
        return Permission(resource, action) in self.permissions

    def has(self, permission: Permission) -> bool:
        """Return `True` iff this scope holds `permission`."""
        return permission in self.permissions

    def can_access_private(self, owner_user_id: str) -> bool:
        """Return `True` for the resource creator or an org/platform administrator."""
        return (
            (bool(owner_user_id) and self.user_id == owner_user_id)
            or self.can(Action.MANAGE, Resource.ORG)
            or self.can(Action.MANAGE, Resource.PLATFORM)
        )

    def can_manage_owned(self, owner_user_id: str) -> bool:
        """Return `True` when this scope may delete or change visibility of an owned resource."""
        if self.api_key_id is not None:
            return False
        if self.can_manage_target:
            return True
        return self.auth_mode == "disabled" or self.can_access_private(owner_user_id)

    def can_transfer_ownership(self, owner_user_id: str) -> bool:
        """Return `True` strictly for the current owner, org/platform admin, or local disabled mode."""
        if self.api_key_id is not None:
            return False
        return self.auth_mode == "disabled" or self.can_access_private(owner_user_id)

    @classmethod
    def system_default(
        cls,
        *,
        org_id: str = "default",
        user_id: str = "system",
        permissions: frozenset[Permission] | None = None,
        workspace_id: str | None = None,
    ) -> AccessScope:
        """Default scope for `AUTH_MODE=disabled` or internal background/CLI tasks."""
        return cls(
            org_id=org_id,
            user_id=user_id,
            subject_key=user_id,
            roles=frozenset(),
            permissions=ALL_PERMISSIONS if permissions is None else permissions,
            auth_mode="disabled",
            workspace_id=workspace_id,
        )


def _read_only_message(resource: Resource) -> str:
    if resource is Resource.STORE:
        return STORES_READ_ONLY_MESSAGE
    if resource is Resource.SETTINGS:
        return SETTINGS_READ_ONLY_MESSAGE
    return DEPLOYMENT_READ_ONLY_MESSAGE


def _authorize_resource_context(scope: AccessScope, resource_context: ResourceContext) -> None:
    """Enforce tenant isolation and private-resource ownership when object context is supplied."""
    if (
        resource_context.org_id is not None
        and resource_context.org_id != scope.org_id
        and not scope.can(Action.MANAGE, Resource.PLATFORM)
    ):
        raise AuthorizationError("Cross-organization access denied.")
    if resource_context.is_private and not scope.can_access_private(
        resource_context.owner_user_id or ""
    ):
        raise AuthorizationError("Access to private resource denied.")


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
        if principal.allowed_permissions is not None:
            permissions = permissions & principal.allowed_permissions
        return AccessScope(
            org_id=principal.org_id,
            user_id=principal.user_id,
            subject_key=principal.subject_key,
            roles=principal.roles,
            permissions=permissions,
            auth_mode="disabled",
            email=principal.email,
            display_name=principal.display_name,
            workspace_id=principal.workspace_id,
            allowed_permissions=principal.allowed_permissions,
            api_key_id=principal.api_key_id,
        )

    def authorize(
        self,
        scope: AccessScope,
        action: Action,
        resource: Resource,
        *,
        resource_context: ResourceContext | None = None,
    ) -> None:
        """Verify `scope` may perform `action` on `resource`, plus optional object context."""
        required = Permission(resource, action)
        if not scope.has(required):
            if self.read_only and required in ADMIN_WRITE_PERMISSIONS:
                raise AuthorizationError(_read_only_message(resource))
            if (
                not self.read_only
                and self.admin_token_configured
                and required in ADMIN_WRITE_PERMISSIONS
            ):
                raise AdminTokenRequiredError(SETTINGS_LOCKED_MESSAGE)
            raise AuthorizationError(f"Missing required permission: {required.key}")
        if resource_context is not None:
            _authorize_resource_context(scope, resource_context)


class RbacAuthorizer:
    """Role-based authorization strategy for `AUTH_MODE=fake-oidc` and `AUTH_MODE=oidc`.

    Maps OIDC roles (via optional `role_map` aliases) to canonical `(Resource, Action)`
    permission sets, intersects with `read_only`, and intentionally ignores `admin_token_valid`.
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

        admin_permissions = EDITOR_PERMISSIONS | {Permission(Resource.ORG, Action.MANAGE)}
        if allow_org_admin_settings:
            admin_permissions = admin_permissions | {
                Permission(Resource.SETTINGS, Action.MANAGE),
                Permission(Resource.STORE, Action.MANAGE),
            }
        superadmin_permissions = EDITOR_PERMISSIONS | {
            Permission(Resource.ORG, Action.MANAGE),
            Permission(Resource.SETTINGS, Action.MANAGE),
            Permission(Resource.STORE, Action.MANAGE),
            Permission(Resource.PLATFORM, Action.MANAGE),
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

        if principal.allowed_permissions is not None:
            if normalized_roles:
                granted.intersection_update(principal.allowed_permissions)
            else:
                granted = set(principal.allowed_permissions)

        if self._read_only:
            granted.difference_update(ADMIN_WRITE_PERMISSIONS)

        return AccessScope(
            org_id=principal.org_id,
            user_id=principal.user_id,
            subject_key=principal.subject_key,
            roles=frozenset(normalized_roles),
            permissions=frozenset(granted),
            auth_mode=self._auth_mode,
            email=principal.email,
            display_name=principal.display_name,
            workspace_id=principal.workspace_id,
            allowed_permissions=principal.allowed_permissions,
            api_key_id=principal.api_key_id,
        )

    def authorize(
        self,
        scope: AccessScope,
        action: Action,
        resource: Resource,
        *,
        resource_context: ResourceContext | None = None,
    ) -> None:
        """Raise `AuthorizationError` (403) when `scope` cannot perform `action` on `resource`."""
        required = Permission(resource, action)
        if not scope.has(required):
            if self._read_only and required in ADMIN_WRITE_PERMISSIONS:
                raise AuthorizationError(_read_only_message(resource))
            raise AuthorizationError(f"Missing required permission: {required.key}")
        if resource_context is not None:
            _authorize_resource_context(scope, resource_context)

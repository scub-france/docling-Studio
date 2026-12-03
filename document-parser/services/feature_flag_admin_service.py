"""Admin feature-flag override service — tenant-scoped RBAC, persistence & hot-reload.

Enforces strict multitenant access rules:
- `auth_mode == "disabled"` or `"superadmin"` role: instance-wide access (`global`, any `org_id`, any `user_id`).
- `"admin"` role: org-scoped access (`org_id == principal.org_id` and users within `principal.org_id` only;
  cannot view or modify `global` overrides or any other organization's overrides).
- Non-admin roles (`viewer`, `editor`, etc.): `403 Forbidden`.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from domain.feature_flags import (
    FlagBlastRadius,
    FlagEvaluationContext,
    FlagLifecycle,
    FlagOverride,
    FlagOverrideScope,
    FlagPrecondition,
    FlagValue,
    FlagValueTypeName,
    canonical_flag_key,
    flag_value_type_name,
    get_flag_constraints,
    validate_flag_override_value,
)
from services.config_overrides import (
    AppConfigError,
    AppConfigValidationError,
    require_writable,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from domain.identity import AuthMode, Principal
    from domain.ports import FeatureFlagOverrideRepository
    from services.feature_flag_service import FeatureFlagService

logger = logging.getLogger(__name__)

ConfiguredSource = Literal["user_db", "org_db", "rule", "global_db", "env", "default"]


class FeatureFlagAdminForbiddenError(AppConfigError):
    """Raised when the caller lacks admin role or crosses their organization boundary (403)."""

    http_status = 403


@dataclass(frozen=True)
class FlagTargetScope:
    """Normalized scope target inspected or mutated in the admin dashboard."""

    scope_type: FlagOverrideScope
    org_id: str = ""
    user_id: str = ""


@dataclass(frozen=True)
class FlagOverrideCounts:
    """Count of active DB overrides visible to the caller for one flag."""

    global_count: int
    org_count: int
    user_count: int


@dataclass(frozen=True)
class FlagAdminEntryView:
    """Resolved metadata, policy value, effective outcome, and override state for one flag."""

    key: str
    value_type: FlagValueTypeName
    default_value: FlagValue
    env_default_value: FlagValue
    description: str
    legacy_env_var: str | None
    preconditions: tuple[FlagPrecondition, ...]
    required_capability: str | None
    allowed_values: tuple[str, ...] | None
    min_value: int | float | None
    max_value: int | float | None
    configured_value: FlagValue
    configured_source: ConfiguredSource
    effective_value: FlagValue
    effective_reason: str
    blocked_by: str | None
    scope_override_value: FlagValue | None
    override_counts: FlagOverrideCounts
    lifecycle: FlagLifecycle = "permanent"
    remove_by: str | None = None
    lifecycle_note: str = ""
    blast_radius: FlagBlastRadius = field(default_factory=FlagBlastRadius)


@dataclass(frozen=True)
class FeatureFlagAdminView:
    """Complete admin dashboard snapshot scoped to the caller's permissions."""

    read_only: bool
    can_edit_global: bool
    allowed_org_id: str | None
    known_orgs: tuple[str, ...]
    known_users: tuple[str, ...]
    capabilities: Mapping[str, bool]
    target: FlagTargetScope
    flags: tuple[FlagAdminEntryView, ...]
    overrides: tuple[FlagOverride, ...]


@dataclass(frozen=True)
class _AdminPermissions:
    can_edit_global: bool
    allowed_org_id: str | None


class FeatureFlagAdminService:
    """Manage runtime feature-flag overrides in SQLite and hot-apply them to OpenFeature."""

    def __init__(
        self,
        *,
        repo: FeatureFlagOverrideRepository,
        flag_service: FeatureFlagService,
        env_defaults: Mapping[str, FlagValue],
        apply_overrides: Callable[[Sequence[FlagOverride]], None],
        auth_mode: AuthMode = "disabled",
        deployment_mode: str = "self-hosted",
        read_only: bool = False,
        known_personas: Sequence[Mapping[str, object]] = (),
        blast_radius_probe: Callable[[], Mapping[str, FlagBlastRadius]] | None = None,
    ) -> None:
        self._repo = repo
        self._flag_service = flag_service
        self._env_defaults = dict(env_defaults)
        self._apply_overrides = apply_overrides
        self._auth_mode = auth_mode
        self._deployment_mode = deployment_mode
        self._read_only = read_only
        self._known_personas = tuple(known_personas)
        self._blast_radius_probe = blast_radius_probe

    async def apply_effective(self) -> None:
        """Load persisted overrides at boot and publish them to the OpenFeature provider."""
        overrides = await self._repo.list_all()
        self._apply_overrides(overrides)

    async def get_view(
        self,
        principal: Principal,
        *,
        scope_type: str | None = None,
        org_id: str | None = None,
        user_id: str | None = None,
    ) -> FeatureFlagAdminView:
        """Return the admin view and evaluated values for the requested target scope."""
        perms = self._resolve_permissions(principal)
        target = self._normalize_target(
            principal,
            perms,
            scope_type=scope_type,
            org_id=org_id,
            user_id=user_id,
            require_explicit_user=False,
        )
        all_overrides = await self._repo.list_all()
        return self._build_view(principal, perms, target, all_overrides)

    async def upsert_override(
        self,
        principal: Principal,
        *,
        scope_type: str,
        org_id: str,
        user_id: str,
        flag_key: str,
        value: object,
    ) -> FeatureFlagAdminView:
        """Validate, persist, and hot-apply a single flag override."""
        perms = self._resolve_permissions(principal)
        require_writable(self._read_only)
        target = self._normalize_target(
            principal,
            perms,
            scope_type=scope_type,
            org_id=org_id,
            user_id=user_id,
            require_explicit_user=True,
        )

        flag_key = canonical_flag_key(flag_key)
        spec = self._flag_service.get_spec(flag_key)
        if spec is None:
            raise AppConfigValidationError(f"Unknown feature flag '{flag_key}'")

        try:
            validated_val = validate_flag_override_value(spec, value)
        except ValueError as exc:
            raise AppConfigValidationError(str(exc)) from exc

        override = FlagOverride(
            scope_type=target.scope_type,
            org_id=target.org_id,
            user_id=target.user_id,
            flag_key=flag_key,
            value=validated_val,
            updated_by=principal.user_id,
        )
        await self._repo.upsert(override)
        all_overrides = await self._repo.list_all()
        self._apply_overrides(all_overrides)
        logger.info(
            "Feature flag override saved by %s: scope=%s org=%s user=%s flag=%s value=%r",
            principal.user_id,
            target.scope_type,
            target.org_id or "*",
            target.user_id or "*",
            flag_key,
            validated_val,
        )
        return self._build_view(principal, perms, target, all_overrides)

    async def delete_overrides(
        self,
        principal: Principal,
        *,
        scope_type: str,
        org_id: str = "",
        user_id: str = "",
        flag_key: str | None = None,
    ) -> FeatureFlagAdminView:
        """Delete one flag override or reset an entire scope, then hot-apply."""
        perms = self._resolve_permissions(principal)
        require_writable(self._read_only)
        target = self._normalize_target(
            principal,
            perms,
            scope_type=scope_type,
            org_id=org_id,
            user_id=user_id,
            require_explicit_user=True,
        )

        if flag_key is not None and flag_key.strip():
            cleaned_key = canonical_flag_key(flag_key.strip())
            if self._flag_service.get_spec(cleaned_key) is None:
                raise AppConfigValidationError(f"Unknown feature flag '{cleaned_key}'")
            await self._repo.delete_one(
                scope_type=target.scope_type,
                org_id=target.org_id,
                user_id=target.user_id,
                flag_key=cleaned_key,
            )
        else:
            await self._repo.delete_scope(
                scope_type=target.scope_type,
                org_id=target.org_id,
                user_id=target.user_id,
            )

        all_overrides = await self._repo.list_all()
        self._apply_overrides(all_overrides)
        return self._build_view(principal, perms, target, all_overrides)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _resolve_permissions(self, principal: Principal) -> _AdminPermissions:
        if self._auth_mode == "disabled" or "superadmin" in principal.roles:
            return _AdminPermissions(can_edit_global=True, allowed_org_id=None)
        if "admin" in principal.roles:
            return _AdminPermissions(can_edit_global=False, allowed_org_id=principal.org_id)
        raise FeatureFlagAdminForbiddenError(
            "Administrator role is required to access feature flag management"
        )

    def _normalize_target(
        self,
        principal: Principal,
        perms: _AdminPermissions,
        *,
        scope_type: str | None,
        org_id: str | None,
        user_id: str | None,
        require_explicit_user: bool,
    ) -> FlagTargetScope:
        default_scope: FlagOverrideScope = "global" if perms.can_edit_global else "org"
        raw_scope = (scope_type or default_scope).strip().lower()
        if raw_scope not in ("global", "org", "user"):
            raise AppConfigValidationError(
                f"scopeType must be 'global', 'org', or 'user' (got {scope_type!r})"
            )

        if raw_scope == "global":
            if not perms.can_edit_global:
                raise FeatureFlagAdminForbiddenError(
                    "Organization administrators cannot view or modify global feature-flag defaults"
                )
            return FlagTargetScope(scope_type="global", org_id="", user_id="")

        cleaned_org = (org_id if org_id is not None else "").strip()
        if not cleaned_org:
            cleaned_org = perms.allowed_org_id or principal.org_id
        if not cleaned_org:
            raise AppConfigValidationError("orgId is required for organization and user scopes")

        if perms.allowed_org_id is not None and cleaned_org != perms.allowed_org_id:
            raise FeatureFlagAdminForbiddenError(
                f"Organization administrator for '{perms.allowed_org_id}' cannot access '{cleaned_org}'"
            )

        if raw_scope == "org":
            return FlagTargetScope(scope_type="org", org_id=cleaned_org, user_id="")

        cleaned_user = (user_id if user_id is not None else "").strip()
        if not cleaned_user:
            if require_explicit_user:
                raise AppConfigValidationError("userId is required when scopeType is 'user'")
            cleaned_user = principal.user_id if principal.org_id == cleaned_org else ""
        return FlagTargetScope(scope_type="user", org_id=cleaned_org, user_id=cleaned_user)

    def _visible_overrides(
        self,
        perms: _AdminPermissions,
        all_overrides: Sequence[FlagOverride],
    ) -> list[FlagOverride]:
        if perms.allowed_org_id is None:
            return list(all_overrides)
        return [
            ov
            for ov in all_overrides
            if ov.scope_type in ("org", "user") and ov.org_id == perms.allowed_org_id
        ]

    def _collect_known_orgs_and_users(
        self,
        principal: Principal,
        perms: _AdminPermissions,
        visible_overrides: Sequence[FlagOverride],
        selected_org: str,
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        if perms.allowed_org_id is not None:
            orgs = {perms.allowed_org_id}
        else:
            orgs = {principal.org_id} if principal.org_id else set()
            for ov in visible_overrides:
                if ov.org_id:
                    orgs.add(ov.org_id)
            for persona in self._known_personas:
                p_org = str(persona.get("orgId") or "").strip()
                if p_org:
                    orgs.add(p_org)

        target_org = selected_org or perms.allowed_org_id or principal.org_id
        users: set[str] = set()
        if principal.org_id == target_org and principal.user_id:
            users.add(principal.user_id)
        for ov in visible_overrides:
            if ov.scope_type == "user" and ov.org_id == target_org and ov.user_id:
                users.add(ov.user_id)
        for persona in self._known_personas:
            p_org = str(persona.get("orgId") or "").strip()
            p_id = str(persona.get("id") or "").strip()
            if p_org == target_org and p_id:
                users.add(f"usr_{p_id}" if not p_id.startswith("usr_") else p_id)

        return tuple(sorted(orgs)), tuple(sorted(users))

    def _build_preview_context(self, target: FlagTargetScope) -> FlagEvaluationContext:
        if target.scope_type == "global":
            return FlagEvaluationContext(
                targeting_key="global",
                org_id="",
                user_id="",
                roles=(),
                deployment_mode=self._deployment_mode,
            )
        return FlagEvaluationContext(
            targeting_key=f"org:{target.org_id}",
            org_id=target.org_id,
            user_id=target.user_id if target.scope_type == "user" else "",
            roles=(),
            deployment_mode=self._deployment_mode,
        )

    def _resolve_configured_source(
        self,
        flag_key: str,
        target: FlagTargetScope,
        leaf_reason: str,
        override_index: Mapping[tuple[str, str, str, str], FlagOverride],
    ) -> ConfiguredSource:
        if (
            target.scope_type == "user"
            and target.user_id
            and ("user", target.org_id, target.user_id, flag_key) in override_index
        ):
            return "user_db"
        if (
            target.scope_type in ("org", "user")
            and target.org_id
            and ("org", target.org_id, "", flag_key) in override_index
        ):
            return "org_db"
        if leaf_reason in ("TARGETING_MATCH", "SPLIT"):
            return "rule"
        if ("global", "", "", flag_key) in override_index:
            return "global_db"
        if flag_key in self._env_defaults:
            return "env"
        return "default"

    def _build_view(
        self,
        principal: Principal,
        perms: _AdminPermissions,
        target: FlagTargetScope,
        all_overrides: Sequence[FlagOverride],
    ) -> FeatureFlagAdminView:
        override_index = {
            (ov.scope_type, ov.org_id, ov.user_id, ov.flag_key): ov for ov in all_overrides
        }
        visible = self._visible_overrides(perms, all_overrides)
        known_orgs, known_users = self._collect_known_orgs_and_users(
            principal,
            perms,
            visible,
            target.org_id,
        )

        preview_ctx = self._build_preview_context(target)
        effective_map = self._flag_service.evaluate_all(preview_ctx)
        capabilities = self._flag_service.probe_capabilities()
        blast_radius_map = (
            self._blast_radius_probe() if self._blast_radius_probe is not None else {}
        )

        entries: list[FlagAdminEntryView] = []
        for spec in self._flag_service.list_specs():
            leaf_res = self._flag_service.evaluate_leaf(spec.key, preview_ctx)
            effective_res = effective_map[spec.key]
            constraints = get_flag_constraints(spec)
            scope_ov = override_index.get(
                (target.scope_type, target.org_id, target.user_id, spec.key)
            )
            counts = FlagOverrideCounts(
                global_count=sum(
                    1 for ov in visible if ov.flag_key == spec.key and ov.scope_type == "global"
                ),
                org_count=sum(
                    1 for ov in visible if ov.flag_key == spec.key and ov.scope_type == "org"
                ),
                user_count=sum(
                    1 for ov in visible if ov.flag_key == spec.key and ov.scope_type == "user"
                ),
            )
            entries.append(
                FlagAdminEntryView(
                    key=spec.key,
                    value_type=flag_value_type_name(spec.default),
                    default_value=spec.default,
                    env_default_value=self._env_defaults.get(spec.key, spec.default),
                    description=spec.description,
                    legacy_env_var=spec.legacy_env_var,
                    preconditions=spec.preconditions,
                    required_capability=spec.required_capability,
                    allowed_values=constraints.allowed_values,
                    min_value=constraints.min_value,
                    max_value=constraints.max_value,
                    configured_value=leaf_res.value,
                    configured_source=self._resolve_configured_source(
                        spec.key,
                        target,
                        leaf_res.reason,
                        override_index,
                    ),
                    effective_value=effective_res.value,
                    effective_reason=effective_res.reason,
                    blocked_by=effective_res.blocked_by,
                    scope_override_value=scope_ov.value if scope_ov is not None else None,
                    override_counts=counts,
                    lifecycle=spec.lifecycle,
                    remove_by=spec.remove_by,
                    lifecycle_note=spec.lifecycle_note,
                    blast_radius=blast_radius_map.get(spec.key, FlagBlastRadius()),
                )
            )

        return FeatureFlagAdminView(
            read_only=self._read_only,
            can_edit_global=perms.can_edit_global,
            allowed_org_id=perms.allowed_org_id,
            known_orgs=known_orgs,
            known_users=known_users,
            capabilities=capabilities,
            target=target,
            flags=tuple(entries),
            overrides=tuple(visible),
        )

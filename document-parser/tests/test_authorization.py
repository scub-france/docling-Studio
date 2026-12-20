"""Unit and HTTP tests for domain authorization, RBAC policy, settings, and API deps."""

from __future__ import annotations

import logging
from dataclasses import FrozenInstanceError
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from api import deps
from api.errors import install_error_handlers, to_http_error
from bootstrap.factories import build_auth_components, build_authorizer
from domain.authorization import (
    ADMIN_WRITE_PERMISSIONS,
    ALL_PERMISSIONS,
    EDITOR_PERMISSIONS,
    MCP_PERMISSIONS,
    SETTINGS_LOCKED_MESSAGE,
    STORES_READ_ONLY_MESSAGE,
    VIEWER_PERMISSIONS,
    AccessScope,
    AdminTokenRequiredError,
    AuthorizationError,
    LocalAuthorizer,
    Permission,
    RbacAuthorizer,
)
from domain.identity import AuthenticationError, Principal
from domain.ports import Authorizer
from infra.auth.claim_mapper import ClaimMapper
from infra.settings import Settings
from tests.app_state import wire_state

EXPECTED_PERMISSIONS: set[str] = {
    "document:read",
    "document:write",
    "document:delete",
    "document:export",
    "analysis:read",
    "analysis:run",
    "analysis:import",
    "analysis:edit",
    "analysis:delete",
    "page_review:write",
    "ask:read",
    "ask:use",
    "ask:clear",
    "version:read",
    "version:restore",
    "chunk:write",
    "ingestion:run",
    "search:read",
    "settings:read",
    "settings:write",
    "store:read",
    "store:manage",
    "mcp:use",
    "org:manage",
    "platform:admin",
}


class TestPermissionCatalogAndAccessScope:
    def test_permission_enum_has_exact_25_canonical_values(self) -> None:
        assert len(Permission) == 25
        assert {p.value for p in Permission} == EXPECTED_PERMISSIONS
        assert frozenset(Permission) == ALL_PERMISSIONS
        assert (
            frozenset(
                {
                    Permission.SETTINGS_WRITE,
                    Permission.STORE_MANAGE,
                    Permission.PLATFORM_ADMIN,
                }
            )
            == ADMIN_WRITE_PERMISSIONS
        )

    def test_access_scope_immutability_has_and_can_access_private(self) -> None:
        viewer_scope = AccessScope(
            org_id="org-a",
            user_id="usr-1",
            subject_key="https://idp.example|usr-1",
            roles=frozenset({"viewer"}),
            permissions=VIEWER_PERMISSIONS,
            auth_mode="oidc",
        )
        assert viewer_scope.has(Permission.DOCUMENT_READ) is True
        assert viewer_scope.has(Permission.DOCUMENT_WRITE) is False
        assert viewer_scope.can_access_private("usr-1") is True
        assert viewer_scope.can_access_private("usr-2") is False
        assert viewer_scope.can_access_private("") is False

        org_admin_scope = AccessScope(
            org_id="org-a",
            user_id="usr-admin",
            subject_key="usr-admin",
            roles=frozenset({"admin"}),
            permissions=frozenset({Permission.ORG_MANAGE}),
            auth_mode="oidc",
        )
        assert org_admin_scope.can_access_private("usr-other") is True

        platform_admin_scope = AccessScope(
            org_id="org-platform",
            user_id="usr-super",
            subject_key="usr-super",
            roles=frozenset({"superadmin"}),
            permissions=frozenset({Permission.PLATFORM_ADMIN}),
            auth_mode="oidc",
        )
        assert platform_admin_scope.can_access_private("usr-other") is True

        with pytest.raises(FrozenInstanceError):
            viewer_scope.org_id = "org-b"  # type: ignore[misc]

    def test_access_scope_system_default(self) -> None:
        default_scope = AccessScope.system_default()
        assert default_scope.org_id == "default"
        assert default_scope.user_id == "system"
        assert default_scope.subject_key == "system"
        assert default_scope.roles == frozenset()
        assert default_scope.permissions == ALL_PERMISSIONS
        assert default_scope.auth_mode == "disabled"

        restricted = AccessScope.system_default(
            org_id="org-cli",
            user_id="cli-bot",
            permissions=frozenset({Permission.DOCUMENT_READ}),
        )
        assert restricted.org_id == "org-cli"
        assert restricted.user_id == "cli-bot"
        assert restricted.subject_key == "cli-bot"
        assert restricted.permissions == frozenset({Permission.DOCUMENT_READ})

    def test_authorizer_port_is_runtime_checkable(self) -> None:
        assert isinstance(LocalAuthorizer(), Authorizer)
        assert isinstance(RbacAuthorizer(), Authorizer)


class TestLocalAuthorizer:
    def test_open_local_grants_all_permissions(self) -> None:
        authorizer = LocalAuthorizer(read_only=False, admin_token_configured=False)
        scope = authorizer.resolve_scope(Principal.system_default())
        assert scope.auth_mode == "disabled"
        assert scope.permissions == ALL_PERMISSIONS
        for perm in Permission:
            authorizer.authorize(scope, perm)

    def test_admin_token_configured_locks_admin_writes_until_valid(self) -> None:
        authorizer = LocalAuthorizer(read_only=False, admin_token_configured=True)
        locked = authorizer.resolve_scope(Principal.system_default(), admin_token_valid=False)
        assert locked.permissions == ALL_PERMISSIONS - ADMIN_WRITE_PERMISSIONS

        for perm in ADMIN_WRITE_PERMISSIONS:
            with pytest.raises(AdminTokenRequiredError) as exc_info:
                authorizer.authorize(locked, perm)
            assert str(exc_info.value) == SETTINGS_LOCKED_MESSAGE
            assert exc_info.value.http_status == 401

        for perm in ALL_PERMISSIONS - ADMIN_WRITE_PERMISSIONS:
            authorizer.authorize(locked, perm)

        unlocked = authorizer.resolve_scope(Principal.system_default(), admin_token_valid=True)
        assert unlocked.permissions == ALL_PERMISSIONS
        for perm in Permission:
            authorizer.authorize(unlocked, perm)

    @pytest.mark.parametrize("admin_token_configured", [False, True])
    @pytest.mark.parametrize("admin_token_valid", [False, True])
    def test_read_only_blocks_admin_writes_with_403_even_with_valid_token(
        self, admin_token_configured: bool, admin_token_valid: bool
    ) -> None:
        authorizer = LocalAuthorizer(
            read_only=True,
            admin_token_configured=admin_token_configured,
        )
        scope = authorizer.resolve_scope(
            Principal.system_default(),
            admin_token_valid=admin_token_valid,
        )
        assert scope.permissions == ALL_PERMISSIONS - ADMIN_WRITE_PERMISSIONS

        with pytest.raises(AuthorizationError, match=STORES_READ_ONLY_MESSAGE):
            authorizer.authorize(scope, Permission.STORE_MANAGE)
        with pytest.raises(AuthorizationError, match="read-only"):
            authorizer.authorize(scope, Permission.SETTINGS_WRITE)
        with pytest.raises(AuthorizationError, match="read-only"):
            authorizer.authorize(scope, Permission.PLATFORM_ADMIN)

    def test_missing_non_admin_permission_raises_authorization_error(self) -> None:
        authorizer = LocalAuthorizer()
        empty_scope = AccessScope.system_default(permissions=frozenset())
        with pytest.raises(AuthorizationError, match="document:read"):
            authorizer.authorize(empty_scope, Permission.DOCUMENT_READ)


class TestRbacAuthorizer:
    def test_canonical_role_permission_sets(self) -> None:
        authorizer = RbacAuthorizer(allow_org_admin_settings=True, auth_mode="oidc")

        viewer = authorizer.resolve_scope(
            Principal(user_id="u1", org_id="org-1", roles=frozenset({"viewer"}))
        )
        assert viewer.permissions == VIEWER_PERMISSIONS
        assert viewer.auth_mode == "oidc"

        editor = authorizer.resolve_scope(
            Principal(user_id="u2", org_id="org-1", roles=frozenset({"editor"}))
        )
        assert editor.permissions == EDITOR_PERMISSIONS

        admin = authorizer.resolve_scope(
            Principal(user_id="u3", org_id="org-1", roles=frozenset({"admin"}))
        )
        assert admin.permissions == (
            EDITOR_PERMISSIONS
            | {
                Permission.ORG_MANAGE,
                Permission.SETTINGS_WRITE,
                Permission.STORE_MANAGE,
            }
        )
        assert not admin.has(Permission.PLATFORM_ADMIN)
        assert not admin.has(Permission.MCP_USE)

        superadmin = authorizer.resolve_scope(
            Principal(user_id="u4", org_id="org-1", roles=frozenset({"superadmin"}))
        )
        assert superadmin.permissions == (
            EDITOR_PERMISSIONS
            | {
                Permission.ORG_MANAGE,
                Permission.SETTINGS_WRITE,
                Permission.STORE_MANAGE,
                Permission.PLATFORM_ADMIN,
            }
        )
        assert not superadmin.has(Permission.MCP_USE)

        mcp = authorizer.resolve_scope(
            Principal(user_id="u5", org_id="org-1", roles=frozenset({"mcp"}))
        )
        assert mcp.permissions == MCP_PERMISSIONS

        unknown = authorizer.resolve_scope(
            Principal(user_id="u6", org_id="org-1", roles=frozenset({"guest"}))
        )
        assert unknown.permissions == frozenset()

    def test_disallowing_org_admin_settings_requires_superadmin(self) -> None:
        authorizer = RbacAuthorizer(allow_org_admin_settings=False, auth_mode="fake-oidc")

        admin = authorizer.resolve_scope(
            Principal(user_id="u-admin", org_id="org-1", roles=frozenset({"admin"}))
        )
        assert admin.auth_mode == "fake-oidc"
        assert admin.has(Permission.ORG_MANAGE)
        assert not admin.has(Permission.SETTINGS_WRITE)
        assert not admin.has(Permission.STORE_MANAGE)
        with pytest.raises(AuthorizationError):
            authorizer.authorize(admin, Permission.SETTINGS_WRITE)

        superadmin = authorizer.resolve_scope(
            Principal(user_id="u-super", org_id="org-1", roles=frozenset({"superadmin"}))
        )
        assert superadmin.has(Permission.SETTINGS_WRITE)
        assert superadmin.has(Permission.STORE_MANAGE)
        assert superadmin.has(Permission.PLATFORM_ADMIN)
        authorizer.authorize(superadmin, Permission.SETTINGS_WRITE)

    def test_role_map_aliases_and_case_sensitivity(self) -> None:
        authorizer = RbacAuthorizer(
            role_map={"corp-admins": "admin", "corp-readers": "viewer"},
        )
        mapped = authorizer.resolve_scope(
            Principal(user_id="u1", org_id="org-1", roles=frozenset({"corp-admins", "extra"}))
        )
        assert mapped.roles == frozenset({"admin", "extra"})
        assert mapped.has(Permission.SETTINGS_WRITE)
        assert mapped.has(Permission.ORG_MANAGE)

        wrong_case = authorizer.resolve_scope(
            Principal(user_id="u2", org_id="org-1", roles=frozenset({"CORP-ADMINS"}))
        )
        assert wrong_case.roles == frozenset({"CORP-ADMINS"})
        assert wrong_case.permissions == frozenset()

    def test_read_only_strips_admin_writes_even_for_superadmin(self) -> None:
        authorizer = RbacAuthorizer(read_only=True)
        superadmin = authorizer.resolve_scope(
            Principal(user_id="u1", org_id="org-1", roles=frozenset({"superadmin"}))
        )
        for perm in ADMIN_WRITE_PERMISSIONS:
            assert not superadmin.has(perm)
        assert superadmin.has(Permission.ORG_MANAGE)
        assert superadmin.has(Permission.DOCUMENT_WRITE)

        with pytest.raises(AuthorizationError, match=STORES_READ_ONLY_MESSAGE):
            authorizer.authorize(superadmin, Permission.STORE_MANAGE)

    def test_ignores_admin_token_valid_flag(self) -> None:
        authorizer = RbacAuthorizer()
        viewer = authorizer.resolve_scope(
            Principal(user_id="u1", org_id="org-1", roles=frozenset({"viewer"})),
            admin_token_valid=True,
        )
        assert viewer.permissions == VIEWER_PERMISSIONS
        with pytest.raises(AuthorizationError):
            authorizer.authorize(viewer, Permission.SETTINGS_WRITE)


class TestErrorMapping:
    def test_admin_token_required_error_is_401_without_bearer_header(self) -> None:
        http_err = to_http_error(AdminTokenRequiredError(SETTINGS_LOCKED_MESSAGE))
        assert http_err.status_code == 401
        assert http_err.detail == SETTINGS_LOCKED_MESSAGE
        assert http_err.headers is None

    def test_other_authentication_error_keeps_bearer_header(self) -> None:
        http_err = to_http_error(AuthenticationError("bad token"))
        assert http_err.status_code == 401
        assert http_err.headers == {"WWW-Authenticate": "Bearer"}

    def test_authorization_error_maps_to_403_without_headers(self) -> None:
        http_err = to_http_error(AuthorizationError("forbidden"))
        assert http_err.status_code == 403
        assert http_err.detail == "forbidden"
        assert http_err.headers is None


class TestSettingsAndClaimMapperRoleMap:
    def test_settings_parses_oidc_role_map_and_superadmin_flag(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("OIDC_ROLE_MAP", '{"idp_admin": "admin", "idp_reader": "viewer"}')
        monkeypatch.setenv("OIDC_SETTINGS_REQUIRE_SUPERADMIN", "true")

        loaded = Settings.from_env()
        assert loaded.oidc_role_map == {"idp_admin": "admin", "idp_reader": "viewer"}
        assert loaded.oidc_settings_require_superadmin is True

    def test_settings_empty_role_map_env_defaults_to_empty_dict(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("OIDC_ROLE_MAP", "   ")
        monkeypatch.delenv("OIDC_SETTINGS_REQUIRE_SUPERADMIN", raising=False)

        loaded = Settings.from_env()
        assert loaded.oidc_role_map == {}
        assert loaded.oidc_settings_require_superadmin is False

    @pytest.mark.parametrize(
        "raw_env",
        [
            "{not-json",
            '["admin"]',
            '{"a": ["admin"]}',
            '{"a": 123}',
            '{"": "admin"}',
            '{"a": "   "}',
        ],
    )
    def test_settings_rejects_invalid_oidc_role_map_env(
        self, monkeypatch: pytest.MonkeyPatch, raw_env: str
    ) -> None:
        monkeypatch.setenv("OIDC_ROLE_MAP", raw_env)
        with pytest.raises(ValueError, match="OIDC_ROLE_MAP"):
            Settings.from_env()

    @pytest.mark.parametrize(
        "bad_map",
        [
            {"": "admin"},
            {"idp_admin": "  "},
            {"idp_admin": ["admin"]},
            {"idp_admin": 42},
        ],
    )
    def test_settings_post_init_validates_oidc_role_map(self, bad_map: object) -> None:
        with pytest.raises(ValueError, match="oidc_role_map"):
            Settings(oidc_role_map=bad_map)  # type: ignore[arg-type]

    def test_claim_mapper_normalizes_roles_when_role_map_configured(self) -> None:
        mapper = ClaimMapper(
            role_map={"idp-admin": "admin", "idp-viewer": "viewer"},
        )
        principal = mapper.map_claims(
            {
                "sub": "u-1",
                "org_id": "org-1",
                "roles": ["idp-admin", "unmapped-role"],
            }
        )
        assert principal.roles == frozenset({"admin", "unmapped-role"})

    def test_claim_mapper_without_role_map_preserves_existing_behavior(self) -> None:
        mapper = ClaimMapper()
        principal = mapper.map_claims(
            {
                "sub": "u-1",
                "org_id": "org-1",
                "roles": ["idp-admin", "editor"],
            }
        )
        assert principal.roles == frozenset({"idp-admin", "editor"})


class TestBootstrapAuthorizerWiring:
    def test_build_authorizer_selects_strategy_and_warns_on_ignored_admin_token(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        secret = "top-secret-do-not-log-12345"

        local = build_authorizer(Settings(auth_mode="disabled", admin_token=secret))
        assert isinstance(local, LocalAuthorizer)
        assert local.admin_token_configured is True
        assert local.read_only is False

        with caplog.at_level(logging.WARNING, logger="bootstrap.factories"):
            rbac = build_authorizer(
                Settings(
                    auth_mode="oidc",
                    oidc_issuer_url="https://idp.example.test",
                    admin_token=secret,
                    oidc_role_map={"kc-admin": "admin"},
                    oidc_settings_require_superadmin=True,
                    deployment_mode="huggingface",
                )
            )

        assert isinstance(rbac, RbacAuthorizer)
        assert rbac.auth_mode == "oidc"
        assert rbac.read_only is True
        assert rbac.allow_org_admin_settings is False
        assert rbac.role_map == {"kc-admin": "admin"}
        assert "ADMIN_TOKEN" in caplog.text
        assert secret not in caplog.text

    def test_build_auth_components_exposes_authorizer_and_role_mapped_claim_mapper(self) -> None:
        components = build_auth_components(
            Settings(
                auth_mode="oidc",
                oidc_issuer_url="https://idp.example.test",
                oidc_role_map={"corp-admin": "admin"},
                oidc_settings_require_superadmin=True,
            )
        )
        assert isinstance(components.authorizer, RbacAuthorizer)
        assert components.authorizer.role_map == {"corp-admin": "admin"}
        assert components.authorizer.allow_org_admin_settings is False


class TestDepsRequirePermissionAndIntrospection:
    def test_require_permission_stamps_and_extracts_metadata(self) -> None:
        assert deps.RequirePermission is deps.require_permission
        assert deps.CurrentAccessContextDep is deps.CurrentAccessScopeDep

        doc_write_dep = deps.require_permission(Permission.DOCUMENT_WRITE)
        assert deps.get_required_permission(doc_write_dep) is Permission.DOCUMENT_WRITE
        assert deps.get_required_permission(Depends(doc_write_dep)) is Permission.DOCUMENT_WRITE
        assert (
            deps.get_required_permission(deps.require_settings_admin) is Permission.SETTINGS_WRITE
        )
        assert deps.get_required_permission(deps.require_store_admin) is Permission.STORE_MANAGE
        assert deps.get_required_permission(deps.get_current_principal) is None
        assert deps.get_required_permission(None) is None

    def test_authenticated_only_marker_round_trip(self) -> None:
        @deps.authenticated_only_endpoint
        async def sample_endpoint() -> None:
            return None

        async def unmarked_endpoint() -> None:
            return None

        assert deps.is_authenticated_only_endpoint(sample_endpoint) is True
        assert deps.is_authenticated_only_endpoint(unmarked_endpoint) is False
        assert deps.is_authenticated_only_endpoint(None) is False

    def test_require_permission_dependency_returns_scope_and_enforces_403(self) -> None:
        app = FastAPI()
        install_error_handlers(app)

        @app.post("/docs")
        async def create_doc(
            scope: Annotated[
                AccessScope,
                Depends(deps.RequirePermission(Permission.DOCUMENT_WRITE)),
            ],
        ) -> dict[str, object]:
            return {
                "orgId": scope.org_id,
                "userId": scope.user_id,
                "canWrite": scope.has(Permission.DOCUMENT_WRITE),
            }

        class _StaticVerifier:
            def __init__(self, principal: Principal) -> None:
                self._principal = principal

            async def verify_token(self, token: str | None) -> Principal:
                del token
                return self._principal

        wire_state(
            app,
            token_verifier=_StaticVerifier(
                Principal(user_id="u-viewer", org_id="org-1", roles=frozenset({"viewer"}))
            ),
            authorizer=RbacAuthorizer(auth_mode="oidc"),
        )
        with TestClient(app) as client:
            denied = client.post("/docs")
            assert denied.status_code == 403
            assert "document:write" in denied.json()["detail"]

        wire_state(
            app,
            token_verifier=_StaticVerifier(
                Principal(user_id="u-editor", org_id="org-1", roles=frozenset({"editor"}))
            ),
            authorizer=RbacAuthorizer(auth_mode="oidc"),
        )
        with TestClient(app) as client:
            allowed = client.post("/docs")
            assert allowed.status_code == 200
            assert allowed.json() == {"orgId": "org-1", "userId": "u-editor", "canWrite": True}

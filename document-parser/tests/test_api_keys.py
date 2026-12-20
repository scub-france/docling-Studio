"""Unit, repository, authenticator, authorizer, and HTTP tests for scoped API keys."""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

import persistence.database as db_module
from api import deps
from api.access_policy import (
    API_ROUTE_POLICIES,
    PERMISSION_API_ROUTES,
    PermissionRoutePolicy,
)
from api.auth import router as auth_router
from bootstrap.factories import build_auth_components
from domain.access_context import (
    UnboundAccessScopeError,
    bind_access_scope,
    unbind_access_scope,
)
from domain.authorization import (
    ADMIN_WRITE_PERMISSIONS,
    ALL_PERMISSIONS,
    AccessScope,
    Action,
    LocalAuthorizer,
    Permission,
    RbacAuthorizer,
    Resource,
    parse_permission_key,
)
from domain.identity import (
    API_KEY_PREFIX,
    AuthenticationError,
    IssuedApiKey,
    MissingOrganizationError,
    Principal,
    RequestCredentials,
    ScopedApiKey,
    generate_api_key_secret,
    hash_api_key,
    is_api_key_token,
)
from domain.ports import ApiKeyRepository, RequestAuthenticator
from infra.auth import (
    DEV_PERSONA_GRANT_TYPE,
    ApiKeyAuthenticator,
    BearerTokenAuthenticator,
    CompositeRequestAuthenticator,
    DisabledTokenVerifier,
)
from infra.settings import Settings
from main import create_app
from persistence.api_key_repo import SqliteApiKeyRepository
from persistence.database import init_db
from services.api_key_service import ApiKeyService

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@pytest.fixture
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    db_file = tmp_path / "api_keys_test.db"
    monkeypatch.setattr(db_module, "DB_PATH", str(db_file))
    yield db_file


def _boot_settings(db_path: Path, **overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "conversion_engine": "remote",
        "mcp_enabled": False,
        "api_allowed_hosts": ["localhost"],
        "rate_limit_rpm": 0,
        "db_path": str(db_path),
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


def _persona_token(client: TestClient, persona_id: str) -> str:
    resp = client.post(
        "/api/fake-oidc/token",
        json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": persona_id},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


class _StaticAuthenticator:
    def __init__(self, principal: Principal | Exception) -> None:
        self._principal = principal
        self.calls: int = 0

    async def authenticate(self, credentials: RequestCredentials) -> Principal:
        del credentials
        self.calls += 1
        if isinstance(self._principal, Exception):
            raise self._principal
        return self._principal


class TestScopedApiKeyDomain:
    def test_secret_generation_hashing_and_prefix_detection(self) -> None:
        plaintext, key_prefix, key_hash = generate_api_key_secret()
        assert plaintext.startswith(API_KEY_PREFIX)
        assert key_prefix.startswith(API_KEY_PREFIX)
        assert plaintext.startswith(key_prefix)
        assert len(plaintext) > len(key_prefix) + 20
        assert len(key_hash) == 64
        assert key_hash == hash_api_key(plaintext)
        assert is_api_key_token(plaintext) is True
        assert is_api_key_token(f"  {plaintext}  ") is True
        assert is_api_key_token("eyJhbGciOiJSUzI1NiJ9.payload.sig") is False
        assert is_api_key_token(None) is False

    def test_scoped_api_key_lifecycle_immutability_and_secret_repr_redaction(self) -> None:
        now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
        plaintext, key_prefix, key_hash = generate_api_key_secret()
        key = ScopedApiKey(
            id="key_1",
            key_prefix=key_prefix,
            key_hash=key_hash,
            org_id="org-alpha",
            created_by_user_id="usr_alice",
            allowed_permissions=frozenset(
                {
                    Permission(Resource.DOCUMENT, Action.READ),
                    Permission(Resource.DOCUMENT, Action.WRITE),
                }
            ),
            name="CI Ingestion",
            created_at=now,
            expires_at=now + timedelta(hours=1),
        )
        assert key.prefix == "dsk_"
        assert key.is_revoked is False
        assert key.is_expired(now=now) is False
        assert key.is_active(now=now) is True
        assert key.is_expired(now=now + timedelta(hours=1)) is True
        assert key.is_active(now=now + timedelta(hours=1)) is False
        assert key_hash not in repr(key)

        issued = IssuedApiKey(api_key=key, plaintext_key=plaintext)
        assert plaintext not in repr(issued)

        with pytest.raises(FrozenInstanceError):
            key.name = "mutated"  # type: ignore[misc]

    def test_sqlite_repo_satisfies_runtime_checkable_port(self) -> None:
        assert isinstance(SqliteApiKeyRepository(), ApiKeyRepository)

    def test_parse_permission_key_resolves_canonical_keys_and_rejects_unknown(self) -> None:
        for perm in ALL_PERMISSIONS:
            assert parse_permission_key(perm.key) == perm
        with pytest.raises(ValueError, match="Unknown permission key"):
            parse_permission_key("platform:admin")
        with pytest.raises(ValueError, match="Unknown permission key"):
            parse_permission_key("nonexistent:perm")


class TestSqliteApiKeyRepository:
    @pytest.mark.asyncio
    async def test_crud_org_isolation_and_plaintext_never_stored(self, isolated_db: Path) -> None:
        await init_db()
        repo = SqliteApiKeyRepository()
        now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
        scope_alpha = AccessScope.system_default(org_id="org-alpha", user_id="usr_alice")
        scope_beta = AccessScope.system_default(org_id="org-beta", user_id="usr_charlie")

        plain_a, prefix_a, hash_a = generate_api_key_secret()
        key_a = ScopedApiKey(
            id="key_alpha",
            key_prefix=prefix_a,
            key_hash=hash_a,
            org_id="org-alpha",
            created_by_user_id="usr_alice",
            allowed_permissions=frozenset(
                {
                    Permission(Resource.DOCUMENT, Action.READ),
                    Permission(Resource.STORE, Action.WRITE),
                }
            ),
            name="Alpha CI",
            created_at=now,
            expires_at=now + timedelta(days=30),
        )
        plain_b, prefix_b, hash_b = generate_api_key_secret()
        key_b = ScopedApiKey(
            id="key_beta",
            key_prefix=prefix_b,
            key_hash=hash_b,
            org_id="org-beta",
            created_by_user_id="usr_charlie",
            allowed_permissions=frozenset({Permission(Resource.DOCUMENT, Action.READ)}),
            name="Beta Reader",
            created_at=now + timedelta(seconds=5),
        )
        with bind_access_scope(scope_alpha):
            await repo.insert(key_a)
        with bind_access_scope(scope_beta):
            await repo.insert(key_b)

        # Pre-auth hash lookup stays unscoped even when no AccessScope is bound.
        with unbind_access_scope():
            found_by_hash = await repo.find_by_hash(hash_a)
            assert found_by_hash == key_a
            assert await repo.find_by_hash("0" * 64) is None

        # Strict org scoping on lookup and list via bound AccessScope.
        with bind_access_scope(scope_alpha):
            assert await repo.find_by_id("key_alpha") == key_a
            assert await repo.list_for_current_org() == [key_a]
        with bind_access_scope(scope_beta):
            assert await repo.find_by_id("key_alpha") is None
            assert await repo.list_for_current_org() == [key_b]

        # Cross-org revoke fails; same-org revoke succeeds once.
        revoked_at = now + timedelta(minutes=10)
        with bind_access_scope(scope_beta):
            assert await repo.revoke("key_alpha", revoked_at=revoked_at) is False
        with bind_access_scope(scope_alpha):
            assert await repo.revoke("key_alpha", revoked_at=revoked_at) is True
            assert await repo.revoke("key_alpha", revoked_at=revoked_at) is False

            assert await repo.list_for_current_org(include_revoked=False) == []
            listed_all = await repo.list_for_current_org(include_revoked=True)
            assert len(listed_all) == 1
            assert listed_all[0].is_revoked is True
            assert listed_all[0].revoked_at == revoked_at

        # Plaintext secrets must never appear anywhere in the SQLite table.
        with sqlite3.connect(isolated_db) as conn:
            rows = conn.execute("SELECT * FROM api_keys").fetchall()
        serialized = repr(rows)
        assert plain_a not in serialized
        assert plain_b not in serialized

    @pytest.mark.asyncio
    async def test_repo_and_service_fail_closed_when_access_scope_unbound(
        self, isolated_db: Path
    ) -> None:
        await init_db()
        repo = SqliteApiKeyRepository()
        service = ApiKeyService(repo)
        now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
        scope_alpha = AccessScope.system_default(org_id="org-alpha", user_id="usr_alice")

        with bind_access_scope(scope_alpha):
            issued = await service.create_key(
                name="Pre-auth Test Key",
                permissions=[Permission(Resource.DOCUMENT, Action.READ)],
            )
            listed = await service.list_keys()
            assert [k.id for k in listed] == [issued.api_key.id]

        _, unbound_prefix, unbound_hash = generate_api_key_secret()
        unbound_key = ScopedApiKey(
            id="key_unbound",
            key_prefix=unbound_prefix,
            key_hash=unbound_hash,
            org_id="org-alpha",
            created_by_user_id="usr_alice",
            allowed_permissions=frozenset({Permission(Resource.DOCUMENT, Action.READ)}),
            name="Should Fail",
            created_at=now,
        )
        auth = ApiKeyAuthenticator(repo)

        with unbind_access_scope():
            # Every tenant-scoped repo method fails closed without a bound AccessScope.
            with pytest.raises(UnboundAccessScopeError):
                await repo.insert(unbound_key)
            with pytest.raises(UnboundAccessScopeError):
                await repo.find_by_id(issued.api_key.id)
            with pytest.raises(UnboundAccessScopeError):
                await repo.list_for_current_org()
            with pytest.raises(UnboundAccessScopeError):
                await repo.revoke(issued.api_key.id, revoked_at=now)

            # Every ApiKeyService method fails closed without a bound AccessScope.
            with pytest.raises(UnboundAccessScopeError):
                await service.create_key(
                    name="Unbound Create",
                    permissions=[Permission(Resource.DOCUMENT, Action.READ)],
                )
            with pytest.raises(UnboundAccessScopeError):
                await service.list_keys()
            with pytest.raises(UnboundAccessScopeError):
                await service.revoke_key(issued.api_key.id)

            # Pre-auth hash lookup and ApiKeyAuthenticator still work when unbound.
            found = await repo.find_by_hash(issued.api_key.key_hash)
            assert found == issued.api_key
            principal_bearer = await auth.authenticate(
                RequestCredentials(bearer_token=issued.plaintext_key)
            )
            assert principal_bearer.api_key_id == issued.api_key.id
            assert principal_bearer.org_id == "org-alpha"
            principal_header = await auth.authenticate(
                RequestCredentials(headers={"X-API-Key": issued.plaintext_key})
            )
            assert principal_header == principal_bearer

        with bind_access_scope(scope_alpha):
            revoked = await service.revoke_key(issued.api_key.id)
            assert revoked.is_revoked is True


class TestApiKeyAndCompositeAuthenticators:
    @pytest.mark.asyncio
    async def test_api_key_authenticator_validates_bearer_header_revocation_and_expiry(
        self, isolated_db: Path
    ) -> None:
        await init_db()
        repo = SqliteApiKeyRepository()
        now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
        current_time = [now]

        plaintext, key_prefix, key_hash = generate_api_key_secret()
        allowed = frozenset(
            {
                Permission(Resource.DOCUMENT, Action.WRITE),
                Permission(Resource.STORE, Action.WRITE),
            }
        )
        key = ScopedApiKey(
            id="key_ci",
            key_prefix=key_prefix,
            key_hash=key_hash,
            org_id="org-alpha",
            created_by_user_id="usr_alice",
            allowed_permissions=allowed,
            name="CI Key",
            created_at=now,
            expires_at=now + timedelta(hours=1),
        )
        scope_alpha = AccessScope.system_default(org_id="org-alpha", user_id="usr_alice")
        with bind_access_scope(scope_alpha):
            await repo.insert(key)

        auth = ApiKeyAuthenticator(repo, clock=lambda: current_time[0])
        assert isinstance(auth, RequestAuthenticator)

        # Authenticate via Authorization: Bearer dsk_... (while unbound during pre-auth)
        with unbind_access_scope():
            p_bearer = await auth.authenticate(RequestCredentials(bearer_token=plaintext))
            assert p_bearer.user_id == "apikey:key_ci"
            assert p_bearer.org_id == "org-alpha"
            assert p_bearer.roles == frozenset()
            assert p_bearer.allowed_permissions == allowed
            assert p_bearer.api_key_id == "key_ci"
            assert p_bearer.issuer == "api-key"

            # Authenticate via X-API-Key header (case-insensitive)
            p_header = await auth.authenticate(RequestCredentials(headers={"X-API-Key": plaintext}))
            assert p_header == p_bearer

            # Unknown key rejected without echoing secret
            bogus = "dsk_unknown_secret_value_should_not_echo"
            with pytest.raises(AuthenticationError) as exc_info:
                await auth.authenticate(RequestCredentials(bearer_token=bogus))
            assert bogus not in str(exc_info.value)

            # Malformed or blank key rejected
            with pytest.raises(AuthenticationError):
                await auth.authenticate(RequestCredentials(headers={"X-API-Key": "   "}))
            with pytest.raises(AuthenticationError):
                await auth.authenticate(RequestCredentials(headers={"X-API-Key": "dsk_"}))

            # Expiry enforced
            current_time[0] = now + timedelta(hours=1, seconds=1)
            with pytest.raises(AuthenticationError, match="expired"):
                await auth.authenticate(RequestCredentials(bearer_token=plaintext))

        # Revocation enforced even before expiry
        current_time[0] = now + timedelta(minutes=5)
        with bind_access_scope(scope_alpha):
            await repo.revoke("key_ci", revoked_at=now + timedelta(minutes=1))
        with unbind_access_scope(), pytest.raises(AuthenticationError, match="revoked"):
            await auth.authenticate(RequestCredentials(bearer_token=plaintext))

        # Missing org context raises 403 MissingOrganizationError
        no_org_plain, no_org_prefix, no_org_hash = generate_api_key_secret()
        with bind_access_scope(AccessScope.system_default(org_id="", user_id="usr_alice")):
            await repo.insert(
                ScopedApiKey(
                    id="key_no_org",
                    key_prefix=no_org_prefix,
                    key_hash=no_org_hash,
                    org_id="",
                    created_by_user_id="usr_alice",
                    allowed_permissions=frozenset({Permission(Resource.DOCUMENT, Action.READ)}),
                    name="Orphan",
                    created_at=now,
                )
            )
        with unbind_access_scope(), pytest.raises(MissingOrganizationError):
            await auth.authenticate(RequestCredentials(bearer_token=no_org_plain))

    @pytest.mark.asyncio
    async def test_composite_authenticator_chains_jwt_and_api_key_without_silent_fallback(
        self, isolated_db: Path
    ) -> None:
        await init_db()
        repo = SqliteApiKeyRepository()
        now = datetime.now(UTC)
        plaintext, key_prefix, key_hash = generate_api_key_secret()
        with bind_access_scope(AccessScope.system_default(org_id="org-alpha", user_id="usr_alice")):
            await repo.insert(
                ScopedApiKey(
                    id="key_comp",
                    key_prefix=key_prefix,
                    key_hash=key_hash,
                    org_id="org-alpha",
                    created_by_user_id="usr_alice",
                    allowed_permissions=frozenset({Permission(Resource.DOCUMENT, Action.READ)}),
                    name="Comp Key",
                    created_at=now,
                )
            )

        jwt_principal = Principal(
            user_id="usr_alice",
            org_id="org-alpha",
            roles=frozenset({"admin"}),
        )
        jwt_auth = _StaticAuthenticator(jwt_principal)
        api_key_auth = ApiKeyAuthenticator(repo)
        composite = CompositeRequestAuthenticator(jwt_auth, api_key_auth)
        assert isinstance(composite, RequestAuthenticator)
        assert composite.api_keys_enabled is True

        # JWT delegates to bearer authenticator
        res_jwt = await composite.authenticate(RequestCredentials(bearer_token="eyJ.jwt.sig"))
        assert res_jwt == jwt_principal
        assert jwt_auth.calls == 1

        # dsk_... bearer routes to API key authenticator
        res_key = await composite.authenticate(RequestCredentials(bearer_token=plaintext))
        assert res_key.api_key_id == "key_comp"
        assert jwt_auth.calls == 1

        # Invalid X-API-Key fails immediately without falling back to JWT
        with pytest.raises(AuthenticationError):
            await composite.authenticate(
                RequestCredentials(
                    bearer_token="eyJ.jwt.sig",
                    headers={"X-API-Key": "dsk_invalid_key"},
                )
            )
        assert jwt_auth.calls == 1

        # Disabled API key slot delegates all requests to bearer authenticator
        disabled_composite = CompositeRequestAuthenticator(
            BearerTokenAuthenticator(DisabledTokenVerifier()),
            None,
        )
        assert disabled_composite.api_keys_enabled is False
        fallback = await disabled_composite.authenticate(
            RequestCredentials(headers={"X-API-Key": "dsk_ignored"})
        )
        assert fallback == Principal.system_default()


class TestAuthorizerApiKeySubsetConstraint:
    def test_rbac_authorizer_constrains_scope_to_api_key_subset_and_read_only(self) -> None:
        subset = frozenset(
            {
                Permission(Resource.DOCUMENT, Action.READ),
                Permission(Resource.DOCUMENT, Action.WRITE),
                Permission(Resource.SETTINGS, Action.MANAGE),
            }
        )
        key_principal = Principal(
            user_id="apikey:key_1",
            org_id="org-alpha",
            roles=frozenset(),
            allowed_permissions=subset,
            api_key_id="key_1",
        )
        rbac = RbacAuthorizer(read_only=False, auth_mode="oidc")
        scope = rbac.resolve_scope(key_principal)
        assert scope.permissions == subset
        assert scope.has(Permission(Resource.DOCUMENT, Action.WRITE)) is True
        assert scope.has(Permission(Resource.DOCUMENT, Action.DELETE)) is False

        # Read-only deployment strips admin writes even from an API key.
        ro_rbac = RbacAuthorizer(read_only=True, auth_mode="oidc")
        ro_scope = ro_rbac.resolve_scope(key_principal)
        assert ro_scope.permissions == (subset - ADMIN_WRITE_PERMISSIONS)

        # When both roles and allowed_permissions are present, effective scope is the intersection.
        role_bounded = Principal(
            user_id="usr_viewer",
            org_id="org-alpha",
            roles=frozenset({"viewer"}),
            allowed_permissions=frozenset(
                {
                    Permission(Resource.DOCUMENT, Action.READ),
                    Permission(Resource.DOCUMENT, Action.DELETE),
                }
            ),
        )
        bounded_scope = rbac.resolve_scope(role_bounded)
        assert bounded_scope.permissions == frozenset({Permission(Resource.DOCUMENT, Action.READ)})

    def test_local_authorizer_constrains_scope_to_api_key_subset(self) -> None:
        subset = frozenset(
            {
                Permission(Resource.DOCUMENT, Action.READ),
                Permission(Resource.SETTINGS, Action.MANAGE),
            }
        )
        principal = Principal(
            user_id="apikey:key_local",
            org_id="default",
            allowed_permissions=subset,
            api_key_id="key_local",
        )
        local = LocalAuthorizer(read_only=False, admin_token_configured=False)
        assert local.resolve_scope(principal).permissions == subset

        locked = LocalAuthorizer(read_only=False, admin_token_configured=True)
        assert locked.resolve_scope(principal, admin_token_valid=False).permissions == frozenset(
            {Permission(Resource.DOCUMENT, Action.READ)}
        )
        assert locked.resolve_scope(principal, admin_token_valid=True).permissions == subset

        normal = LocalAuthorizer().resolve_scope(Principal.system_default())
        assert normal.permissions == ALL_PERMISSIONS


class TestApiKeyEndpointsEndToEnd:
    def test_token_routes_require_org_manage_permission_contract(self) -> None:
        token_routes = [
            route
            for route in auth_router.routes
            if isinstance(route, APIRoute) and route.path.startswith("/api/auth/tokens")
        ]
        assert len(token_routes) == 3
        expected_perm = Permission(Resource.ORG, Action.MANAGE)
        for route in token_routes:
            assert deps.is_public_endpoint(route.endpoint) is False
            assert deps.is_authenticated_only_endpoint(route.endpoint) is False
            # Centralized enforcement lives in API_ROUTE_POLICIES / AccessPolicyMiddleware.
            assert [
                dep for dep in route.dependencies if deps.get_required_permission(dep) is not None
            ] == []
            for method in sorted((route.methods or set()) - {"HEAD", "OPTIONS"}):
                key = (method, route.path)
                assert PERMISSION_API_ROUTES.get(key) == expected_perm
                assert API_ROUTE_POLICIES.get(key) == PermissionRoutePolicy(expected_perm)

    def test_token_crud_scoping_privilege_guard_revocation_and_no_secret_logs(
        self,
        isolated_db: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        app = create_app(_boot_settings(isolated_db, auth_mode="fake-oidc"))

        with (
            caplog.at_level(logging.DEBUG),
            TestClient(app, base_url="http://localhost") as client,
        ):
            alice_jwt = _persona_token(client, "alice")
            bob_jwt = _persona_token(client, "bob")
            charlie_jwt = _persona_token(client, "charlie")

            alice_headers = {"Authorization": f"Bearer {alice_jwt}"}
            bob_headers = {"Authorization": f"Bearer {bob_jwt}"}
            charlie_headers = {"Authorization": f"Bearer {charlie_jwt}"}

            # Unauthenticated -> 401
            assert client.get("/api/auth/tokens").status_code == 401

            # Viewer (bob) lacks org:manage -> 403 on all token endpoints
            assert client.get("/api/auth/tokens", headers=bob_headers).status_code == 403
            assert (
                client.post(
                    "/api/auth/tokens",
                    headers=bob_headers,
                    json={"name": "Nope", "permissions": ["document:read"]},
                ).status_code
                == 403
            )
            assert client.delete("/api/auth/tokens/key_1", headers=bob_headers).status_code == 403

            # Privilege escalation blocked: alice lacks platform:manage
            escalate = client.post(
                "/api/auth/tokens",
                headers=alice_headers,
                json={"name": "Escalate", "permissions": ["platform:manage"]},
            )
            assert escalate.status_code == 403

            # Validation errors: unknown permission and past expiry
            bad_perm = client.post(
                "/api/auth/tokens",
                headers=alice_headers,
                json={"name": "Bad Perm", "permissions": ["nonexistent:perm"]},
            )
            assert bad_perm.status_code == 422

            past_expiry = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
            bad_exp = client.post(
                "/api/auth/tokens",
                headers=alice_headers,
                json={
                    "name": "Expired",
                    "permissions": ["document:read"],
                    "expiresAt": past_expiry,
                },
            )
            assert bad_exp.status_code == 422

            # Alice creates a scoped CI ingestion key in org-alpha
            future_expiry = (datetime.now(UTC) + timedelta(days=7)).isoformat()
            created = client.post(
                "/api/auth/tokens",
                headers=alice_headers,
                json={
                    "name": "GitHub Actions CI",
                    "permissions": ["document:read", "document:write", "store:write"],
                    "expiresAt": future_expiry,
                },
            )
            assert created.status_code == 201, created.text
            body = created.json()
            plaintext_key = body["token"]
            key_id = body["id"]
            assert plaintext_key.startswith("dsk_")
            assert body["prefix"] == "dsk_"
            assert plaintext_key.startswith(body["keyPrefix"])
            assert body["orgId"] == "org-alpha"
            assert body["createdByUserId"] == "usr_alice"
            assert body["allowedPermissions"] == [
                "document:read",
                "document:write",
                "store:write",
            ]
            assert body["active"] is True
            assert "keyHash" not in body

            # Plaintext key must never appear in logs or SQLite storage.
            assert plaintext_key not in caplog.text
            with sqlite3.connect(isolated_db) as conn:
                db_dump = repr(conn.execute("SELECT * FROM api_keys").fetchall())
            assert plaintext_key not in db_dump

            # List returns metadata only (no plaintext token or hash)
            listed = client.get("/api/auth/tokens", headers=alice_headers)
            assert listed.status_code == 200
            items = listed.json()
            assert len(items) == 1
            assert items[0]["id"] == key_id
            assert items[0]["keyPrefix"] == body["keyPrefix"]
            assert "token" not in items[0]
            assert "keyHash" not in items[0]

            # Cross-tenant isolation: Charlie (org-beta) sees none and cannot revoke Alice's key
            charlie_list = client.get("/api/auth/tokens", headers=charlie_headers)
            assert charlie_list.status_code == 200
            assert charlie_list.json() == []
            assert (
                client.delete(f"/api/auth/tokens/{key_id}", headers=charlie_headers).status_code
                == 404
            )

            # Authenticate with the scoped key via Authorization: Bearer dsk_...
            me_bearer = client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {plaintext_key}"},
            )
            assert me_bearer.status_code == 200
            assert me_bearer.json() == {
                "userId": f"apikey:{key_id}",
                "orgId": "org-alpha",
                "roles": [],
                "permissions": ["document:read", "document:write", "store:write"],
                "email": None,
                "displayName": "GitHub Actions CI",
                "issuer": "api-key",
            }

            # Authenticate via X-API-Key header
            me_header = client.get(
                "/api/auth/me",
                headers={"X-API-Key": plaintext_key},
            )
            assert me_header.status_code == 200
            assert me_header.json() == me_bearer.json()

            # Permitted endpoint succeeds through AccessPolicyMiddleware for both transports
            assert (
                client.get(
                    "/api/documents",
                    headers={"Authorization": f"Bearer {plaintext_key}"},
                ).status_code
                == 200
            )
            assert (
                client.get(
                    "/api/documents",
                    headers={"X-API-Key": plaintext_key},
                ).status_code
                == 200
            )

            # Scoped key cannot access permissions outside its declared subset (403)
            for auth_header in (
                {"X-API-Key": plaintext_key},
                {"Authorization": f"Bearer {plaintext_key}"},
            ):
                for method, path, payload in (
                    ("GET", "/api/auth/tokens", None),
                    ("POST", "/api/config/unlock", None),
                    (
                        "POST",
                        "/api/stores",
                        {
                            "name": "ci-blocked",
                            "slug": "ci-blocked",
                            "kind": "opensearch",
                            "embedder": "bge-m3",
                            "config": {"indexName": "ci-blocked"},
                        },
                    ),
                ):
                    denied = client.request(
                        method,
                        path,
                        headers=auth_header,
                        json=payload,
                    )
                    assert denied.status_code == 403, f"{method} {path} -> {denied.status_code}"

            # Alice revokes the key -> immediately rejected with 401
            revoked = client.delete(f"/api/auth/tokens/{key_id}", headers=alice_headers)
            assert revoked.status_code == 200
            assert revoked.json()["active"] is False
            assert revoked.json()["revokedAt"] is not None

            rejected_after_revoke = client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {plaintext_key}"},
            )
            assert rejected_after_revoke.status_code == 401
            assert rejected_after_revoke.headers.get("www-authenticate") == "Bearer"

            # includeRevoked=false omits revoked key
            active_only = client.get(
                "/api/auth/tokens?includeRevoked=false",
                headers=alice_headers,
            )
            assert active_only.status_code == 200
            assert active_only.json() == []

    def test_disabled_mode_disables_api_key_auth_unless_opted_in(self, isolated_db: Path) -> None:
        # Default AUTH_MODE=disabled: API key auth is off in CompositeRequestAuthenticator
        default_components = build_auth_components(
            _boot_settings(isolated_db, auth_mode="disabled")
        )
        assert isinstance(default_components.request_authenticator, CompositeRequestAuthenticator)
        assert default_components.request_authenticator.api_keys_enabled is False

        default_app = create_app(_boot_settings(isolated_db, auth_mode="disabled"))
        with TestClient(default_app, base_url="http://localhost") as client:
            me = client.get("/api/auth/me", headers={"X-API-Key": "dsk_ignored_in_disabled"})
            assert me.status_code == 200
            assert me.json()["userId"] == "system"

        # Opted in via API_KEYS_ENABLED=true: API keys authenticate and constrain scope
        opt_in_app = create_app(
            _boot_settings(isolated_db, auth_mode="disabled", api_keys_enabled=True)
        )
        with TestClient(opt_in_app, base_url="http://localhost") as client:
            created = client.post(
                "/api/auth/tokens",
                json={"name": "Local CI", "permissions": ["document:read"]},
            )
            assert created.status_code == 201
            token = created.json()["token"]

            scoped_me = client.get("/api/auth/me", headers={"X-API-Key": token})
            assert scoped_me.status_code == 200
            assert scoped_me.json()["permissions"] == ["document:read"]

            # Excluded permission is denied with 403
            assert client.get("/api/auth/tokens", headers={"X-API-Key": token}).status_code == 403
            # Invalid API key is rejected with 401
            assert client.get("/api/auth/me", headers={"X-API-Key": "dsk_bogus"}).status_code == 401
            # Requests without an API key still get anonymous local access
            assert client.get("/api/auth/me").json()["userId"] == "system"

    def test_settings_parses_api_keys_enabled_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("API_KEYS_ENABLED", raising=False)
        assert Settings.from_env().api_keys_enabled is False
        monkeypatch.setenv("API_KEYS_ENABLED", "true")
        assert Settings.from_env().api_keys_enabled is True

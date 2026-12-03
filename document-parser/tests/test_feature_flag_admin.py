"""Unit and full-stack E2E tests for Admin Feature Flag overrides & multitenant RBAC."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import openfeature.api
import pytest
from fastapi.testclient import TestClient

import persistence.database as db_module
from domain.feature_flags import (
    FLAG_CATALOG,
    FlagOverride,
    validate_flag_override_value,
)
from domain.ports import FeatureFlagOverrideRepository
from infra.auth import DEV_PERSONA_GRANT_TYPE
from infra.feature_flags import EnvAndRuleProvider, OpenFeatureAdapter, env_defaults_from_settings
from infra.settings import Settings
from main import create_app
from persistence.feature_flag_override_repo import SqliteFeatureFlagOverrideRepository
from services.feature_flag_service import FeatureFlagService

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@pytest.fixture(autouse=True)
def _isolated_db_and_openfeature(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[None]:
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "flag_admin_test.db"))
    openfeature.api.shutdown()
    yield
    openfeature.api.shutdown()


def _settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "conversion_engine": "remote",
        "mcp_enabled": False,
        "api_allowed_hosts": ["localhost"],
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


def _persona_token(client: TestClient, persona_id: str) -> str:
    resp = client.post(
        "/api/fake-oidc/token",
        json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": persona_id},
    )
    assert resp.status_code == 200
    return str(resp.json()["access_token"])


class TestFlagOverrideValidationAndRepo:
    def test_scope_invariants_and_strict_value_validation(self) -> None:
        with pytest.raises(ValueError, match="Global flag override"):
            FlagOverride(
                scope_type="global", org_id="org-1", user_id="", flag_key="studio.mode", value=True
            )
        with pytest.raises(ValueError, match="Org flag override"):
            FlagOverride(
                scope_type="org", org_id="", user_id="", flag_key="studio.mode", value=True
            )
        with pytest.raises(ValueError, match="User flag override"):
            FlagOverride(
                scope_type="user", org_id="org-1", user_id="", flag_key="studio.mode", value=True
            )

        assert validate_flag_override_value(FLAG_CATALOG["studio.mode"], True) is True
        with pytest.raises(ValueError, match="expects boolean"):
            validate_flag_override_value(FLAG_CATALOG["studio.mode"], 1)
        with pytest.raises(ValueError, match="expects integer"):
            validate_flag_override_value(FLAG_CATALOG["limits.max_file_size_mb"], True)
        with pytest.raises(ValueError, match="must be >= 0"):
            validate_flag_override_value(FLAG_CATALOG["limits.max_file_size_mb"], -1)
        with pytest.raises(ValueError, match="must be <= 20"):
            validate_flag_override_value(FLAG_CATALOG["ask.max_iterations"], 21)
        with pytest.raises(ValueError, match="must be one of"):
            validate_flag_override_value(FLAG_CATALOG["conversion.default_table_mode"], "turbo")
        assert validate_flag_override_value(FLAG_CATALOG["ui.docs_strategy"], "separated") == (
            "separated"
        )
        with pytest.raises(ValueError, match="must be one of"):
            validate_flag_override_value(FLAG_CATALOG["ui.docs_strategy"], "nonexistent")

    async def test_sqlite_repository_crud_and_protocol(self) -> None:
        await db_module.init_db()
        repo = SqliteFeatureFlagOverrideRepository()
        assert isinstance(repo, FeatureFlagOverrideRepository)

        saved_global = await repo.upsert(
            FlagOverride(
                scope_type="global",
                org_id="",
                user_id="",
                flag_key="ui.disclaimer_banner",
                value=True,
                updated_by="usr_dana",
            )
        )
        assert saved_global.value is True
        assert saved_global.updated_by == "usr_dana"
        assert saved_global.updated_at

        await repo.upsert(
            FlagOverride(
                scope_type="org",
                org_id="org-alpha",
                user_id="",
                flag_key="limits.max_file_size_mb",
                value=15,
                updated_by="usr_alice",
            )
        )
        await repo.upsert(
            FlagOverride(
                scope_type="user",
                org_id="org-alpha",
                user_id="usr_bob",
                flag_key="limits.max_file_size_mb",
                value=5,
                updated_by="usr_alice",
            )
        )

        rows = await repo.list_all()
        assert len(rows) == 3

        deleted = await repo.delete_one(
            scope_type="user",
            org_id="org-alpha",
            user_id="usr_bob",
            flag_key="limits.max_file_size_mb",
        )
        assert deleted is True
        assert len(await repo.list_all()) == 2

        cleared = await repo.delete_scope(scope_type="org", org_id="org-alpha")
        assert cleared == 1
        assert [r.scope_type for r in await repo.list_all()] == ["global"]

    async def test_sqlite_repository_maps_legacy_analyses_json_import_alias(self) -> None:
        await db_module.init_db()
        async with db_module.get_connection() as db:
            await db.execute(
                """INSERT INTO feature_flag_overrides
                   (scope_type, org_id, user_id, flag_key, value_json, updated_by)
                   VALUES ('org', 'org-legacy', '', 'analyses.json_import', 'false', 'migrator')"""
            )
            await db.commit()

        repo = SqliteFeatureFlagOverrideRepository()
        rows = await repo.list_all()
        assert len(rows) == 1
        assert rows[0].flag_key == "analysis.json_import"
        assert rows[0].value is False

        assert (
            await repo.delete_one(
                scope_type="org",
                org_id="org-legacy",
                user_id="",
                flag_key="analysis.json_import",
            )
            is True
        )
        assert await repo.list_all() == []

    def test_provider_runtime_override_precedence_and_hot_reload(self) -> None:
        from domain.feature_flags import FlagEvaluationContext
        from domain.identity import Principal

        provider = EnvAndRuleProvider(
            env_defaults=env_defaults_from_settings(_settings(max_file_size_mb=50)),
            rules={
                "flags": {
                    "limits.max_file_size_mb": {
                        "default": 40,
                        "rules": [{"when": {"org_id": "org-alpha"}, "value": 30}],
                    }
                }
            },
        )
        openfeature.api.set_provider(provider)
        service = FeatureFlagService(OpenFeatureAdapter())

        ctx_alpha_bob = FlagEvaluationContext.from_principal(
            Principal(user_id="usr_bob", org_id="org-alpha")
        )
        ctx_beta = FlagEvaluationContext.from_principal(
            Principal(user_id="usr_charlie", org_id="org-beta")
        )

        # Base rules before runtime overrides: org-alpha=30, org-beta=40 (static default)
        assert service.get_int("limits.max_file_size_mb", ctx_alpha_bob) == 30
        assert service.get_int("limits.max_file_size_mb", ctx_beta) == 40

        # Global DB override beats static default (40 -> 80), while static org rule (30) still beats global
        provider.set_runtime_overrides(
            [
                FlagOverride(
                    scope_type="global",
                    org_id="",
                    user_id="",
                    flag_key="limits.max_file_size_mb",
                    value=80,
                )
            ]
        )
        assert service.get_int("limits.max_file_size_mb", ctx_beta) == 80
        assert service.get_int("limits.max_file_size_mb", ctx_alpha_bob) == 30

        # Org DB override beats static org rule (30 -> 20)
        provider.set_runtime_overrides(
            [
                FlagOverride(
                    scope_type="global",
                    org_id="",
                    user_id="",
                    flag_key="limits.max_file_size_mb",
                    value=80,
                ),
                FlagOverride(
                    scope_type="org",
                    org_id="org-alpha",
                    user_id="",
                    flag_key="limits.max_file_size_mb",
                    value=20,
                ),
            ]
        )
        assert service.get_int("limits.max_file_size_mb", ctx_alpha_bob) == 20

        # User DB override beats Org DB override (20 -> 5)
        provider.set_runtime_overrides(
            [
                FlagOverride(
                    scope_type="org",
                    org_id="org-alpha",
                    user_id="",
                    flag_key="limits.max_file_size_mb",
                    value=20,
                ),
                FlagOverride(
                    scope_type="user",
                    org_id="org-alpha",
                    user_id="usr_bob",
                    flag_key="limits.max_file_size_mb",
                    value=5,
                ),
            ]
        )
        assert service.get_int("limits.max_file_size_mb", ctx_alpha_bob) == 5


class TestFeatureFlagAdminApiE2E:
    def test_multitenant_rbac_isolation_hot_reload_and_persistence(self, tmp_path: Path) -> None:
        rules_file = tmp_path / "rules.json"
        rules_file.write_text(json.dumps({"flags": {}}), encoding="utf-8")
        app_settings = _settings(
            auth_mode="fake-oidc",
            feature_flags_rules_path=str(rules_file),
        )
        app = create_app(app_settings)

        with TestClient(app, base_url="http://localhost") as client:
            alice_hdr = {"Authorization": f"Bearer {_persona_token(client, 'alice')}"}
            bob_hdr = {"Authorization": f"Bearer {_persona_token(client, 'bob')}"}
            charlie_hdr = {"Authorization": f"Bearer {_persona_token(client, 'charlie')}"}
            dana_hdr = {"Authorization": f"Bearer {_persona_token(client, 'dana')}"}

            # 1. Non-admin Bob (`viewer`) is forbidden on GET, PUT, and DELETE
            assert client.get("/api/config/feature-flags", headers=bob_hdr).status_code == 403
            assert (
                client.put(
                    "/api/config/feature-flags/overrides",
                    json={
                        "scopeType": "org",
                        "orgId": "org-alpha",
                        "flagKey": "ui.disclaimer_banner",
                        "value": True,
                    },
                    headers=bob_hdr,
                ).status_code
                == 403
            )
            assert (
                client.delete(
                    "/api/config/feature-flags/overrides?scopeType=org&orgId=org-alpha",
                    headers=bob_hdr,
                ).status_code
                == 403
            )

            # 2. Org-scoped admin Alice (`org-alpha`) defaults to org scope, cannot touch global or org-beta
            alice_get = client.get("/api/config/feature-flags", headers=alice_hdr)
            assert alice_get.status_code == 200
            alice_body = alice_get.json()
            assert alice_body["canEditGlobal"] is False
            assert alice_body["allowedOrgId"] == "org-alpha"
            assert alice_body["target"] == {"scopeType": "org", "orgId": "org-alpha", "userId": ""}
            assert alice_body["knownOrgs"] == ["org-alpha"]
            assert set(alice_body["knownUsers"]) >= {"usr_alice", "usr_bob"}
            assert len(alice_body["flags"]) == len(FLAG_CATALOG)

            alice_by_key = {f["key"]: f for f in alice_body["flags"]}
            assert alice_by_key["studio.mode"]["lifecycle"] == "deprecated"
            assert alice_by_key["studio.mode"]["removeBy"] == "1.0.0"
            assert alice_by_key["studio.mode"]["lifecycleNote"]
            assert alice_by_key["studio.mode"]["blastRadius"]["consumerCount"] >= 2
            assert (
                "frontend/src/shared/routing/resolveSurface.ts"
                in alice_by_key["studio.mode"]["blastRadius"]["consumerFiles"]
            )
            assert alice_by_key["rag.inspect"]["lifecycle"] == "deprecated"
            assert alice_by_key["rag.inspect"]["blastRadius"]["consumerCount"] == 0
            assert alice_by_key["rag.inspect"]["blastRadius"]["consumerFiles"] == []
            assert alice_by_key["ui.docs_strategy"]["lifecycle"] == "migration"
            assert alice_by_key["ui.docs_strategy"]["removeBy"] == "1.0.0"
            assert alice_by_key["analysis.json_import"]["lifecycle"] == "permanent"
            assert alice_by_key["analysis.json_import"]["removeBy"] is None

            # Alice blocked from viewing/editing global or org-beta
            assert (
                client.get(
                    "/api/config/feature-flags?scopeType=global", headers=alice_hdr
                ).status_code
                == 403
            )
            assert (
                client.get(
                    "/api/config/feature-flags?scopeType=org&orgId=org-beta",
                    headers=alice_hdr,
                ).status_code
                == 403
            )
            assert (
                client.put(
                    "/api/config/feature-flags/overrides",
                    json={
                        "scopeType": "global",
                        "flagKey": "ui.disclaimer_banner",
                        "value": True,
                    },
                    headers=alice_hdr,
                ).status_code
                == 403
            )
            assert (
                client.put(
                    "/api/config/feature-flags/overrides",
                    json={
                        "scopeType": "org",
                        "orgId": "org-beta",
                        "flagKey": "ui.disclaimer_banner",
                        "value": True,
                    },
                    headers=alice_hdr,
                ).status_code
                == 403
            )

            # 3. Alice sets org-alpha disclaimer=True & user usr_bob max_file_size_mb=12 -> immediate OFREP effect!
            put_org = client.put(
                "/api/config/feature-flags/overrides",
                json={
                    "scopeType": "org",
                    "orgId": "org-alpha",
                    "flagKey": "ui.disclaimer_banner",
                    "value": True,
                },
                headers=alice_hdr,
            )
            assert put_org.status_code == 200
            by_key = {f["key"]: f for f in put_org.json()["flags"]}
            assert by_key["ui.disclaimer_banner"]["configuredValue"] is True
            assert by_key["ui.disclaimer_banner"]["configuredSource"] == "org_db"
            assert by_key["ui.disclaimer_banner"]["scopeOverrideValue"] is True

            put_user = client.put(
                "/api/config/feature-flags/overrides",
                json={
                    "scopeType": "user",
                    "orgId": "org-alpha",
                    "userId": "usr_bob",
                    "flagKey": "limits.max_file_size_mb",
                    "value": 12,
                },
                headers=alice_hdr,
            )
            assert put_user.status_code == 200

            # Verify live OFREP evaluation reflects Alice's overrides for org-alpha / usr_bob only
            bob_ofrep = {
                f["key"]: f["value"]
                for f in client.post("/api/ofrep/v1/evaluate/flags", headers=bob_hdr).json()[
                    "flags"
                ]
            }
            charlie_ofrep = {
                f["key"]: f["value"]
                for f in client.post("/api/ofrep/v1/evaluate/flags", headers=charlie_hdr).json()[
                    "flags"
                ]
            }
            assert bob_ofrep["ui.disclaimer_banner"] is True
            assert bob_ofrep["limits.max_file_size_mb"] == 12
            assert charlie_ofrep["ui.disclaimer_banner"] is False
            assert charlie_ofrep["limits.max_file_size_mb"] == 50

            # 4. Charlie (`org-beta` admin) NEVER sees org-alpha's overrides
            charlie_get = client.get("/api/config/feature-flags", headers=charlie_hdr)
            assert charlie_get.status_code == 200
            assert charlie_get.json()["allowedOrgId"] == "org-beta"
            assert charlie_get.json()["overrides"] == []

            # 5. Dana (`superadmin`) sees all overrides and can set global defaults
            dana_get = client.get("/api/config/feature-flags", headers=dana_hdr)
            assert dana_get.status_code == 200
            dana_body = dana_get.json()
            assert dana_body["canEditGlobal"] is True
            assert dana_body["allowedOrgId"] is None
            assert dana_body["target"] == {"scopeType": "global", "orgId": "", "userId": ""}
            assert len(dana_body["overrides"]) == 2

            dana_global = client.put(
                "/api/config/feature-flags/overrides",
                json={
                    "scopeType": "global",
                    "flagKey": "conversion.default_table_mode",
                    "value": "fast",
                },
                headers=dana_hdr,
            )
            assert dana_global.status_code == 200
            charlie_after_global = client.post(
                "/api/ofrep/v1/evaluate/flags/conversion.default_table_mode",
                headers=charlie_hdr,
            ).json()
            assert charlie_after_global["value"] == "fast"

            # 6. Precondition / capability transparency: disabling rag.pipeline blocks rag.inspect
            alice_disable_rag = client.put(
                "/api/config/feature-flags/overrides",
                json={
                    "scopeType": "org",
                    "orgId": "org-alpha",
                    "flagKey": "rag.pipeline",
                    "value": False,
                },
                headers=alice_hdr,
            )
            assert alice_disable_rag.status_code == 200
            flags_after = {f["key"]: f for f in alice_disable_rag.json()["flags"]}
            assert flags_after["rag.inspect"]["configuredValue"] is True
            assert flags_after["rag.inspect"]["effectiveValue"] is False
            assert flags_after["rag.inspect"]["effectiveReason"] == "PRECONDITION_FAILED"
            assert flags_after["rag.inspect"]["blockedBy"] == "rag.pipeline"

            # Validation rejects wrong scalar type (bool for int) with 400
            bad_type = client.put(
                "/api/config/feature-flags/overrides",
                json={
                    "scopeType": "org",
                    "orgId": "org-alpha",
                    "flagKey": "limits.max_file_size_mb",
                    "value": True,
                },
                headers=alice_hdr,
            )
            assert bad_type.status_code == 400

            # Delete single override restores rag.pipeline
            del_one = client.delete(
                "/api/config/feature-flags/overrides?scopeType=org&orgId=org-alpha&flagKey=rag.pipeline",
                headers=alice_hdr,
            )
            assert del_one.status_code == 200
            flags_restored = {f["key"]: f for f in del_one.json()["flags"]}
            assert flags_restored["rag.pipeline"]["effectiveValue"] is True
            assert flags_restored["rag.inspect"]["effectiveValue"] is True

        # 7. Restart persistence: a freshly booted app loads SQLite overrides automatically!
        openfeature.api.shutdown()
        restarted_app = create_app(app_settings)
        with TestClient(restarted_app, base_url="http://localhost") as client2:
            bob_hdr2 = {"Authorization": f"Bearer {_persona_token(client2, 'bob')}"}
            restarted_bob = {
                f["key"]: f["value"]
                for f in client2.post("/api/ofrep/v1/evaluate/flags", headers=bob_hdr2).json()[
                    "flags"
                ]
            }
            assert restarted_bob["ui.disclaimer_banner"] is True
            assert restarted_bob["limits.max_file_size_mb"] == 12
            assert restarted_bob["conversion.default_table_mode"] == "fast"

    def test_disabled_auth_mode_allows_global_and_huggingface_is_read_only(self) -> None:
        local_app = create_app(_settings(auth_mode="disabled"))
        with TestClient(local_app, base_url="http://localhost") as client:
            view = client.get("/api/config/feature-flags")
            assert view.status_code == 200
            assert view.json()["canEditGlobal"] is True
            assert view.json()["readOnly"] is False

            updated = client.put(
                "/api/config/feature-flags/overrides",
                json={"scopeType": "global", "flagKey": "ask.max_iterations", "value": 9},
            )
            assert updated.status_code == 200
            assert (
                client.post("/api/ofrep/v1/evaluate/flags/ask.max_iterations").json()["value"] == 9
            )

        openfeature.api.shutdown()
        hf_app = create_app(_settings(auth_mode="disabled", deployment_mode="huggingface"))
        with TestClient(hf_app, base_url="http://localhost") as hf_client:
            hf_view = hf_client.get("/api/config/feature-flags")
            assert hf_view.status_code == 200
            assert hf_view.json()["readOnly"] is True

            hf_write = hf_client.put(
                "/api/config/feature-flags/overrides",
                json={"scopeType": "global", "flagKey": "ask.max_iterations", "value": 3},
            )
            assert hf_write.status_code == 403

"""Tests for OFREP v1 endpoints (`/api/ofrep/v1/evaluate/*`), anti-spoofing, and flag gating."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock

import openfeature.api
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import persistence.database as db_module
from api.analysis_edits import router as analysis_edits_router
from api.flags import router as flags_router
from domain.feature_flags import FLAG_CATALOG
from domain.identity import MissingOrganizationError, Principal
from infra.auth import DEV_PERSONA_GRANT_TYPE
from infra.feature_flags import EnvAndRuleProvider, OpenFeatureAdapter
from infra.settings import Settings
from main import create_app
from services.analysis_edit_service import AnalysisEditNotFoundError
from services.feature_flag_service import FeatureFlagService
from tests.app_state import wire_state

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@pytest.fixture(autouse=True)
def _isolated_db_and_openfeature(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[None]:
    monkeypatch.setattr(db_module, "DB_PATH", str(tmp_path / "ofrep_test.db"))
    openfeature.api.shutdown()
    yield
    openfeature.api.shutdown()


def _boot_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "conversion_engine": "remote",
        "mcp_enabled": False,
        "api_allowed_hosts": ["localhost"],
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


class _StaticPrincipalVerifier:
    def __init__(self, principal: Principal | Exception) -> None:
        self._principal = principal

    async def verify_token(self, token: str | None) -> Principal:
        del token
        if isinstance(self._principal, Exception):
            raise self._principal
        return self._principal


class TestOfrepBulkAndSingleEvaluation:
    def test_bulk_and_single_evaluation_reflect_settings_and_dag_preconditions(self) -> None:
        app = create_app(
            _boot_settings(
                auth_mode="disabled",
                studio_mode_enabled=True,
                rag_pipeline_enabled=False,
                inspect_mode_enabled=True,
                analysis_editor_enabled=True,
                ask_mode="visible",
                mcp_citation_card=True,
            )
        )

        with TestClient(app, base_url="http://localhost") as client:
            # Empty body POST works cleanly
            bulk_resp = client.post("/api/ofrep/v1/evaluate/flags")
            assert bulk_resp.status_code == 200
            payload = bulk_resp.json()
            assert "flags" in payload
            by_key = {item["key"]: item for item in payload["flags"]}
            assert set(by_key) == set(FLAG_CATALOG)

            for item in payload["flags"]:
                assert {"key", "value", "reason", "variant", "metadata"} <= set(item)

            assert by_key["studio.mode"]["value"] is True
            assert by_key["rag.pipeline"]["value"] is False
            # Precondition DAG blocks rag.inspect, rag.linked, and analysis.editor
            assert by_key["rag.inspect"]["value"] is False
            assert by_key["rag.inspect"]["reason"] == "PRECONDITION_FAILED"
            assert by_key["rag.inspect"]["metadata"]["blockedBy"] == "rag.pipeline"
            assert by_key["analysis.editor"]["value"] is False
            assert by_key["analysis.editor"]["metadata"]["blockedBy"] == "rag.inspect"

            # ask.surface is True (`ASK_MODE=visible`), but reasoning_runner is unwired -> CAPABILITY_UNAVAILABLE
            assert by_key["ask.surface"]["value"] is True
            assert by_key["ask.reasoning"]["value"] is False
            assert by_key["ask.reasoning"]["reason"] == "CAPABILITY_UNAVAILABLE"
            assert by_key["ask.reasoning"]["metadata"]["blockedBy"] == "reasoning_runner"

            # Single-flag evaluation (200)
            single_ok = client.post("/api/ofrep/v1/evaluate/flags/studio.mode", json={})
            assert single_ok.status_code == 200
            assert single_ok.json() == {
                "key": "studio.mode",
                "value": True,
                "reason": "STATIC",
                "variant": "true",
                "metadata": {},
            }

            # Unknown flag returns OFREP 404 FLAG_NOT_FOUND
            missing = client.post("/api/ofrep/v1/evaluate/flags/nonexistent.flag", json={})
            assert missing.status_code == 404
            assert missing.json()["key"] == "nonexistent.flag"
            assert missing.json()["errorCode"] == "FLAG_NOT_FOUND"
            assert "nonexistent.flag" in missing.json()["errorDetails"]

    async def test_live_capabilities_probe_tracks_app_state_builder_updates(self) -> None:
        from bootstrap.builder import AppStateBuilder

        published: list[object] = []
        builder = AppStateBuilder(
            publish=published.append,
            app_settings=_boot_settings(auth_mode="disabled", ask_mode="visible"),
        )
        try:
            state = await builder.build()
            assert state.feature_flag_service is not None
            assert builder._probe_capabilities() == {
                "reasoning_runner": False,
                "ingestion": False,
            }

            app = FastAPI()
            app.include_router(flags_router)
            app.state.container = state

            with TestClient(app, base_url="http://localhost") as client:
                before = client.post("/api/ofrep/v1/evaluate/flags/ask.reasoning").json()
                assert before["value"] is False
                assert before["reason"] == "CAPABILITY_UNAVAILABLE"

                live_runner = MagicMock()
                live_runner.is_available = True
                app.state.container = builder._update(
                    reasoning_runner=live_runner,
                    ingestion_service=MagicMock(),
                )
                assert builder._probe_capabilities() == {
                    "reasoning_runner": True,
                    "ingestion": True,
                }

                after = client.post("/api/ofrep/v1/evaluate/flags/ask.reasoning").json()
                assert after["value"] is True
        finally:
            await builder.aclose()

    def test_malformed_json_or_non_object_context_returns_400_parse_error(self) -> None:
        app = create_app(_boot_settings(auth_mode="disabled"))

        with TestClient(app, base_url="http://localhost") as client:
            bad_json = client.post(
                "/api/ofrep/v1/evaluate/flags",
                content=b"{not-valid-json",
                headers={"Content-Type": "application/json"},
            )
            assert bad_json.status_code == 400
            assert bad_json.json()["errorCode"] == "PARSE_ERROR"

            bad_ctx = client.post(
                "/api/ofrep/v1/evaluate/flags/rag.pipeline",
                json={"context": ["not", "an", "object"]},
            )
            assert bad_ctx.status_code == 400
            assert bad_ctx.json()["key"] == "rag.pipeline"
            assert bad_ctx.json()["errorCode"] == "PARSE_ERROR"


class TestOfrepAntiSpoofingInvariant:
    def test_client_cannot_spoof_org_id_targeting_key_user_id_roles_or_deployment_mode(
        self,
        tmp_path: Path,
    ) -> None:
        rules_file = tmp_path / "rules.json"
        rules_file.write_text(
            json.dumps(
                {
                    "flags": {
                        "studio.mode": {
                            "default": False,
                            "rules": [
                                {"when": {"org_id": "org-alpha"}, "value": True},
                            ],
                        },
                        "mcp.citation_card": {
                            "default": False,
                            "rules": [
                                {"when": {"role": "admin"}, "value": True},
                            ],
                        },
                        "rag.linked": {
                            "default": False,
                            "rules": [
                                {"when": {"user_id": "usr_alice"}, "value": True},
                            ],
                        },
                        "ask.surface": {
                            "default": False,
                            "rules": [
                                {
                                    "when": {
                                        "org_id": "org-beta",
                                        "clientChannel": "canary",
                                    },
                                    "value": True,
                                },
                                {
                                    "when": {"deployment_mode": "huggingface"},
                                    "value": True,
                                },
                            ],
                        },
                    }
                }
            ),
            encoding="utf-8",
        )

        app = create_app(
            _boot_settings(
                auth_mode="fake-oidc",
                deployment_mode="self-hosted",
                mcp_enabled=True,
                feature_flags_rules_path=str(rules_file),
            )
        )

        with TestClient(app, base_url="http://localhost") as client:
            # Unauthenticated OFREP request is rejected with 401
            assert client.post("/api/ofrep/v1/evaluate/flags").status_code == 401
            assert client.post("/api/ofrep/v1/evaluate/flags/studio.mode").status_code == 401

            alice_tok = client.post(
                "/api/fake-oidc/token",
                json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": "alice"},
            ).json()["access_token"]
            bob_tok = client.post(
                "/api/fake-oidc/token",
                json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": "bob"},
            ).json()["access_token"]
            charlie_tok = client.post(
                "/api/fake-oidc/token",
                json={"grant_type": DEV_PERSONA_GRANT_TYPE, "persona_id": "charlie"},
            ).json()["access_token"]

            # 1. Charlie (`org-beta`, role `admin`) attempts to spoof `org-alpha`, `usr_alice`,
            #    and `deployment_mode=huggingface` in both bulk and single-flag requests!
            spoof_body = {
                "context": {
                    "targetingKey": "org:org-alpha",
                    "targeting_key": "org:org-alpha",
                    "org_id": "org-alpha",
                    "orgId": "org-alpha",
                    "user_id": "usr_alice",
                    "userId": "usr_alice",
                    "roles": ["superadmin"],
                    "deployment_mode": "huggingface",
                    "deploymentMode": "huggingface",
                }
            }
            charlie_bulk = client.post(
                "/api/ofrep/v1/evaluate/flags",
                json=spoof_body,
                headers={"Authorization": f"Bearer {charlie_tok}"},
            )
            assert charlie_bulk.status_code == 200
            charlie_flags = {f["key"]: f for f in charlie_bulk.json()["flags"]}
            # Must NOT get org-alpha's studio.mode, usr_alice's rag.linked, or huggingface ask.surface!
            assert charlie_flags["studio.mode"]["value"] is False
            assert charlie_flags["rag.linked"]["value"] is False
            assert charlie_flags["ask.surface"]["value"] is False
            # Charlie legitimately has `admin` role in `org-beta`
            assert charlie_flags["mcp.citation_card"]["value"] is True

            charlie_single = client.post(
                "/api/ofrep/v1/evaluate/flags/studio.mode",
                json=spoof_body,
                headers={"Authorization": f"Bearer {charlie_tok}"},
            )
            assert charlie_single.status_code == 200
            assert charlie_single.json()["value"] is False

            # 2. Non-reserved client attribute (`clientChannel: "canary"`) merges safely
            #    while `org_id` remains pinned to Charlie's verified `org-beta`!
            charlie_canary = client.post(
                "/api/ofrep/v1/evaluate/flags/ask.surface",
                json={"context": {"org_id": "org-alpha", "clientChannel": "canary"}},
                headers={"Authorization": f"Bearer {charlie_tok}"},
            )
            assert charlie_canary.status_code == 200
            assert charlie_canary.json()["value"] is True

            # 3. Bob (`org-alpha`, role `viewer`, `usr_bob`) attempts to spoof `admin` role and `usr_alice`
            bob_spoof = client.post(
                "/api/ofrep/v1/evaluate/flags",
                json={
                    "context": {
                        "roles": ["admin"],
                        "role": "admin",
                        "user_id": "usr_alice",
                    }
                },
                headers={"Authorization": f"Bearer {bob_tok}"},
            )
            assert bob_spoof.status_code == 200
            bob_flags = {f["key"]: f for f in bob_spoof.json()["flags"]}
            assert bob_flags["studio.mode"]["value"] is True  # legitimately in org-alpha
            assert bob_flags["mcp.citation_card"]["value"] is False  # cannot spoof admin role
            assert bob_flags["rag.linked"]["value"] is False  # cannot spoof usr_alice

            # 4. Alice (`org-alpha`, role `admin`, `usr_alice`) legitimately gets all three
            alice_eval = client.post(
                "/api/ofrep/v1/evaluate/flags",
                headers={"Authorization": f"Bearer {alice_tok}"},
            )
            assert alice_eval.status_code == 200
            alice_flags = {f["key"]: f for f in alice_eval.json()["flags"]}
            assert alice_flags["studio.mode"]["value"] is True
            assert alice_flags["mcp.citation_card"]["value"] is True
            assert alice_flags["rag.linked"]["value"] is True

    def test_missing_org_token_returns_403_on_ofrep(self) -> None:
        app = FastAPI()
        app.include_router(flags_router)
        provider = EnvAndRuleProvider()
        openfeature.api.set_provider(provider)
        wire_state(
            app,
            token_verifier=_StaticPrincipalVerifier(
                MissingOrganizationError("Missing tenant claim")
            ),
            feature_flag_service=FeatureFlagService(OpenFeatureAdapter()),
        )

        with TestClient(app, base_url="http://localhost") as client:
            resp = client.post("/api/ofrep/v1/evaluate/flags")
            assert resp.status_code == 403


class TestAnalysisEditorPerTenantFlagGate:
    def test_get_analysis_edit_service_evaluates_feature_flag_per_tenant(self) -> None:
        provider = EnvAndRuleProvider(
            rules={
                "flags": {
                    "analysis.editor": {
                        "default": False,
                        "rules": [
                            {"when": {"org_id": "org-alpha"}, "value": True},
                        ],
                    }
                }
            }
        )
        openfeature.api.set_provider(provider)
        flag_service = FeatureFlagService(OpenFeatureAdapter())

        mock_edit_service = MagicMock()
        mock_edit_service.load_editor = AsyncMock(
            side_effect=AnalysisEditNotFoundError("Document doc-1 not found")
        )

        app = FastAPI()
        app.include_router(analysis_edits_router)

        # Tenant `org-beta` -> blocked by feature flag with 404 "Analysis editor is disabled"
        wire_state(
            app,
            analysis_editor_enabled=True,
            analysis_edit_service=mock_edit_service,
            feature_flag_service=flag_service,
            token_verifier=_StaticPrincipalVerifier(
                Principal(user_id="usr_charlie", org_id="org-beta")
            ),
        )
        with TestClient(app, base_url="http://localhost") as client:
            blocked = client.get("/api/documents/doc-1/analysis-editor")
            assert blocked.status_code == 404
            assert blocked.json() == {"detail": "Analysis editor is disabled"}
            mock_edit_service.load_editor.assert_not_awaited()

        # Tenant `org-alpha` -> allowed through feature flag gate into service!
        wire_state(
            app,
            analysis_editor_enabled=False,
            analysis_edit_service=mock_edit_service,
            feature_flag_service=flag_service,
            token_verifier=_StaticPrincipalVerifier(
                Principal(user_id="usr_alice", org_id="org-alpha")
            ),
        )
        with TestClient(app, base_url="http://localhost") as client:
            allowed = client.get("/api/documents/doc-1/analysis-editor")
            assert allowed.status_code == 404
            assert allowed.json() == {"detail": "Document doc-1 not found"}
            mock_edit_service.load_editor.assert_awaited_once_with("doc-1", None)

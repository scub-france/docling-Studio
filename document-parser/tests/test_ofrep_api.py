"""Tests for OFREP v1 endpoints (`/api/ofrep/v1/evaluate/*`) and anti-spoofing invariant."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import openfeature.api
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import persistence.database as db_module
from api.deps import get_flag_context
from api.flags import router as flags_router
from domain.feature_flags import FLAG_CATALOG, FlagEvaluationContext
from infra.settings import Settings
from main import create_app
from services.graph_service import GraphService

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


class TestOfrepBulkAndSingleEvaluation:
    def test_bulk_and_single_evaluation_reflect_settings_and_dag_preconditions(self) -> None:
        app = create_app(
            _boot_settings(
                studio_mode_enabled=True,
                rag_pipeline_enabled=False,
                inspect_mode_enabled=True,
                analysis_editor_enabled=True,
                ask_mode="visible",
                mcp_citation_card=True,
                disclaimer_banner_enabled=True,
                max_file_size_mb=25,
                max_page_count=12,
                max_paste_image_size_mb=8,
                rate_limit_rpm=250,
                default_table_mode="fast",
                batch_page_size=15,
                reasoning_max_iterations=9,
            )
        )

        with TestClient(app, base_url="http://localhost") as client:
            # Empty body POST works cleanly and returns all 24 flags (bool + int + str)
            bulk_resp = client.post("/api/ofrep/v1/evaluate/flags")
            assert bulk_resp.status_code == 200
            payload = bulk_resp.json()
            assert "flags" in payload
            assert len(payload["flags"]) == 24
            by_key = {item["key"]: item for item in payload["flags"]}
            assert set(by_key) == set(FLAG_CATALOG)

            for item in payload["flags"]:
                assert {"key", "value", "reason", "variant", "metadata"} <= set(item)

            assert by_key["studio.mode"]["value"] is True
            assert by_key["rag.pipeline"]["value"] is False
            # Precondition DAG blocks rag.inspect, rag.linked, analysis.editor, chunking, ingestion, graph
            assert by_key["rag.inspect"]["value"] is False
            assert by_key["rag.inspect"]["reason"] == "PRECONDITION_FAILED"
            assert by_key["rag.inspect"]["metadata"]["blockedBy"] == "rag.pipeline"
            assert by_key["analysis.editor"]["value"] is False
            assert by_key["analysis.editor"]["metadata"]["blockedBy"] == "rag.inspect"
            assert by_key["chunking.enabled"]["value"] is False
            assert by_key["chunking.enabled"]["reason"] == "PRECONDITION_FAILED"
            assert by_key["ingestion.enabled"]["value"] is False
            assert by_key["ingestion.enabled"]["reason"] == "PRECONDITION_FAILED"
            assert by_key["ingestion.enabled"]["metadata"]["blockedBy"] == "chunking.enabled"
            assert by_key["graph.view"]["value"] is False
            assert by_key["graph.view"]["reason"] == "PRECONDITION_FAILED"
            assert by_key["graph.view"]["metadata"]["blockedBy"] == "rag.pipeline"

            # Promoted boolean & typed int/str flags reflect Settings bootstrap defaults
            assert by_key["ui.disclaimer_banner"]["value"] is True
            assert type(by_key["limits.max_file_size_mb"]["value"]) is int
            assert by_key["limits.max_file_size_mb"]["value"] == 25
            assert by_key["limits.max_page_count"]["value"] == 12
            assert by_key["limits.max_paste_image_mb"]["value"] == 8
            assert by_key["limits.rate_limit_rpm"]["value"] == 250
            assert type(by_key["conversion.default_table_mode"]["value"]) is str
            assert by_key["conversion.default_table_mode"]["value"] == "fast"
            assert by_key["conversion.batch_page_size"]["value"] == 15
            assert by_key["ask.max_iterations"]["value"] == 9

            # ask.surface is True (`ASK_MODE=visible`), but reasoning_runner is unwired -> CAPABILITY_UNAVAILABLE
            assert by_key["ask.surface"]["value"] is True
            assert by_key["ask.reasoning"]["value"] is False
            assert by_key["ask.reasoning"]["reason"] == "CAPABILITY_UNAVAILABLE"
            assert by_key["ask.reasoning"]["metadata"]["blockedBy"] == "reasoning_runner"

            # Single-flag evaluation (200) for boolean, int, and str flags
            single_ok = client.post("/api/ofrep/v1/evaluate/flags/studio.mode", json={})
            assert single_ok.status_code == 200
            assert single_ok.json() == {
                "key": "studio.mode",
                "value": True,
                "reason": "STATIC",
                "variant": "true",
                "metadata": {},
            }

            single_int = client.post(
                "/api/ofrep/v1/evaluate/flags/limits.max_file_size_mb", json={}
            )
            assert single_int.status_code == 200
            assert single_int.json() == {
                "key": "limits.max_file_size_mb",
                "value": 25,
                "reason": "STATIC",
                "variant": "25",
                "metadata": {},
            }

            single_str = client.post(
                "/api/ofrep/v1/evaluate/flags/conversion.default_table_mode",
                json={},
            )
            assert single_str.status_code == 200
            assert single_str.json() == {
                "key": "conversion.default_table_mode",
                "value": "fast",
                "reason": "STATIC",
                "variant": "fast",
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
            app_settings=_boot_settings(ask_mode="visible"),
        )
        state = await builder.build()
        assert state.feature_flag_service is not None
        assert builder._probe_capabilities() == {
            "reasoning_runner": False,
            "ingestion": False,
            "graph": False,
        }

        app = FastAPI()
        app.include_router(flags_router)
        app.state.container = state

        with TestClient(app, base_url="http://localhost") as client:
            before = client.post("/api/ofrep/v1/evaluate/flags/ask.reasoning").json()
            assert before["value"] is False
            assert before["reason"] == "CAPABILITY_UNAVAILABLE"

            before_graph = client.post("/api/ofrep/v1/evaluate/flags/graph.view").json()
            assert before_graph["value"] is False
            assert before_graph["reason"] == "CAPABILITY_UNAVAILABLE"
            assert before_graph["metadata"] == {"blockedBy": "graph"}

            live_runner = MagicMock()
            live_runner.is_available = True
            app.state.container = builder._update(
                reasoning_runner=live_runner,
                ingestion_service=MagicMock(),
                graph_service=GraphService(graph_reader=MagicMock()),
            )
            assert builder._probe_capabilities() == {
                "reasoning_runner": True,
                "ingestion": True,
                "graph": True,
            }

            after = client.post("/api/ofrep/v1/evaluate/flags/ask.reasoning").json()
            assert after["value"] is True

            after_graph = client.post("/api/ofrep/v1/evaluate/flags/graph.view").json()
            assert after_graph["value"] is True

    def test_malformed_json_or_non_object_context_returns_400_parse_error(self) -> None:
        app = create_app(_boot_settings())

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
                deployment_mode="self-hosted",
                mcp_enabled=True,
                feature_flags_rules_path=str(rules_file),
            )
        )

        verified_ctx = FlagEvaluationContext.system_default(
            org_id="org-beta",
            user_id="usr_charlie",
            roles=("admin",),
            deployment_mode="self-hosted",
        )
        app.dependency_overrides[get_flag_context] = lambda: verified_ctx

        with TestClient(app, base_url="http://localhost") as client:
            # 1. Charlie (`org-beta`, role `admin`) attempts to spoof `org-alpha`, `usr_alice`,
            #    and `deployment_mode=huggingface` in both bulk and single-flag requests.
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
            charlie_bulk = client.post("/api/ofrep/v1/evaluate/flags", json=spoof_body)
            assert charlie_bulk.status_code == 200
            charlie_flags = {f["key"]: f for f in charlie_bulk.json()["flags"]}
            # Must NOT get org-alpha's studio.mode, usr_alice's rag.linked, or huggingface ask.surface
            assert charlie_flags["studio.mode"]["value"] is False
            assert charlie_flags["rag.linked"]["value"] is False
            assert charlie_flags["ask.surface"]["value"] is False
            # Charlie legitimately has `admin` role in `org-beta`
            assert charlie_flags["mcp.citation_card"]["value"] is True

            charlie_single = client.post(
                "/api/ofrep/v1/evaluate/flags/studio.mode",
                json=spoof_body,
            )
            assert charlie_single.status_code == 200
            assert charlie_single.json()["value"] is False

            # 2. Non-reserved client attribute (`clientChannel: "canary"`) merges safely
            #    while `org_id` remains pinned to Charlie's verified `org-beta`.
            charlie_canary = client.post(
                "/api/ofrep/v1/evaluate/flags/ask.surface",
                json={"context": {"org_id": "org-alpha", "clientChannel": "canary"}},
            )
            assert charlie_canary.status_code == 200
            assert charlie_canary.json()["value"] is True

            # 3. Bob (`org-alpha`, role `viewer`, `usr_bob`) attempts to spoof `admin` role and `usr_alice`
            verified_ctx = FlagEvaluationContext.system_default(
                org_id="org-alpha",
                user_id="usr_bob",
                roles=("viewer",),
                deployment_mode="self-hosted",
            )
            bob_spoof = client.post(
                "/api/ofrep/v1/evaluate/flags",
                json={
                    "context": {
                        "roles": ["admin"],
                        "role": "admin",
                        "user_id": "usr_alice",
                    }
                },
            )
            assert bob_spoof.status_code == 200
            bob_flags = {f["key"]: f for f in bob_spoof.json()["flags"]}
            assert bob_flags["studio.mode"]["value"] is True
            assert bob_flags["mcp.citation_card"]["value"] is False
            assert bob_flags["rag.linked"]["value"] is False

            # 4. Alice (`org-alpha`, role `admin`, `usr_alice`) legitimately gets all three
            verified_ctx = FlagEvaluationContext.system_default(
                org_id="org-alpha",
                user_id="usr_alice",
                roles=("admin",),
                deployment_mode="self-hosted",
            )
            alice_eval = client.post("/api/ofrep/v1/evaluate/flags")
            assert alice_eval.status_code == 200
            alice_flags = {f["key"]: f for f in alice_eval.json()["flags"]}
            assert alice_flags["studio.mode"]["value"] is True
            assert alice_flags["mcp.citation_card"]["value"] is True
            assert alice_flags["rag.linked"]["value"] is True

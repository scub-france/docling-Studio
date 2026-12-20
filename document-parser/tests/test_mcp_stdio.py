"""The stdio entry point reads Studio's database, wherever the client spawns it."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import replace
from typing import TYPE_CHECKING

from mcp import Client

import mcp_stdio
from bootstrap.factories import build_document_tools, build_parse_loader
from domain.access_context import (
    bind_access_scope,
    current_access_scope,
    system_access_scope,
    unbind_access_scope,
)
from domain.mcp_config import McpRuntimeConfig
from domain.models import AnalysisJob, AnalysisOutput, Document
from mcp_adapter.server import McpSurface, build_mcp_server
from persistence import database
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from services.current_analysis import CurrentAnalysisResolver
from tests.navigation_fixtures import SECTIONED

if TYPE_CHECKING:
    from pathlib import Path


def test_a_relative_db_path_is_the_backend_s_not_the_caller_s(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DB_PATH", raising=False)
    assert mcp_stdio.resolve_db_path() == mcp_stdio.BACKEND_DIR / "data" / "docling_studio.db"


def test_resolve_stdio_scope_defaults_to_default_org(monkeypatch):
    monkeypatch.delenv("DOCLING_ORG_ID", raising=False)
    scope = mcp_stdio.resolve_stdio_scope()
    assert scope.org_id == "default"
    assert scope.auth_mode == "disabled"


def test_resolve_stdio_scope_respects_docling_org_id_override(monkeypatch):
    monkeypatch.setenv("DOCLING_ORG_ID", "  org-acme  ")
    scope = mcp_stdio.resolve_stdio_scope()
    assert scope.org_id == "org-acme"
    assert scope.auth_mode == "disabled"


async def test_serve_binds_access_scope_during_stdio_run(monkeypatch, tmp_path: Path):
    db_file = tmp_path / "stdio-serve.db"
    monkeypatch.setenv("DOCLING_ORG_ID", "org-acme")
    monkeypatch.setattr(database, "DB_PATH", str(db_file))
    monkeypatch.setattr(database, "ARTIFACT_DIR", None)

    from infra import settings as settings_mod

    monkeypatch.setattr(
        settings_mod, "settings", replace(settings_mod.settings, db_path=str(db_file))
    )

    observed_org_ids: list[str | None] = []

    class _FakeServer:
        async def run_stdio_async(self) -> None:
            scope = current_access_scope()
            observed_org_ids.append(scope.org_id if scope is not None else None)

    import mcp_adapter.server as mcp_server_mod

    monkeypatch.setattr(mcp_server_mod, "build_mcp_server", lambda *_args, **_kw: _FakeServer())

    with unbind_access_scope():
        await mcp_stdio._serve()
        assert current_access_scope() is None

    assert observed_org_ids == ["org-acme"]


async def test_stdio_bound_scope_filters_documents_to_target_org(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "stdio-filter.db"))
    monkeypatch.setattr(database, "ARTIFACT_DIR", None)
    await database.init_db()

    docs = SqliteDocumentRepository()
    analyses = SqliteAnalysisRepository()
    states = SqliteDocumentAnalysisRepository()
    current = CurrentAnalysisResolver(state_repo=states, analysis_repo=analyses)
    tools = build_document_tools(
        build_parse_loader(docs, analyses, current),
        McpRuntimeConfig(
            max_rounds=5,
            max_read_tokens=4000,
            studio_base_url="http://localhost:3000",
            enabled=True,
        ),
    )

    for org_id, doc_id, job_id, filename in (
        ("default", "doc-default", "an-default", "local.pdf"),
        ("org-acme", "doc-acme", "an-acme", "acme.pdf"),
    ):
        with system_access_scope(org_id=org_id):
            await docs.insert(
                Document(
                    id=doc_id,
                    filename=filename,
                    page_count=2,
                    storage_path=str(tmp_path / filename),
                )
            )
            job = AnalysisJob(id=job_id, document_id=doc_id)
            await analyses.insert(job)
            job.mark_running()
            job.mark_completed(
                AnalysisOutput(
                    markdown="# Doc",
                    html="<h1>Doc</h1>",
                    pages_json="[]",
                    document_json=json.dumps(SECTIONED),
                )
            )
            await analyses.complete_and_select(job)

    server = build_mcp_server(lambda: tools, surface=McpSurface(apps=False))

    monkeypatch.delenv("DOCLING_ORG_ID", raising=False)
    with bind_access_scope(mcp_stdio.resolve_stdio_scope()):
        async with Client(server) as client:
            res = await client.call_tool("find_documents", {})
    assert res.is_error is False
    assert [d["document_id"] for d in res.structured_content["documents"]] == ["doc-default"]

    monkeypatch.setenv("DOCLING_ORG_ID", "org-acme")
    with bind_access_scope(mcp_stdio.resolve_stdio_scope()):
        async with Client(server) as client:
            res = await client.call_tool("find_documents", {})
    assert res.is_error is False
    assert [d["document_id"] for d in res.structured_content["documents"]] == ["doc-acme"]


def test_a_missing_database_stops_the_server_with_a_message(tmp_path):
    missing = tmp_path / "nope.db"
    run = subprocess.run(
        [sys.executable, str(mcp_stdio.BACKEND_DIR / "mcp_stdio.py")],
        cwd=tmp_path,
        env={**os.environ, "DB_PATH": str(missing)},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert run.returncode == 1
    assert f"No Docling Studio database at {missing}" in run.stderr
    assert run.stdout == ""  # stdout is the protocol channel
    assert not missing.exists()

"""The stdio entry point reads Studio's database, wherever the client spawns it."""

from __future__ import annotations

import os
import subprocess
import sys

from mcp import Client

import mcp_stdio
from domain.authorization import bind_mcp_scope
from mcp_adapter.server import McpSurface, build_mcp_server
from tests.navigation_fixtures import make_document, make_document_tools, make_job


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


async def test_stdio_bound_scope_filters_documents_to_target_org(monkeypatch):
    default_doc = make_document("doc-default", "local.pdf")
    acme_doc = make_document("doc-acme", "acme.pdf")
    acme_doc.org_id = "org-acme"
    default_job = make_job(job_id="an-default", doc_id="doc-default")
    acme_job = make_job(job_id="an-acme", doc_id="doc-acme")
    acme_job.org_id = "org-acme"

    tools = make_document_tools(documents=[default_doc, acme_doc], jobs=[default_job, acme_job])
    server = build_mcp_server(lambda: tools, surface=McpSurface(apps=False), require_scope=True)

    monkeypatch.delenv("DOCLING_ORG_ID", raising=False)
    with bind_mcp_scope(mcp_stdio.resolve_stdio_scope()):
        async with Client(server) as client:
            res = await client.call_tool("find_documents", {})
    assert res.is_error is False
    assert [d["document_id"] for d in res.structured_content["documents"]] == ["doc-default"]

    monkeypatch.setenv("DOCLING_ORG_ID", "org-acme")
    with bind_mcp_scope(mcp_stdio.resolve_stdio_scope()):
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

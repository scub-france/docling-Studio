"""Tests for MCP skill resources exposed by `mcp_adapter.resources`."""

from __future__ import annotations

from contextlib import asynccontextmanager

from mcp import Client

from mcp_adapter.resources import COLAB_INGEST_SKILL_MARKDOWN, COLAB_INGEST_SKILL_URI
from mcp_adapter.server import McpSurface, build_mcp_server
from tests.navigation_fixtures import make_document_tools


@asynccontextmanager
async def _client(*, apps: bool = True):
    server = build_mcp_server(
        lambda: make_document_tools(), surface=McpSurface(version="test", apps=apps)
    )
    async with Client(server) as client:
        yield client


class TestSkillResources:
    async def test_colab_ingest_skill_is_listed_and_readable(self):
        async with _client(apps=True) as client:
            listed = {str(r.uri): r for r in (await client.list_resources()).resources}
            assert COLAB_INGEST_SKILL_URI in listed
            meta = listed[COLAB_INGEST_SKILL_URI]
            assert meta.name == "colab_ingest_and_upload_skill"
            assert meta.mime_type == "text/markdown"
            assert meta.description

            read = await client.read_resource(COLAB_INGEST_SKILL_URI)

        assert len(read.contents) == 1
        assert read.contents[0].mime_type == "text/markdown"
        assert read.contents[0].text == COLAB_INGEST_SKILL_MARKDOWN

    async def test_skill_is_still_listed_when_apps_disabled(self):
        async with _client(apps=False) as client:
            uris = {str(r.uri) for r in (await client.list_resources()).resources}
        assert COLAB_INGEST_SKILL_URI in uris

    async def test_colab_ingest_skill_covers_cli_upload_and_search_workflow(self):
        text = COLAB_INGEST_SKILL_MARKDOWN
        assert "name: colab-ingest-and-upload" in text
        for expected in (
            "uv tool install",
            "uvx --from",
            "docling-studio configure colab",
            "docling-studio login",
            "docling-studio verify colab",
            "docling-studio convert",
            "--provider colab",
            "docling-studio import",
            "/api/documents/upload",
            "/api/analyses/import",
            "find_documents",
            "get_outline",
            "read_element",
            "verify_citation",
        ):
            assert expected in text, f"Missing expected skill guidance: {expected}"

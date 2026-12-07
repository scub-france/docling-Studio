"""MCP resources exposing Docling Studio agent skills."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mcp.server.mcpserver import MCPServer

_SKILLS_DIR = Path(__file__).parent / "skills"

COLAB_INGEST_SKILL_URI = "skill://docling-studio/colab-ingest-and-upload"
COLAB_INGEST_SKILL_MARKDOWN = (_SKILLS_DIR / "colab-ingest-and-upload" / "SKILL.md").read_text(
    encoding="utf-8"
)


def register_resources(server: MCPServer) -> None:
    """Publish read-only Docling Studio skill resources on *server*."""

    @server.resource(
        COLAB_INGEST_SKILL_URI,
        name="colab_ingest_and_upload_skill",
        title="Ingest PDFs with Google Colab CLI and Upload to Docling Studio",
        description=(
            "Step-by-step skill for running the docling-studio CLI (via uvx or uv tool install), "
            "authenticating automatically with Google Colab and Docling Studio OIDC (PKCE / dev "
            "persona / token), converting PDFs on Google Colab (--provider colab), uploading PDF + "
            ".docling.json pairs, and searching imported documents via Docling Studio MCP."
        ),
        mime_type="text/markdown",
    )
    def colab_ingest_and_upload_skill() -> str:
        return COLAB_INGEST_SKILL_MARKDOWN

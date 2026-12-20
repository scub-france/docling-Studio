"""Run the MCP document server over stdio — the local-agent entry point.

Second composition entrypoint of the backend, beside `main.py`. Claude Code
and Claude Desktop launch a stdio server as a subprocess, so this module
builds only what the tools actually need — the repositories and the
document services over them — instead of the full `AppStateBuilder` sequence. No
Docling import, no Neo4j dial-out, no converter: startup stays instant, which
matters when the client spawns the process on every session.

Register it with::

    claude mcp add docling-studio -- \\
        /abs/path/document-parser/.venv/bin/python /abs/path/document-parser/mcp_stdio.py

The venv interpreter is not optional: a bare `python` resolves against the
ambient interpreter, which does not carry the project's dependencies.

The database is Studio's own: `DB_PATH` read as the backend reads it, relative
to this directory rather than to wherever the client spawned the process. A
missing file stops the server with a message instead of serving an empty one.
The budgets set in Studio's admin panel live there too (#364), so they apply
here from the next launch: the client spawns this process per session.

**Nothing may be written to stdout** — stdout is the JSON-RPC channel. Logging
is pinned to stderr below; a stray `print()` anywhere in the call path
corrupts the protocol stream.
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from domain.authorization import AccessScope
    from domain.mcp_config import McpRuntimeConfig
    from services.document_tools import DocumentTools

logger = logging.getLogger("mcp_stdio")

BACKEND_DIR = Path(__file__).resolve().parent


def resolve_db_path() -> Path:
    """`DB_PATH`, resolved against the backend directory when relative."""
    raw = Path(os.environ.get("DB_PATH") or "./data/docling_studio.db")
    return raw if raw.is_absolute() else BACKEND_DIR / raw


def resolve_stdio_scope() -> AccessScope:
    """Resolve the tenant and optional workspace scope for local stdio MCP."""
    from domain.authorization import AccessScope

    org_id = (os.environ.get("DOCLING_ORG_ID") or "").strip() or "default"
    workspace_id = (os.environ.get("DOCLING_WORKSPACE_ID") or "").strip() or None
    return AccessScope.system_default(org_id=org_id, workspace_id=workspace_id)


async def _serve() -> None:
    # Imported once DB_PATH is pinned: `settings` reads it at import time.
    from bootstrap.factories import build_env_mcp_config
    from domain.access_context import bind_access_scope
    from infra.settings import settings
    from mcp_adapter.server import McpSurface, build_mcp_server
    from persistence.app_settings_repo import SqliteAppSettingsRepository
    from persistence.database import configure_database, init_db
    from services.mcp_config_service import load_effective_mcp_config

    configure_database(settings.db_path, settings.default_embedder)
    # Applies pending migrations; idempotent against an up-to-date database.
    await init_db()

    scope = resolve_stdio_scope()
    with bind_access_scope(scope):
        config = await load_effective_mcp_config(
            SqliteAppSettingsRepository(), build_env_mcp_config()
        )
        tools = _build_document_tools(config)
        surface = McpSurface(
            version=settings.app_version,
            apps=settings.mcp_apps_enabled,
            citation_card=settings.mcp_citation_card,
            # The database is open before the server is built, so here the
            # instructions state the effective cap, not the env one.
            max_rounds=config.max_rounds,
        )
        server = build_mcp_server(lambda: tools, surface=surface)
        logger.info(
            "Docling Studio MCP (stdio) ready — db=%s, org_id=%s",
            settings.db_path,
            scope.org_id,
        )
        await server.run_stdio_async()


def _build_document_tools(config: McpRuntimeConfig) -> DocumentTools:
    """The document services over Studio's repositories, at `config`'s budgets."""
    from bootstrap.factories import build_document_tools, build_parse_loader
    from persistence.analysis_repo import SqliteAnalysisRepository
    from persistence.document_analysis_repo import SqliteDocumentAnalysisRepository
    from persistence.document_repo import SqliteDocumentRepository
    from services.current_analysis import CurrentAnalysisResolver

    analyses = SqliteAnalysisRepository()
    # The same "current analysis" as Studio: the analysis its state selects.
    current_analysis = CurrentAnalysisResolver(
        state_repo=SqliteDocumentAnalysisRepository(),
        analysis_repo=analyses,
    )
    return build_document_tools(
        build_parse_loader(SqliteDocumentRepository(), analyses, current_analysis),
        config,
    )


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
        stream=sys.stderr,
    )
    db = resolve_db_path()
    if not db.is_file():
        logger.error(
            "No Docling Studio database at %s. Start Docling Studio once to create it, "
            "or set DB_PATH to its database file.",
            db,
        )
        return 1
    os.environ["DB_PATH"] = str(db)
    try:
        asyncio.run(_serve())
    except KeyboardInterrupt:  # pragma: no cover — client closed the pipe
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

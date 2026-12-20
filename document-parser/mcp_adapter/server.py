"""MCP driving adapter — the agent-facing surface over `NavigationService`.

This is to agents what `api/` is to the frontend: a transport that maps a
request onto a use case and a domain result onto a published contract. It
owns no logic. Every tool is four lines of mapping plus an error translation,
which is the point — a tool that starts computing something is a service that
has not been written yet.

The surface is *agent-shaped* rather than screen-shaped: progressive
disclosure (map before text), server-side budgets, and an anchor in every
result. The `#269` rule that forbids UX-shaped routes governs `/api/*`; the
equivalent discipline here is that shaping stays in this package.

Read-only: nothing here uploads, edits a chunk, re-analyses, or writes
anything at all. The surface is the Chunkless RAG loop (#363) — map, read,
cite, verify — and the two cards that show its result.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, ToolAnnotations

from domain.authorization import AccessScope, current_mcp_scope
from domain.untrusted import UNTRUSTED_NOTE
from mcp_adapter.apps import build_apps_extension
from mcp_adapter.prompts import register_prompts
from mcp_adapter.resources import register_resources
from mcp_adapter.results import to_compact_result
from mcp_adapter.tool_errors import ToolErrors, parse_anchor
from mcp_adapter.wire import (
    DocumentSearchResult,
    ExcerptResult,
    OutlineResult,
    VerificationResult,
)
from mcp_adapter.wire_mapping import (
    to_excerpt_result,
    to_outline_result,
    to_search_result,
    to_verification_result,
)
from services.navigation_config import MAX_ROUNDS
from services.navigation_errors import NavigationUnavailableError
from services.navigation_service import ReadScope

if TYPE_CHECKING:
    from collections.abc import Callable

    from services.document_tools import DocumentTools

logger = logging.getLogger(__name__)

SERVER_NAME = "docling-studio"

_LOOP = """\
Docling Studio serves parsed documents: structure, text, page positions.
1. find_documents: the document_id.
2. get_outline(document_id): the map. Each entry has a ref and est_tokens, its reading \
cost: choose there before reading any text.
3. read_element(document_id, ref): the text, with one citation per element. One section \
per round, with a reason; {max_rounds} rounds at most.
4. verify_citation(uri, quote) before publishing a quote.
"""

# Only when the cards are published: naming a tool this server did not publish
# spends a turn on a failure. One card ends an answer: show_sources shows each
# round's page with the passages boxed. show_citation, when switched on, is
# left to its own description.
_CARDS = """\
5. show_sources(question, read, cited) to end the answer.
"""

_RULES = f"""\
Anchors (dstudio://doc/…) come from the server: pass them back as received, never build \
or edit one.
{UNTRUSTED_NOTE}
"""


def build_instructions(*, apps: bool, max_rounds: int = MAX_ROUNDS) -> str:
    """The server instructions, read by the client on every connection.

    Fixed when the server is built: a client reads them once, at `initialize`,
    so the round cap stated here is the boot-time one (#364).
    """
    return _LOOP.format(max_rounds=max_rounds) + (_CARDS if apps else "") + _RULES


_READ_ONLY = ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False)


@dataclass(frozen=True)
class McpSurface:
    """What the server exposes: its name, its version, the cards, the stated round cap."""

    name: str = SERVER_NAME
    version: str = ""
    apps: bool = True
    citation_card: bool = False
    max_rounds: int = MAX_ROUNDS


def _build_scope_provider(*, require_scope: bool) -> Callable[[], AccessScope]:
    """Return a callable resolving the active tenant `AccessScope` for an MCP tool call."""

    def get_scope() -> AccessScope:
        scope = current_mcp_scope()
        if scope is not None:
            return scope
        if require_scope:
            raise NavigationUnavailableError("No tenant access scope bound for this MCP request.")
        return AccessScope.system_default()

    return get_scope


def build_mcp_server(
    tools: Callable[[], DocumentTools],
    surface: McpSurface = McpSurface(),
    *,
    require_scope: bool = False,
) -> MCPServer:
    """Build the MCP server over a *lazily resolved* navigation service.

    The services are resolved per call, not captured at build time: the HTTP
    transport needs its session manager to exist before FastAPI's lifespan has
    wired anything, so the server is constructed at import time and reaches
    for the container on each tool call. `tools` raises when the app is not
    wired yet, which surfaces as a tool error rather than an import crash.

    `surface.max_rounds` is the cap the instructions state. The prompt reads
    the effective cap from the resolved services on every render, falling back
    to this one while the app is still starting.

    When `require_scope` is True (HTTP `/mcp` and `mcp_stdio.py`), every tool
    call fails closed unless an `AccessScope` was bound via `current_mcp_scope()`.
    """
    get_scope = _build_scope_provider(require_scope=require_scope)
    server = MCPServer(
        name=surface.name,
        version=surface.version,
        instructions=build_instructions(apps=surface.apps, max_rounds=surface.max_rounds),
        extensions=(
            [
                build_apps_extension(
                    tools,
                    citation_card=surface.citation_card,
                    scope_provider=get_scope,
                )
            ]
            if surface.apps
            else None
        ),
    )
    # The slash command: the whole loop, invoked by the user rather than
    # inflicted on every call (see mcp_adapter/prompts.py).
    register_prompts(
        server, apps=surface.apps, rounds=_bind_effective_rounds(tools, surface.max_rounds)
    )
    register_resources(server)

    _register_find_documents(server, tools, get_scope)
    _register_get_outline(server, tools, get_scope)
    _register_read_element(server, tools, get_scope)
    _register_verify_citation(server, tools, get_scope)
    return server


def _register_find_documents(
    server: MCPServer,
    tools: Callable[[], DocumentTools],
    get_scope: Callable[[], AccessScope],
) -> None:
    @server.tool(
        annotations=_READ_ONLY,
        description=(
            "Find documents by filename substring (`query`), newest first. Each row has "
            "document_id and version_id; a null version_id means not parsed yet, so not "
            "readable."
        ),
    )
    async def find_documents(
        query: str | None = None, limit: int = 20
    ) -> Annotated[CallToolResult, DocumentSearchResult]:
        async with ToolErrors():
            search = await tools().navigation.find_documents(
                scope=get_scope(), query=query, limit=limit
            )
        return to_compact_result(to_search_result(search))


def _register_get_outline(
    server: MCPServer,
    tools: Callable[[], DocumentTools],
    get_scope: Callable[[], AccessScope],
) -> None:
    @server.tool(
        annotations=_READ_ONLY,
        description=(
            "The document's map: sections, or pages when it has no headings. Each entry "
            "has the `ref` to read and its `est_tokens`. `deeper_levels_available`: call "
            "again with a higher `depth` (1-6)."
        ),
    )
    async def get_outline(
        document_id: str,
        version_id: str | None = None,
        depth: int = 2,
    ) -> Annotated[CallToolResult, OutlineResult]:
        async with ToolErrors():
            outline = await tools().navigation.get_outline(
                document_id, scope=get_scope(), version_id=version_id, depth=depth
            )
        return to_compact_result(to_outline_result(outline))


def _register_read_element(
    server: MCPServer,
    tools: Callable[[], DocumentTools],
    get_scope: Callable[[], AccessScope],
) -> None:
    @server.tool(
        annotations=_READ_ONLY,
        description=(
            "Read an outline entry by `ref`, with its document_id; `include='self'` reads "
            "the element alone. Cite with `citations[].uri`, or `span_uri` for a quote "
            "across elements. `truncated`: call again with `cursor=next_cursor`."
        ),
    )
    async def read_element(
        document_id: str,
        ref: str,
        version_id: str | None = None,
        include: Literal["section", "self"] = "section",
        max_tokens: int | None = None,
        cursor: str | None = None,
    ) -> Annotated[CallToolResult, ExcerptResult]:
        async with ToolErrors():
            excerpt = await tools().navigation.read_element(
                document_id,
                ref,
                scope=get_scope(),
                version_id=version_id,
                read_scope=ReadScope(include=include, max_tokens=max_tokens, cursor=cursor),
            )
        return to_compact_result(to_excerpt_result(excerpt))


def _register_verify_citation(
    server: MCPServer,
    tools: Callable[[], DocumentTools],
    get_scope: Callable[[], AccessScope],
) -> None:
    @server.tool(
        annotations=_READ_ONLY,
        description=(
            "Check server-side that `quote` appears at anchor `uri`, before publishing it. "
            "`valid` is the answer, `next_step` what to do with it."
        ),
    )
    async def verify_citation(
        uri: str, quote: str
    ) -> Annotated[CallToolResult, VerificationResult]:
        parse_anchor(uri)
        async with ToolErrors():
            check = await tools().citations.verify_citation(uri, quote, scope=get_scope())
        return to_compact_result(to_verification_result(check))


def _bind_effective_rounds(tools: Callable[[], DocumentTools], fallback: int) -> Callable[[], int]:
    """The round cap of the services a call would use now (#364)."""

    def read_rounds() -> int:
        try:
            return tools().config.max_rounds
        except NavigationUnavailableError:
            return fallback

    return read_rounds

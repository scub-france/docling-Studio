"""docling-agent reasoning runner adapter.

Implements `ReasoningRunner` for an `OllamaProvider`-backed `LLMProvider`.
Encapsulates everything that talks to docling-agent / mellea so neither the
domain nor the API layer depends on those packages.

Consumes the **public** `run_with_trace(task, document)` surface, released in
docling-agent 0.6.0 (docling-project/docling-agent#39) — the v1 adapter reached
into the private `_rag_loop`. `duration_ms`/`model_id` are read defensively
(`getattr`): 0.6.0 carries them on neither `RAGResult` nor `RAGIteration`, so
the trace timeline degrades to 0 until docling-project/docling-agent#42 lands.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any, NamedTuple

from domain.ports import ReasoningParseError
from domain.value_objects import ReasoningIteration, ReasoningResult

if TYPE_CHECKING:
    from collections.abc import Callable

    from domain.ports import LLMProvider

logger = logging.getLogger(__name__)


class _Deps(NamedTuple):
    """The docling-agent / docling-core surface this adapter binds to."""

    rag_agent_cls: type
    create_backend: Callable[..., Any]
    backend_config_cls: type
    model_config_cls: type
    document_cls: type


def _import_deps() -> _Deps:
    """Import every symbol the adapter needs, and assert the agent really
    carries the trace surface.

    Single source of truth for the dependency contract: `run()` calls it to do
    its work and `has_usable_deps()` calls it to decide availability at boot, so
    the boot check cannot drift from what `run()` actually imports. That drift
    is what let docling-agent 0.1.0 — which has `agents` but neither `backends`
    nor `run_with_trace` — pass the old two-module check, advertise
    `reasoning_available: true`, and then 500 on the first Ask.

    Raises ImportError when a module is missing or when the version resolved is
    too old to expose `run_with_trace`.
    """
    import mellea  # noqa: F401
    from docling_agent.agents import DoclingRAGAgent
    from docling_agent.backends import create_backend
    from docling_agent.task_model import BackendConfig, ModelConfig
    from docling_core.types.doc.document import DoclingDocument

    if not hasattr(DoclingRAGAgent, "run_with_trace"):
        raise ImportError(
            "DoclingRAGAgent has no run_with_trace() — docling-agent >= 0.6.0 is "
            "required (docling-project/docling-agent#39)"
        )

    return _Deps(
        rag_agent_cls=DoclingRAGAgent,
        create_backend=create_backend,
        backend_config_cls=BackendConfig,
        model_config_cls=ModelConfig,
        document_cls=DoclingDocument,
    )


def has_usable_deps() -> bool:
    """Whether the reasoning stack is importable *and* new enough. Used by the
    DI wire-up to decide whether to instantiate the runner at all, so a missing
    or stale docling-agent surfaces as `reasoning_available: false` at boot
    rather than a 500 on the first Ask."""
    try:
        _import_deps()
    except ImportError as e:
        logger.debug("Reasoning deps unusable: %s", e)
        return False
    return True


def describe_deps_provenance() -> str:
    """Which docling-agent actually got resolved, as `version from path`.

    Logged at boot: the install is easy to get wrong (a bare `uvicorn` picks up
    the ambient interpreter rather than the project venv), and the version alone
    doesn't say which one won. Never raises — this is diagnostics.
    """
    import importlib.metadata as md

    try:
        import docling_agent
    except ImportError:
        return "docling-agent not importable"
    try:
        version = md.version("docling-agent")
    except md.PackageNotFoundError:
        version = "unknown version"
    return f"docling-agent {version} from {docling_agent.__file__}"


def _to_iteration(raw: dict[str, Any]) -> ReasoningIteration:
    """Map one dumped `RAGIteration` onto the domain value object.

    `raw` comes from `model_dump()`; every key but `duration_ms` is part of
    docling-agent 0.6.0's declared schema and is read positionally.
    """
    return ReasoningIteration(
        iteration=raw["iteration"],
        section_ref=raw["section_ref"],
        reason=raw["reason"],
        section_text_length=raw["section_text_length"],
        can_answer=raw["can_answer"],
        response=raw["response"],
        duration_ms=raw.get("duration_ms", 0),
    )


class DoclingAgentReasoningRunner:
    """ReasoningRunner adapter wrapping docling-agent + mellea.

    The Ollama host is carried on a per-instance `BackendConfig` and threaded
    into the agent's backend at call time — no process-wide `OLLAMA_HOST` env
    mutation, so concurrent runs can't race on a shared global.
    """

    def __init__(self, provider: LLMProvider, *, max_iterations: int = 5) -> None:
        # Ollama only: `build_reasoning_runner` is the one place that refuses
        # another LLM_PROVIDER_TYPE, before a provider is built (04-4.2).
        self._provider = provider
        self._max_iterations = max_iterations
        self._deps_ok = has_usable_deps()

    @property
    def is_available(self) -> bool:
        return self._deps_ok

    async def run(
        self,
        *,
        document_json: str,
        query: str,
        model_id: str | None = None,
    ) -> ReasoningResult:
        if not self._deps_ok:
            raise RuntimeError("docling-agent / mellea not importable — cannot run reasoning")

        # Lazy import keeps the module loadable when deps are missing. Shared
        # with `has_usable_deps()` so the boot check covers exactly what runs here.
        deps = _import_deps()

        raw_model_id = model_id or self._provider.default_model_id

        # Validating a whole Docling document takes about a second at 300
        # pages: off the event loop, like the agent run below (12.1.4).
        doc = await asyncio.to_thread(_parse_document, deps, document_json)
        agent = self._build_agent(deps, raw_model_id)
        logger.info(
            "Reasoning run: model_id=%s ollama_host=%s max_iterations=%d query=%r",
            raw_model_id,
            self._provider.host,
            self._max_iterations,
            query[:120],
        )

        run_result = await _run_agent_with_trace(agent, doc, query, raw_model_id)
        rag_result = _read_single_document_result(run_result, query, raw_model_id)
        return _build_reasoning_result(rag_result, raw_model_id)

    def _build_agent(self, deps: _Deps, raw_model_id: str) -> Any:
        # Per-instance Ollama backend — the host lives on the config, not in a
        # shared env var. `reasoning` is the role the RAG loop reads; `writing`
        # mirrors it so the merge step (multi-doc, unused here) stays coherent.
        backend = deps.create_backend(
            deps.backend_config_cls(
                type="ollama",
                base_url=self._provider.host,
                models=deps.model_config_cls(reasoning=raw_model_id, writing=raw_model_id),
            )
        )
        # `max_iterations` bounds the RAG loop — runtime-configurable via the
        # admin panel (#317); DoclingRAGAgent's own default is 5.
        return deps.rag_agent_cls(tools=[], backend=backend, max_iterations=self._max_iterations)


def _parse_document(deps: _Deps, document_json: str) -> Any:
    try:
        return deps.document_cls.model_validate_json(document_json)
    except Exception as e:
        raise RuntimeError(f"Failed to parse document_json: {e}") from e


async def _run_agent_with_trace(agent: Any, doc: Any, query: str, raw_model_id: str) -> Any:
    try:
        # `run_with_trace` is sync + LLM-heavy (N * model latency). Offload
        # to a worker thread so concurrent calls don't block the event loop.
        return await asyncio.to_thread(agent.run_with_trace, task=query, document=doc)
    except IndexError as e:
        # docling-agent's `_attempt_answer` still ends with an unguarded
        # `find_json_dicts(answer)[0]`. When the model can't produce a
        # parseable JSON after rejection-sampling retries, the list is
        # empty and `[0]` raises IndexError. Translate to a domain-level
        # error the API maps to 502.
        logger.warning(
            "docling-agent produced no parseable JSON for model=%s query=%r",
            raw_model_id,
            query[:120],
        )
        raise ReasoningParseError(
            model_id=raw_model_id,
            reason="no parseable answer after retries",
        ) from e


def _read_single_document_result(run_result: Any, query: str, raw_model_id: str) -> Any:
    # Single-document reasoning: read the first (only) per-document result.
    # An empty list means the agent produced nothing for the doc — map it to
    # a domain parse error (502) instead of letting IndexError surface as 500.
    if not run_result.per_document:
        logger.warning(
            "docling-agent returned no per-document result for model=%s query=%r",
            raw_model_id,
            query[:120],
        )
        raise ReasoningParseError(
            model_id=raw_model_id,
            reason="agent returned no per-document result",
        )
    return run_result.per_document[0]


def _build_reasoning_result(rag_result: Any, raw_model_id: str) -> ReasoningResult:
    # `RAGResult` / `RAGIteration` are pydantic models, so the mapping goes
    # through `model_dump()` rather than attribute-by-attribute reads
    # (#306 review). The timing fields stay `.get()`-with-default on
    # purpose: docling-agent 0.6.0 declares neither `duration_ms` nor
    # `model_id` (verified against `model_fields`), they exist only on the
    # fork carrying the timing commit. The trace timeline degrades to a
    # uniform step-order layout when they are absent, so a default of 0 is
    # a supported state, not a silent failure.
    raw = rag_result.model_dump()
    return ReasoningResult(
        answer=raw["answer"],
        iterations=[_to_iteration(it) for it in raw["iterations"]],
        converged=raw["converged"],
        duration_ms=raw.get("duration_ms", 0),
        model_id=raw.get("model_id") or raw_model_id,
    )

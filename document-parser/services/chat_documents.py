"""The documents of a chat turn (#488): chosen in the perimeter, loaded,
and told to the reader.

    perimeter of one document ── kept as it is ("perimeter")
    library, tag ── the card of every document is scored for the question,
                    `domain.chat_selection.keep_documents` keeps a few

The documents kept are loaded with their saved edits, which pins the text
the turn reads; one that cannot be loaded is set apart and the turn goes on
with the others. Those set aside by the ranking are shown from their card
and never loaded.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from domain.ask import AskNotFoundError, AskUnavailableError
from domain.ask_ranking import build_standing, judge_confidence
from domain.chat_events import DocumentsSelected
from domain.chat_reading import ReadableDocument
from domain.chat_selection import Choice, allocate_labels, keep_documents
from domain.chat_view import DocumentCandidate, SkippedDocument

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from domain.ask import AskHistoryEntry
    from domain.chat_view import SelectionConfidence
    from domain.perimeter import PerimeterDocument, PerimeterScope
    from services.ask_document import AskDocument, AskDocumentLoader
    from services.chat_ranking import TurnRanker


@dataclass(frozen=True)
class SelectionConfig:
    # Documents the ranking keeps for a question (CHAT_DOCUMENTS_PER_TURN).
    documents_per_turn: int = 4
    # Cards the ranker proper scores at most; past it, a lexical ranker
    # narrows them first (CHAT_CARD_PREFILTER).
    card_prefilter: int = 100


@dataclass(frozen=True)
class TurnPlan:
    """A question accepted, and what its turn may read."""

    question: str
    # The perimeter as it was resolved when the question was accepted.
    scope: PerimeterScope
    # Document id → the label the conversation has given it so far.
    labels: Mapping[str, str]
    # The documents the turn before cited: kept again while the perimeter
    # still holds them.
    previous: tuple[str, ...] = ()
    # The last turns a model answered, question then answer, oldest first.
    history: tuple[AskHistoryEntry, ...] = ()


@dataclass(frozen=True)
class LoadedDocument:
    """A document kept and loaded: what is ranked and read of it."""

    document: AskDocument
    readable: ReadableDocument


@dataclass(frozen=True)
class TurnDocuments:
    """The documents a turn reads, best first, and what it says of them."""

    loaded: tuple[LoadedDocument, ...]
    announced: DocumentsSelected


@dataclass(frozen=True)
class _Ranked:
    """The perimeter as the ranking leaves it: the documents shown."""

    confidence: SelectionConfidence
    # Cards the ranker proper scored.
    ranked: int
    choices: tuple[Choice, ...]


class ChatDocumentSelector:
    def __init__(
        self,
        *,
        documents: AskDocumentLoader,
        card_ranker: TurnRanker | None,
        config: SelectionConfig,
    ) -> None:
        self._documents = documents
        # Scores cards; None where Chat is off, and no turn runs.
        self._card_ranker = card_ranker
        self._config = config

    async def select(self, plan: TurnPlan, wordings: Sequence[str]) -> TurnDocuments:
        """Choose the documents of the perimeter the turn reads, for the
        question under its `wordings`, and load them.

        Raises:
            TurnAbortedError: the ranker failed.
        """
        sources = plan.scope.documents
        ranked = await self._rank(plan, wordings)
        read = {c.position: await self._load(sources[c.position]) for c in ranked.choices if c.kept}
        loaded = {at: found for at, found in read.items() if not isinstance(found, SkippedDocument)}
        skipped = tuple(found for found in read.values() if isinstance(found, SkippedDocument))
        shown = [c for c in ranked.choices if not c.kept or c.position in loaded]
        labels = allocate_labels(plan.labels, [sources[c.position].document_id for c in shown])
        candidates = tuple(
            _describe(c, sources[c.position], loaded.get(c.position), labels) for c in shown
        )
        return TurnDocuments(
            loaded=tuple(
                LoadedDocument(loaded[c.position], _lay_out(loaded[c.position], candidate))
                for c, candidate in zip(shown, candidates, strict=True)
                if c.kept
            ),
            announced=DocumentsSelected(
                confidence=ranked.confidence,
                ranked=ranked.ranked,
                not_shown=len(sources) - len(candidates) - len(skipped),
                documents=candidates,
                skipped=skipped,
            ),
        )

    async def _rank(self, plan: TurnPlan, wordings: Sequence[str]) -> _Ranked:
        sources = plan.scope.documents
        if plan.scope.snapshot.kind == "document":
            # Nothing ranks the documents of a perimeter that names its own.
            return _Ranked(
                "ok", 0, tuple(Choice(at, at + 1, 1.0, "perimeter") for at in range(len(sources)))
            )
        ranking = await self._card_ranker.rank(
            wordings, [source.card.passage for source in sources]
        )
        sticky = [at for at, source in enumerate(sources) if source.document_id in plan.previous]
        return _Ranked(
            confidence=judge_confidence(ranking),
            ranked=min(len(sources), self._config.card_prefilter),
            choices=keep_documents(
                build_standing(ranking), sticky, self._config.documents_per_turn
            ),
        )

    async def _load(self, source: PerimeterDocument) -> AskDocument | SkippedDocument:
        """The document with its saved edits, indexed; or why it cannot be read."""
        try:
            return await self._documents.load(source.analysis_id)
        except AskUnavailableError:
            return SkippedDocument(source.document_id, source.title, "unreadable")
        except AskNotFoundError:
            return SkippedDocument(source.document_id, source.title, "load_failed")


def _lay_out(document: AskDocument, shown: DocumentCandidate) -> ReadableDocument:
    """A document loaded, under the label and the names it is shown with."""
    outline = document.outline
    return ReadableDocument(
        label=shown.label,
        document_id=document.document_id,
        analysis_id=document.analysis_id,
        applied_sequence=document.applied_sequence,
        title=shown.title,
        filename=shown.filename,
        page_count=shown.page_count,
        sections=outline.sections,
        total_tokens=outline.total_tokens,
        unreadable_sections=outline.unreadable_sections,
    )


def _describe(
    choice: Choice,
    source: PerimeterDocument,
    loaded: AskDocument | None,
    labels: Mapping[str, str],
) -> DocumentCandidate:
    """A document as the reader is shown it: one kept as it was loaded,
    which is what the turn reads; one set aside as its card says."""
    card = source.card
    if loaded is not None:
        sequence, sections = loaded.applied_sequence, len(loaded.outline.sections)
        pages = source.page_count or loaded.index.page_count or None
    else:
        sequence, sections, pages = card.applied_sequence, card.section_count, source.page_count
    return DocumentCandidate(
        label=labels[source.document_id],
        document_id=source.document_id,
        analysis_id=source.analysis_id,
        applied_sequence=sequence,
        title=source.title,
        filename=source.filename,
        page_count=pages,
        section_count=sections,
        rank=choice.rank,
        score=choice.score,
        kept=choice.kept,
        reason=choice.reason,
    )

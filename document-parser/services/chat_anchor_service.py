"""Stale citations (#493): where the citations of a conversation stand
against their documents now, and looking for a passage again on demand.

Two costs, kept apart on purpose:

    reading     `stand`: every turn of a conversation against what its
                documents are now. No document is loaded: the current
                analysis of each and its last saved edit are read in a few
                queries, whatever the number of turns.
    re-check    `recheck`: one turn, asked for by its reader. The current
                analysis of each document it cites is loaded and the passage
                of each citation looked for again (`domain.recheck`). What
                was found is stored with the turn and with what it was
                looked for in, so reading shows it again at no cost until
                the document moves; asking twice loads nothing the second
                time.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from domain.ask import AskError
from domain.chat_standing import StandingTurn, judge_anchors, stand
from domain.proof import DocumentStanding, Rechecked
from domain.recheck import CitedPassage, find_again

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from datetime import datetime

    from domain.chat import ChatTurn
    from domain.chat_view import ChatCitation
    from domain.ports import ChatTurnRepository, DocumentStandingReader
    from services.ask_document import AskDocument, AskDocumentLoader

logger = logging.getLogger(__name__)


class ChatAnchorService:
    def __init__(
        self,
        *,
        turns: ChatTurnRepository,
        standings: DocumentStandingReader,
        documents: AskDocumentLoader,
        now: Callable[[], datetime],
    ) -> None:
        self._turns = turns
        self._standings = standings
        self._documents = documents
        self._now = now

    async def stand(self, turns: Sequence[ChatTurn]) -> tuple[StandingTurn, ...]:
        """Each turn as it reads now. No document is loaded."""
        cited = sorted({c.document_id for turn in turns for c in turn.view.citations})
        standings = await self._standings.read_standings(cited) if cited else {}
        return tuple(stand(turn, standings) for turn in turns)

    async def recheck(self, turn: ChatTurn) -> StandingTurn:
        """Look for the passages of a turn again in its documents as they
        are now, keep what was found, and return the turn as it then reads.

        A citation already re-checked against the document as it is keeps
        its result: its document is not loaded for it."""
        citations = turn.view.citations
        standings = await self._standings.read_standings(sorted({c.document_id for c in citations}))
        held = judge_anchors(citations, standings, turn.rechecks)
        to_check = [c for c in citations if c.document_id in standings and not held[c.n].recheck]
        found = dict(turn.rechecks)
        for analysis_id in sorted({standings[c.document_id].analysis_id for c in to_check}):
            document = await self._load(analysis_id)
            if document is None:
                continue
            for citation in to_check:
                if standings[citation.document_id].analysis_id == analysis_id:
                    found[citation.n] = self._look_again(citation, document)
        if found != turn.rechecks:
            await self._turns.save_recheck(turn.id, found)
            turn.rechecks = found
        # What was read of a document is what it was looked for in: an edit
        # saved in between is the document as the re-check saw it.
        seen = standings | {
            citation.document_id: found[citation.n].against
            for citation in to_check
            if citation.n in found
        }
        return stand(turn, seen)

    async def _load(self, analysis_id: str) -> AskDocument | None:
        """The analysis with its saved edits; None when it can no longer be
        read: its citations are then left as they are, not called changed."""
        try:
            return await self._documents.load(analysis_id)
        except AskError:
            logger.warning("A cited analysis could not be read again: %s", analysis_id)
            return None

    def _look_again(self, citation: ChatCitation, document: AskDocument) -> Rechecked:
        found = find_again(
            document.index,
            document.outline.sections,
            CitedPassage(citation.ref, citation.proof.passage.passage_hash, citation.quote),
            same_analysis=document.analysis_id == citation.analysis_id,
        )
        return Rechecked(
            result=found.result,
            checked_at=self._now(),
            against=DocumentStanding(document.analysis_id, document.applied_sequence),
            ref=found.ref,
            page=found.page,
        )

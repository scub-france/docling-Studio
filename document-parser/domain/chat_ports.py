"""Ports of the Chat tab (#483) and of what it reads in the library.

Kept apart from `domain/ports.py`, which re-exports them: every port stays
reachable from there.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from datetime import datetime

    from domain.ask import AskHistoryEntry
    from domain.chat import Admission, ChatTurn, Conversation, ConversationSummary
    from domain.document_card import DocumentCard
    from domain.extraction import ExtractionSignals
    from domain.proof import DocumentStanding, Rechecked
    from domain.tags import Tag, TagCount


# --- Tags (#485) ---------------------------------------------------------------


class TagRepository(Protocol):
    """Port for the tags documents carry (#485).

    A row is one tag on one document; a tag no document carries has no row.
    """

    async def add(self, document_ids: Sequence[str], tag: Tag) -> None:
        """Put the tag on each document; one that already carries it is left as is."""
        ...

    async def remove(self, document_ids: Sequence[str], key: str) -> None:
        """Take the tag off each document; one that does not carry it is left as is."""
        ...

    async def find_label(self, key: str) -> str | None:
        """The label the tag is shown under, or None when no document carries it."""
        ...

    async def list_with_counts(self) -> list[TagCount]:
        """Every tag a document carries, in the order of their keys."""
        ...

    async def list_for_documents(self, document_ids: Sequence[str]) -> dict[str, tuple[str, ...]]:
        """The labels each document carries, in the order of their keys.

        A document without a tag is absent from the mapping.
        """
        ...

    async def list_document_ids(self, key: str) -> list[str]:
        """The documents that carry the tag, in the order of their ids."""
        ...


# --- Document cards (#486) -----------------------------------------------------


class DocumentCardRepository(Protocol):
    """Port for the cards of analysed documents (#486): one per analysis,
    gone with it."""

    async def upsert(self, card: DocumentCard) -> None:
        """Store the card of its analysis, in place of an older one. A card
        built at an earlier saved-edit sequence than the one stored is left
        out: two builds may finish out of order."""
        ...

    async def list_for_analyses(self, analysis_ids: Sequence[str]) -> list[DocumentCard]:
        """The cards of these analyses, in the order asked; an analysis
        without a card is absent."""
        ...

    async def list_missing(self, analysis_ids: Sequence[str], builder_version: int) -> list[str]:
        """Those of these analyses that have no card built by this version of
        the rule, in the order asked."""
        ...


class AnalysisCompletionListener(Protocol):
    """Told when an analysis has completed and is its document's current one (#486)."""

    async def on_analysis_completed(self, analysis_id: str) -> None: ...


# --- Conversations and their turns (#487) --------------------------------------


class ConversationRepository(Protocol):
    """Port for the chat conversations (#487)."""

    async def create(self, conversation: Conversation) -> None: ...

    async def find(self, conversation_id: str) -> Conversation | None: ...

    async def list_recent(
        self, limit: int, before: datetime | None, before_id: str | None = None
    ) -> list[ConversationSummary]:
        """The conversations listed after the one changed at `before` whose
        id is `before_id`, latest first, then by id: those changed at that
        very time with a smaller id come too. Without `before_id`, those
        changed before `before`."""
        ...

    async def save(self, conversation: Conversation) -> None:
        """Its title, its perimeter and when it changed."""
        ...

    async def delete(self, conversation_id: str) -> None:
        """The conversation and its turns. One that is gone is not an error."""
        ...


class ChatTurnRepository(Protocol):
    """Port for the turns of the chat conversations (#487).

    A conversation has one running turn at most, and a turn id names one
    turn: both hold whatever arrives at the same time.
    """

    async def start(self, turn: ChatTurn, conversation: Conversation) -> Admission:
        """Store the turn as running, at the next position of its
        conversation, with what the question changes of the conversation:
        when it changed, and its title where it has none yet. Its labels
        and a title it has are left as stored. All of it, or nothing.

        A turn of that id already in the conversation is returned as it is
        stored, and nothing is written.

        Raises:
            ConversationNotFoundError: the conversation is gone.
            TurnRunningError: another turn of the conversation is running.
            ConversationFullError: the conversation holds `MAX_TURNS` turns.
            QuestionInvalidError: the id is a turn of another conversation.
        """
        ...

    async def finish(self, turn: ChatTurn) -> bool:
        """Store how a running turn ended and what it showed, and add the
        labels it gave documents (`ChatTurn.labels`) to those of its
        conversation. False when it is no longer there to end: its
        conversation was deleted."""
        ...

    async def find(self, turn_id: str) -> ChatTurn | None: ...

    async def find_running_id(self, conversation_id: str) -> str | None:
        """The id of the turn of the conversation that is running, if any."""
        ...

    async def find_last_completed(self, conversation_id: str) -> ChatTurn | None:
        """The latest turn of the conversation that completed, if any."""
        ...

    async def list_for_conversation(self, conversation_id: str) -> list[ChatTurn]:
        """The turns of a conversation, oldest first."""
        ...

    async def list_history(self, conversation_id: str, turns: int) -> list[AskHistoryEntry]:
        """What a model is given back of a conversation: the question and
        the answer of its last `turns` turns that completed with an answer
        written by a model, oldest first. A turn that failed, was cancelled
        or interrupted is never one of them."""
        ...

    async def interrupt_running(self, at: datetime) -> int:
        """Mark every running turn interrupted: how many there were."""
        ...

    async def interrupt(self, turn_id: str, at: datetime) -> None:
        """Mark the turn interrupted if it is running; any other is left
        as it is, and one that is gone is not an error."""
        ...

    async def save_recheck(self, turn_id: str, rechecks: Mapping[int, Rechecked]) -> None:
        """Store what looking for the passages of a turn again found, by the
        number of the citation, in place of what was stored before. Nothing
        else of the turn is touched; a turn that is gone is not an error."""
        ...


# --- The proof of a citation (#490) --------------------------------------------


class ExtractionSignalsReader(Protocol):
    """Port for what Studio knows of the reading of an analysis (#490):
    Docling's confidence, the pages a reader verified, the elements a reader
    corrected."""

    async def read_signals(self, analysis_id: str, applied_sequence: int) -> ExtractionSignals:
        """The signals of an analysis as it stood at the saved edit
        `applied_sequence`. What is not known is left empty, never guessed:
        an analysis without scores has no page, and the corrected elements
        are given only when they are known for that very sequence."""
        ...


# --- Stale citations (#493) ----------------------------------------------------


class DocumentStandingReader(Protocol):
    """Port for what documents are now, as far as a citation made earlier
    needs to know (#493)."""

    async def read_standings(self, document_ids: Sequence[str]) -> dict[str, DocumentStanding]:
        """The current analysis of each document and the last edit saved on
        it, in a fixed number of queries whatever the count. A document that
        is gone, or has no analysis left to read, is absent. No document is
        loaded."""
        ...

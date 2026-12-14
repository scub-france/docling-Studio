"""Chat (#493): what becomes of a citation once its document moves, through
the conversations as the application wires them, on a real database.

A citation is made of the manual, then the manual is edited in the editor,
analysed again or deleted. Reading the conversation says so for the
citation, without loading a document; re-checking looks for its passage
again and keeps what it found until the document moves once more.
"""

from __future__ import annotations

from dataclasses import asdict

import pytest

from domain.analysis_editing import EditCommand
from domain.chat import TurnNotFoundError, TurnRunningError
from domain.proof import AnchorCheck, DocumentStanding
from infra.llm.stub_chat import StubChatModel
from persistence import database
from persistence.analysis_repo import SqliteAnalysisRepository
from persistence.document_repo import SqliteDocumentRepository
from services.analysis_edit_service import AnalysisEditService
from services.ask_document import AskDocumentLoader
from tests.chat_answers import ask
from tests.chat_helpers import IN_MANUAL, TURN_1, TURN_2, ChatRig, build_chat
from tests.chat_library import (
    FILTER_QUESTION,
    MANUAL,
    MANUAL_ANALYSIS,
    GatedRanker,
    add_analysis,
    build_edits,
    read_manual,
    seed_library,
)
from tests.chat_shelf import build_leaflet

# What the answer cites: the first sentence of "2 Maintenance", `#/texts/5`.
QUOTE = "Replace the water filter every six months."
CITED = "#/texts/5"
UPKEEP = f"{QUOTE} Clean the evaporator fins with a soft brush."
REWORDED = "Replace the water filter every twelve months. Clean the evaporator fins."
AGAIN = "analysis-manual-again"


@pytest.fixture
async def rig(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "anchors.db"))
    await seed_library()
    built = build_chat(chat=StubChatModel())
    yield built
    await built.runner.shutdown()


@pytest.fixture
async def conversation(rig: ChatRig) -> str:
    """A conversation whose one turn cites the manual, and is over."""
    conversation_id = await ask(rig, IN_MANUAL, FILTER_QUESTION)
    (turn,) = (await rig.service.read(conversation_id)).turns
    (citation,) = turn.view.citations
    assert (turn.status, citation.ref, citation.quote) == ("completed", CITED, QUOTE)
    assert (citation.analysis_id, citation.applied_sequence) == (MANUAL_ANALYSIS, 0)
    return conversation_id


async def _edit(ref: str, text: str, *, after: int = 0) -> None:
    """Save one edit of the manual in the editor, on top of `after` others."""
    command = EditCommand("replaceText", {"elementId": f"{MANUAL_ANALYSIS}:{ref}", "text": text})
    await build_edits().save(MANUAL, [command], after)


async def _analyse_again(document=None) -> None:
    """A new analysis of the manual, which becomes its current one."""
    await add_analysis(MANUAL, AGAIN, "manual.pdf", document or read_manual())


async def _delete_manual() -> None:
    """What deleting a document does: its analyses, then itself."""
    await SqliteAnalysisRepository().delete_by_document(MANUAL)
    await SqliteDocumentRepository().delete(MANUAL)


async def _read(rig: ChatRig, conversation_id: str):
    """The one citation of the conversation as it reads now, and where it stands."""
    detail = await rig.service.read(conversation_id)
    (turn,) = detail.turns
    (citation,) = turn.view.citations
    return citation, detail.anchors[turn.id][citation.n], turn


def _forbid_loading(monkeypatch) -> None:
    """From here on, reading the content of any document fails the test."""

    def refuse(*args, **kwargs):
        raise AssertionError("A document was loaded")

    monkeypatch.setattr(AskDocumentLoader, "load", refuse)
    monkeypatch.setattr(AnalysisEditService, "load_editor", refuse)
    monkeypatch.setattr(SqliteAnalysisRepository, "find_by_id", refuse)


def _count_loads(monkeypatch) -> list[str]:
    """The analyses loaded from here on, in order."""
    loaded: list[str] = []
    load = AskDocumentLoader.load

    async def count(self, analysis_id: str):
        loaded.append(analysis_id)
        return await load(self, analysis_id)

    monkeypatch.setattr(AskDocumentLoader, "load", count)
    return loaded


# --- Reading: the state of an anchor, at no cost -------------------------------------


async def test_a_citation_of_a_document_nothing_happened_to_reads_current(rig, conversation):
    citation, anchor, _ = await _read(rig, conversation)

    assert anchor == AnchorCheck("current")
    assert citation.certainty.level == "solid"


async def test_after_a_saved_edit_of_its_document_a_citation_reads_edited(rig, conversation):
    # Another element than the one cited: the document was edited, whatever of.
    await _edit("#/texts/1", "This manual covers the unit.")

    citation, anchor, _ = await _read(rig, conversation)

    assert anchor == AnchorCheck("edited")
    # Not re-checked: nothing says the passage changed.
    assert (citation.certainty.level, citation.quote) == ("solid", QUOTE)


async def test_after_an_analysis_that_becomes_current_a_citation_reads_superseded(
    rig, conversation
):
    await _analyse_again()

    citation, anchor, _ = await _read(rig, conversation)

    assert anchor == AnchorCheck("superseded")
    assert citation.certainty.level == "solid"


async def test_after_its_document_is_deleted_a_citation_reads_gone_and_keeps_what_it_showed(
    rig, conversation
):
    before, _, _ = await _read(rig, conversation)
    await _delete_manual()

    citation, anchor, turn = await _read(rig, conversation)

    assert anchor == AnchorCheck("gone")
    assert citation.certainty.reasons == ("changed_since",)
    assert (citation.quote, citation.document_title, citation.page, citation.proof) == (
        before.quote,
        before.document_title,
        before.page,
        before.proof,
    )
    assert asdict(turn.view.summary.citations) == {"total": 1, "solid": 0, "uncertain": 1}


@pytest.mark.parametrize("change", ["edit", "analyse", "delete", "nothing"])
async def test_reading_a_conversation_loads_no_document(rig, conversation, monkeypatch, change):
    if change == "edit":
        await _edit(CITED, REWORDED)
    if change == "analyse":
        await _analyse_again()
    if change == "delete":
        await _delete_manual()
    _forbid_loading(monkeypatch)

    _, anchor, _ = await _read(rig, conversation)

    assert (
        anchor.state
        == {
            "edit": "edited",
            "analyse": "superseded",
            "delete": "gone",
            "nothing": "current",
        }[change]
    )


async def test_what_a_turn_stored_is_not_rewritten_by_reading_it(rig, conversation):
    await _delete_manual()
    await _read(rig, conversation)

    stored = await rig.turns.find(TURN_1)

    assert stored.view.citations[0].certainty.level == "solid"
    assert asdict(stored.view.summary.citations) == {"total": 1, "solid": 1, "uncertain": 0}


async def test_each_turn_is_read_against_its_own_anchor(rig, conversation):
    await _edit(CITED, REWORDED)
    await rig.service.ask(conversation, TURN_2, FILTER_QUESTION)
    await rig.runner.settle(TURN_2)

    detail = await rig.service.read(conversation)

    first, second = detail.turns
    assert second.view.citations[0].applied_sequence == 1
    assert [detail.anchors[turn.id][1].state for turn in (first, second)] == ["edited", "current"]


# --- Re-check: the passage, looked for again -----------------------------------------


async def test_a_passage_an_edit_left_alone_is_rechecked_unchanged(rig, conversation):
    await _edit("#/texts/1", "This manual covers the unit.")

    read = await rig.service.recheck(TURN_1)

    anchor = read.anchors[1]
    assert (anchor.state, anchor.recheck.result) == ("edited", "unchanged")
    assert (anchor.recheck.ref, anchor.recheck.page) == (None, None)
    assert anchor.recheck.against == DocumentStanding(MANUAL_ANALYSIS, 1)
    assert read.turn.view.citations[0].certainty.level == "solid"


async def test_a_passage_edited_around_its_words_is_rechecked_unchanged(rig, conversation):
    await _edit(CITED, f"{QUOTE} Rinse the fins with clear water.")

    read = await rig.service.recheck(TURN_1)

    assert read.anchors[1].recheck.result == "unchanged"


async def test_a_passage_whose_words_are_now_elsewhere_is_rechecked_moved_with_where(
    rig, conversation
):
    await _edit(CITED, "Clean the evaporator fins with a soft brush.")
    await _edit("#/texts/7", f"The compressor is covered for five years. {QUOTE}", after=1)

    read = await rig.service.recheck(TURN_1)

    anchor = read.anchors[1]
    assert (anchor.state, anchor.recheck.result) == ("edited", "moved")
    assert (anchor.recheck.ref, anchor.recheck.page) == ("#/texts/7", 2)
    # Said, never repointed: the citation is the one its turn made.
    citation = read.turn.view.citations[0]
    assert (citation.ref, citation.page, citation.quote) == (CITED, 1, QUOTE)
    assert citation.certainty.level == "solid"


async def test_a_passage_the_document_no_longer_holds_is_rechecked_changed(rig, conversation):
    await _edit(CITED, REWORDED)

    read = await rig.service.recheck(TURN_1)

    anchor, citation = read.anchors[1], read.turn.view.citations[0]
    assert (anchor.state, anchor.recheck.result, anchor.recheck.ref) == ("edited", "changed", None)
    assert (citation.certainty.level, citation.certainty.reasons) == (
        "uncertain",
        ("changed_since",),
    )
    # It still shows what its turn read.
    assert citation.quote == QUOTE
    assert asdict(read.turn.view.summary.citations) == {"total": 1, "solid": 0, "uncertain": 1}


async def test_in_the_analysis_that_replaced_the_one_read_a_passage_is_moved_or_changed(
    rig, conversation
):
    await _analyse_again()

    same_words = await rig.service.recheck(TURN_1)

    anchor = same_words.anchors[1]
    assert (anchor.state, anchor.recheck.result) == ("superseded", "moved")
    assert (anchor.recheck.ref, anchor.recheck.page) == (CITED, 1)
    assert anchor.recheck.against == DocumentStanding(AGAIN, 0)


async def test_an_analysis_that_does_not_hold_the_words_makes_the_citation_changed(
    rig, conversation
):
    await _analyse_again(
        build_leaflet(
            "Heat pump manual", ("Upkeep", "The filter is washed."), ("Safety", "Unplug.")
        )
    )

    read = await rig.service.recheck(TURN_1)

    assert read.anchors[1].recheck.result == "changed"
    assert read.turn.view.citations[0].certainty.reasons == ("changed_since",)


async def test_a_document_that_is_gone_cannot_be_rechecked_and_stays_gone(rig, conversation):
    await _delete_manual()

    read = await rig.service.recheck(TURN_1)

    assert read.anchors[1] == AnchorCheck("gone")
    assert read.turn.view.citations[0].certainty.reasons == ("changed_since",)


# --- The result of a re-check is kept, until the document moves again ----------------


async def test_a_recheck_is_shown_again_by_reading_without_loading_a_document(
    rig, conversation, monkeypatch
):
    await _edit(CITED, REWORDED)
    rechecked = (await rig.service.recheck(TURN_1)).anchors[1]
    _forbid_loading(monkeypatch)

    citation, anchor, turn = await _read(rig, conversation)

    assert anchor == rechecked
    assert anchor.recheck.result == "changed"
    assert citation.certainty.reasons == ("changed_since",)
    assert turn.view.summary.citations.uncertain == 1


async def test_a_recheck_asked_twice_loads_the_document_once(rig, conversation, monkeypatch):
    await _edit(CITED, REWORDED)
    loaded = _count_loads(monkeypatch)

    first = await rig.service.recheck(TURN_1)
    second = await rig.service.recheck(TURN_1)

    assert loaded == [MANUAL_ANALYSIS]
    assert second.anchors == first.anchors


async def test_a_recheck_no_longer_holds_once_an_edit_is_saved_after_it(rig, conversation):
    await _edit(CITED, REWORDED)
    await rig.service.recheck(TURN_1)
    # The words are written back: the document is not what was re-checked.
    await _edit(CITED, UPKEEP, after=1)

    citation, anchor, turn = await _read(rig, conversation)

    assert anchor == AnchorCheck("edited")
    assert citation.certainty.level == "solid"
    assert turn.view.summary.citations.uncertain == 0


async def test_a_recheck_no_longer_holds_once_another_analysis_is_current(rig, conversation):
    await _edit(CITED, REWORDED)
    await rig.service.recheck(TURN_1)
    await _analyse_again()

    _, anchor, _ = await _read(rig, conversation)

    assert anchor == AnchorCheck("superseded")


async def test_rechecking_again_after_the_document_moved_looks_again(
    rig, conversation, monkeypatch
):
    await _edit(CITED, REWORDED)
    await rig.service.recheck(TURN_1)
    await _edit(CITED, UPKEEP, after=1)
    loaded = _count_loads(monkeypatch)

    read = await rig.service.recheck(TURN_1)

    assert loaded == [MANUAL_ANALYSIS]
    assert read.anchors[1].recheck.result == "unchanged"
    assert read.anchors[1].recheck.against == DocumentStanding(MANUAL_ANALYSIS, 2)


async def test_a_recheck_is_kept_with_its_turn_across_a_restart(rig, conversation):
    await _edit(CITED, REWORDED)
    rechecked = (await rig.service.recheck(TURN_1)).anchors[1]
    restarted = build_chat(chat=StubChatModel())

    try:
        _, anchor, _ = await _read(restarted, conversation)
    finally:
        await restarted.runner.shutdown()

    assert anchor == rechecked


# --- What cannot be re-checked -------------------------------------------------------


async def test_a_turn_that_does_not_exist_cannot_be_rechecked(rig):
    with pytest.raises(TurnNotFoundError):
        await rig.service.recheck("00000000-0000-4000-8000-00000000dead")


async def test_a_turn_that_runs_cannot_be_rechecked(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "anchors-running.db"))
    await seed_library()
    ranker = GatedRanker()
    held = build_chat(ranker=ranker)
    try:
        conversation_id = (await held.service.create(IN_MANUAL, None)).conversation.id
        await held.service.ask(conversation_id, TURN_1, FILTER_QUESTION)

        with pytest.raises(TurnRunningError) as refused:
            await held.service.recheck(TURN_1)
    finally:
        ranker.gate.set()
        await held.runner.shutdown()

    assert refused.value.turn_id == TURN_1


async def test_a_turn_without_a_citation_is_rechecked_to_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "anchors-find.db"))
    await seed_library()
    finding = build_chat()
    try:
        await ask(finding, IN_MANUAL, FILTER_QUESTION)
        _forbid_loading(monkeypatch)

        read = await finding.service.recheck(TURN_1)
    finally:
        await finding.runner.shutdown()

    assert read.anchors == {}

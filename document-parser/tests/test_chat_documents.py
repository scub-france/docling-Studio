"""Chat (#488): the documents a turn keeps over a library or a tag, through
the conversations as the application wires them, on a real database."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from domain.chat import PerimeterEmptyError
from domain.perimeter import Perimeter
from infra.llm.stub_chat import StubChatModel
from infra.rankers.lexical import LexicalRanker
from persistence import database
from persistence.tag_repo import SqliteTagRepository
from services.chat_documents import SelectionConfig
from tests.chat_helpers import TURN_1, TURN_2, ChatRig, build_chat
from tests.chat_library import FILTER_QUESTION, MANUAL
from tests.chat_shelf import (
    CONTRACT,
    CONTRATS,
    FROST_QUESTION,
    NOTICE_QUESTION,
    WARRANTY,
    WARRANTY_ANALYSIS,
    seed_shelf,
    tag,
)

if TYPE_CHECKING:
    from domain.ask import Ranking

LIBRARY = Perimeter("library")
IN_CONTRATS = Perimeter("tag", tag_key=CONTRATS.key)
TURN_3 = "00000000-0000-4000-8000-000000000003"


@pytest.fixture
def database_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "documents.db"))


class CountingRanker:
    """The lexical ranker, which remembers how many passages it was given."""

    def __init__(self) -> None:
        self._ranker = LexicalRanker()
        self.sizes: list[int] = []

    def rank(self, question: str, passages: list[str]) -> Ranking:
        self.sizes.append(len(passages))
        return self._ranker.rank(question, passages)


async def _open(rig: ChatRig, perimeter: Perimeter) -> str:
    return (await rig.service.create(perimeter, None)).conversation.id


async def _ask(rig: ChatRig, conversation_id: str, turn_id: str, question: str):
    """Ask, wait for the end of the turn, and return what it showed."""
    await rig.service.ask(conversation_id, turn_id, question)
    await rig.runner.settle(turn_id)
    turn = await rig.turns.find(turn_id)
    assert turn.status == "completed"
    return turn.view


def _kept(view) -> list[tuple[str, str]]:
    return [(d.document_id, d.reason) for d in view.documents if d.kept]


async def test_over_the_library_the_document_that_answers_is_kept_first_and_read(database_file):
    await seed_shelf()
    rig = build_chat()

    view = await _ask(rig, await _open(rig, LIBRARY), TURN_1, FROST_QUESTION)

    best = view.documents[0]
    assert (best.document_id, best.analysis_id, best.title) == (
        WARRANTY,
        WARRANTY_ANALYSIS,
        "Warranty terms 2024",
    )
    assert (best.kept, best.reason, best.rank, best.score) == (True, "ranked", 1, 1.0)
    assert (view.reads[0].document_id, view.reads[0].title) == (WARRANTY, "Exclusions")
    assert view.confidence == "ok"
    await rig.runner.shutdown()


async def test_over_a_tag_that_leaves_it_out_the_document_that_answers_is_not_kept(database_file):
    await seed_shelf()
    await tag(MANUAL, CONTRACT)
    rig = build_chat()

    view = await _ask(rig, await _open(rig, IN_CONTRATS), TURN_1, FROST_QUESTION)

    assert sorted(d.document_id for d in view.documents) == [CONTRACT, MANUAL]
    assert WARRANTY not in {read.document_id for read in view.reads}
    assert (view.ranked, view.not_shown) == (2, 0)
    turn = await rig.turns.find(TURN_1)
    assert (turn.perimeter.kind, turn.perimeter.label, turn.perimeter.size) == (
        "tag",
        "Contrats",
        2,
    )
    await rig.runner.shutdown()


async def test_only_as_many_documents_as_a_turn_keeps_are_read_the_others_are_set_aside(
    database_file,
):
    await seed_shelf()
    rig = build_chat(selection=SelectionConfig(documents_per_turn=1))

    view = await _ask(rig, await _open(rig, LIBRARY), TURN_1, FROST_QUESTION)

    assert _kept(view) == [(WARRANTY, "ranked")]
    aside = [d for d in view.documents if not d.kept]
    assert sorted(d.document_id for d in aside) == [CONTRACT, MANUAL]
    assert all(d.reason is None and d.label and d.section_count for d in aside)
    assert {read.document_id for read in view.reads} == {WARRANTY}
    assert [document.document_id for document in view.sources.by_document] == [WARRANTY]
    assert [pin.document_id for pin in (await rig.turns.find(TURN_1)).pins] == [WARRANTY]
    await rig.runner.shutdown()


async def test_past_the_prefilter_the_ranker_scores_no_more_cards_than_it_allows(database_file):
    await seed_shelf(notes=9)
    ranker = CountingRanker()
    rig = build_chat(
        ranker=ranker, selection=SelectionConfig(documents_per_turn=4, card_prefilter=5)
    )

    view = await _ask(rig, await _open(rig, LIBRARY), TURN_1, FROST_QUESTION)

    turn = await rig.turns.find(TURN_1)
    # Twelve cards in the perimeter; the ranker proper read five of them,
    # then the sections of the documents kept.
    assert turn.perimeter.size == 12
    assert ranker.sizes[0] == 5
    assert len(ranker.sizes) == 2
    assert (view.ranked, len(view.documents), view.not_shown) == (5, 8, 4)
    assert view.documents[0].document_id == WARRANTY
    await rig.runner.shutdown()


async def test_under_the_prefilter_every_card_is_scored_and_the_turn_says_so(database_file):
    await seed_shelf()
    ranker = CountingRanker()
    rig = build_chat(ranker=ranker)

    view = await _ask(rig, await _open(rig, LIBRARY), TURN_1, FROST_QUESTION)

    assert ranker.sizes[0] == 3
    assert (view.ranked, len(view.documents), view.not_shown) == (3, 3, 0)
    await rig.runner.shutdown()


async def test_the_document_cited_the_turn_before_is_kept_while_the_perimeter_holds_it(
    database_file,
):
    await seed_shelf()
    await tag(MANUAL, CONTRACT, WARRANTY)
    rig = build_chat(selection=SelectionConfig(documents_per_turn=1), chat=StubChatModel())
    conversation_id = await _open(rig, IN_CONTRATS)

    first = await _ask(rig, conversation_id, TURN_1, FROST_QUESTION)
    second = await _ask(rig, conversation_id, TURN_2, NOTICE_QUESTION)
    # The warranty leaves the perimeter: it is not kept any more.
    await SqliteTagRepository().remove([WARRANTY], CONTRATS.key)
    third = await _ask(rig, conversation_id, TURN_3, FILTER_QUESTION)

    assert _kept(first) == [(WARRANTY, "ranked")]
    assert {citation.document_id for citation in first.citations} == {WARRANTY}
    assert _kept(second) == [(CONTRACT, "ranked"), (WARRANTY, "previous")]
    assert WARRANTY in {read.document_id for read in second.reads}
    assert _kept(third) == [(MANUAL, "ranked"), (CONTRACT, "previous")]
    assert WARRANTY not in {d.document_id for d in third.documents}
    await rig.runner.shutdown()


async def test_a_document_read_and_not_cited_the_turn_before_is_not_kept_for_it(database_file):
    """Without a model nothing is cited: a follow-up keeps what ranks."""
    await seed_shelf()
    rig = build_chat(selection=SelectionConfig(documents_per_turn=1))
    conversation_id = await _open(rig, LIBRARY)

    first = await _ask(rig, conversation_id, TURN_1, FROST_QUESTION)
    second = await _ask(rig, conversation_id, TURN_2, NOTICE_QUESTION)

    assert {read.document_id for read in first.reads} == {WARRANTY}
    assert _kept(second) == [(CONTRACT, "ranked")]
    await rig.runner.shutdown()


async def test_a_document_keeps_its_label_from_a_turn_to_the_next_kept_or_set_aside(
    database_file,
):
    await seed_shelf()
    rig = build_chat(selection=SelectionConfig(documents_per_turn=1), chat=StubChatModel())
    conversation_id = await _open(rig, LIBRARY)

    first = await _ask(rig, conversation_id, TURN_1, FROST_QUESTION)
    second = await _ask(rig, conversation_id, TURN_2, NOTICE_QUESTION)

    labels = {d.document_id: d.label for d in first.documents}
    assert labels[WARRANTY] == "D1"
    assert sorted(labels.values()) == ["D1", "D2", "D3"]
    assert {d.document_id: d.label for d in second.documents} == labels
    assert {read.label for read in second.reads} == {labels[CONTRACT], labels[WARRANTY]}
    assert (await rig.conversations.find(conversation_id)).labels == labels
    await rig.runner.shutdown()


async def test_the_first_round_opens_the_best_section_of_each_document_kept(database_file):
    await seed_shelf()
    rig = build_chat()

    view = await _ask(rig, await _open(rig, LIBRARY), TURN_1, FILTER_QUESTION)

    # By score alone the round would be three sections of the manual.
    assert {c.document_id for c in view.candidates[:3]} == {MANUAL}
    assert [d.document_id for d in view.documents] == [MANUAL, CONTRACT, WARRANTY]
    assert [(read.document_id, read.title) for read in view.reads] == [
        (MANUAL, "2 Maintenance"),
        (CONTRACT, "Renewal"),
        (WARRANTY, "Claims"),
    ]
    await rig.runner.shutdown()


async def test_a_question_that_shares_no_word_with_any_card_is_read_with_low_confidence(
    database_file,
):
    await seed_shelf()
    rig = build_chat()

    view = await _ask(rig, await _open(rig, LIBRARY), TURN_1, "zzzz qqqq")

    assert view.confidence == "low"
    assert [d.kept for d in view.documents] == [True, True, True]
    await rig.runner.shutdown()


async def test_a_tag_that_lost_its_last_document_refuses_and_earlier_turns_keep_its_label(
    database_file,
):
    await seed_shelf()
    await tag(WARRANTY)
    rig = build_chat()
    conversation_id = await _open(rig, IN_CONTRATS)
    await _ask(rig, conversation_id, TURN_1, FROST_QUESTION)
    await SqliteTagRepository().remove([WARRANTY], CONTRATS.key)

    with pytest.raises(PerimeterEmptyError) as refusal:
        await rig.service.ask(conversation_id, TURN_2, FROST_QUESTION)

    assert refusal.value.reason == "tag_gone"
    detail = await rig.service.read(conversation_id)
    assert detail.perimeter_label == ""
    (earlier,) = detail.turns
    assert (earlier.perimeter.kind, earlier.perimeter.label) == ("tag", "Contrats")
    await rig.runner.shutdown()

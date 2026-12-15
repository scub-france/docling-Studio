"""Chat (#489): the rounds of an answered turn. What the model may ask to
open, what it is given back of the conversation, how its question is
understood, and how a turn ends when the model fails or time runs out.

Through the conversations as the application wires them, on a real
database, with a clock the test moves.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from domain.ask import ChatModelError
from domain.ask_markers import MARK_CLOSE, MARK_OPEN
from domain.chat_budget import DEFAULT_BUDGET, ChatBudget
from domain.chat_events import (
    AnswerDelta,
    QuestionRewritten,
    RoundStarted,
    SectionOpened,
    TurnFailed,
)
from domain.perimeter import Perimeter
from infra.rankers.lexical import LexicalRanker
from persistence import database
from services.ask_answer import NOT_FOUND_SENTENCE
from services.chat_documents import SelectionConfig
from services.chat_rounds import MODEL_EMPTY
from tests.chat_answers import SHORTLIST_LINE, PointingChat, ask, ask_again, cite
from tests.chat_helpers import TURN_1, TURN_2, build_chat, read_events
from tests.chat_library import FILTER_QUESTION, MANUAL
from tests.chat_samples import TickingClock
from tests.chat_shelf import FROST_QUESTION, seed_shelf

LIBRARY = Perimeter("library")
IN_MANUAL = Perimeter("document", document_id=MANUAL)
TURN_3 = "00000000-0000-4000-8000-000000000003"
FILTER = "Replace the water filter every six months."
FOUND_FILTER = "FOUND\nEvery six months {}."
NOT_THERE = f"NOT FOUND\n{NOT_FOUND_SENTENCE}"
SET_ASIDE = ("Warranty terms 2024", "Service contract")


def _answer_filter(prompt: str) -> str:
    return FOUND_FILTER.format(cite(prompt, FILTER, "every six months"))


def _repeat(prompt: str) -> str:
    """The rewrite of a model that finds the question stands alone."""
    return prompt.rsplit("Question:", 1)[-1].strip()


@pytest.fixture
async def shelf(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "rounds.db"))
    await seed_shelf()


@pytest.fixture
async def rigs():
    """Builds Chat for a test, and stops what it ran at the end."""
    built = []

    def build(**options):
        built.append(build_chat(**options))
        return built[-1]

    yield build
    for rig in built:
        await rig.runner.shutdown()


async def _events(rig, turn_id: str = TURN_1) -> list:
    return [record.event for record in await read_events(rig, turn_id)]


def _opened(events: list, round_number: int) -> list[tuple[str, str]]:
    return [
        (e.read.label, e.read.title)
        for e in events
        if isinstance(e, SectionOpened) and e.read.round == round_number
    ]


# --- What the model may ask to open -------------------------------------------------


async def test_read_s3_opens_the_third_line_of_the_shortlist_the_model_was_shown(shelf, rigs):
    chat = PointingChat("NOT FOUND\nREAD S3", NOT_THERE, NOT_THERE)
    rig = rigs(chat=chat, selection=SelectionConfig(documents_per_turn=3))

    await ask(rig, LIBRARY, FILTER_QUESTION)

    events = await _events(rig)
    shown = SHORTLIST_LINE.findall(chat.prompts[0][-1].content)
    assert [number for number, _, _ in shown] == ["1", "2", "3", "4", "5", "6"]
    _, label, title = shown[2]
    assert _opened(events, 2)[0] == (label, title)
    # By score alone it would have been the first line.
    assert _opened(events, 2)[0] != shown[0][1:]
    # The next round is shown what is still closed, numbered again from 1.
    again = SHORTLIST_LINE.findall(chat.prompts[1][-1].content)
    assert [number for number, _, _ in again] == ["1", "2", "3"]
    assert not {line[1:] for line in again} & {*_opened(events, 1), *_opened(events, 2)}
    assert [e.round for e in events if isinstance(e, RoundStarted)] == [2, 3]


async def test_a_turn_reads_eight_sections_at_most_and_opens_each_document_kept_first(shelf, rigs):
    """Chat's own budget (8), not the MCP rounds (5); and a first round of
    two sections still opens the best section of each of the three
    documents kept."""
    chat = PointingChat(*[NOT_THERE] * 8)
    rig = rigs(chat=chat, sections_per_round=2, selection=SelectionConfig(documents_per_turn=3))

    await ask(rig, LIBRARY, FILTER_QUESTION)

    turn = await rig.turns.find(TURN_1)
    kept = {d.label for d in turn.view.documents if d.kept}
    first = [read for read in turn.view.reads if read.round == 1]
    assert (len(kept), {read.label for read in first}, len(first)) == (3, kept, 3)
    assert len(turn.view.reads) == DEFAULT_BUDGET.max_reads == 8


async def test_a_model_cannot_open_a_section_of_a_document_that_was_not_kept(shelf, rigs):
    chat = PointingChat("NOT FOUND\nREAD S9, S3, S40", NOT_THERE)
    rig = rigs(chat=chat, selection=SelectionConfig(documents_per_turn=1))

    await ask(rig, LIBRARY, FILTER_QUESTION)

    turn = await rig.turns.find(TURN_1)
    (kept,) = [d for d in turn.view.documents if d.kept]
    assert kept.document_id == MANUAL
    assert {d.title for d in turn.view.documents if not d.kept} == set(SET_ASIDE)
    # The two sections left of the manual: nothing else can be named.
    shortlist = SHORTLIST_LINE.findall(chat.prompts[0][-1].content)
    assert [(number, label) for number, label, _ in shortlist] == [
        ("1", kept.label),
        ("2", kept.label),
    ]
    assert {read.document_id for read in turn.view.reads} == {MANUAL}
    assert len(turn.view.reads) == 5
    for messages in chat.prompts:
        assert not any(title in message.content for message in messages for title in SET_ASIDE)


async def test_a_not_found_while_sections_are_left_is_not_shown(shelf, rigs):
    chat = PointingChat("NOT FOUND\nNothing here, sorry.", _answer_filter)
    rig = rigs(chat=chat)

    await ask(rig, IN_MANUAL, "What about the unit?")

    turn = await rig.turns.find(TURN_1)
    assert "sorry" not in turn.view.answer
    assert (turn.view.found, turn.view.answer) == (
        True,
        f"Every six months {MARK_OPEN}1{MARK_CLOSE}.",
    )


# --- What the model is given back of the conversation -------------------------------


async def test_a_not_found_shows_no_words_of_the_model_and_is_given_back_as_one(shelf, rigs):
    """The reader sees the outcome and what was read, never a sentence that
    the outcome then replaces; the model is told what that turn came to."""
    chat = PointingChat(NOT_THERE, NOT_THERE, _repeat, _answer_filter)
    rig = rigs(chat=chat)

    conversation_id = await ask(rig, IN_MANUAL, "What about the unit?")
    events = await _events(rig)
    turn = await rig.turns.find(TURN_1)
    assert (turn.view.found, turn.view.answer) == (False, "")
    assert not [event for event in events if isinstance(event, AnswerDelta)]
    assert events[-1].answer == ""

    await ask_again(rig, conversation_id, "And the filter?", TURN_2)
    history = [message.content for message in chat.prompts[-1][1:-1]]
    assert history == ["What about the unit?", NOT_FOUND_SENTENCE]


async def test_a_turn_that_failed_is_not_part_of_the_history_sent_to_the_model(shelf, rigs):
    secret = "What about the secret second question?"
    chat = PointingChat(
        _answer_filter,
        "What about the secret second question, of the manual?",
        ChatModelError("The model pointing did not answer."),
        _repeat,
        _answer_filter,
    )
    rig = rigs(chat=chat)
    conversation_id = await ask(rig, IN_MANUAL, FILTER_QUESTION)

    failed = await ask_again(rig, conversation_id, secret, TURN_2)
    third = await ask_again(rig, conversation_id, "And the water filter, how often?", TURN_3)

    assert (failed.status, failed.failure.code) == ("failed", "model_unavailable")
    assert third.status == "completed"
    rewrite, answer = chat.prompts[3], chat.prompts[4]
    assert [message.role for message in answer] == ["system", "user", "assistant", "user"]
    assert (answer[1].content, answer[2].content) == (FILTER_QUESTION, "Every six months.")
    for message in (*rewrite, *answer):
        assert "secret" not in message.content


async def test_a_follow_up_is_shown_as_it_was_understood_and_ranked_under_both_wordings(
    shelf, rigs
):
    standalone = "How is the water filter of the heat pump replaced?"
    asked: list[str] = []

    class Recording(LexicalRanker):
        def rank(self, question, passages):
            asked.append(question)
            return super().rank(question, passages)

    chat = PointingChat(_answer_filter, f'"{standalone}"\nnothing after', _answer_filter)
    rig = rigs(chat=chat, ranker=Recording())
    conversation_id = await ask(rig, LIBRARY, FILTER_QUESTION)
    first_turn = len(asked)

    second = await ask_again(rig, conversation_id, "And how?", TURN_2)

    events = await _events(rig, TURN_2)
    assert events[1] == QuestionRewritten(standalone)
    assert second.view.standalone == standalone
    assert (await rig.turns.find(TURN_1)).view.standalone is None
    # The cards, then the sections: each under the question and its rewrite.
    assert asked[first_turn:] == ["And how?", standalone, "And how?", standalone]


# --- When the model fails -----------------------------------------------------------


async def test_a_model_that_cannot_answer_fails_the_turn_which_keeps_what_it_read(shelf, rigs):
    rig = rigs(chat=PointingChat(ChatModelError("The model pointing is not available.")))

    await ask(rig, IN_MANUAL, FILTER_QUESTION)

    turn = await rig.turns.find(TURN_1)
    assert (turn.status, turn.failure.code, turn.failure.retryable) == (
        "failed",
        "model_unavailable",
        True,
    )
    assert turn.failure.message == "The model pointing is not available."
    assert (len(turn.view.reads), turn.view.answer, turn.view.sources) == (3, "", None)


async def test_a_model_that_writes_nothing_fails_the_turn(shelf, rigs):
    rig = rigs(chat=PointingChat("FOUND\n"))

    await ask(rig, IN_MANUAL, FILTER_QUESTION)

    turn = await rig.turns.find(TURN_1)
    assert (turn.status, turn.failure.code, turn.failure.message) == (
        "failed",
        "model_empty",
        MODEL_EMPTY,
    )


# --- When time runs out --------------------------------------------------------------


async def test_a_turn_past_its_hard_deadline_fails_and_keeps_its_partial_answer(shelf, rigs):
    """The clock moves 10 s each time it is read: 50 s when the model starts
    to write, then 10 s a word. The deadline of 180 s falls in the answer."""
    words = [f"word{number}" for number in range(40)]
    rig = rigs(
        chat=PointingChat("FOUND\n" + " ".join(words)),
        clock=TickingClock(step=timedelta(seconds=10)),
        budget=ChatBudget(deadline_seconds=180),
    )

    conversation_id = await ask(rig, IN_MANUAL, FILTER_QUESTION)

    events = await _events(rig)
    assert isinstance(events[-1], TurnFailed)
    turn = await rig.turns.find(TURN_1)
    assert (turn.status, turn.failure.code, turn.failure.retryable) == (
        "failed",
        "deadline_exceeded",
        True,
    )
    assert turn.view.answer == "".join(f"{word} " for word in words[:13])
    # What a reload shows.
    (read,) = (await rig.service.read(conversation_id)).turns
    assert read.view.answer == turn.view.answer
    assert len(read.view.reads) == 3


async def test_past_the_soft_deadline_no_new_round_is_started(shelf, rigs):
    """25 s each reading of the clock: 150 s when the first round has said
    "not found", past the 108 s after which a turn opens nothing more."""
    chat = PointingChat("NOT FOUND\nREAD S1")
    rig = rigs(
        chat=chat,
        clock=TickingClock(step=timedelta(seconds=25)),
        budget=ChatBudget(deadline_seconds=180),
    )

    await ask(rig, IN_MANUAL, "What about the unit?")

    events = await _events(rig)
    turn = await rig.turns.find(TURN_1)
    assert (turn.status, turn.view.found) == ("completed", False)
    # Said by the outcome and what was read, not by a sentence.
    assert turn.view.answer == ""
    assert not [event for event in events if isinstance(event, AnswerDelta)]
    assert len(turn.view.reads) == 3
    assert not [event for event in events if isinstance(event, RoundStarted)]
    assert len(chat.prompts) == 1
    assert turn.durations.total == 175_000


async def test_with_time_left_the_same_model_is_given_its_next_round(shelf, rigs):
    chat = PointingChat("NOT FOUND\nREAD S1", NOT_THERE)
    rig = rigs(chat=chat)

    await ask(rig, IN_MANUAL, "What about the unit?")

    turn = await rig.turns.find(TURN_1)
    assert (len(turn.view.reads), len(chat.prompts)) == (5, 2)


# --- The window ---------------------------------------------------------------------


async def test_every_call_of_a_turn_asks_the_model_for_the_same_window(shelf, rigs):
    chat = PointingChat(_answer_filter, _repeat, "NOT FOUND\nREAD S1", NOT_THERE)
    rig = rigs(chat=chat)
    conversation_id = await ask(rig, IN_MANUAL, FILTER_QUESTION)

    await ask_again(rig, conversation_id, FROST_QUESTION, TURN_2)

    assert len(chat.contexts) == 4
    assert len(set(chat.contexts)) == 1
    assert chat.contexts[0] >= 8192

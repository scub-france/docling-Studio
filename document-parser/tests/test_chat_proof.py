"""Chat (#490): the proof of the citations of an answer, through the
conversations as the application wires them, on a real database.

What Studio knows of the reading of a page (verified, corrected, scored by
Docling) reaches the citation; the figures of a sentence are held against
what it cites; a sentence nothing backs is counted; and the ranker is asked
nothing after the answer unless the relation check is on.
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime

import pytest

from domain.analysis_editing import EditCommand
from domain.ask import Ranking
from domain.chat_budget import ChatBudget
from domain.chat_events import CitationAdded, ProofUpdated, TurnCompleted
from domain.confidence import PageConfidence, build_confidence, serialize_confidence
from domain.page_review import PageReview
from domain.perimeter import Perimeter
from domain.proof import CloserPassage
from infra.llm.stub_chat import StubChatModel
from infra.rankers.lexical import LexicalRanker
from persistence import database
from persistence.database import get_connection
from persistence.page_review_repo import SqlitePageReviewRepository
from services.chat_proof_service import RelatesCheck
from tests.chat_answers import PointingChat, ask, cite
from tests.chat_helpers import TURN_1, build_chat, read_events
from tests.chat_library import MANUAL, MANUAL_ANALYSIS, build_edits
from tests.chat_shelf import CONTRACT, CONTRATS, WARRANTY, seed_shelf, tag

IN_MANUAL = Perimeter("document", document_id=MANUAL)
IN_CONTRATS = Perimeter("tag", tag_key=CONTRATS.key)
QUESTION = "How often should the water filter be replaced?"
FILTER = "Replace the water filter every six months."
NOTICE = "Either party ends the contract with a notice of sixty days."
FROST = "Frost damage is excluded from the cover."


@pytest.fixture
async def shelf(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "proof.db"))
    await seed_shelf()
    await tag(WARRANTY, CONTRACT)


@pytest.fixture
async def rigs():
    built = []

    def build(**options):
        built.append(build_chat(**options))
        return built[-1]

    yield build
    for rig in built:
        await rig.runner.shutdown()


def _filter(prompt: str) -> str:
    return f"FOUND\nEvery six months {cite(prompt, FILTER, 'every six months')}."


async def _answer(rig, perimeter=IN_MANUAL, question=QUESTION):
    await ask(rig, perimeter, question)
    turn = await rig.turns.find(TURN_1)
    assert turn.status == "completed"
    return turn


async def _score_pages(**scores) -> None:
    """Docling's scores for the two pages of the manual."""
    pages = [PageConfidence(1, **scores), PageConfidence(2, parse=0.97, layout=0.93)]
    report = json.dumps(serialize_confidence(build_confidence(pages)))
    async with get_connection() as db:
        await db.execute(
            "UPDATE analysis_jobs SET confidence_json = ? WHERE id = ?", (report, MANUAL_ANALYSIS)
        )
        await db.commit()


# --- Link 3: the reading of the page ------------------------------------------------


async def test_a_citation_on_an_analysis_without_scores_is_unmeasured(shelf, rigs):
    turn = await _answer(rigs(chat=PointingChat(_filter)))

    (citation,) = turn.view.citations
    assert citation.proof.extraction.status == "unmeasured"
    assert citation.proof.extraction.scores == {}
    assert citation.certainty.level == "solid"


async def test_a_citation_on_a_page_whose_ocr_score_is_low_is_fragile_and_uncertain(shelf, rigs):
    await _score_pages(parse=0.95, layout=0.9, ocr=0.62)

    turn = await _answer(rigs(chat=PointingChat(_filter)))

    (citation,) = turn.view.citations
    extraction = citation.proof.extraction
    assert (extraction.status, extraction.ocr) == ("fragile", True)
    assert "ocr_low" in extraction.reasons
    assert extraction.scores == {"ocr": 0.62, "parse": 0.95, "layout": 0.9}
    assert citation.certainty.reasons == ("fragile_extraction",)
    assert turn.view.summary.citations.uncertain == 1


async def test_a_citation_on_a_page_with_good_scores_is_sound(shelf, rigs):
    await _score_pages(parse=0.95, layout=0.9)

    turn = await _answer(rigs(chat=PointingChat(_filter)))

    extraction = turn.view.citations[0].proof.extraction
    assert (extraction.status, extraction.ocr) == ("sound", False)


async def test_a_citation_on_a_page_marked_verified_and_unchanged_is_checked(shelf, rigs):
    await _score_pages(parse=0.95, layout=0.9, ocr=0.62)
    verified = PageReview(MANUAL_ANALYSIS, 1, "fingerprint", datetime(2026, 12, 14, tzinfo=UTC))
    await SqlitePageReviewRepository().save(verified)

    turn = await _answer(rigs(chat=PointingChat(_filter)))

    (citation,) = turn.view.citations
    assert citation.page == 1
    assert citation.proof.extraction.status == "checked"
    # What Docling thought of the page is still said; a reader looked.
    assert "ocr_low" in citation.proof.extraction.reasons
    assert citation.certainty.level == "solid"


async def test_a_verified_page_modified_since_is_judged_on_its_scores_again(shelf, rigs):
    await _score_pages(parse=0.95, layout=0.9, ocr=0.62)
    reviews = SqlitePageReviewRepository()
    await reviews.save(PageReview(MANUAL_ANALYSIS, 1, "fingerprint", datetime.now(UTC)))
    await reviews.set_modified_since(MANUAL_ANALYSIS, {1: True})

    turn = await _answer(rigs(chat=PointingChat(_filter)))

    assert turn.view.citations[0].proof.extraction.status == "fragile"


async def test_a_citation_of_an_element_corrected_in_the_editor_says_so(shelf, rigs):
    await _score_pages(parse=0.95, layout=0.9, ocr=0.62)
    corrected = "Replace the water filter every three months. Clean the fins."
    edit = EditCommand(
        "replaceText", {"elementId": f"{MANUAL_ANALYSIS}:#/texts/5", "text": corrected}
    )
    await build_edits().save(MANUAL, [edit], 0)
    chat = PointingChat(
        lambda p: (
            f"FOUND\nEvery three months {cite(p, 'every three months')}. "
            f"The manual says what it covers {cite(p, 'This manual covers')}."
        )
    )

    turn = await _answer(rigs(chat=chat))

    edited, untouched = turn.view.citations
    assert edited.applied_sequence == 1
    assert (edited.quote, edited.proof.extraction.status) == (
        "Replace the water filter every three months.",
        "corrected",
    )
    # Another element of the same page was not corrected: Docling's doubt stands.
    assert untouched.proof.extraction.status == "fragile"


# --- Link 2: the figures ------------------------------------------------------------


async def test_a_sentence_stating_30_that_cites_a_passage_holding_60_is_uncertain(shelf, rigs):
    chat = PointingChat(lambda p: f"FOUND\nThe notice is 30 days {cite(p, NOTICE)}.")
    rig = rigs(chat=chat)

    turn = await _answer(rig, IN_CONTRATS, "Which notice ends the contract?")

    (citation,) = turn.view.citations
    assert (citation.proof.figures, citation.proof.missing_figures) == ("mismatch", ("30",))
    assert citation.certainty.reasons == ("figure_mismatch",)
    assert turn.view.summary.citations.uncertain == 1
    # Solid when it was sent: the sentence was not whole yet.
    events = [record.event for record in await read_events(rig, TURN_1)]
    born = next(event.citation for event in events if isinstance(event, CitationAdded))
    assert (born.proof.figures, born.certainty.level) == (None, "solid")


async def test_the_figure_the_passage_writes_in_words_is_found(shelf, rigs):
    chat = PointingChat(lambda p: f"FOUND\nThe notice is 60 days {cite(p, NOTICE)}.")

    turn = await _answer(rigs(chat=chat), IN_CONTRATS, "Which notice ends the contract?")

    (citation,) = turn.view.citations
    assert (citation.proof.figures, citation.certainty.level) == ("match", "solid")


async def test_a_citation_that_was_uncertain_when_sent_stays_so_once_proved(shelf, rigs):
    chat = PointingChat(
        lambda p: f"FOUND\nThe notice is 60 days {cite(p, NOTICE, 'a notice of 60 days')}."
    )
    rig = rigs(chat=chat)

    turn = await _answer(rig, IN_CONTRATS, "Which notice ends the contract?")

    events = [record.event for record in await read_events(rig, TURN_1)]
    born = next(event.citation for event in events if isinstance(event, CitationAdded))
    proved = next(event for event in events if isinstance(event, ProofUpdated))
    assert born.certainty.reasons == ("words_not_in_document",)
    # Its figure is right, and it is no less uncertain for it.
    assert proved.citations[0].figures == "match"
    assert proved.citations[0].certainty.reasons == ("words_not_in_document",)
    assert turn.view.citations[0].certainty.level == "uncertain"


# --- Sentences nothing backs, and the summary ---------------------------------------


async def test_a_sentence_without_a_citation_is_a_claim_that_cites_nothing(shelf, rigs):
    chat = PointingChat(
        lambda p: (
            "FOUND\nThe documents are about a contract. "
            f"Frost is excluded {cite(p, FROST)}. Nothing else is said."
        )
    )

    turn = await _answer(rigs(chat=chat), IN_CONTRATS, "Is frost damage excluded?")

    assert [claim.cites for claim in turn.view.claims] == [(), (1,), ()]
    assert [turn.view.answer[c.start : c.end] for c in turn.view.claims] == [
        "The documents are about a contract.",
        "Frost is excluded \u27e61\u27e7.",
        "Nothing else is said.",
    ]
    summary = turn.view.summary
    assert (summary.claims.total, summary.claims.unsourced) == (3, 2)
    assert (summary.citations.total, summary.citations.solid, summary.citations.uncertain) == (
        1,
        1,
        0,
    )


async def test_the_stub_s_doubtful_answer_is_doubted_three_ways(shelf, rigs):
    turn = await _answer(rigs(chat=StubChatModel()), question=f"{QUESTION} doubtful")

    misquoted, miscounted = turn.view.citations
    assert misquoted.certainty.reasons == ("words_not_in_document",)
    assert (miscounted.proof.figures, miscounted.proof.missing_figures) == ("mismatch", ("30",))
    assert miscounted.certainty.reasons == ("figure_mismatch",)
    assert [claim.cites for claim in turn.view.claims] == [(1,), (2,), ()]
    summary = turn.view.summary
    assert (summary.citations.solid, summary.citations.uncertain) == (0, 2)
    assert summary.claims.unsourced == 1


@pytest.mark.parametrize(
    ("chat", "question"),
    [(StubChatModel(), "Is it said nowhere?"), (None, QUESTION)],
    ids=["nothing found", "no model"],
)
async def test_a_turn_that_finds_nothing_or_that_no_model_answers_is_not_proved(
    shelf, rigs, chat, question: str
):
    rig = rigs(chat=chat)

    turn = await _answer(rig, question=question)

    assert (turn.view.claims, turn.view.relates_method) == ((), None)
    assert turn.view.summary.claims.total == 0
    assert turn.durations.proving == 0
    events = [record.event for record in await read_events(rig, TURN_1)]
    assert not [event for event in events if isinstance(event, ProofUpdated)]


# --- Link 2: the relation, by the ranker --------------------------------------------


class Counting(LexicalRanker):
    """The lexical ranker, which keeps the questions it was asked."""

    def __init__(self) -> None:
        super().__init__()
        self.asked: list[str] = []

    def rank(self, question: str, passages: list[str]) -> Ranking:
        self.asked.append(question)
        return super().rank(question, passages)


class Preferring:
    """A ranker of meaning for the tests: it prefers the passages that hold
    `words`, whatever the question."""

    def __init__(self, words: str) -> None:
        self._words = words
        self.asked: list[tuple[str, int]] = []

    def rank(self, question: str, passages: list[str]) -> Ranking:
        self.asked.append((question, len(passages)))
        return Ranking(tuple(9.0 if self._words in passage else 0.0 for passage in passages))


async def test_with_the_relation_off_the_ranker_is_asked_nothing_after_the_answer(shelf, rigs):
    ranker = Counting()

    turn = await _answer(rigs(chat=PointingChat(_filter), ranker=ranker))

    # One ranking, of the sections: a perimeter of one document ranks no card.
    assert ranker.asked == [QUESTION]
    assert turn.view.relates_method == "off"
    assert turn.view.citations[0].proof.relates.status == "unmeasured"


async def test_with_the_relation_on_a_closer_passage_makes_the_citation_uncertain(shelf, rigs):
    # For this ranker every sentence stands closest to the preamble.
    ranker = Preferring("This manual covers")
    relates = RelatesCheck(ranker=ranker, scores_meaning=lambda: True)

    turn = await _answer(rigs(chat=PointingChat(_filter), relates=relates))

    (citation,) = turn.view.citations
    assert turn.view.relates_method == "cross-encoder"
    # One sentence, against the four passages the model was given.
    assert ranker.asked == [("Every six months.", 4)]
    assert citation.proof.relates.status == "weak"
    assert citation.proof.relates.closer == CloserPassage("#/texts/1", citation.label)
    assert citation.certainty.reasons == ("weak_relation",)


async def test_with_the_relation_on_a_passage_that_comes_first_is_related(shelf, rigs):
    relates = RelatesCheck(ranker=Preferring("water filter"), scores_meaning=lambda: True)

    turn = await _answer(rigs(chat=PointingChat(_filter), relates=relates))

    (citation,) = turn.view.citations
    assert (citation.proof.relates.status, citation.proof.relates.closer) == ("related", None)
    assert citation.certainty.level == "solid"


async def test_a_ranker_that_scores_words_not_meaning_measures_no_relation(shelf, rigs):
    ranker = Preferring("Fix the unit")
    relates = RelatesCheck(ranker=ranker, scores_meaning=lambda: False)

    turn = await _answer(rigs(chat=PointingChat(_filter), relates=relates))

    assert (turn.view.relates_method, ranker.asked) == ("unmeasured", [])
    assert turn.view.citations[0].proof.relates.status == "unmeasured"


async def test_the_proof_stops_at_its_budget_and_the_turn_still_completes(shelf, rigs):
    release = threading.Event()

    class Stuck:
        def rank(self, question: str, passages: list[str]) -> Ranking:
            # Bounded, so that a test that fails leaves no thread waiting.
            release.wait(timeout=30)
            return Ranking(tuple(0.0 for _ in passages))

    relates = RelatesCheck(ranker=Stuck(), scores_meaning=lambda: True)
    rig = rigs(chat=PointingChat(_filter), relates=relates, budget=ChatBudget(proof_seconds=0.05))

    try:
        turn = await _answer(rig)
    finally:
        release.set()

    assert (turn.status, turn.view.relates_method) == ("completed", "cross-encoder")
    (citation,) = turn.view.citations
    # Not looked at in time: unmeasured, and the figures were checked all the same.
    assert (citation.proof.relates.status, citation.proof.figures) == ("unmeasured", "none")
    assert citation.certainty.level == "solid"
    events = [record.event for record in await read_events(rig, TURN_1)]
    assert isinstance(events[-1], TurnCompleted)


async def test_a_ranker_that_fails_while_proving_fails_no_turn(shelf, rigs):
    class Broken:
        def rank(self, question: str, passages: list[str]) -> Ranking:
            raise RuntimeError("the model is gone")

    relates = RelatesCheck(ranker=Broken(), scores_meaning=lambda: True)

    turn = await _answer(rigs(chat=PointingChat(_filter), relates=relates))

    assert turn.view.citations[0].proof.relates.status == "unmeasured"


def test_the_proof_has_four_seconds():
    assert ChatBudget().proof_seconds == 4.0

"""The reading core (#484): what Ask and Chat share, and Ask unchanged by it.

Ask's rounds and its ranking were moved out of `AskService` so that Chat can
run them over several documents. The move must change nothing for Ask: the
transcripts in `fixtures/ask_transcripts/` were captured before it, at
0.7.5, and every scenario is still compared with them byte for byte: the
events as sent, the prompts each model call received, the thread as stored.

Then the rounds themselves, over a pool of two documents: a section is read,
and a quote cited, in its own document only.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from api.ask import encode_event
from api.schemas import AskThreadResponse
from domain.anchors import hash_quote
from domain.ask_events import CitationEvent, ReadEvent, RoundEvent
from domain.ask_markers import format_mark
from domain.ask_ranking import ReadingBudget
from domain.ask_sections import list_sections, read_section
from domain.element_reader import resolve
from infra.llm.stub_chat import StubChatModel
from infra.rankers.lexical import LexicalRanker
from persistence import database
from services.ask_answer import AnswerWriter, Outline
from services.ask_cite import CitationBuilder
from services.ask_document import AskDocument
from services.ask_turn import ASK_CITATIONS
from services.reading_rounds import (
    PoolEntry,
    Reading,
    ReadingConfig,
    ReadingRequest,
    ReadingRounds,
    RoundBrief,
)
from tests.ask_helpers import (
    ANALYSIS,
    BY_RELEVANCE,
    FixedRanker,
    PrintedPages,
    ScriptedChat,
    build_manual,
    index_of,
    seed,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from docling_core.types.doc import DoclingDocument

    from domain.ask import ChatMessage
    from services.ask_prompt import RoundKind
    from services.ask_service import AskService

TRANSCRIPTS = Path(__file__).parent / "fixtures" / "ask_transcripts"
# Set to write the transcripts instead of comparing with them. Only for a
# change that is meant to alter what Ask sends: the diff of the files is
# then what the change does, and is reviewed as such.
RECORD = os.environ.get("ASK_TRANSCRIPTS") == "record"

FILTER_QUESTION = "How often should the water filter be replaced?"


class RecordingChat:
    """A chat model as given, keeping what each call was asked."""

    def __init__(self, model: Any) -> None:
        self._model = model
        self.calls: list[dict[str, Any]] = []

    @property
    def model_id(self) -> str:
        return self._model.model_id

    @property
    def remote_provider(self) -> str | None:
        return self._model.remote_provider

    def stream(
        self, messages: list[ChatMessage], *, context_tokens: int | None = None
    ) -> AsyncGenerator[str, None]:
        self.calls.append(
            {
                "contextTokens": context_tokens,
                "messages": [{"role": m.role, "content": m.content} for m in messages],
            }
        )
        return self._model.stream(messages, context_tokens=context_tokens)


@pytest.fixture
async def manual(tmp_path, monkeypatch):
    """The manual of the Ask tests, seven sections and a table, with a clock
    that does not move and ids that count: a turn is the same every time."""
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "reading-core.db"))
    wired = await seed(build_manual(7, with_table=True))
    ids = iter(range(1, 1000))
    monkeypatch.setattr(uuid, "uuid4", lambda: uuid.UUID(int=next(ids)))
    monkeypatch.setattr(time, "perf_counter", lambda: 0.0)
    return wired


async def _run_turns(service: AskService, turns: list[dict[str, Any]]) -> str:
    """The frames of each turn as the API sends them, one turn after the
    other. Comment lines tell the turns apart and end the file on one line."""
    frames: list[str] = []
    for number, options in enumerate(turns, start=1):
        frames.append(f": turn {number}\n\n")
        turn = await service.prepare(ANALYSIS, **options)
        frames.extend([encode_event(event) async for event in service.run(turn)])
    return "".join(frames) + ": end\n"


async def _read_stored(service: AskService) -> str:
    thread = AskThreadResponse.from_thread(await service.read_thread(ANALYSIS))
    stored = thread.model_dump(by_alias=True)
    for message in stored["messages"]:
        del message["createdAt"]
    return _to_json(stored)


def _to_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1) + "\n"


def _check(scenario: str, produced: dict[str, str]) -> None:
    for suffix, content in produced.items():
        path = TRANSCRIPTS / f"{scenario}.{suffix}"
        if RECORD:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode())
        assert content.encode() == path.read_bytes(), f"{path.name} is no longer what Ask sends"


async def test_ask_with_the_stub_model_sends_what_it_sent_before_the_extraction(manual):
    # An answer with its quote placed on the page, a follow-up (rewritten,
    # ranked twice), a question nothing answers (round after round), then a
    # question inside one section with another one opened by hand.
    chat = RecordingChat(StubChatModel())
    service = manual.service(
        ranker=LexicalRanker(), chat=chat, page_text=PrintedPages(manual.document)
    )

    sent = await _run_turns(
        service,
        [
            {"question": FILTER_QUESTION},
            {"question": "And the compressor?"},
            {"question": "Is the price of the unit said nowhere?"},
            {
                "question": "How long is the compressor covered?",
                "scope_ref": "#/texts/6",
                "also_read": ["#/texts/8"],
            },
        ],
    )

    _check(
        "stub_model",
        {
            "sse": sent,
            "prompts.json": _to_json(chat.calls),
            "thread.json": await _read_stored(service),
        },
    )


async def test_ask_with_a_model_that_strays_sends_what_it_sent_before_the_extraction(manual):
    # What a small model does, scripted: it names where to read next (one
    # section out of the outline's numbers), then quotes words under the
    # wrong handle, a table row, a handle without words, the same quote
    # twice, one word, words the document does not hold, its own sentence
    # and a handle that names nothing.
    chat = RecordingChat(
        ScriptedChat(
            "NOT FOUND\nREAD S6, S99, S5\nThe sections read do not say.",
            "FOUND\n"
            'Before opening it [E6: "Disconnect the power supply"]. '
            'Every six months [E5: "Replace the water filter every six months."], '
            'as the table says [E5: "Water filter | 6 months"]. '
            "It goes to a recycling centre [E5]. "
            'Again [E6: "Disconnect the power supply"], the power [E6: "power"]. '
            'It costs little [E5: "The unit costs nine hundred euros."]. '
            'The unit is handed over somewhere [E5: "The unit is handed over somewhere"]. '
            'Nothing else [E42: "Fix the unit"].',
            "And what about the fins?",
            'FOUND\nWith a brush [E1: "Clean the fins with a brush."].',
        )
    )
    service = manual.service(
        ranker=FixedRanker(BY_RELEVANCE), chat=chat, page_text=PrintedPages(manual.document)
    )

    sent = await _run_turns(service, [{"question": FILTER_QUESTION}, {"question": "And the fins?"}])

    _check(
        "straying_model",
        {
            "sse": sent,
            "prompts.json": _to_json(chat.calls),
            "thread.json": await _read_stored(service),
        },
    )


async def test_ask_without_a_model_sends_what_it_sent_before_the_extraction(manual):
    service = manual.service(ranker=LexicalRanker())

    sent = await _run_turns(
        service,
        [
            {"question": FILTER_QUESTION},
            {"question": "Which parts are covered?", "scope_ref": "#/texts/6"},
        ],
    )

    _check("no_model", {"sse": sent, "thread.json": await _read_stored(service)})


# --- The rounds over a pool of two documents ---------------------------------------

# The same sentence as the manual's, in the same place of another document.
SHARED = "Replace the water filter every six months."
FROST = "Damage by frost is not covered."
SEVEN_YEARS = "The compressor is covered for seven years."
FIVE_YEARS = "The compressor is covered for five years."
MANUAL_PDF, TERMS_PDF = "/files/manual.pdf", "/files/terms.pdf"


def _build_terms() -> DoclingDocument:
    """Warranty terms laid out as the manual is: element for element the
    same refs and the same boxes, other words."""
    terms = build_manual(3)
    for position, text in enumerate(
        (
            "Warranty terms",
            "These terms say what the guarantee of the unit covers.",
            "1 Cover",
            SEVEN_YEARS,
            "2 Exclusions",
            f"{SHARED} {FROST} Nor is damage by a fall, a power surge or a repair nobody approved.",
            "3 Claims",
            "Send a claim within thirty days.",
        )
    ):
        terms.texts[position].text = text
    return terms


def _load(document: DoclingDocument, analysis_id: str, storage_path: str) -> AskDocument:
    index = index_of(document)
    return AskDocument(
        analysis_id=analysis_id,
        document_id=f"doc-{analysis_id}",
        storage_path=storage_path,
        applied_sequence=0,
        index=index,
        outline=list_sections(index),
    )


class TwoFiles:
    """The text layers of the two stored files, and which pages were read."""

    def __init__(self, **documents: DoclingDocument) -> None:
        self._pages = {path: PrintedPages(document) for path, document in documents.items()}
        self.read: list[tuple[str, int]] = []

    def read_glyphs(self, storage_path: str, *, page: int) -> list:
        self.read.append((storage_path, page))
        return self._pages[storage_path].read_glyphs(storage_path, page=page)


class PoolBrief(RoundBrief):
    """A brief over several documents: every entry of the pool on a line of
    its own, numbered as it stands in the pool."""

    def write_rules(self, kind: RoundKind) -> str:
        return f"Answer from the excerpts of several documents ({kind.name})."

    def render_outline(self, pool, opened) -> Outline:
        lines = [
            f"S{number} {entry.document.analysis_id}: {entry.section.breadcrumb}"
            for number, entry in enumerate(pool, start=1)
        ]
        return Outline(text="\n".join(lines), numbered=tuple(range(len(pool))))

    def head_excerpt(self, entry) -> str:
        return f"Section: {entry.section.breadcrumb}"


class TwoDocuments:
    """The manual and the warranty terms pooled, and the rounds over them."""

    def __init__(self, *titles: str) -> None:
        manual, terms = build_manual(), _build_terms()
        self.files = TwoFiles(**{MANUAL_PDF: manual, TERMS_PDF: terms})
        entries = {
            entry.section.title: entry
            for document in (_load(manual, "manual", MANUAL_PDF), _load(terms, "terms", TERMS_PDF))
            for entry in (PoolEntry(document, section) for section in document.outline.sections)
        }
        self.pool = tuple(entries[title] for title in titles)

    async def read(self, chat: ScriptedChat | None, *, per_round: int) -> tuple[list, Reading]:
        """The events of the rounds, the pool opened in its order, and what
        they left."""
        writer = (
            AnswerWriter(
                chat=chat,
                citations=CitationBuilder(page_text=self.files, rules=ASK_CITATIONS),
                context_tokens=8192,
            )
            if chat
            else None
        )
        rounds = ReadingRounds(
            writer=writer,
            config=ReadingConfig(
                budget=ReadingBudget(per_round=per_round, max_reads=len(self.pool)),
                read_tokens=1200,
                round_tokens=4000,
            ),
        )
        queue = list(range(len(self.pool)))
        reading = Reading(queue=queue, batch=rounds.take_first_round(self.pool, queue, 0))
        request = ReadingRequest(
            pool=self.pool, question="How long?", history=[], brief=PoolBrief()
        )
        return [event async for event in rounds.run(request, reading)], reading


def _citations(events: list) -> list[tuple[int, str, str, bool]]:
    return [
        (c.n, c.section_title, c.ref, c.verified)
        for c in (event.citation for event in events if isinstance(event, CitationEvent))
    ]


async def test_a_section_is_read_in_its_own_document():
    # Both sections are `#/texts/4` of their document.
    pooled = TwoDocuments("2 Maintenance", "2 Exclusions")

    events, reading = await pooled.read(None, per_round=2)

    assert all(isinstance(event, ReadEvent) for event in events)
    assert [(e.read.ref, e.read.title) for e in events] == [
        ("#/texts/4", "2 Maintenance"),
        ("#/texts/4", "2 Exclusions"),
    ]
    # What was read is each document's own text: the two do not cost the same.
    assert [e.read for e in events] == [
        read_section(entry.document.index, entry.section, 1200).read for entry in pooled.pool
    ]
    assert events[0].read.tokens != events[1].read.tokens
    assert reading.opened == [0, 1]


async def test_a_quote_is_cited_in_the_document_of_its_handle_and_in_no_other():
    pooled = TwoDocuments("2 Maintenance", "2 Exclusions")
    chat = ScriptedChat(
        "FOUND\n"
        f'In the manual [E1: "{SHARED}"]. '
        f'In the terms [E2: "{SHARED}"]. '
        f'Frost [E1: "{FROST}"]. '
        f'Frost again [E2: "{FROST}"].'
    )

    events, reading = await pooled.read(chat, per_round=2)

    # The same words under the same ref in two documents are two citations,
    # each where its handle is. Words only the terms hold, given under a
    # handle of the manual, are not looked for in the terms, though both
    # were read this round.
    assert _citations(events) == [
        (1, "2 Maintenance", "#/texts/5", True),
        (2, "2 Exclusions", "#/texts/5", True),
        (3, "2 Maintenance", "#/texts/5", False),
        (4, "2 Exclusions", "#/texts/5", True),
    ]
    assert reading.answer.text.count(format_mark(1)) == 1
    assert reading.answer.text.count(format_mark(2)) == 1
    # Each quote is placed on a page of its own file; page 1 of one file is
    # not page 1 of the other.
    assert pooled.files.read == [(MANUAL_PDF, 1), (TERMS_PDF, 1)]
    marked = [e.citation for e in events if isinstance(e, CitationEvent) and e.citation.marks]
    assert [citation.n for citation in marked] == [1, 2, 4]


async def test_words_under_the_wrong_handle_are_looked_for_in_the_same_document_only():
    pooled = TwoDocuments("2 Maintenance", "1 Cover", "3 Warranty")
    chat = ScriptedChat(
        "FOUND\n"
        f'Five years [E1: "{FIVE_YEARS}"], not [E2: "{FIVE_YEARS}"]. '
        f'Seven [E3: "{SEVEN_YEARS}"].'
    )

    events, _ = await pooled.read(chat, per_round=3)

    assert _citations(events) == [
        # Under a handle of the manual: found in another section of the manual.
        (1, "3 Warranty", "#/texts/7", True),
        # Under the handle of the terms: the terms do not hold it.
        (2, "1 Cover", "#/texts/3", False),
        # And the other way round.
        (3, "3 Warranty", "#/texts/7", False),
    ]


async def test_each_citation_says_its_document_and_how_its_passage_was_obtained():
    pooled = TwoDocuments("2 Maintenance", "1 Cover", "3 Warranty")
    chat = ScriptedChat(
        f'FOUND\nFive years [E1: "{FIVE_YEARS}"], not [E2: "{FIVE_YEARS}"]. Covered [E3] [E9].'
    )

    events, reading = await pooled.read(chat, per_round=3)

    cited = [event for event in events if isinstance(event, CitationEvent)]
    assert [(event.analysis_id, event.passage.anchoring) for event in cited] == [
        ("manual", "relocated"),
        ("terms", "mismatch"),
        ("manual", "selected"),
    ]
    # Each bound to the text of the element cited, in its own document.
    warranty = pooled.pool[2].document.index
    assert cited[0].passage.passage_hash == hash_quote(resolve(warranty, "#/texts/7").text)
    assert cited[0].passage.passage_hash == cited[2].passage.passage_hash
    # A handle that names nothing cites nothing, and is counted.
    assert reading.answer.dropped_markers == 1


async def test_a_section_read_in_another_document_does_not_widen_the_search():
    # "3 Claims" of the terms is `#/texts/6`, as "3 Warranty" of the manual
    # is. The manual's was not read: its words, given under a handle of the
    # manual, are not to be found through the ref of the terms' section.
    pooled = TwoDocuments("2 Maintenance", "3 Claims")
    chat = ScriptedChat(f'FOUND\nFive years [E1: "{FIVE_YEARS}"].')

    events, _ = await pooled.read(chat, per_round=2)

    assert _citations(events) == [(1, "2 Maintenance", "#/texts/5", False)]


async def test_the_model_reads_the_brief_and_names_an_entry_of_the_pool_by_its_number():
    pooled = TwoDocuments("2 Maintenance", "1 Cover", "3 Warranty", "2 Exclusions")
    chat = ScriptedChat("NOT FOUND\nREAD S4, S9", f'FOUND\nFrost [E3: "{FROST}"].')

    events, reading = await pooled.read(chat, per_round=2)

    # The fourth line of the outline is the fourth entry of the pool: it is
    # opened before the third, which the order alone would have opened.
    assert reading.opened == [0, 1, 3, 2]
    assert [type(event) for event in events[:5]] == [ReadEvent] * 2 + [RoundEvent] + [ReadEvent] * 2
    assert _citations(events) == [(1, "2 Exclusions", "#/texts/5", True)]
    system, user = chat.prompts[0]
    assert system.content == "Answer from the excerpts of several documents (MORE_TO_READ)."
    assert "S2 terms: 1 Cover\nS3 manual: 3 Warranty" in user.content
    # Handles go on across the documents of a round, and of the turn.
    assert f"[E1] {SHARED}" in user.content
    assert f"[E2] {SEVEN_YEARS}" in user.content
    assert f"[E3] {SHARED} {FROST}" in chat.prompts[1][-1].content
    assert chat.prompts[1][0].content.endswith("(LAST).")

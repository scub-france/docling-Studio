"""Chat (#487): from the pool the reading core ranks to what a reader is
shown, document by document. Pure."""

from __future__ import annotations

from domain.ask import AskRead
from domain.ask_ranking import Standing
from domain.ask_sections import AskSection
from domain.chat_reading import (
    OpenedSection,
    ReadableDocument,
    describe_read,
    lay_out_pool,
    select_section_candidates,
    summarise_reading,
    summarise_turn,
)
from domain.chat_view import Coverage


def _section(name: str, tokens: int = 100) -> AskSection:
    return AskSection(
        ref=f"#/{name}",
        title=name,
        breadcrumb=f"Manual / {name}",
        kind="section",
        refs=(f"#/{name}",),
        page_start=3,
        page_end=4,
        est_tokens=tokens,
        passage=name,
        snippet=f"About {name}.",
    )


def _document(label: str, *names: str, unreadable: int = 0) -> ReadableDocument:
    return ReadableDocument(
        label=label,
        document_id=f"doc-{label}",
        analysis_id=f"analysis-{label}",
        applied_sequence=2,
        title=f"Title of {label}",
        filename=f"{label}.pdf",
        page_count=4,
        sections=tuple(_section(name) for name in names),
        total_tokens=100 * len(names),
        unreadable_sections=unreadable,
    )


MANUAL = _document("D1", "install", "upkeep", "warranty")
TERMS = _document("D2", "scope", "exclusions", unreadable=1)
POOL = lay_out_pool([MANUAL, TERMS])


def _opened(at: int, tokens: int = 60) -> OpenedSection:
    section = POOL[at].section
    read = AskRead(section.ref, section.title, 3, 4, tokens, section.refs)
    return OpenedSection(place=POOL[at], round=1, read=read)


def test_the_pool_holds_every_section_document_after_document():
    assert [(place.document.label, place.position, place.section.title) for place in POOL] == [
        ("D1", 0, "install"),
        ("D1", 1, "upkeep"),
        ("D1", 2, "warranty"),
        ("D2", 0, "scope"),
        ("D2", 1, "exclusions"),
    ]


def test_candidates_are_the_best_ranked_each_under_its_document():
    standing = Standing(order=[4, 1, 0, 3, 2], scores=[0.4, 0.8, 0.0, 0.1, 1.0])

    candidates = select_section_candidates(POOL, standing, limit=3)

    assert [(c.rank, c.label, c.position, c.title, c.score) for c in candidates] == [
        (1, "D2", 1, "exclusions", 1.0),
        (2, "D1", 1, "upkeep", 0.8),
        (3, "D1", 0, "install", 0.4),
    ]
    first = candidates[0]
    assert (first.document_id, first.ref, first.breadcrumb) == (
        "doc-D2",
        "#/exclusions",
        "Manual / exclusions",
    )
    assert (first.page_start, first.page_end, first.est_tokens, first.snippet) == (
        3,
        4,
        100,
        "About exclusions.",
    )


def test_twelve_candidates_are_shown_at_most():
    many = lay_out_pool([_document("D1", *(f"s{n}" for n in range(20)))])
    standing = Standing(order=list(range(20)), scores=[1.0] * 20)

    assert [c.rank for c in select_section_candidates(many, standing)] == list(range(1, 13))


def test_a_section_opened_is_shown_at_its_place_in_its_document():
    read = describe_read(_opened(4), order=2)

    assert (read.order, read.round, read.label, read.position) == (2, 1, "D2", 1)
    assert (read.document_id, read.analysis_id, read.ref) == (
        "doc-D2",
        "analysis-D2",
        "#/exclusions",
    )
    assert (read.title, read.page_start, read.page_end, read.tokens, read.element_refs) == (
        "exclusions",
        3,
        4,
        60,
        ("#/exclusions",),
    )


def test_what_was_read_is_counted_in_all_and_document_by_document():
    sources = summarise_reading([MANUAL, TERMS], [_opened(1), _opened(4), _opened(0)])

    assert sources.totals == Coverage(
        sections_read=3, sections_total=5, tokens_read=180, tokens_total=500, percent=36
    )
    manual, terms = sources.by_document
    assert (manual.label, manual.sections_read, manual.sections_total, manual.percent) == (
        "D1",
        2,
        3,
        40,
    )
    assert (terms.label, terms.sections_read, terms.tokens_read, terms.unreadable_sections) == (
        "D2",
        1,
        60,
        1,
    )
    assert (terms.document_id, terms.analysis_id) == ("doc-D2", "analysis-D2")


def test_a_document_kept_and_not_opened_is_counted_as_read_at_nothing():
    sources = summarise_reading([MANUAL, TERMS], [_opened(1)])

    terms = sources.by_document[1]
    assert (terms.sections_read, terms.tokens_read, terms.percent) == (0, 0, 0)
    summary = summarise_turn(sources)
    assert (summary.documents_read, summary.sections_read, summary.sections_total) == (1, 1, 5)


def test_nothing_read_sums_up_to_nothing():
    summary = summarise_turn(summarise_reading([MANUAL], []))

    assert (summary.documents_read, summary.sections_read, summary.sections_total) == (0, 0, 3)

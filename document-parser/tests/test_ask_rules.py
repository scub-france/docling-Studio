"""Ask (#462), the pure rules: the sections a question is asked over, the
order they are opened in, what is shown, and the fate of a quote."""

from __future__ import annotations

import pytest

from domain.ask import AskMessage, AskRead, Ranking, is_stale
from domain.ask_citations import (
    LocatedQuote,
    build_citation,
    find_marks,
    locate_cited,
    to_top_left_points,
)
from domain.ask_ranking import (
    MAX_CANDIDATES,
    ReadingBudget,
    Standing,
    build_standing,
    judge_confidence,
    normalise_scores,
    order_by_score,
    plan_reading,
    select_candidates,
    summarise_sources,
    take_round,
)
from domain.ask_sections import (
    BREADCRUMB_SEPARATOR as SEP,
)
from domain.ask_sections import (
    PASSAGE_CHARS,
    SNIPPET_CHARS,
    build_passage,
    find_scope,
    find_sections,
    flatten,
    list_sections,
    read_section,
)
from domain.element_reader import resolve
from domain.navigation import BoundingBox
from tests.ask_helpers import (
    GARBLED,
    INTRO,
    PrintedPages,
    build_manual,
    build_nested,
    index_of,
)

# --- Candidates ---------------------------------------------------------------


def test_the_candidates_are_the_text_under_the_title_then_each_section():
    outline = list_sections(index_of(build_manual()))

    assert [section.title for section in outline.sections] == [
        "Heat pump manual",
        "1 Installation",
        "2 Maintenance",
        "3 Warranty",
        "4 Safety",
    ]
    assert outline.total_tokens == sum(section.est_tokens for section in outline.sections)


def test_the_document_title_is_no_crumb_of_the_sections_under_it():
    sections = list_sections(index_of(build_manual())).sections

    assert sections[2].breadcrumb == "2 Maintenance"
    assert sections[2].passage.startswith("2 Maintenance: Replace the water filter")
    assert sections[0].passage == f"Heat pump manual: {INTRO}"


def test_a_section_knows_its_elements_its_pages_and_what_it_costs_to_read():
    index = index_of(build_manual())
    warranty = list_sections(index).sections[3]

    assert warranty.ref == warranty.refs[0]
    assert len(warranty.refs) == 2
    assert (warranty.page_start, warranty.page_end) == (2, 2)
    assert warranty.est_tokens > 0
    assert (
        warranty.snippet == "The compressor is covered for five years. Other parts for two years."
    )


def test_what_a_heading_holds_before_its_first_subsection_is_a_candidate_of_its_own():
    index = index_of(build_nested())
    sections = list_sections(index).sections

    assert [(s.title, s.breadcrumb, s.kind) for s in sections] == [
        ("Read this before anything else.", "Read this before anything else.", "preamble"),
        ("2 Maintenance", "2 Maintenance", "section"),
        ("2.1 Filters", f"2 Maintenance{SEP}2.1 Filters", "section"),
        ("2.2 Fins", f"2 Maintenance{SEP}2.2 Fins", "section"),
        ("3 Warranty", "3 Warranty", "section"),
    ]
    own = sections[1]
    # A span over the heading and its own sentence: the subsections are not in it.
    assert ".." in own.ref
    assert [resolve(index, ref).text for ref in own.refs] == ["2 Maintenance", "Upkeep is yearly."]
    assert sections[0].passage == "Read this before anything else."


def test_a_heading_with_nothing_under_it_is_not_a_candidate():
    document = build_nested()
    document.add_heading(text="4 Notes", level=1)

    titles = [s.title for s in list_sections(index_of(document)).sections]

    assert "4 Notes" not in titles


def test_a_document_without_headings_is_offered_page_by_page():
    from docling_core.types.doc import BoundingBox as Box
    from docling_core.types.doc import DocItemLabel, DoclingDocument, ProvenanceItem, Size

    document = DoclingDocument(name="scan")
    for page_no, text in ((1, "First page text."), (2, "Second page text.")):
        document.add_page(page_no=page_no, size=Size(width=600, height=800))
        document.add_text(
            label=DocItemLabel.TEXT,
            text=text,
            prov=ProvenanceItem(page_no=page_no, bbox=Box(l=1, t=1, r=9, b=9), charspan=(0, 1)),
        )
    index = index_of(document)
    sections = list_sections(index).sections

    assert [(s.ref, s.kind, s.breadcrumb, s.passage) for s in sections] == [
        ("#/pages/1", "page", "Page 1", "First page text."),
        ("#/pages/2", "page", "Page 2", "Second page text."),
    ]
    scope, inside = find_scope(index, sections, sections[1].refs[0])
    assert (scope.ref, inside) == ("#/pages/2", [1])
    assert find_scope(index, sections, "#/pages/1")[1] == [0]


def test_a_passage_is_the_breadcrumb_and_the_first_characters_of_the_text():
    long = "word " * 200

    passage = build_passage(f"A{SEP}B", long)

    assert passage.startswith(f"A{SEP}B: word word")
    assert len(passage) <= len(f"A{SEP}B: ") + PASSAGE_CHARS
    assert build_passage("", "  spaced\n\nout  ") == "spaced out"


def test_a_table_is_given_to_the_ranker_and_shown_as_its_cells():
    maintenance = list_sections(index_of(build_manual(with_table=True))).sections[2]

    assert maintenance.snippet == (
        "Replace the water filter every six months. Clean the fins with a brush. "
        "Task Interval Water filter 6 months Fins 12 months"
    )
    assert maintenance.passage == f"2 Maintenance: {maintenance.snippet}"
    assert flatten("a \\| b | c\n| --- | :---: |\n| d | e |") == "a b c d e"


def test_a_long_section_shows_a_snippet_cut_and_marked():
    document = build_manual()
    document.texts[3].text = "ab" * 250

    snippet = list_sections(index_of(document)).sections[1].snippet

    assert snippet == "ab" * (SNIPPET_CHARS // 2) + "…"


# --- Scope and "also read" ----------------------------------------------------


def test_any_ref_inside_a_section_names_that_section_as_the_scope():
    index = index_of(build_manual())
    sections = list_sections(index).sections
    heading, paragraph = sections[3].refs

    for ref in (heading, paragraph):
        scope, inside = find_scope(index, sections, ref)
        assert (scope.ref, scope.title, inside) == (heading, "3 Warranty", [3])


def test_a_chapter_as_scope_holds_its_own_text_and_its_subsections():
    index = index_of(build_nested())
    sections = list_sections(index).sections
    chapter = sections[1].refs[0]

    scope, inside = find_scope(index, sections, chapter)

    assert (scope.title, inside) == ("2 Maintenance", [1, 2, 3])


def test_a_candidate_s_own_span_names_that_candidate_alone():
    index = index_of(build_nested())
    sections = list_sections(index).sections

    scope, inside = find_scope(index, sections, sections[1].ref)

    assert (scope.ref, inside) == (sections[1].ref, [1])


def test_text_before_the_first_heading_is_a_scope_too():
    index = index_of(build_nested())
    sections = list_sections(index).sections

    scope, inside = find_scope(index, sections, sections[0].refs[0])

    assert (scope.title, inside) == ("Read this before anything else.", [0])


def test_a_ref_the_document_does_not_have_is_no_scope():
    index = index_of(build_manual())
    sections = list_sections(index).sections

    assert find_scope(index, sections, "#/texts/99") is None
    assert find_scope(index, sections, "#/pages/1") is None


def test_also_read_names_sections_by_their_ref_or_by_an_element_inside():
    index = index_of(build_manual())
    sections = list_sections(index).sections
    safety, warranty = sections[4], sections[3]

    found = find_sections(sections, [safety.ref, "#/texts/99", warranty.refs[1], safety.refs[1]])

    assert found == [4, 3]


# --- Reading ------------------------------------------------------------------


def test_reading_a_section_returns_its_elements_and_what_they_cost():
    index = index_of(build_manual())
    section = list_sections(index).sections[2]

    reading = read_section(index, section, 1200)

    assert reading.read == AskRead(
        ref=section.ref,
        title="2 Maintenance",
        page_start=1,
        page_end=1,
        tokens=section.est_tokens,
        element_refs=section.refs,
    )
    assert reading.elements[0].text == "2 Maintenance"


def test_a_read_stops_at_its_token_budget():
    document = build_manual()
    document.texts[5].text = "word " * 2000
    index = index_of(document)
    section = list_sections(index).sections[2]

    reading = read_section(index, section, 200)

    # The heading fits; the long paragraph after it does not.
    assert reading.read.element_refs == section.refs[:1]
    assert reading.read.tokens <= 200


# --- Order, rounds, what is shown ----------------------------------------------


def test_sections_are_ordered_by_score_and_ties_keep_the_reading_order():
    assert order_by_score((0.1, 2.0, 0.1, 5.0)) == [3, 1, 0, 2]


@pytest.mark.parametrize(
    ("scores", "expected"),
    [
        ((1.0, 3.0, 2.0), [0.0, 1.0, 0.5]),
        ((-4.0, 6.0), [0.0, 1.0]),
        ((7.5,), [1.0]),
        ((0.0, 0.0, 0.0), [0.0, 0.0, 0.0]),
        ((), []),
    ],
    ids=["spread", "logits", "alone", "all equal", "none"],
)
def test_scores_are_shown_relative_to_the_best_of_the_turn(scores, expected):
    assert normalise_scores(scores) == expected


def test_confidence_is_low_only_when_no_section_beats_the_none_score():
    assert judge_confidence(Ranking(scores=(1.0, 2.0))) == "ok"
    assert judge_confidence(Ranking(scores=(1.0, 2.0), none_score=1.5)) == "ok"
    assert judge_confidence(Ranking(scores=(1.0, 2.0), none_score=2.5)) == "low"
    assert judge_confidence(Ranking(scores=(0.0, 0.0), none_score=0.0)) == "low"


def test_the_standing_orders_by_score_and_puts_scores_on_one_scale():
    standing = build_standing(Ranking(scores=(0.1, 2.0, 0.1, 5.0)))

    assert standing.order == [3, 1, 0, 2]
    assert standing.scores == normalise_scores((0.1, 2.0, 0.1, 5.0))


def test_sections_asked_for_are_opened_first_then_the_others_by_rank():
    assert plan_reading([2, 0, 1, 3], []) == [2, 0, 1, 3]
    assert plan_reading([2, 0, 1, 3], [3, 0]) == [3, 0, 2, 1]


def test_a_turn_reads_k_sections_a_round_and_never_more_than_its_cap():
    queue = list(range(10))
    budget = ReadingBudget(per_round=3, max_reads=5)

    first = take_round(queue, 0, budget)
    second = take_round(queue, len(first), budget)
    third = take_round(queue, len(first) + len(second), budget)

    assert (first, second, third) == ([0, 1, 2], [3, 4], [])


def test_the_first_round_opens_every_section_asked_for_within_the_cap():
    queue = list(range(10))

    assert take_round(queue, 0, ReadingBudget(per_round=3, max_reads=5), forced=4) == [0, 1, 2, 3]
    assert take_round(queue, 0, ReadingBudget(per_round=3, max_reads=5), forced=9) == [
        0,
        1,
        2,
        3,
        4,
    ]
    assert take_round(queue, 4, ReadingBudget(per_round=3, max_reads=5), forced=4) == [4]


def test_a_short_document_is_read_whole_in_one_round():
    assert take_round([1, 0], 0, ReadingBudget(per_round=3, max_reads=5)) == [1, 0]
    assert take_round([1, 0], 2, ReadingBudget(per_round=3, max_reads=5)) == []


def test_the_candidates_shown_are_the_ones_read_then_the_best_of_the_others():
    sections = list_sections(index_of(build_manual(7))).sections
    ranked = [2, 3, 1, 0, 4, 5, 6, 7]
    scores = [0.3, 0.5, 1.0, 0.8, 0.2, 0.1, 0.05, 0.0]

    shown = select_candidates(sections, Standing(ranked, scores), [6, 2, 3])

    assert len(shown) == MAX_CANDIDATES == len(sections)
    assert [(c.title, c.rank, c.read) for c in shown[:4]] == [
        ("6 Spare parts", 7, True),
        ("2 Maintenance", 1, True),
        ("3 Warranty", 2, True),
        ("1 Installation", 3, False),
    ]
    assert shown[1].score == 1.0
    assert shown[1].snippet.startswith("Replace the water filter")
    assert [c.rank for c in shown[3:]] == [3, 4, 5, 6, 8]
    assert len(select_candidates(sections, Standing(ranked, scores), [2], limit=3)) == 3


def test_sources_say_how_much_of_the_document_was_read():
    reads = [
        AskRead("#/a", "A", 1, 1, 150, ("#/a",)),
        AskRead("#/b", "B", 2, 2, 50, ("#/b",)),
    ]

    sources = summarise_sources(reads, sections_total=31, tokens_total=4000)

    assert (sources.sections_read, sources.sections_total) == (2, 31)
    assert (sources.tokens_read, sources.tokens_total, sources.percent) == (200, 4000, 5)


def test_something_read_is_never_zero_percent_and_nothing_read_is():
    small = [AskRead("#/a", "A", 1, 1, 1, ("#/a",))]

    assert summarise_sources(small, sections_total=9, tokens_total=100_000).percent == 1
    assert summarise_sources([], sections_total=9, tokens_total=100_000).percent == 0
    assert summarise_sources(small, sections_total=1, tokens_total=0).percent == 0


# --- Quotes --------------------------------------------------------------------


def _cited(text: str, with_table: bool = False):
    index = index_of(build_manual(with_table=with_table))
    sections = list_sections(index).sections
    by_text = {resolve(index, ref).text: ref for section in sections for ref in section.refs}
    return index, sections, resolve(index, by_text[text])


WARRANTY = "The compressor is covered for five years. Other parts for two years."
MAINTENANCE = "Replace the water filter every six months. Clean the fins with a brush."


def test_a_quote_in_the_element_named_is_verified_there():
    index, sections, element = _cited(WARRANTY)

    found, elsewhere, verified = locate_cited(
        index, element, "covered for five years", [sections[3]]
    )

    assert (found.ref, elsewhere, verified) == (element.ref, None, True)


@pytest.mark.parametrize(
    "quote",
    [
        "The compressor   is covered\nfor five years.",
        "the COMPRESSOR is covered for five years",
        "Other parts for two years…",
        "“The compressor is covered for five years.”",
    ],
    ids=["spacing", "case", "ellipsis added", "curly quotes"],
)
def test_what_a_model_changes_without_meaning_to_is_not_drift(quote):
    index, sections, element = _cited(WARRANTY)

    assert locate_cited(index, element, quote, [sections[3]])[2] is True


def test_words_that_are_not_in_the_document_are_flagged_on_the_element_named():
    index, sections, element = _cited(WARRANTY)

    found, elsewhere, verified = locate_cited(
        index, element, "The compressor is covered for ten years.", sections
    )

    assert (found.ref, elsewhere, verified) == (element.ref, None, False)


def test_right_words_under_the_wrong_handle_are_found_where_they_are():
    index, sections, warranty = _cited(WARRANTY)
    maintenance = sections[2]

    found, elsewhere, verified = locate_cited(
        index, warranty, "Replace the water filter every six months.", [sections[3], maintenance]
    )

    assert verified is True
    assert elsewhere is maintenance
    assert found.text == MAINTENANCE


def test_a_few_characters_are_only_looked_for_in_the_element_named():
    index, sections, warranty = _cited(WARRANTY)

    # "six" is in the Maintenance section, not in the paragraph named.
    assert locate_cited(index, warranty, "six", [sections[3], sections[2]])[2] is False
    assert locate_cited(index, warranty, "five", [sections[3], sections[2]])[2] is True


def test_no_words_given_verifies_nothing():
    index, sections, element = _cited(WARRANTY)

    assert locate_cited(index, element, "  ", sections) == (element, None, False)


def test_a_row_of_a_table_is_verified_with_or_without_its_bars():
    index, sections, _ = _cited(MAINTENANCE, with_table=True)
    table = resolve(index, sections[2].refs[2])

    assert table.label == "table"
    assert locate_cited(index, table, "| Water filter | 6 months |", [sections[2]])[2] is True
    assert locate_cited(index, table, "Water filter 6 months", [sections[2]])[2] is True
    assert locate_cited(index, table, "Water filter 9 months", [sections[2]])[2] is False


def test_a_quote_running_over_two_elements_is_cited_as_their_span():
    index, sections, heading = _cited("3 Warranty")

    found, _, verified = locate_cited(
        index, heading, "3 Warranty The compressor is covered", [sections[3]]
    )

    assert verified is True
    assert found.ref == f"{sections[3].refs[0]}..{sections[3].refs[1]}"


def test_a_citation_carries_where_the_element_is_in_page_points_from_the_top():
    _, sections, element = _cited(WARRANTY)

    citation = build_citation(
        n=2,
        quote="five years",
        located=LocatedQuote(element=element, section=sections[3], verified=True),
    )

    assert (citation.n, citation.ref, citation.label) == (2, element.ref, "text")
    assert (citation.section_ref, citation.section_title) == (sections[3].ref, "3 Warranty")
    assert citation.page == 2
    assert citation.bbox == (50.0, 80.0, 550.0, 110.0)
    assert citation.marks == ()


def test_a_box_measured_from_the_bottom_is_flipped_and_needs_the_page_height():
    box = BoundingBox(
        page=1, left=50, top=700, right=550, bottom=670, coord_origin="BOTTOMLEFT", page_height=800
    )

    assert to_top_left_points(box) == (50.0, 100.0, 550.0, 130.0)
    assert to_top_left_points(BoundingBox(1, 50, 700, 550, 670, "BOTTOMLEFT")) is None


def test_the_quoted_words_are_placed_on_the_page_as_fractions():
    document = build_manual()
    index, _, element = _cited(WARRANTY)
    pages = PrintedPages(document)

    marks = find_marks(
        index, element, "covered for five years", lambda page: pages.read_glyphs("", page=page)
    )

    assert [mark.page for mark in marks] == [2]
    left, top, right, bottom = marks[0].rect
    assert 0 < left < right < 1
    assert (top, bottom) == (80 / 800, 110 / 800)
    assert pages.pages_read == [2]


def test_a_page_without_text_layer_gives_no_mark():
    index, _, element = _cited(WARRANTY)

    assert find_marks(index, element, "covered for five years", lambda page: []) == ()


# --- Staleness ----------------------------------------------------------------


def test_an_answer_is_stale_once_the_analysis_has_newer_saved_edits():
    from datetime import UTC, datetime

    answer = AskMessage("m", "assistant", "", datetime.now(UTC), applied_sequence=2)
    question = AskMessage("q", "user", "?", datetime.now(UTC))

    assert is_stale(answer, 2) is False
    assert is_stale(answer, 3) is True
    assert is_stale(question, 9) is False


# --- A passage cited without words, a follow-up ranked twice --------------------


def test_a_short_passage_is_quoted_whole_and_a_long_one_by_its_first_sentences():
    from domain.ask_citations import PASSAGE_QUOTE_CHARS, open_passage

    assert open_passage("  Replace the filter.  ") == "Replace the filter."
    long = "The unit is fixed on a level base, away from the wall. " * 8
    quote = open_passage(long)
    assert len(quote) <= PASSAGE_QUOTE_CHARS
    assert quote.endswith("wall.")
    assert long.startswith(quote)
    # Without a sentence to end on, it stops at a word.
    words = "pressure " * 60
    assert words.startswith(open_passage(words))
    assert not open_passage(words).endswith(" ")


def test_two_wordings_of_a_question_keep_each_section_s_better_score():
    from domain.ask import Ranking
    from domain.ask_ranking import merge_rankings

    merged = merge_rankings(
        Ranking(scores=(0.1, 0.9, 0.2), none_score=0.5),
        Ranking(scores=(0.8, 0.3, 0.2), none_score=0.4),
    )

    assert merged == Ranking(scores=(0.8, 0.9, 0.2), none_score=0.4)
    assert merge_rankings(Ranking((1.0,)), Ranking((2.0,))) == Ranking((2.0,))


def test_a_preamble_opening_on_a_picture_is_named_by_its_first_words():
    from docling_core.types.doc import (
        BoundingBox,
        CoordOrigin,
        DocItemLabel,
        DoclingDocument,
        ProvenanceItem,
        Size,
    )

    from domain.ask_sections import list_sections
    from tests.ask_helpers import index_of

    def prov(top: int) -> ProvenanceItem:
        box = BoundingBox(l=50, t=top, r=500, b=top + 20, coord_origin=CoordOrigin.TOPLEFT)
        return ProvenanceItem(page_no=1, bbox=box, charspan=(0, 1))

    document = DoclingDocument(name="leaflet")
    document.add_page(page_no=1, size=Size(width=595, height=842))
    document.add_picture(prov=prov(40))
    document.add_text(label=DocItemLabel.TEXT, text="A leaflet about heat pumps.", prov=prov(80))
    document.add_heading(text="1 Use", level=1, prov=prov(120))
    document.add_text(label=DocItemLabel.TEXT, text="Press the button.", prov=prov(160))
    document.add_heading(text="2 Care", level=1, prov=prov(200))
    document.add_text(label=DocItemLabel.TEXT, text="Wipe the casing.", prov=prov(240))
    document.add_heading(text="3 Storage", level=1, prov=prov(280))
    document.add_text(label=DocItemLabel.TEXT, text="Keep it dry.", prov=prov(320))

    first = list_sections(index_of(document)).sections[0]

    assert (first.kind, first.title) == ("preamble", "A leaflet about heat pumps.")
    # The picture gives the ranker no words, and the reader no opening.
    assert "[figure]" not in first.passage
    assert first.snippet == "A leaflet about heat pumps."


def test_a_section_holding_only_a_picture_is_no_candidate():
    from docling_core.types.doc import (
        BoundingBox,
        CoordOrigin,
        DocItemLabel,
        DoclingDocument,
        ProvenanceItem,
        Size,
    )

    from domain.ask_sections import list_sections
    from tests.ask_helpers import index_of

    def prov(top: int) -> ProvenanceItem:
        box = BoundingBox(l=50, t=top, r=500, b=top + 20, coord_origin=CoordOrigin.TOPLEFT)
        return ProvenanceItem(page_no=1, bbox=box, charspan=(0, 1))

    document = DoclingDocument(name="leaflet")
    document.add_page(page_no=1, size=Size(width=595, height=842))
    document.add_picture(prov=prov(40))
    for number, top in enumerate((80, 160, 240), start=1):
        document.add_heading(text=f"{number} Part", level=1, prov=prov(top))
        document.add_text(
            label=DocItemLabel.TEXT, text=f"Words of part {number}.", prov=prov(top + 40)
        )

    titles = [section.title for section in list_sections(index_of(document)).sections]

    assert titles == ["1 Part", "2 Part", "3 Part"]


# --- A text layer that cannot be read ----------------------------------------------

# "s'il est utilisé sous surveillance", as the manual's text layer gives it.
CIPHER_SAMPLE = "V·LO HVW XWLOLVp VRXV VXUYHLOODQFH"


def test_a_shifted_text_layer_is_told_from_words():
    from domain.ask_readability import MIN_LETTERS, MIN_VOWEL_SHARE, is_unreadable, measure_vowels

    assert CIPHER_SAMPLE in GARBLED
    letters, vowels = measure_vowels(GARBLED)
    assert letters >= MIN_LETTERS
    assert vowels / letters < MIN_VOWEL_SHARE
    assert is_unreadable(GARBLED) is True
    assert is_unreadable(f"{CIPHER_SAMPLE} GHV HQIDQWV") is True
    # The sample alone is 29 letters at 0.21: one short of what is judged.
    assert measure_vowels(CIPHER_SAMPLE) == (29, 6)
    assert is_unreadable(CIPHER_SAMPLE) is False


@pytest.mark.parametrize(
    "sentence",
    [
        "Cet appareil peut être utilisé par des enfants âgés d'au moins huit ans s'il est "
        "utilisé sous surveillance.",
        "Débranchez l'alimentation électrique avant toute intervention sur la pompe à chaleur.",
        "Disconnect the power supply before opening the casing, then check the pressure switch.",
        "Tighten the four bolts with a torque wrench. Fix the unit on a level base.",
        "Die Wärmepumpe muss vor jeder Wartung vollständig vom Stromnetz getrennt werden.",
        "Der Schutzschalter schützt den Verdichter vor Überlast.",
        "Przed otwarciem obudowy należy odłączyć urządzenie od zasilania elektrycznego.",
        "W Szczebrzeszynie chrząszcz brzmi w trzcinie i Szczebrzeszyn z tego słynie.",
        # Few vowels, and words all the same: a table of the manual, units, a rhythm.
        "| Task | Interval |\n| --- | --- |\n| Water filter | 6 months |\n| Fins | 12 months |",
        "| Puissance | 14 kW | Débit | 2400 m³/h | Pression | 35 dB(A) | Poids | 98 kg |",
        "Twelfth strengths, rhythms and crypts: lynx, nymphs, glyphs.",
        "word " * 200,
    ],
    ids=[
        "french",
        "french accents",
        "english",
        "english short words",
        "german",
        "german compounds",
        "polish",
        "polish consonants",
        "table",
        "units",
        "few vowels",
        "one word",
    ],
)
def test_clean_text_is_never_taken_for_a_broken_layer(sentence):
    from domain.ask_readability import is_unreadable

    assert is_unreadable(sentence) is False


@pytest.mark.parametrize(
    "text",
    ["", "R32", "kW", "§ 4.2.1", "1 234,50 € HT", "Это руководство по установке теплового насоса."],
    ids=["empty", "reference", "unit", "number", "amount", "another script"],
)
def test_what_is_too_short_or_not_latin_is_not_judged(text):
    from domain.ask_readability import is_unreadable

    assert is_unreadable(text) is False


def test_accented_vowels_and_y_are_vowels():
    from domain.ask_readability import measure_vowels, measure_words

    assert measure_vowels("été à Œuvre, ÿ ! 42 ł") == (10, 7)
    assert measure_words("HVW est là, kW XWLOLVp VRXV") == (4, 2)


def _garble(document, *positions: int):
    for position in positions:
        document.texts[position].text = GARBLED
    return document


def test_an_element_that_cannot_be_read_is_left_out_of_what_is_ranked_and_shown():
    from docling_core.types.doc import DocItemLabel

    document = build_manual()
    document.add_text(label=DocItemLabel.TEXT, text=GARBLED)
    document.add_text(label=DocItemLabel.TEXT, text="Wear gloves.")
    index = index_of(document)

    outline = list_sections(index)

    safety = outline.sections[4]
    assert safety.snippet == "Disconnect the power supply before opening the casing. Wear gloves."
    assert safety.passage == f"4 Safety: {safety.snippet}"
    # It is still part of the section: a scope or "also read" on it finds the section.
    assert len(safety.refs) == 4
    assert outline.unreadable_sections == 0
    # Reading the section skips it, and costs what is read.
    reading = read_section(index, safety, 1200)
    assert [element.text for element in reading.elements] == [
        "4 Safety",
        "Disconnect the power supply before opening the casing.",
        "Wear gloves.",
    ]
    assert reading.read.tokens == safety.est_tokens
    assert GARBLED not in "".join(element.text for element in reading.elements)


def test_a_section_with_no_readable_words_left_is_not_a_candidate_and_is_counted():
    # The intro under the title and the body of "3 Warranty".
    outline = list_sections(index_of(_garble(build_manual(), 1, 7)))

    assert [section.title for section in outline.sections] == [
        "1 Installation",
        "2 Maintenance",
        "4 Safety",
    ]
    assert outline.unreadable_sections == 2


def test_a_heading_with_nothing_under_it_is_not_counted_as_unreadable():
    document = build_nested()
    document.add_heading(text="4 Notes", level=1)

    assert list_sections(index_of(document)).unreadable_sections == 0


def test_a_picture_without_caption_has_no_words():
    from domain.ask_sections import NO_WORDS, has_words

    assert NO_WORDS == "[figure]"
    assert has_words("[figure]") is False
    assert has_words("  [figure]\n") is False
    assert has_words("") is False
    assert has_words("[figure] Figure 3: the circuit") is True
    assert has_words("Replace the filter.") is True


# --- What fits a round ----------------------------------------------------------------


def test_a_round_keeps_the_sections_that_fit_its_budget_in_the_order_given():
    from domain.ask_ranking import fit_round

    sections = list_sections(index_of(build_manual(7))).sections
    cost = [min(section.est_tokens, 40) for section in sections]
    batch = [5, 2, 6, 1]

    assert fit_round(batch, sections, read_tokens=40, budget=sum(cost)) == batch
    assert fit_round(batch, sections, read_tokens=40, budget=cost[5] + cost[2]) == [5, 2]
    # The first is read whatever it costs: a round is never empty.
    assert fit_round(batch, sections, read_tokens=40, budget=1) == [5]
    assert fit_round([], sections, read_tokens=40, budget=100) == []


# --- Where the model would read next ---------------------------------------------


def test_the_sections_a_not_found_reply_asks_for_are_read_off_its_read_line():
    from domain.ask_markers import read_wanted

    assert read_wanted("\nREAD S4, S12\nNothing here.", sections=20) == [4, 12]
    assert read_wanted("READ: S 3 and S3, s7", sections=20) == [3]
    # Unknown numbers are left out, and three sections are enough.
    assert read_wanted("READ S0, S21, S2, S5, S6, S7", sections=20) == [2, 5, 6]
    # Without the word, a section named in passing asks for nothing.
    assert read_wanted("Section S4 does not say.", sections=20) == []
    assert read_wanted("READ\nS4 is elsewhere", sections=20) == []


def test_the_sections_asked_for_go_first_among_those_not_opened():
    from domain.ask_ranking import move_up

    assert move_up([5, 2, 9, 4, 7], 2, [7, 9]) == [5, 2, 7, 9, 4]
    # What was read stays read; a section out of the queue is not added.
    assert move_up([5, 2, 9, 4], 2, [5, 1, 4]) == [5, 2, 4, 9]
    assert move_up([5, 2, 9], 2, []) == [5, 2, 9]


@pytest.mark.parametrize(
    ("text", "quote", "held"),
    [
        ("Revenue grew 12 % in 2023.", "12 %", True),
        ("Revenue grew 12 % in 2023.", "2023", True),
        ("Revenue grew 12 % in 2023.", "2023.", True),
        ("Revenue grew 12 % in 2023.", "20", False),
        ("Revenue grew 12 % in 2023.", "1", False),
        ("The file is 1.5 GB.", "1", False),
        ("The file is 1.5 GB.", "5 GB", False),
        ("The file is 1.5 GB.", "1.5 GB", True),
        ("| Size | 42 |", "42", True),
        ("Covered: Yes", "yes", True),
        ("Yesterday it rained.", "yes", False),
    ],
)
def test_a_short_quote_is_held_only_where_it_stands_alone(text, quote, held):
    from domain.ask_citations import _stands_alone

    assert _stands_alone(text, quote) is held

"""Pointed evidence (#489): whatever the model wrote under a handle, the
citation shows the document's own characters, and says how they were found."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from docling_core.types.doc import DocItemLabel, DoclingDocument, Size

from domain.anchors import hash_quote
from domain.ask_citations import find_held, holds
from domain.ask_sections import list_sections
from domain.claims import read_open_claim
from domain.element_reader import resolve
from domain.evidence import (
    PassageProof,
    Pointer,
    locate_as_quoted,
    resolve_pointed,
    select_unit,
)
from domain.sentences import UNIT_MAX_CHARS, split_units
from tests.ask_helpers import _intervals, index_of

NBSP = "\u00a0"
UPKEEP = (
    "Replace the water filter every six months. Clean the fins with a soft brush. "
    "The pump was fitted in 2023 and runs 20 hours a week."
)
FRENCH = f"L\u2019appareil est \u00ab{NBSP}e\ufb03cace{NBSP}\u00bb \u00e0 95{NBSP}%. Il se r\u00e8gle sans outil."
WRAPPED = "The infor\u00admation is on the rating plate. The serial num-\nber is under it."
TWICE = "Drain the tank. Check the seal. Drain the tank. Then refill it."
COVER = "The compressor is covered for five years. Other parts are covered for two years."
CLAIMS = "A claim is sent within thirty days."
LONG = " ".join(f"Sentence {number} speaks of valve {number}." for number in range(1, 40))


def _build() -> DoclingDocument:
    document = DoclingDocument(name="manual")
    document.add_page(page_no=1, size=Size(width=600, height=800))
    document.add_heading(text="Maintenance", level=1)
    for text in (UPKEEP, FRENCH, WRAPPED, TWICE, LONG):
        document.add_text(label=DocItemLabel.TEXT, text=text)
    document.add_table(data=_intervals())
    document.add_heading(text="Warranty", level=1)
    document.add_text(label=DocItemLabel.TEXT, text=COVER)
    document.add_text(label=DocItemLabel.TEXT, text=CLAIMS)
    return document


INDEX = index_of(_build())
MAINTENANCE, WARRANTY = list_sections(INDEX).sections
ELEMENTS = {
    name: resolve(INDEX, ref)
    for name, ref in {
        "upkeep": "#/texts/1",
        "french": "#/texts/2",
        "wrapped": "#/texts/3",
        "twice": "#/texts/4",
        "long": "#/texts/5",
        "table": "#/tables/0",
        "cover": "#/texts/7",
        "claims": "#/texts/8",
    }.items()
}


def _read(handle: str) -> list:
    """The two sections as read, the one the element is in first."""
    own = MAINTENANCE if ELEMENTS[handle].ref in MAINTENANCE.refs else WARRANTY
    return [own, WARRANTY if own is MAINTENANCE else MAINTENANCE]


def _point(handle: str, quote: str = "", answer: str = "", sections=None):
    pointer = Pointer(ELEMENTS[handle], quote, answer)
    return resolve_pointed(INDEX, pointer, sections or _read(handle))


@dataclass(frozen=True)
class Case:
    handle: str
    quote: str
    anchoring: str
    # The element cited, and what is shown of it.
    cited: str
    shown: str
    answer: str = ""


CASES = [
    pytest.param(
        Case(
            "upkeep",
            "water filter every six months",
            "exact",
            "upkeep",
            "Replace the water filter every six months.",
        ),
        id="words the element holds: the sentence holding them",
    ),
    pytest.param(
        Case(
            "upkeep",
            "REPLACE the water filter every six months...",
            "exact",
            "upkeep",
            "Replace the water filter every six months.",
        ),
        id="case and an ellipsis the model added",
    ),
    pytest.param(
        Case(
            "french",
            'L\'appareil est "efficace" \u00e0 95 %',
            "exact",
            "french",
            f"L\u2019appareil est \u00ab{NBSP}e\ufb03cace{NBSP}\u00bb \u00e0 95{NBSP}%.",
        ),
        id="straight quotes for typographic ones, a ligature, non-breaking spaces",
    ),
    pytest.param(
        Case(
            "wrapped",
            "The information is on the rating plate",
            "exact",
            "wrapped",
            "The infor\u00admation is on the rating plate.",
        ),
        id="a soft hyphen the model did not copy",
    ),
    pytest.param(
        Case(
            "wrapped",
            "The serial num- ber is under it.",
            "exact",
            "wrapped",
            "The serial num-\nber is under it.",
        ),
        id="a word wrapped on two lines, quoted on one",
    ),
    pytest.param(
        Case(
            "upkeep",
            "every six months. Clean the fins",
            "exact",
            "upkeep",
            "Replace the water filter every six months. Clean the fins with a soft brush.",
        ),
        id="a quote over two sentences: both",
    ),
    pytest.param(
        Case("twice", "Drain the tank.", "exact", "twice", "Drain the tank."),
        id="a sentence the element holds twice",
    ),
    pytest.param(
        Case("table", "Water filter | 6 months", "exact", "table", "| Water filter | 6 months |"),
        id="a row of a table, with its bars",
    ),
    pytest.param(
        Case("table", "Fins 12 months", "exact", "table", "| Fins | 12 months |"),
        id="a row of a table, without them",
    ),
    pytest.param(
        Case(
            "upkeep",
            "20 hours",
            "exact",
            "upkeep",
            "The pump was fitted in 2023 and runs 20 hours a week.",
        ),
        id="a few characters, where they stand alone",
    ),
    pytest.param(
        Case(
            "claims",
            "Other parts are covered for two years",
            "relocated",
            "cover",
            "Other parts are covered for two years.",
        ),
        id="the wrong handle of the same section",
    ),
    pytest.param(
        Case("upkeep", "A claim is sent within thirty days", "relocated", "claims", CLAIMS),
        id="the wrong handle, the words in another section read",
    ),
    pytest.param(
        Case(
            "upkeep",
            "",
            "selected",
            "upkeep",
            "Clean the fins with a soft brush.",
            answer="The filter lasts. The fins are cleaned with a brush",
        ),
        id="no words: the sentence closest to the one cited",
    ),
    pytest.param(
        Case(
            "upkeep",
            "",
            "selected",
            "upkeep",
            "The pump was fitted in 2023 and runs 20 hours a week.",
            answer="The filter and the pump: 20 hours",
        ),
        id="no words: a number counts twice",
    ),
    pytest.param(
        Case("upkeep", "", "selected", "upkeep", UPKEEP, answer="Rien \u00e0 voir."),
        id="no words and nothing in common: the opening of the element",
    ),
    pytest.param(
        Case(
            "table",
            "",
            "selected",
            "table",
            "| Fins | 12 months |",
            answer="The fins are brushed every 12 months",
        ),
        id="no words, a table: the row",
    ),
    pytest.param(
        Case(
            "upkeep",
            "The filter is replaced every two years",
            "mismatch",
            "upkeep",
            "Replace the water filter every six months.",
            answer="The filter is replaced every two years",
        ),
        id="words the document does not hold",
    ),
    pytest.param(
        Case(
            "cover",
            "20",
            "mismatch",
            "cover",
            "The compressor is covered for five years.",
            answer="The compressor is covered",
        ),
        id="a few characters under the wrong handle are not looked for elsewhere",
    ),
    pytest.param(
        Case(
            "upkeep",
            "202",
            "mismatch",
            "upkeep",
            "The pump was fitted in 2023 and runs 20 hours a week.",
            answer="The pump was fitted in 202",
        ),
        id="a few characters that are a piece of a number",
    ),
]


@pytest.mark.parametrize("case", CASES)
def test_a_marker_is_resolved_to_the_document_s_own_text(case: Case):
    evidence = _point(case.handle, case.quote, case.answer)

    assert (evidence.anchoring, evidence.element.ref) == (case.anchoring, ELEMENTS[case.cited].ref)
    assert evidence.shown == case.shown
    assert evidence.shown in resolve(INDEX, evidence.element.ref).text
    assert len(evidence.shown) <= UNIT_MAX_CHARS


def test_what_is_looked_for_on_the_page_is_the_words_given_or_the_text_shown():
    exact = _point("upkeep", "water filter every six months")
    selected = _point("upkeep", answer="The fins are cleaned with a brush")
    mismatch = _point("upkeep", "It never needs a filter", "The fins are cleaned with a brush")

    assert exact.highlight == "water filter every six months"
    assert selected.highlight == selected.shown == "Clean the fins with a soft brush."
    assert mismatch.highlight == mismatch.shown == selected.shown


def test_words_the_document_does_not_hold_are_kept_aside_and_never_shown():
    evidence = _point("upkeep", "It never needs a filter", "The unit needs nothing")

    assert evidence.claimed == "It never needs a filter"
    assert evidence.claimed not in evidence.shown
    assert [_point("upkeep", "six months").claimed, _point("upkeep").claimed] == ["", ""]


def test_a_relocated_citation_says_the_section_its_passage_is_in():
    assert _point("upkeep", "A claim is sent within thirty days").section is WARRANTY
    assert _point("claims", "Other parts are covered for two years").section is WARRANTY
    assert _point("upkeep", "water filter every six months").section is MAINTENANCE


def test_words_of_a_section_that_was_not_read_are_not_found():
    evidence = _point("upkeep", "A claim is sent within thirty days", sections=[MAINTENANCE])

    assert (evidence.anchoring, evidence.element.ref) == ("mismatch", ELEMENTS["upkeep"].ref)


def test_a_quote_that_ends_in_the_next_element_cites_the_run_of_both():
    evidence = _point("cover", "covered for two years. A claim is sent within thirty days.")

    assert (evidence.anchoring, evidence.element.ref) == ("exact", "#/texts/7..#/texts/8")
    assert evidence.shown in resolve(INDEX, "#/texts/7..#/texts/8").text
    assert "A claim is sent within thirty days." in evidence.shown


def test_a_quote_over_more_sentences_than_are_shown_whole_shows_the_opening():
    quote = LONG[: LONG.index("Sentence 8")].strip()

    evidence = _point("long", quote)

    assert evidence.anchoring == "exact"
    assert LONG.startswith(evidence.shown)
    assert len(evidence.shown) <= UNIT_MAX_CHARS
    assert not evidence.shown.endswith(" ")


def test_the_proof_of_a_passage_binds_it_to_the_text_of_its_element():
    proof = _point("upkeep", "It never needs a filter").prove(on_page=True)

    assert proof == PassageProof(
        anchoring="mismatch",
        passage_hash=hash_quote(UPKEEP),
        on_page=True,
        claimed="It never needs a filter",
    )


# --- The words pointed with, in the text shown ---------------------------------------

# What the document writes where the model pointed, by the case above. Not
# listed: the model gave no words, or words the document does not hold.
POINTED = {
    "words the element holds: the sentence holding them": "water filter every six months",
    "case and an ellipsis the model added": "Replace the water filter every six months",
    "straight quotes for typographic ones, a ligature, non-breaking spaces": (
        f"L\u2019appareil est \u00ab{NBSP}e\ufb03cace{NBSP}\u00bb \u00e0 95{NBSP}%"
    ),
    "a word wrapped on two lines, quoted on one": "The serial num-\nber is under it",
    "a quote over two sentences: both": "every six months. Clean the fins",
    "a sentence the element holds twice": "Drain the tank",
    "a row of a table, with its bars": "Water filter | 6 months",
    "a row of a table, without them": "Fins | 12 months",
    "a few characters, where they stand alone": "20 hours",
    "the wrong handle of the same section": "Other parts are covered for two years",
    "the wrong handle, the words in another section read": "A claim is sent within thirty days",
}
# Held by the document, at a place that cannot be told character for
# character: the citation shows its sentence, and marks no word of it.
UNPLACED = {"a soft hyphen the model did not copy"}


@pytest.mark.parametrize("case", CASES)
def test_the_words_pointed_with_are_placed_in_the_text_shown(case: Case, request):
    name = request.node.callspec.id
    evidence = _point(case.handle, case.quote, case.answer)

    pointed = evidence.prove(on_page=True).pointed

    if case.anchoring in ("selected", "mismatch") or name in UNPLACED:
        assert pointed is None
        assert name not in POINTED
    else:
        start, end = pointed
        assert evidence.shown[start:end] == POINTED[name]


def test_the_place_pointed_at_never_holds_words_the_document_does_not():
    invented = "It never needs a filter"

    proof = _point("upkeep", invented, "The unit needs nothing").prove(on_page=True)

    assert (proof.anchoring, proof.claimed, proof.pointed) == ("mismatch", invented, None)


@pytest.mark.parametrize(
    ("text", "claimed", "held"),
    [
        ("Replace the filter.", "replace the filter", "Replace the filter"),
        ("  Replace   the\nfilter.", "Replace the filter", "Replace   the\nfilter"),
        ("| Fins | 12 months |", "Fins 12 months", "Fins | 12 months"),
        ("It runs 20 hours.", "20", "20"),
        ("Fitted in 2023.", "20", None),
        ("Costs 1.5 euros.", "1", None),
        ("Replace the filter.", "Replace the pump", None),
        ("Replace the filter.", "", None),
        # A decomposed accent: its normal form joins two characters into one.
        ("Re\u0301gler la pompe sans outil.", "R\u00e9gler la pompe", None),
    ],
)
def test_a_quote_held_is_placed_where_the_text_writes_it(text: str, claimed: str, held):
    place = find_held(text, claimed)

    assert (text[place[0] : place[1]] if place else None) == held
    # Never a place where the rule of `holds` finds nothing.
    assert place is None or holds(text, claimed)


# --- The sentence a marker backs, and the unit closest to it ------------------------


@pytest.mark.parametrize(
    ("answer", "claim"),
    [
        ("", ""),
        ("The filter lasts six months", "The filter lasts six months"),
        ("The filter lasts six months. ", "The filter lasts six months."),
        ("It lasts.\u27e61\u27e7 The fins are brushed", "The fins are brushed"),
        ("It lasts. The fins are brushed.\u27e62\u27e7 ", "The fins are brushed."),
    ],
)
def test_the_sentence_a_marker_backs_is_the_last_of_the_answer_so_far(answer: str, claim: str):
    assert read_open_claim(answer) == claim


def test_the_first_of_the_units_that_tie_is_selected_and_none_without_a_word_in_common():
    units = split_units(TWICE, "text")

    assert select_unit(units, "The tank is drained").start == 0
    assert select_unit(units, "Rien de commun") is None
    assert select_unit((), "The tank is drained") is None


# --- Ask's rule, unchanged: the words the model gave ---------------------------------


def _quote(handle: str, quote: str = "", answer: str = ""):
    return locate_as_quoted(INDEX, Pointer(ELEMENTS[handle], quote, answer), _read(handle))


def test_ask_shows_the_words_the_model_gave_and_says_whether_they_are_held():
    held = _quote("upkeep", " water filter every six months ")
    moved = _quote("upkeep", "A claim is sent within thirty days")
    bare = _quote("upkeep")
    invented = _quote("upkeep", "It never needs a filter")

    assert (held.shown, held.highlight, held.anchoring) == (
        "water filter every six months",
        "water filter every six months",
        "exact",
    )
    assert (moved.anchoring, moved.element.ref, moved.section) == (
        "relocated",
        ELEMENTS["claims"].ref,
        WARRANTY,
    )
    assert (bare.shown, bare.anchoring) == (UPKEEP, "selected")
    assert (invented.shown, invented.highlight, invented.anchoring) == (
        "It never needs a filter",
        "",
        "mismatch",
    )


def test_ask_cites_nothing_for_a_sentence_of_the_answer_given_as_a_quote():
    answer = "The unit never needs a new filter at all."

    assert _quote("upkeep", "The unit never needs a new filter at all", answer) is None
    assert _quote("upkeep", "water filter every six months", answer) is not None

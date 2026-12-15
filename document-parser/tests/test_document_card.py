"""The card of a document (#486): the pure rule that builds it."""

from __future__ import annotations

import pytest
from docling_core.types.doc import (
    BoundingBox,
    DocItemLabel,
    DoclingDocument,
    ProvenanceItem,
    Size,
)

from domain.ask_sections import list_sections
from domain.document_card import (
    CARD_BUILDER_VERSION,
    PASSAGE_MAX_CHARS,
    CardSource,
    DocumentCard,
    build_card,
)
from tests.ask_helpers import GARBLED, INTRO, build_manual, build_nested, index_of

SOURCE = CardSource(
    analysis_id="analysis-1", document_id="doc-1", applied_sequence=3, filename="manual.pdf"
)


def _card(document: DoclingDocument, source: CardSource = SOURCE) -> DocumentCard:
    index = index_of(document)
    return build_card(source, index, list_sections(index))


def _blank() -> DoclingDocument:
    document = DoclingDocument(name="blank")
    document.add_page(page_no=1, size=Size(width=600, height=800))
    return document


def test_a_card_names_its_analysis_and_the_rule_that_built_it():
    card = _card(build_manual())

    assert (card.analysis_id, card.document_id, card.applied_sequence) == (
        "analysis-1",
        "doc-1",
        3,
    )
    assert card.builder_version == CARD_BUILDER_VERSION


def test_the_passage_is_the_title_the_file_the_headings_and_the_opening():
    card = _card(build_manual(sections=2))

    assert card.title == "Heat pump manual"
    assert card.passage == (
        "Heat pump manual (manual.pdf): 1 Installation; 2 Maintenance. "
        f"{INTRO} "
        "Fix the unit on a level base. Tighten the four bolts with a torque wrench. "
        "Replace the water filter every six months. Clean the fins with a brush."
    )


def test_a_card_holds_the_size_of_the_document():
    index = index_of(build_manual())
    outline = list_sections(index)

    card = build_card(SOURCE, index, outline)

    assert card.page_count == 2
    # The text under the title, then the four sections.
    assert card.section_count == len(outline.sections) == 5
    assert card.est_tokens == outline.total_tokens > 0
    assert card.unreadable_sections == 0


def test_a_document_without_a_title_is_named_by_its_file():
    card = _card(build_nested(), CardSource("a", "d", 0, "pump.guide.pdf"))

    assert card.title == "pump.guide"
    assert card.passage.startswith(
        "pump.guide.pdf: 2 Maintenance; 2.1 Filters; 2.2 Fins; 3 Warranty. Read this before"
    )


def test_a_heading_without_text_of_its_own_is_still_on_the_card():
    document = _blank()
    document.add_heading(text="Part one", level=1)
    document.add_heading(text="Chapter A", level=2)
    document.add_text(label=DocItemLabel.TEXT, text="Body of the chapter.")

    assert _card(document).passage == "manual.pdf: Part one; Chapter A. Body of the chapter."


def test_a_heading_worded_twice_is_listed_once():
    document = _blank()
    for body in ("First.", "Second."):
        document.add_heading(text="Notes", level=1)
        document.add_text(label=DocItemLabel.TEXT, text=body)

    assert _card(document).passage == "manual.pdf: Notes. First. Second."


def test_a_document_without_headings_is_told_by_its_text():
    document = _blank()
    for top, text in ((50, "First line of the scan."), (100, "Second line of the scan.")):
        box = BoundingBox(l=50, t=top, r=550, b=top + 30)
        prov = ProvenanceItem(page_no=1, bbox=box, charspan=(0, 1))
        document.add_text(label=DocItemLabel.TEXT, text=text, prov=prov)

    card = _card(document)

    assert card.passage == "manual.pdf: First line of the scan. Second line of the scan."
    assert card.section_count == 1


def test_the_passage_of_a_long_document_stays_within_its_limit():
    document = _blank()
    document.add_title(text="Reference handbook")
    for number in range(200):
        document.add_heading(text=f"Chapter {number} of the handbook", level=1)
        document.add_text(label=DocItemLabel.TEXT, text=f"Paragraph {number}. " * 60)

    passage = _card(document).passage

    assert PASSAGE_MAX_CHARS - 30 < len(passage) <= PASSAGE_MAX_CHARS
    # Headings are kept whole, and the opening keeps its room after them.
    listed, _, opening = passage.partition(". ")
    assert listed.endswith("of the handbook")
    assert opening.startswith("Paragraph 0. Paragraph 0.")
    assert len(opening) >= 200


def test_a_very_long_file_name_cannot_push_the_passage_past_its_limit():
    card = _card(build_manual(), CardSource("a", "d", 0, "x" * 900 + ".pdf"))

    assert len(card.passage) == PASSAGE_MAX_CHARS


def test_what_cannot_be_read_is_counted_and_kept_off_the_card():
    document = _blank()
    document.add_title(text=GARBLED)
    document.add_heading(text="1 Use", level=1)
    document.add_text(label=DocItemLabel.TEXT, text=GARBLED)
    document.add_heading(text="2 Care", level=1)
    document.add_text(label=DocItemLabel.TEXT, text="Wipe with a dry cloth.")

    card = _card(document)

    assert card.title == "manual"
    assert card.passage == "manual.pdf: 1 Use; 2 Care. Wipe with a dry cloth."
    assert card.unreadable_sections == 1
    assert card.section_count == 1


def test_a_document_with_nothing_to_read_still_has_a_card():
    card = _card(_blank())

    assert card.passage == "manual.pdf"
    assert card.section_count == 0
    assert card.est_tokens == 0


def test_a_card_refuses_a_passage_past_the_limit():
    card = _card(build_manual())

    with pytest.raises(ValueError, match="at most 800"):
        DocumentCard(**{**card.__dict__, "passage": "x" * (PASSAGE_MAX_CHARS + 1)})

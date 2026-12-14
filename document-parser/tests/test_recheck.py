"""Re-checking a citation (#493): the passage it showed, looked for again
in the document as it is now."""

from __future__ import annotations

import pytest
from docling_core.types.doc import DocItemLabel, DoclingDocument, Size

from domain.anchors import hash_quote
from domain.ask_sections import list_sections
from domain.recheck import CitedPassage, Found, find_again
from tests.ask_helpers import index_of

UPKEEP = "Replace the water filter every six months. Clean the fins with a soft brush."
COVER = "The compressor is covered for five years. Other parts are covered for two years."
CLAIMS = "A claim is sent within thirty days."
QUOTE = "Replace the water filter every six months."
# The documents built here have no page: an element found again has none.
NO_PAGE = None
# What a citation of the first sentence of `UPKEEP` keeps.
CITED = CitedPassage(ref="#/texts/1", passage_hash=hash_quote(UPKEEP), quote=QUOTE)


def _build(*sections: tuple[str, tuple[str, ...]]) -> DoclingDocument:
    document = DoclingDocument(name="manual")
    document.add_page(page_no=1, size=Size(width=600, height=800))
    for title, texts in sections:
        document.add_heading(text=title, level=1)
        for text in texts:
            document.add_text(label=DocItemLabel.TEXT, text=text)
    return document


def _recheck(document: DoclingDocument, *, same_analysis: bool = True, cited=CITED) -> Found:
    index = index_of(document)
    return find_again(index, list_sections(index).sections, cited, same_analysis=same_analysis)


AS_READ = _build(("Maintenance", (UPKEEP,)), ("Warranty", (COVER, CLAIMS)))
# The same headings and elements, the texts edited in place.
EDITED_AROUND = _build(
    ("Maintenance", (f"{QUOTE} Rinse the fins with clear water.",)), ("Warranty", (COVER, CLAIMS))
)
REWORDED = _build(
    ("Maintenance", ("Replace the water filter every twelve months.",)),
    ("Warranty", (COVER, CLAIMS)),
)
# The sentence taken out of its paragraph and written under the warranty.
MOVED = _build(
    ("Maintenance", ("Clean the fins with a soft brush.",)), ("Warranty", (COVER, QUOTE, CLAIMS))
)
# Another analysis of the document: a heading more, so every ref names another element.
ANOTHER = _build(("Foreword", ("Read this first.",)), ("Maintenance", (UPKEEP,)))
ANOTHER_REWORDED = _build(("Foreword", ("Read this first.",)), ("Maintenance", (COVER,)))

CASES = [
    pytest.param(AS_READ, True, Found("unchanged"), id="the same text at the same place"),
    pytest.param(
        EDITED_AROUND,
        True,
        Found("unchanged"),
        id="the element was edited around the words shown, and still holds them",
    ),
    pytest.param(REWORDED, True, Found("changed"), id="the words were reworded"),
    pytest.param(
        MOVED, True, Found("moved", "#/texts/4", NO_PAGE), id="the words are under another element"
    ),
    pytest.param(
        ANOTHER,
        False,
        Found("moved", "#/texts/3", NO_PAGE),
        id="another analysis holds the words: said moved, with where",
    ),
    pytest.param(
        ANOTHER_REWORDED, False, Found("changed"), id="another analysis does not hold them"
    ),
]


@pytest.mark.parametrize(("document", "same_analysis", "expected"), CASES)
def test_a_passage_is_found_again_or_said_changed(document, same_analysis: bool, expected: Found):
    assert _recheck(document, same_analysis=same_analysis) == expected


def test_a_ref_of_another_analysis_is_never_taken_for_the_passage():
    # In `AS_READ` the ref of the citation holds the very text it read: in
    # an analysis that replaced the one read, that is a coincidence of names.
    assert _recheck(AS_READ, same_analysis=False) == Found("moved", "#/texts/1", NO_PAGE)


def test_the_words_are_compared_as_quotes_are():
    reflowed = _build(
        ("Maintenance", ("Replace  the water\u00a0filter every six\nmonths. Then rinse.",)),
        ("Warranty", (COVER,)),
    )

    assert _recheck(reflowed) == Found("unchanged")


def test_a_quote_that_ran_over_two_elements_is_found_as_their_run():
    split = _build(
        ("Maintenance", ("Replace the water filter", "every six months.")), ("Warranty", (COVER,))
    )
    cited = CitedPassage("#/texts/9", hash_quote(UPKEEP), QUOTE)

    assert _recheck(split, cited=cited) == Found("moved", "#/texts/1..#/texts/2", NO_PAGE)


def test_a_citation_that_shows_no_words_cannot_be_found_again():
    nothing = CitedPassage("#/texts/9", hash_quote(UPKEEP), "  ")

    assert _recheck(AS_READ, cited=nothing) == Found("changed")

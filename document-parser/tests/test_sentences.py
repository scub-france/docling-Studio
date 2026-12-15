"""The units of an element (#489): sentences and table rows, each a piece of
the element's own text."""

from __future__ import annotations

import pytest

from domain.sentences import UNIT_MAX_CHARS, TextUnit, join_units, split_units

NBSP = "\u00a0"

SENTENCES = [
    pytest.param(
        "Replace the filter every six months. Clean the fins with a brush.",
        ["Replace the filter every six months.", "Clean the fins with a brush."],
        id="two sentences",
    ),
    pytest.param(
        "Is it covered? Yes! Five years\u2026 And two for the rest.",
        ["Is it covered?", "Yes!", "Five years\u2026", "And two for the rest."],
        id="question, exclamation, ellipsis",
    ),
    pytest.param(
        "The unit draws 3.5 kW at 7.2 A. It costs 1,200.50 EUR.",
        ["The unit draws 3.5 kW at 7.2 A.", "It costs 1,200.50 EUR."],
        id="decimal numbers and an initial",
    ),
    pytest.param(
        "Use an approved filter, e.g. the F-200, cf. Dr. Martin et al. for more. Then rinse.",
        ["Use an approved filter, e.g. the F-200, cf. Dr. Martin et al. for more.", "Then rinse."],
        id="abbreviations",
    ),
    pytest.param(
        "See p. 12 and art. 3 of No. 5. No. It is not covered.",
        ["See p. 12 and art. 3 of No. 5.", "No.", "It is not covered."],
        id="an abbreviation only before its number",
    ),
    pytest.param(
        "Signed by J. Smith and M. Dupont. Dated 2024.",
        ["Signed by J. Smith and M. Dupont.", "Dated 2024."],
        id="initials",
    ),
    pytest.param(
        f"Il a dit{NBSP}: \u00ab{NBSP}Oui.{NBSP}\u00bb Ensuite il est parti. \u00ab Non ! \u00bb dit-elle.",
        [
            f"Il a dit{NBSP}: \u00ab{NBSP}Oui.{NBSP}\u00bb",
            "Ensuite il est parti.",
            "\u00ab Non ! \u00bb dit-elle.",
        ],
        id="French guillemets and non-breaking spaces",
    ),
    pytest.param(
        'He wrote "Stop." Then he left. "Come back" she said. \u201cNever.\u201d She meant it.',
        [
            'He wrote "Stop."',
            "Then he left.",
            '"Come back" she said.',
            "\u201cNever.\u201d",
            "She meant it.",
        ],
        id="straight and typographic quotes",
    ),
    pytest.param(
        "The notice is sixty days.2 It runs from the 1st. the rest is unchanged.",
        ["The notice is sixty days.2 It runs from the 1st. the rest is unchanged."],
        id="no space, or a lower-case letter: no end",
    ),
    pytest.param(
        "First line\nSecond line.\n\n  Third line  ",
        ["First line", "Second line.", "Third line"],
        id="line breaks",
    ),
    pytest.param(
        "The infor-\nmation is on the plate. A well-\nKnown rule.",
        ["The infor-\nmation is on the plate.", "A well-", "Known rule."],
        id="a hyphenated word wrapped on two lines",
    ),
    pytest.param(
        "The e\ufb03cient \ufb01lter is \ufb02at. It lasts.",
        ["The e\ufb03cient \ufb01lter is \ufb02at.", "It lasts."],
        id="ligatures are kept as written",
    ),
    pytest.param("   ", [], id="nothing but spaces"),
    pytest.param("", [], id="nothing"),
]


@pytest.mark.parametrize(("text", "expected"), SENTENCES)
def test_a_text_is_cut_into_its_sentences(text: str, expected: list[str]):
    assert [unit.text for unit in split_units(text, "text")] == expected


TABLE = "| Task | Interval |\n| --- | --- |\n| Water filter | 6 months. Then yearly |\n| Fins | 12 months |"


def test_a_table_is_cut_into_its_rows_without_the_ruler():
    assert [unit.text for unit in split_units(TABLE, "table")] == [
        "| Task | Interval |",
        "| Water filter | 6 months. Then yearly |",
        "| Fins | 12 months |",
    ]


def test_a_table_of_contents_is_cut_by_row_too():
    assert len(split_units(TABLE, "document_index")) == 3


@pytest.mark.parametrize(
    ("text", "label"), [(case.values[0], "text") for case in SENTENCES] + [(TABLE, "table")]
)
def test_every_unit_is_a_piece_of_the_text_at_its_offsets(text: str, label: str):
    units = split_units(text, label)

    assert all(text[unit.start : unit.end] == unit.text for unit in units)
    assert all(unit.text and unit.text == unit.text.strip() for unit in units)
    assert [unit.start for unit in units] == sorted(unit.start for unit in units)


def test_a_unit_longer_than_what_a_citation_shows_is_cut_at_a_word():
    text = " ".join(["compressor"] * 100) + ". Short one."

    units = split_units(text, "text")

    assert all(len(unit.text) <= UNIT_MAX_CHARS for unit in units)
    assert all(unit.text.split()[-1] in ("compressor", "compressor.", "one.") for unit in units)
    assert " ".join(unit.text for unit in units) == text


def test_a_word_longer_than_a_unit_is_cut_where_the_unit_ends():
    units = split_units("x" * (UNIT_MAX_CHARS + 10), "text")

    assert [len(unit.text) for unit in units] == [UNIT_MAX_CHARS, 10]


def test_consecutive_units_are_joined_with_what_is_between_them():
    text = "One.  Two.\nThree."
    units = split_units(text, "text")

    assert join_units(text, units[:2]) == TextUnit("One.  Two.", 0)
    assert join_units(text, units[1:]) == TextUnit("Two.\nThree.", 6)

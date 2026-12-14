"""The figures check (#490): every number a sentence states is looked for in
what it cites. In English and in French, by value, and never louder than
it is sure."""

from __future__ import annotations

import pytest

from domain.figures import check_figures, extract_figures, read_values
from domain.number_words import read_spelled

NBSP, NNBSP = "\u00a0", "\u202f"


def _check(sentence: str, *cited: str, nearby: tuple[str, ...] = ()) -> tuple[str, tuple]:
    verdict = check_figures(sentence, cited, nearby)
    return verdict.status, verdict.missing


# --- The same figure, written two ways ----------------------------------------------

SAME = [
    pytest.param("The notice is 60 days.", "a notice of 60 days", id="a whole number"),
    pytest.param("It costs 1,200 euros.", "Prix : 1200 EUR", id="a comma between thousands"),
    pytest.param("Il co\u00fbte 1 200 euros.", "a price of 1,200", id="a space between thousands"),
    pytest.param(
        f"Il co\u00fbte 1{NBSP}200{NBSP}\u20ac.", "1.200 EUR", id="a non-breaking space, a dot"
    ),
    pytest.param(f"12{NNBSP}300{NNBSP}000 units.", "12,300,000 units", id="millions"),
    pytest.param("It weighs 1'200 kg.", "1200 kilos", id="an apostrophe between thousands"),
    pytest.param("The rate is 3.5 %.", "un taux de 3,5 %", id="a decimal point for a comma"),
    pytest.param("Le taux est de 3,50 %.", "a rate of 3.5 percent", id="a trailing zero"),
    pytest.param("It costs 1,200.50.", "1 200,50 \u20ac", id="thousands and decimals, both ways"),
    pytest.param(
        "Il co\u00fbte 1.200,50.", "$1,200.50", id="thousands and decimals, the other way"
    ),
    pytest.param("A fee of $30.", "30 dollars", id="a currency sign before"),
    pytest.param("30\u20ac de frais.", "EUR 30", id="a currency sign after"),
    pytest.param("It draws 5kW.", "5 kW", id="a unit stuck to the number"),
    pytest.param("At 10h30.", "open from 10:30", id="an hour"),
    pytest.param("Between 10-15 %.", "from 10 to 15 percent", id="a range"),
    pytest.param("De 10 \u00e0 15 jours.", "10\u201315 jours", id="a range with a dash"),
    pytest.param(
        "Signed on 12/05/2024.", "le 12 mai 2024", id="a date in digits, the month in words"
    ),
    pytest.param(
        "Sign\u00e9 le 12.05.2024.", "2024-05-12", id="a date with full stops, an ISO date"
    ),
    pytest.param("On 3 March 2023.", "03/03/2023", id="a day with a leading zero"),
    pytest.param("A budget of 2 million.", "2,000,000 euros", id="a magnitude in words"),
    pytest.param("Un budget de 3 milliards.", "3 000 000 000 \u20ac", id="milliards"),
    pytest.param("About 5k users.", "5,000 users", id="k for thousand"),
    pytest.param("It is 007.", "agent 7", id="leading zeros"),
    pytest.param("The 3rd clause applies.", "the third clause", id="an ordinal in words"),
    pytest.param("Le 1er paiement.", "le premier paiement", id="an ordinal, in French"),
    pytest.param("-5 degrees.", "5 degrees below", id="a sign"),
]


@pytest.mark.parametrize(("sentence", "passage"), SAME)
def test_a_figure_is_found_whatever_way_it_is_written(sentence: str, passage: str):
    assert _check(sentence, passage) == ("match", ())


SPELLED = [
    pytest.param("The notice is 60 days.", "a notice of sixty days", id="tens"),
    pytest.param("Covered 5 years.", "covered for five years", id="a unit"),
    pytest.param("Within 25 days.", "within twenty-five days", id="tens and unit"),
    pytest.param("It holds 105 pages.", "one hundred and five pages", id="a hundred and"),
    pytest.param("2,300 parts.", "two thousand three hundred parts", id="thousands"),
    pytest.param(
        "Le pr\u00e9avis est de 90 jours.", "quatre-vingt-dix jours", id="quatre-vingt-dix"
    ),
    pytest.param("80 jours.", "quatre-vingts jours", id="quatre-vingts"),
    pytest.param("71 jours.", "soixante et onze jours", id="soixante et onze"),
    pytest.param("250 euros.", "deux cent cinquante euros", id="deux cent cinquante"),
    pytest.param("1 000 euros.", "mille euros", id="mille"),
    pytest.param("21 jours.", "vingt et un jours", id="vingt et un"),
    pytest.param("12 months.", "renewed every twelve months", id="a teen"),
]


@pytest.mark.parametrize(("sentence", "passage"), SPELLED)
def test_a_figure_the_passage_writes_in_words_is_found(sentence: str, passage: str):
    assert _check(sentence, passage) == ("match", ())


# --- A figure the passage does not hold ---------------------------------------------

WRONG = [
    pytest.param("The notice is 30 days.", "a notice of 60 days", ("30",), id="30 for 60"),
    pytest.param(
        "Le pr\u00e9avis est de 30 jours.",
        "un pr\u00e9avis de soixante jours",
        ("30",),
        id="30 pour soixante",
    ),
    pytest.param("It is 30.", "in 2030, 1.30 and 300", ("30",), id="a piece of a longer number"),
    pytest.param("It costs 1,200.", "it costs 1,300", ("1,200",), id="another amount"),
    pytest.param("A rate of 3.5 %.", "a rate of 35 %", ("3.5",), id="a decimal point that moved"),
    pytest.param("60 days and 5 years.", "sixty days, two years", ("5",), id="one of two"),
    pytest.param("In 2023.", "in 2024", ("2023",), id="a year"),
    pytest.param("2 million.", "2 thousand", ("2",), id="another magnitude"),
    pytest.param("It is 7 years.", "5 years then 2 years", ("7",), id="a sum nobody announced"),
    pytest.param("The 2 documents agree.", "they agree", ("2",), id="a count of the model's own"),
]


@pytest.mark.parametrize(("sentence", "passage", "missing"), WRONG)
def test_a_figure_the_passage_does_not_hold_is_a_mismatch(sentence, passage, missing):
    assert _check(sentence, passage) == ("mismatch", missing)


# --- What is not a figure to check --------------------------------------------------

NOT_STATED = [
    pytest.param("Frost damage is excluded.", id="no number"),
    pytest.param("The notice is sixty days.", id="a number in words"),
    pytest.param("Une notice de soixante jours.", id="un nombre en lettres"),
    pytest.param("D2 says so, as E7 and the F-200 do.", id="labels and names"),
    pytest.param("See page 4.", id="a page"),
    pytest.param("See pages 4 and 5, or 7-9.", id="pages, one after the other"),
    pytest.param("Voir la section 3 et l'article 12.", id="une section, un article"),
    pytest.param("As \u00a7 4 and n\u00b0 7 say.", id="a paragraph sign, a number sign"),
    pytest.param("Clause 4.2.1 applies, in version 1.2.3.", id="a numbering in several parts"),
    pytest.param("1. Frost is excluded.", id="the marker of a list item"),
    pytest.param("(2) Frost is excluded.", id="a marker in brackets"),
    pytest.param("Table 3 and figure 2 show it, at step 5.", id="a table, a figure, a step"),
]


@pytest.mark.parametrize("sentence", NOT_STATED)
def test_what_names_a_place_or_a_thing_is_not_checked(sentence: str):
    assert extract_figures(sentence) == ()
    assert _check(sentence, "nothing of the kind") == ("none", ())


def test_a_list_marker_does_not_hide_the_figure_of_its_item():
    assert _check("1. The notice is 30 days.", "sixty days") == ("mismatch", ("30",))
    assert _check("2) Page 3 says 60 days.", "sixty days") == ("match", ())


# --- A figure that may still be right -----------------------------------------------


def test_a_figure_held_by_what_the_sentences_around_cite_is_left_unchecked():
    status = _check("Covered 5 years.", "Other parts: two years.", nearby=("five years",))

    assert status == ("unchecked", ("5",))
    assert _check("Covered 5 years.", "Other parts: two years.") == ("mismatch", ("5",))


@pytest.mark.parametrize(
    ("sentence", "passage"),
    [
        ("About 59 units.", "58.7 units"),
        ("Pr\u00e8s de 3,1 %.", "3,14 %"),
        ("Roughly 1235 euros.", "1,234.56 euros"),
    ],
)
def test_a_figure_of_the_passage_rounded_is_left_unchecked(sentence: str, passage: str):
    assert _check(sentence, passage)[0] == "unchecked"


def test_rounding_excuses_the_rounded_value_and_no_other():
    assert _check("About 58 units.", "58.7 units") == ("mismatch", ("58",))
    assert _check("About 60 units.", "58.7 units") == ("mismatch", ("60",))


@pytest.mark.parametrize(
    "sentence",
    ["A total of 7 years.", "7 ans au total.", "A difference of 3 years.", "Soit 7 ans."],
)
def test_a_total_or_a_difference_the_sentence_announces_is_left_unchecked(sentence: str):
    assert _check(sentence, "5 years for the compressor, 2 years for the rest")[0] == "unchecked"


def test_an_announced_total_that_no_two_figures_give_is_a_mismatch():
    assert _check("A total of 9 years.", "5 years, 2 years") == ("mismatch", ("9",))


def test_one_wrong_figure_makes_a_mismatch_and_only_it_is_listed():
    verdict = _check("About 59 of the 40 units.", "58.7 of 45 units")

    assert verdict == ("mismatch", ("40",))


# --- Ambiguous numbers --------------------------------------------------------------


def test_a_number_that_reads_two_ways_is_found_under_either():
    # "1,200": twelve hundred in English, one and two tenths in French.
    assert _check("It is 1,200.", "1200")[0] == "match"
    assert _check("Il vaut 1,200.", "1.2")[0] == "match"
    # "24 300": one number, or two side by side.
    assert _check("24 300 units.", "24300 units")[0] == "match"
    assert _check("Page count: 24 300 units.", "24 pages and 300 units")[0] == "match"


def test_a_passage_holds_every_value_it_can_be_read_to_hold():
    values = read_values(["1,200 units on 12.05.2024, clause 4.2.1, the F-200, sixty-five"])

    assert {"1200", "1.2", "12", "5", "2024", "4", "2", "1", "200", "65", "60"} <= values


def test_the_same_number_in_another_role_reads_as_a_match():
    """A limit, stated: only values are compared."""
    assert _check("A rate of 30 %.", "within 30 days")[0] == "match"


def test_a_figure_missing_twice_is_listed_once():
    assert _check("30 days, then 30 days more.", "sixty") == ("mismatch", ("30",))


def test_a_sentence_that_cites_nothing_readable_is_checked_against_nothing():
    assert _check("The notice is 30 days.") == ("mismatch", ("30",))


# --- Numbers in words ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "held"),
    [
        ("sixty", {"60"}),
        ("twenty-five", {"20", "5", "25"}),
        ("one hundred and five", {"1", "100", "5", "105"}),
        ("three thousand two hundred", {"3200"}),
        ("quatre-vingt-dix-sept", {"97"}),
        ("soixante-dix", {"70"}),
        ("deux mille vingt-quatre", {"2024"}),
        ("cinq cents", {"500"}),
        ("a hundred", {"100"}),
        ("le douze mai", {"12", "5"}),
        ("the second of March", {"2", "3"}),
    ],
)
def test_the_words_of_a_number_spell_its_value(text: str, held: set[str]):
    assert held <= read_spelled(text)


@pytest.mark.parametrize(
    ("sentence", "passage"),
    [
        pytest.param(
            "The tenant may terminate with 5 days notice.",
            "The tenant may terminate with 60 days notice.",
            id="may, a verb",
        ),
        pytest.param("Allow 1 week.", "Allow one more week than the 60 days.", id="one, a word"),
        pytest.param("Wait 2 minutes.", "Wait a second time for 60 minutes.", id="second, alone"),
        pytest.param(
            "Le d\u00e9lai est de 1 mois.", "Un d\u00e9lai de 3 semaines.", id="un, article"
        ),
        pytest.param("1 jour.", "Une semaine de 60 jours.", id="une, article"),
        pytest.param("Il marche 3 jours.", "Il marche au pas de mars.", id="mars, alone"),
        pytest.param("Un appareil de 9 ans.", "Un appareil neuf de 2 ans.", id="neuf, new"),
    ],
)
def test_a_word_that_may_not_be_a_number_never_makes_a_figure_match(sentence, passage):
    """At most a doubt: what it could be is not what it surely is."""
    assert _check(sentence, passage)[0] == "unchecked"


@pytest.mark.parametrize(
    ("sentence", "passage"),
    [
        pytest.param("Signed on 05/12/2024.", "signed on 12 May 2024", id="May next to a day"),
        pytest.param("Le 03/03/2023.", "le 3 mars 2023", id="mars next to a day"),
        pytest.param("In 2024-05.", "in May 2024", id="May next to a year"),
        pytest.param("On 2/3.", "the second of March", id="second next to a month"),
        pytest.param("21 jours.", "vingt et un jours", id="un in a run"),
        pytest.param("101 pages.", "one hundred and one pages", id="one in a run"),
    ],
)
def test_a_word_that_may_not_be_a_number_is_one_where_it_plainly_is(sentence, passage):
    assert _check(sentence, passage) == ("match", ())


@pytest.mark.parametrize(
    "text",
    [
        "The tenant may terminate.",
        "One of them said so, the second did not.",
        "Un locataire et une locataire.",
        "En mars, un appareil neuf.",
    ],
)
def test_words_that_may_not_be_numbers_alone_spell_none(text: str):
    assert read_spelled(text) == set()


def test_words_that_are_not_numbers_spell_none():
    assert read_spelled("The compressor is covered and the filter is not.") == set()

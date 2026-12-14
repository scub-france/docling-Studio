"""Ask (#462): reading the model's reply as it streams — the verdict on its
first line, and the citation markers in its text."""

from __future__ import annotations

import pytest

from domain.ask_markers import (
    MARK_CLOSE,
    MARK_OPEN,
    MAX_MARKER_CHARS,
    MAX_VERDICT_HOLD,
    Marker,
    MarkerParser,
    VerdictGate,
    find_handle_lines,
    format_handle_line,
    format_mark,
    remove_marks,
    strip_mark_characters,
)


def _gate(*pieces: str) -> tuple[bool | None, str]:
    """The verdict and the text let through, the reply fed piece by piece."""
    gate = VerdictGate()
    text = "".join(gate.feed(piece) for piece in pieces) + gate.close()
    return gate.found, text


def _parse(*pieces: str) -> list[str | Marker]:
    parser = MarkerParser()
    out: list[str | Marker] = []
    for piece in pieces:
        out.extend(parser.feed(piece))
    out.extend(parser.close())
    merged: list[str | Marker] = []
    for item in out:
        if isinstance(item, str) and merged and isinstance(merged[-1], str):
            merged[-1] += item
        else:
            merged.append(item)
    return merged


def _by_characters(text: str) -> list[str]:
    return list(text)


# --- The verdict ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("reply", "found", "text"),
    [
        ("FOUND\nFive years.", True, "Five years."),
        ("NOT FOUND\nNothing on this.", False, "Nothing on this."),
        ("NOT_FOUND: nothing on this.", False, "nothing on this."),
        ("**FOUND**\n\nFive years.", True, "Five years."),
        ("found. Five years.", True, "Five years."),
        ("  \nNot found.\nThe sections do not say.", False, "The sections do not say."),
        ("FOUND", True, ""),
        ("NOT FOUND", False, ""),
    ],
    ids=[
        "found",
        "not found",
        "underscore",
        "bold",
        "lower case",
        "blank first",
        "bare",
        "bare no",
    ],
)
def test_the_first_line_is_the_verdict_and_does_not_reach_the_reader(reply, found, text):
    assert _gate(reply) == (found, text)
    assert _gate(*_by_characters(reply)) == (found, text)


@pytest.mark.parametrize(
    "reply",
    [
        "The compressor is covered for five years.",
        "Foundations are poured first.",
        "Nothing is said about it.",
        "No.",
        "",
    ],
    ids=["an answer", "a word starting like the verdict", "nothing", "short", "empty"],
)
def test_a_reply_without_verdict_is_an_answer_kept_whole(reply):
    assert _gate(reply) == (True, reply)
    assert _gate(*_by_characters(reply)) == (True, reply)


def test_nothing_goes_out_while_the_verdict_is_being_read():
    gate = VerdictGate()

    assert [gate.feed(piece) for piece in ("NOT", " FO")] == ["", ""]
    assert gate.found is None
    assert gate.feed("UND\nSorry.") == "Sorry."
    assert gate.found is False
    assert gate.feed(" More.") == " More."


def test_found_waits_for_one_more_character_before_it_is_a_verdict():
    gate = VerdictGate()

    assert gate.feed("FOUND") == ""
    assert gate.found is None
    assert gate.feed("\nYes.") == "Yes."
    assert gate.found is True


# --- The markers ----------------------------------------------------------------


def test_a_marker_is_taken_out_of_the_text_with_its_handle_and_its_words():
    reply = 'It is covered five years [E7: "covered for five years"]. Then two.'

    assert _parse(reply) == [
        "It is covered five years ",
        Marker(7, "covered for five years"),
        ". Then two.",
    ]


def test_a_marker_reads_the_same_however_the_stream_is_cut():
    reply = 'A [E1: "one two"] and B [E12: "4.21 [3.54, 4.86]"].'
    expected = ["A ", Marker(1, "one two"), " and B ", Marker(12, "4.21 [3.54, 4.86]"), "."]

    assert _parse(reply) == expected
    assert _parse(*_by_characters(reply)) == expected
    assert _parse(reply[:9], reply[9:30], reply[30:]) == expected


@pytest.mark.parametrize(
    ("written", "marker"),
    [
        ('[E3: "exact words"]', Marker(3, "exact words")),
        ("[E3: “exact words”]", Marker(3, "exact words")),
        ("[E3: «exact words»]", Marker(3, "exact words")),
        ('[E3 "exact words"]', Marker(3, "exact words")),
        ('[e3, "exact words"]', Marker(3, "exact words")),
        ('[ E3 : "exact words" ]', Marker(3, "exact words")),
        ("[E3: exact words]", Marker(3, "exact words")),
        ('[E3: "he said "no" twice"]', Marker(3, 'he said "no" twice')),
        ("[E3]", Marker(3, "")),
    ],
    ids=[
        "as asked",
        "curly quotes",
        "guillemets",
        "no colon",
        "comma, lower case",
        "spaced",
        "no quote marks",
        "quotes inside",
        "bare handle",
    ],
)
def test_the_forms_a_small_model_writes_are_all_read(written, marker):
    assert _parse(f"x {written} y") == ["x ", marker, " y"]
    assert _parse(*_by_characters(f"x {written} y")) == ["x ", marker, " y"]


def test_several_handles_in_one_bracket_are_several_markers():
    assert _parse("x [E1, E4] y") == ["x ", Marker(1, ""), Marker(4, ""), " y"]


@pytest.mark.parametrize(
    "text",
    [
        "the interval [3.54, 4.86] holds",
        "see [1] and [Example]",
        "an [E] alone, an [Edge], a [ and a ]",
        "ends on a bracket [",
        "ends on a handle [E",
    ],
)
def test_brackets_that_are_not_markers_stay_text(text):
    assert _parse(text) == [text]
    assert _parse(*_by_characters(text)) == [text]


def test_text_is_not_held_back_once_a_bracket_proved_not_to_be_a_marker():
    parser = MarkerParser()

    assert parser.feed("see [") == ["see "]
    assert parser.feed("3.54") == ["[3.54"]
    assert parser.feed(", 4.86] ok") == [", 4.86] ok"]


def test_a_marker_still_open_is_held_until_it_closes():
    parser = MarkerParser()

    assert parser.feed('yes [E2: "five') == ["yes "]
    assert parser.feed(" years") == []
    assert parser.feed('"] end') == [Marker(2, "five years"), " end"]


def test_a_marker_never_closed_is_read_leniently_at_the_end():
    # The closing quote is missing: what follows the handle up to the bracket.
    assert _parse('yes [E2: "five years]') == ["yes ", Marker(2, "five years")]
    # Nothing closes it at all: it was text.
    assert _parse('yes [E2: "five years') == ['yes [E2: "five years']


@pytest.mark.parametrize(
    "tail", ['[E2: "five years', "[E2", "[E2: five", '[ e12 , "words [3.5'], ids=str
)
def test_a_marker_the_stream_ends_inside_is_dropped_where_asked_and_counted(tail):
    parser = MarkerParser(drop_unclosed=True)

    out = [*parser.feed(f"yes {tail}"), *parser.close()]

    assert (out, parser.unclosed) == (["yes "], 1)
    # Ask's own parser still shows it as text.
    assert _parse(f"yes {tail}") == [f"yes {tail}"]


def test_only_a_handle_left_open_is_dropped_at_the_end():
    parser = MarkerParser(drop_unclosed=True)

    out = [*parser.feed("a [note] then [E2 is cited] and [x"), *parser.close()]

    assert ("".join(out), parser.unclosed) == ("a [note] then [E2 is cited] and [x", 0)


def test_a_marker_far_too_long_stops_holding_the_stream():
    parser = MarkerParser()
    runaway = "[E2: " + "x" * (MAX_MARKER_CHARS + 10)

    assert "".join(parser.feed(runaway)) == runaway


# --- Handles in a prompt ---------------------------------------------------------


def test_an_element_is_given_under_its_handle_and_found_again():
    prompt = "\n".join(
        [
            "Section: 2 Maintenance",
            format_handle_line(1, "Replace the filter.\nSecond line of it."),
            "## A heading without handle",
            format_handle_line(2, "| a | b |"),
        ]
    )

    assert find_handle_lines(prompt) == [(1, "Replace the filter."), (2, "| a | b |")]
    assert find_handle_lines("no excerpt here") == []


# --- The verdict, hardened ---------------------------------------------------------


@pytest.mark.parametrize(
    ("reply", "text"),
    [
        ("FOUND\n**Important**: five years.", "**Important**: five years."),
        ("FOUND\n* one\n* two", "* one\n* two"),
        ("FOUND\n\n`code` first", "`code` first"),
        ("**FOUND**\n**Important**", "**Important**"),
        ("**FOUND:** Five years.", "Five years."),
        ("FOUND: *Five* years.", "*Five* years."),
    ],
    ids=["bold", "bullet", "code", "dressed then bold", "colon inside bold", "colon then italics"],
)
def test_markdown_that_opens_the_answer_is_the_answer_s(reply, text):
    assert _gate(reply) == (True, text)
    assert _gate(*_by_characters(reply)) == (True, text)


@pytest.mark.parametrize(
    "reply",
    [
        "Found in section 3, the compressor is covered for five years.",
        "FOUND five years in the warranty section.",
        "Found it: five years.",
    ],
)
def test_found_is_a_verdict_only_when_its_line_ends_after_it(reply):
    assert _gate(reply) == (True, reply)
    assert _gate(*_by_characters(reply)) == (True, reply)


@pytest.mark.parametrize(
    ("reply", "text"),
    [
        ("Verdict: NOT FOUND\nThe sections do not say.", "The sections do not say."),
        ("Answer: **NOT_FOUND**.\n\nNothing on this.", "Nothing on this."),
        ("Verdict: NOT FOUND", ""),
        (
            "The answer is NOT FOUND in the sections read.",
            "The answer is NOT FOUND in the sections read.",
        ),
    ],
    ids=["label", "dressed label", "label alone", "a sentence"],
)
def test_not_found_anywhere_on_the_first_line_is_not_found(reply, text):
    assert _gate(reply) == (False, text)
    assert _gate(*_by_characters(reply)) == (False, text)


def test_not_found_in_lower_case_inside_a_sentence_is_an_answer():
    reply = "The interval is not found in section 2, but section 3 gives six months."

    assert _gate(reply) == (True, reply)


def test_not_found_on_a_later_line_is_text():
    reply = "Five years.\nFor the fins: NOT FOUND."

    assert _gate(reply) == (True, reply)


@pytest.mark.parametrize("filler", ["\n", " ", "*", "#", "> "], ids=repr)
def test_a_reply_of_nothing_but_dressing_does_not_hold_the_turn_for_ever(filler):
    gate = VerdictGate()
    fed = ""
    while gate.found is None:
        assert gate.feed(filler) in ("", fed + filler)
        fed += filler
        assert len(fed) <= MAX_VERDICT_HOLD + len(filler)

    # Given up on: an answer, handed on as it came.
    assert gate.found is True
    assert MAX_VERDICT_HOLD <= len(fed) < MAX_VERDICT_HOLD + len(filler)
    assert gate.feed("more") == "more"


def test_a_first_line_without_end_is_handed_on_once_enough_of_it_is_held():
    gate = VerdictGate()
    words = "The compressor is covered for five years and the other parts for two years, "

    assert gate.feed(words[:40]) == ""
    assert gate.feed(words[40:]) == words
    assert gate.found is True


# --- The markers, hardened ----------------------------------------------------------


def test_handles_joined_by_and_are_several_markers_read_as_the_bracket_closes():
    parser = MarkerParser()

    assert parser.feed("See [E7 and E9] for") == ["See ", Marker(7, ""), Marker(9, ""), " for"]
    assert _parse(*_by_characters("See [E7 and E9] for more")) == [
        "See ",
        Marker(7, ""),
        Marker(9, ""),
        " for more",
    ]


def test_a_full_stop_between_the_closing_quote_and_the_bracket_is_not_part_of_the_words():
    parser = MarkerParser()

    assert parser.feed('It is [E7: "the value".] Then') == [
        "It is ",
        Marker(7, "the value"),
        " Then",
    ]
    assert _parse(*_by_characters('[E7: "the value".]')) == [Marker(7, "the value")]


@pytest.mark.parametrize(
    "text",
    [
        "The [e2e tests] run nightly",
        "See [E7 is cited] for more",
        "An [E7 or E9] choice",
        "The [E2E] suite",
    ],
)
def test_a_bracket_that_closes_without_being_a_marker_is_text_at_once(text):
    parser = MarkerParser()

    # Nothing is held once the bracket has closed: no waiting for 700 characters.
    assert parser.feed(text) == [text]
    assert _parse(*_by_characters(text)) == [text]


def test_a_handle_followed_by_a_letter_is_a_word_before_its_bracket_closes():
    parser = MarkerParser()

    assert parser.feed("The [e2") == ["The "]
    assert parser.feed("e tes") == ["[e2e tes"]


@pytest.mark.parametrize(
    "written",
    [
        "[E3: 'exact words']",
        "[E3: \u2018exact words\u2019]",
        "[E3: \u201aexact words\u2018]",
        "[E3: \u201eexact words\u201c]",
        "[E3: \u2039exact words\u203a]",
        "[E3 'exact words'.]",
    ],
    ids=["straight single", "curly single", "low single", "low double", "angle single", "stop"],
)
def test_every_kind_of_quote_mark_is_read(written):
    assert _parse(f"x {written} y") == ["x ", Marker(3, "exact words"), " y"]
    assert _parse(*_by_characters(f"x {written} y")) == ["x ", Marker(3, "exact words"), " y"]


def test_an_apostrophe_inside_single_quotes_does_not_end_the_words():
    assert _parse("[E3: 'l'appareil est sous tension']") == [
        Marker(3, "l'appareil est sous tension")
    ]


# --- The marks ----------------------------------------------------------------------


def test_a_mark_is_written_in_brackets_no_model_is_left_to_write():
    assert format_mark(3) == f"{MARK_OPEN}3{MARK_CLOSE}"
    assert (MARK_OPEN, MARK_CLOSE) == ("\u27e6", "\u27e7")
    forged = f"As said {format_mark(3)} and [3], {MARK_OPEN}9{MARK_CLOSE}."

    assert strip_mark_characters(forged) == "As said 3 and [3], 9."


def test_an_answer_goes_back_to_a_model_without_its_marks():
    answer = f"Every six months {format_mark(1)}. Five years{format_mark(12)}, they say."

    assert remove_marks(answer) == "Every six months. Five years, they say."
    assert remove_marks("No mark [1] here.") == "No mark [1] here."

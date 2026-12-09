"""Ask (#462): reading the model's reply as it streams — the verdict on its
first line, and the citation markers in its text."""

from __future__ import annotations

import pytest

from domain.ask_markers import (
    MAX_MARKER_CHARS,
    Marker,
    MarkerParser,
    VerdictGate,
    find_handle_lines,
    format_handle_line,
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

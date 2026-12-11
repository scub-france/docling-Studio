"""Telling words from a text layer that cannot be read (#462).

Some PDFs carry a text layer whose characters are not the ones printed: a
font without a character map gives every letter shifted ("s'il est utilisé"
comes out as "V·LO HVW XWLOLVp"). Docling hands that over as text. A ranker
scores it like any passage and a model is asked to answer from it, so it is
told apart here and left out.

The sign is the share of vowels among the letters. Written language sits
around 0.40 to 0.45 in the Latin alphabet; a shifted layer around 0.14 to
0.28. On a few dozen letters the two overlap: a clean English table
("Task Interval Water filter 6 months Fins 12 months") measures 0.28, a
short German sentence 0.24. So a second sign must agree before text is left
out: words without any vowel, which a language hardly has ("months" and
"schützt" have one) and a shifted layer is full of ("HVW", "VRXV").
Dropping words a reader can read is worse than letting through a few that
nobody can.

Only Latin letters are counted: another script is not judged at all.

Pure.
"""

from __future__ import annotations

import unicodedata

# Below this many letters a text is too short to judge: an abbreviation, a
# unit or a reference has few vowels and is words all the same.
MIN_LETTERS = 30
# Under this share of vowels among its letters, a text may not be words...
MIN_VOWEL_SHARE = 0.30
# ...and is not when this share of its words has no vowel at all. Words of
# three letters or more: "kW" and "mm" are units in any clean table.
MIN_VOWELLESS_WORD_SHARE = 0.10
_WORD_LETTERS = 3

_VOWELS = frozenset("aeiouy")
# Vowels that do not decompose to a base letter and an accent.
_VOWEL_LIGATURES = frozenset("œæø")


def _fold(char: str) -> str:
    """The plain Latin letter `char` stands for, accents dropped ("é" is an
    "e"); empty for anything else."""
    if not char.isalpha():
        return ""
    folded = char.casefold()
    if folded in _VOWEL_LIGATURES:
        return "e"
    base = unicodedata.normalize("NFD", folded)[0]
    return base if "a" <= base <= "z" else ""


def measure_vowels(text: str) -> tuple[int, int]:
    """`(letters, vowels)` of `text`, Latin letters only; "y" counts as a
    vowel."""
    letters = [letter for letter in map(_fold, text) if letter]
    return len(letters), sum(letter in _VOWELS for letter in letters)


def measure_words(text: str) -> tuple[int, int]:
    """`(words, words without a vowel)` of `text`, among its runs of three
    Latin letters or more."""
    words = vowelless = 0
    run = ""
    # The space closes the last run.
    for char in f"{text} ":
        letter = _fold(char)
        if letter:
            run += letter
            continue
        if len(run) >= _WORD_LETTERS:
            words += 1
            vowelless += not _VOWELS.intersection(run)
        run = ""
    return words, vowelless


def is_unreadable(text: str) -> bool:
    """Whether `text` is long enough to judge and is not words: too few
    vowels among its letters, and words that have none. The mark of a broken
    text layer."""
    letters, vowels = measure_vowels(text)
    if letters < MIN_LETTERS or vowels >= MIN_VOWEL_SHARE * letters:
        return False
    words, vowelless = measure_words(text)
    return vowelless >= MIN_VOWELLESS_WORD_SHARE * words > 0

"""Numbers written in words (#490), in English and in French.

A passage that says "sixty days" holds the figure 60. The figures check
(`domain.figures`) reads the words of a passage for the numbers they spell,
so that an answer written with digits is not called wrong for it. Only a
passage is read this way: in a sentence that is checked, "one" and "une"
are words more often than numbers.

Each number word counts, and each run of them counts as one number: "one
hundred and five" is 100, 5 and 105; "quatre-vingt-dix" is 90. Ordinals
and months count too ("third" is 3, "12 mai" is 5), for a sentence that
gives them as numbers.

A word that is as often something else is not read as a number on its own:
"un", "une" and "one" are articles and pronouns, "second" a unit of time,
"neuf" new. Such a word counts within a run of number words ("vingt et un",
"one hundred"), and a month counts next to a day or a year ("12 May", "mars
2024", "the second of March"), never alone ("the tenant may"). What such a
word could still mean is kept apart (`Spelled.doubtful`): enough to doubt a
figure, never to find it.

Pure.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

# What multiplies the number before it, also after digits: "2 million".
MAGNITUDES = {
    "thousand": 10**3,
    "mille": 10**3,
    "million": 10**6,
    "millions": 10**6,
    "billion": 10**9,
    "billions": 10**9,
    "milliard": 10**9,
    "milliards": 10**9,
}
_UNITS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen"
)
_FRENCH_UNITS = "z\u00e9ro un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize"
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety"
_FRENCH_TENS = "vingt trente quarante cinquante soixante septante huitante nonante"
_SPELLED: dict[str, int] = {
    **{word: value for value, word in enumerate(_UNITS.split())},
    **{word: value for value, word in enumerate(_FRENCH_UNITS.split())},
    **{word: 10 * value for value, word in enumerate(_TENS.split(), start=2)},
    **{word: 10 * value for value, word in enumerate(_FRENCH_TENS.split(), start=2)},
    "une": 1,
    "vingts": 20,
    "octante": 80,
}
# Ordinals and months, which a sentence may give as a number: "the 3rd",
# "12/05/2024". Read in a passage only, where a word too many costs nothing.
_RANKS = (
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth",
    "premier deuxi\u00e8me troisi\u00e8me quatri\u00e8me cinqui\u00e8me sixi\u00e8me septi\u00e8me "
    "huiti\u00e8me neuvi\u00e8me dixi\u00e8me onzi\u00e8me douzi\u00e8me",
    "january february march april may june july august september october november december",
    "janvier f\u00e9vrier mars avril mai juin juillet ao\u00fbt septembre octobre novembre "
    "d\u00e9cembre",
)
_ORDINALS: dict[str, int] = {
    "premi\u00e8re": 1,
    "seconde": 2,
    **{word: value for names in _RANKS[:2] for value, word in enumerate(names.split(), start=1)},
}
_MONTHS: dict[str, int] = {
    word: value for names in _RANKS[2:] for value, word in enumerate(names.split(), start=1)
}
_SPELLED_TIMES: dict[str, int] = {"hundred": 100, "cent": 100, "cents": 100, **MAGNITUDES}
_JOINERS = frozenset({"and", "et"})
# Words as often something else than a number: a number only among others.
_AMBIGUOUS = frozenset({"one", "un", "une", "second", "seconde", "neuf"})
# What may stand between a day and its month: "the 3rd of May", "1er de mai".
_DATE_GLUE = frozenset({"of", "the", "de", "du"})
# A word, or digits with what may follow them as an ordinal ("3rd", "1er").
_TOKEN = re.compile(r"\d+[^\W\d_]{0,3}|[^\W\d_]+")


@dataclass(frozen=True)
class Spelled:
    """The numbers a text writes in words."""

    # What the text says as a number.
    sure: frozenset[str]
    # What a word that is as often something else could mean.
    doubtful: frozenset[str]


def read_spelled(text: str) -> set[str]:
    """The numbers a text surely writes in words."""
    return set(spell_out(text).sure)


def spell_out(text: str) -> Spelled:
    """The numbers a text writes in words: each word, and each run of them
    read as one number ("one hundred and five", "quatre-vingt-dix"); apart,
    what the words that may not be numbers would be."""
    words = [match.group().casefold() for match in _TOKEN.finditer(text)]
    sure: set[int] = set()
    doubtful: set[int] = set()
    run = _Run()
    for position, word in enumerate(words):
        if run.takes(word):
            continue
        if not (run.words and word in _JOINERS and _is_spelled(words, position + 1)):
            run.close(sure, doubtful)
            _read_named(words, position, sure, doubtful)
    run.close(sure, doubtful)
    return Spelled(
        frozenset(str(value) for value in sure),
        frozenset(str(value) for value in doubtful - sure),
    )


class _Run:
    """Number words one after the other, read as one number."""

    def __init__(self) -> None:
        self.words: list[str] = []
        self.values: set[int] = set()
        self.total = self.current = 0

    def _reset(self) -> None:
        self.words, self.values = [], set()
        self.total = self.current = 0

    def takes(self, word: str) -> bool:
        if word in _SPELLED:
            unit = _SPELLED[word]
            # "quatre-vingts": four twenties.
            self.current += 76 if unit == 20 and self.current % 100 == 4 else unit
        elif word in _SPELLED_TIMES:
            unit = _SPELLED_TIMES[word]
            if unit == 100:
                self.current = max(self.current, 1) * 100
            else:
                self.total, self.current = self.total + max(self.current, 1) * unit, 0
        else:
            return False
        self.words.append(word)
        self.values.add(unit)
        return True

    def close(self, sure: set[int], doubtful: set[int]) -> None:
        if not self.words:
            return
        alone = len(self.words) == 1 and self.words[0] in _AMBIGUOUS
        (doubtful if alone else sure).update({*self.values, self.total + self.current})
        self._reset()


def _read_named(words: list[str], position: int, sure: set[int], doubtful: set[int]) -> None:
    """An ordinal, or a month: next to a day or a year, or alone."""
    word = words[position]
    if word in _ORDINALS:
        # "second" alone is a unit of time; next to a month it is a day.
        is_day = word not in _AMBIGUOUS or _next_to(words, position, _is_month)
        (sure if is_day else doubtful).add(_ORDINALS[word])
    elif word in _MONTHS:
        (sure if _next_to(words, position, _is_day) else doubtful).add(_MONTHS[word])


def _next_to(words: list[str], position: int, test: Callable[[str], bool]) -> bool:
    """Whether the closest word on either side, past "of", "the", "de",
    passes `test`."""
    for step in (-1, 1):
        at = position + step
        while 0 <= at < len(words) and words[at] in _DATE_GLUE:
            at += step
        if 0 <= at < len(words) and test(words[at]):
            return True
    return False


def _is_month(word: str) -> bool:
    return word in _MONTHS


def _is_day(word: str) -> bool:
    """Digits ("12", "3rd", "2024"), an ordinal or a number in words; not
    an article ("un mars" is no date)."""
    if word[0].isdigit() or word in _ORDINALS:
        return True
    return word in _SPELLED and word not in _AMBIGUOUS


def _is_spelled(words: list[str], position: int) -> bool:
    word = words[position] if position < len(words) else ""
    return word in _SPELLED or word in _SPELLED_TIMES

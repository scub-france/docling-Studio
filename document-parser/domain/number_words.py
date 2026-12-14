"""Numbers written in words (#490), in English and in French.

A passage that says "sixty days" holds the figure 60. The figures check
(`domain.figures`) reads the words of a passage for the numbers they spell,
so that an answer written with digits is not called wrong for it. Only a
passage is read this way: in a sentence that is checked, "one" and "une"
are words more often than numbers.

Each number word counts, and each run of them counts as one number: "one
hundred and five" is 100, 5 and 105; "quatre-vingt-dix" is 90. Ordinals
and months count too ("third" is 3, "mai" is 5), for a sentence that gives
them as numbers.

Pure.
"""

from __future__ import annotations

import re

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
_NAMED: dict[str, int] = {
    "premi\u00e8re": 1,
    "seconde": 2,
    **{word: value for names in _RANKS for value, word in enumerate(names.split(), start=1)},
}
_SPELLED_TIMES: dict[str, int] = {"hundred": 100, "cent": 100, "cents": 100, **MAGNITUDES}
_JOINERS = frozenset({"and", "et"})
_WORD = re.compile(r"[^\W\d_]+")


def read_spelled(text: str) -> set[str]:
    """The numbers a text writes in words: each word, and each run of them
    read as one number ("one hundred and five", "quatre-vingt-dix")."""
    values: set[int] = set()
    words = [match.group().casefold() for match in _WORD.finditer(text)]
    total = current = 0
    counting = False
    for position, word in enumerate(words):
        if word in _SPELLED:
            unit = _SPELLED[word]
            values.add(unit)
            # "quatre-vingts": four twenties.
            current += 76 if unit == 20 and current % 100 == 4 else unit
            counting = True
        elif word in _SPELLED_TIMES:
            times = _SPELLED_TIMES[word]
            values.add(times)
            if times == 100:
                current = max(current, 1) * 100
            else:
                total, current = total + max(current, 1) * times, 0
            counting = True
        elif not (counting and word in _JOINERS and _is_spelled(words, position + 1)):
            if word in _NAMED:
                values.add(_NAMED[word])
            if counting:
                values.add(total + current)
            total, current, counting = 0, 0, False
    if counting:
        values.add(total + current)
    return {str(value) for value in values}


def _is_spelled(words: list[str], position: int) -> bool:
    word = words[position] if position < len(words) else ""
    return word in _SPELLED or word in _SPELLED_TIMES

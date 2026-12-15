"""The sentences of an answer (#490), each with the citations given for it."""

from __future__ import annotations

from itertools import pairwise

import pytest

from domain.claims import Claim, split_claims

M1, M2, M3 = "\u27e61\u27e7", "\u27e62\u27e7", "\u27e63\u27e7"


def _cites(answer: str) -> list[tuple[str, tuple[int, ...]]]:
    return [(claim.text, claim.cites) for claim in split_claims(answer)]


CASES = [
    pytest.param(
        f"The notice is sixty days {M1}. Frost is excluded {M2}.",
        [("The notice is sixty days.", (1,)), ("Frost is excluded.", (2,))],
        id="a mark before the full stop",
    ),
    pytest.param(
        f"The notice is sixty days. {M1} Frost is excluded. {M2}",
        [("The notice is sixty days.", (1,)), ("Frost is excluded.", (2,))],
        id="a mark after the full stop is the sentence's it follows",
    ),
    pytest.param(
        f"Both say so {M1}{M2}. And again {M1}.",
        [("Both say so.", (1, 2)), ("And again.", (1,))],
        id="several marks, and a mark given twice",
    ),
    pytest.param(
        f"The documents are about a heat pump. It is covered {M1}. Nothing else is said.",
        [
            ("The documents are about a heat pump.", ()),
            ("It is covered.", (1,)),
            ("Nothing else is said.", ()),
        ],
        id="sentences nothing backs",
    ),
    pytest.param(
        f"Covered {M1}, {M1} twice {M1}.",
        [("Covered, twice.", (1,))],
        id="one citation given three times in a sentence",
    ),
    pytest.param(
        f"1. The notice is sixty days {M1}.\n2. Frost is excluded {M2}.\n- A remark.",
        [
            ("1. The notice is sixty days.", (1,)),
            ("2. Frost is excluded.", (2,)),
            ("- A remark.", ()),
        ],
        id="a list: each marker goes with its item",
    ),
    pytest.param(
        f"Le pr\u00e9avis est de 60 jours\u00a0{M1}. Le gel est exclu\u00a0!",
        [("Le pr\u00e9avis est de 60 jours.", (1,)), ("Le gel est exclu !", ())],
        id="French, with its spaces before a mark",
    ),
    pytest.param(f"{M1} Covered.", [("Covered.", (1,))], id="a mark before the first word"),
    pytest.param("", [], id="no answer"),
    pytest.param(M1, [], id="a mark and nothing else"),
]


@pytest.mark.parametrize(("answer", "expected"), CASES)
def test_an_answer_is_cut_into_its_sentences_with_their_citations(answer: str, expected: list):
    assert _cites(answer) == expected


def test_a_claim_says_where_it_is_in_the_answer_as_stored_with_its_marks():
    answer = f"The notice is sixty days. {M1} Frost is excluded {M2}{M3}. A remark."

    claims = split_claims(answer)

    assert [answer[claim.start : claim.end] for claim in claims] == [
        f"The notice is sixty days. {M1}",
        f"Frost is excluded {M2}{M3}.",
        "A remark.",
    ]
    assert [claim.index for claim in claims] == [0, 1, 2]
    # They follow one another without overlapping.
    assert all(a.end <= b.start for a, b in pairwise(claims))
    assert claims[2] == Claim(
        index=2, text="A remark.", start=claims[2].start, end=len(answer), cites=()
    )

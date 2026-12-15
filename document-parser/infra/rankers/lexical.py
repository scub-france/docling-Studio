"""Lexical section ranker (#462): BM25 over the passages, no dependency.

What Ask ranks with when there is no `torch` (the `remote` image) or the
cross-encoder cannot be loaded. It only knows the words of the question: a
question that shares none with the document scores every section 0, which
is reported as "no section answers" rather than as a ranking.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

from domain.ask import Ranking

# Okapi BM25, the usual constants.
_K1 = 1.5
_B = 0.75
_WORD = re.compile(r"\w+")


class LexicalRanker:
    """BM25 implementation of the `SectionRanker` port."""

    @property
    def model_id(self) -> str:
        return "bm25"

    def rank(self, question: str, passages: list[str]) -> Ranking:
        documents = [Counter(_tokenise(passage)) for passage in passages]
        lengths = [sum(counts.values()) for counts in documents]
        average = (sum(lengths) / len(lengths)) if lengths else 0.0
        terms = set(_tokenise(question))
        weights = {term: _weigh(term, documents) for term in terms}
        scores = tuple(
            sum(
                weights[term] * _saturate(counts[term], length, average)
                for term in terms
                if counts[term]
            )
            for counts, length in zip(documents, lengths, strict=True)
        )
        return Ranking(scores=scores, none_score=0.0)


def _tokenise(text: str) -> list[str]:
    """Words, case and accents folded, a plural `s` dropped: "Filters" and
    "filter", "référence" and "reference" are the same word."""
    folded = unicodedata.normalize("NFKD", text.casefold())
    folded = "".join(char for char in folded if not unicodedata.combining(char))
    return [
        word[:-1] if len(word) > 3 and word.endswith("s") else word
        for word in _WORD.findall(folded)
    ]


def _weigh(term: str, documents: list[Counter[str]]) -> float:
    """Inverse document frequency: a word every section holds tells little."""
    holding = sum(1 for counts in documents if counts[term])
    return math.log(1 + (len(documents) - holding + 0.5) / (holding + 0.5))


def _saturate(frequency: int, length: int, average: float) -> float:
    """Term frequency, damped, and normalised by the passage's length."""
    norm = 1 - _B + _B * (length / average) if average else 1.0
    return frequency * (_K1 + 1) / (frequency + _K1 * norm)

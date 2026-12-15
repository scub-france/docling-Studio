"""The cost and latency ledger: one line per model or ranker call.

Every call a run makes to a model (answer, judge, rewrite) or a ranker is
written to `ledger.jsonl` with what it was, how long it took, the tokens it
moved, and what it cost. Local models and rankers cost 0 $; a hosted model
costs its tokens at the price given on the command line (dollars per
million tokens, in and out). Token counts are the product's own estimate
(`domain.navigation.estimate_tokens`) unless a runtime says better.
"""

from __future__ import annotations

import json
import threading
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from chatbench import PARSER_DIR  # noqa: F401  (puts the product on the path)
from domain.navigation import estimate_tokens

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from domain.ask import ChatMessage, Ranking


@dataclass(frozen=True)
class Price:
    """Dollars per million tokens."""

    input: float = 0.0
    output: float = 0.0

    @classmethod
    def parse(cls, text: str | None) -> Price:
        if not text:
            return cls()
        given, _, out = text.partition(",")
        return cls(float(given), float(out or given))


class Ledger:
    def __init__(self, path: Path | None) -> None:
        self._path = path
        self._lock = threading.Lock()
        self.entries: list[dict[str, Any]] = []

    def record(self, **entry: Any) -> None:
        with self._lock:
            self.entries.append(entry)
            if self._path is not None:
                with self._path.open("a", encoding="utf-8") as out:
                    out.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def summary(self) -> dict[str, Any]:
        """Calls, seconds, tokens and dollars, by what was called."""
        totals: dict[str, dict[str, float]] = defaultdict(
            lambda: {"calls": 0, "seconds": 0.0, "tokens_in": 0, "tokens_out": 0, "dollars": 0.0}
        )
        for entry in self.entries:
            key = f"{entry['kind']}:{entry['what']}"
            total = totals[key]
            total["calls"] += 1
            total["seconds"] += entry.get("seconds", 0.0)
            total["tokens_in"] += entry.get("tokens_in", 0)
            total["tokens_out"] += entry.get("tokens_out", 0)
            total["dollars"] += entry.get("dollars", 0.0)
        dollars = sum(t["dollars"] for t in totals.values())
        return {"by_call": dict(totals), "dollars": round(dollars, 4)}


class LedgerModel:
    """A `ChatModel` that writes each of its calls to the ledger, and
    remembers when its first piece came (time to first word)."""

    def __init__(self, inner: Any, ledger: Ledger, *, role: str, price: Price) -> None:
        self._inner = inner
        self._ledger = ledger
        self._role = role
        self._price = price
        self.first_piece_at: float | None = None

    @property
    def model_id(self) -> str:
        return self._inner.model_id

    @property
    def remote_provider(self) -> str | None:
        return self._inner.remote_provider

    async def stream(
        self, messages: list[ChatMessage], *, context_tokens: int | None = None
    ) -> AsyncGenerator[str, None]:
        started = time.perf_counter()
        pieces: list[str] = []
        first: float | None = None
        try:
            async for piece in self._inner.stream(messages, context_tokens=context_tokens):
                if first is None:
                    first = time.perf_counter()
                    self.first_piece_at = first
                pieces.append(piece)
                yield piece
        finally:
            tokens_in = sum(estimate_tokens(m.content) for m in messages)
            tokens_out = estimate_tokens("".join(pieces))
            self._ledger.record(
                kind="model",
                what=f"{self._role}:{self.model_id}",
                seconds=round(time.perf_counter() - started, 4),
                first_piece_seconds=round(first - started, 4) if first else None,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                dollars=(tokens_in * self._price.input + tokens_out * self._price.output) / 1e6,
            )


class LedgerRanker:
    """A `SectionRanker` that writes each of its calls to the ledger."""

    def __init__(self, inner: Any, ledger: Ledger, *, name: str) -> None:
        self._inner = inner
        self._ledger = ledger
        self._name = name

    def rank(self, question: str, passages: list[str]) -> Ranking:
        started = time.perf_counter()
        ranking = self._inner.rank(question, passages)
        self._ledger.record(
            kind="ranker",
            what=self._name,
            seconds=round(time.perf_counter() - started, 4),
            pairs=len(passages),
        )
        return ranking

"""The inputs of the bench, read into one shape per part.

    questions (R, L)   FinanceBench's open subset, and the owner's set
                       (inputs/owner_questions.jsonl, PREREGISTRATION.md §2.2)
    rows (C, S)        the Qasper rows of experiments/ask-ft, parsed back from
                       the prompt they were stored as
    French (S)         inputs/french_rows.jsonl (§2.4)
    figures (F)        inputs/figures_sentences.jsonl (§2.5)

Every file read is hashed: its sha256 goes in the run's config.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

from chatbench import MASTER_SEED


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]


@dataclass(frozen=True)
class Question:
    id: str
    question: str
    answer: str
    lang: str
    kind: str  # single | comparative | unanswerable
    # File names, or file names without extension, as in the library.
    gold_documents: tuple[str, ...]
    # Gold pages (1-based, the library's numbering) by gold document.
    gold_pages: dict[str, tuple[int, ...]] = field(default_factory=dict)
    source: str = ""


def load_financebench(path: Path, *, page_base: int) -> list[Question]:
    """The open subset: one gold document each, its evidence pages moved to
    the library's 1-based numbering (`page_base` is FinanceBench's: 0 or 1,
    checked by hand before the run, control R0)."""
    questions = []
    for row in read_jsonl(path):
        pages: dict[str, list[int]] = {}
        for evidence in row.get("evidence", []):
            name = evidence.get("doc_name", row["doc_name"])
            number = evidence.get("evidence_page_num")
            if number is not None:
                pages.setdefault(name, []).append(int(number) + (1 - page_base))
        questions.append(
            Question(
                id=str(row["financebench_id"]),
                question=row["question"],
                answer=str(row.get("answer", "")),
                lang="en",
                kind="single",
                gold_documents=(row["doc_name"],),
                gold_pages={name: tuple(sorted(set(p))) for name, p in pages.items()},
                source="financebench",
            )
        )
    return questions


def load_owner(path: Path) -> list[Question]:
    return [_question(row, "owner") for row in read_jsonl(path)]


def _question(row: dict, source: str) -> Question:
    return Question(
        id=str(row["id"]),
        question=row["question"],
        answer=row.get("answer", ""),
        lang=row.get("lang", "en"),
        kind=row.get("kind", "single"),
        gold_documents=tuple(row.get("gold_documents", ())),
        gold_pages={name: tuple(pages) for name, pages in row.get("gold_pages", {}).items()},
        source=source,
    )


def questions_from_dicts(rows: list[dict], source: str) -> list[Question]:
    return [_question(row, source) for row in rows]


@dataclass(frozen=True)
class Row:
    """A Qasper row: sections of passages under handles, and the gold."""

    id: str
    question: str
    # (heading, ((handle, text), …)), in reading order.
    sections: tuple[tuple[str, tuple[tuple[int, str], ...]], ...]
    gold: frozenset[int]
    answers: tuple[str, ...]

    @property
    def passages(self) -> dict[int, str]:
        return {handle: text for _, items in self.sections for handle, text in items}


_HANDLE = re.compile(r"^\[E(\d+)\] (.*)$")


def parse_row(row: dict) -> Row:
    """A row of `eval_test.json` back into its sections and passages."""
    body, question = row["messages"][1]["content"].rsplit("\n\nQuestion: ", 1)
    body = body.split("Passages:\n", 1)[1]
    sections = []
    for block in body.split("\n\n"):
        lines = block.split("\n")
        heading = (
            lines[0].removeprefix("Section: ").strip() if lines[0].startswith("Section:") else ""
        )
        items = []
        for line in lines[1:] if heading else lines:
            match = _HANDLE.match(line)
            if match:
                items.append((int(match.group(1)), match.group(2)))
            elif items:
                # A passage that ran over a line break.
                handle, text = items[-1]
                items[-1] = (handle, f"{text}\n{line}")
        if items:
            sections.append((heading or "Passages", tuple(items)))
    return Row(
        id=row["id"],
        question=question.strip(),
        sections=tuple(sections),
        gold=frozenset(int(ref[1:]) for ref in row.get("refs") or ()),
        answers=tuple(row.get("answers") or ()),
    )


def load_rows(path: Path, *, limit: int | None = None) -> list[Row]:
    """The answerable rows (`found: true`), in file order."""
    rows = [parse_row(r) for r in json.loads(path.read_text(encoding="utf-8")) if r.get("found")]
    return rows[:limit] if limit else rows


def rows_from_dicts(rows: list[dict]) -> list[Row]:
    return [parse_row(r) for r in rows if r.get("found")]


def pick_french_rows(rows: list[Row], count: int = 40) -> list[str]:
    """The ids of the rows to translate (§2.4): seed 494, rows of at most 8
    passages. Printed by `bench.py S --pick-french` for the owner."""
    eligible = [row.id for row in rows if len(row.passages) <= 8]
    return random.Random(MASTER_SEED).sample(eligible, min(count, len(eligible)))


def claim_of(row: Row) -> str:
    """The claim of part S: the row's first annotator answer, as a sentence."""
    answer = (row.answers[0] if row.answers else "").strip()
    return answer if answer.endswith((".", "!", "?")) else f"{answer}."

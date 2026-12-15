"""Part F — the figures check (PREREGISTRATION.md §3.4, rule F1).

`domain.figures.check_figures` as built, on sentences labelled by hand.
`propose` only helps the owner write the file: it offers, from the Qasper
rows, a passage sentence that holds a figure and the same sentence with that
figure changed. Nothing it writes is a label until the owner sets one.
"""

from __future__ import annotations

import random
import re

from chatbench import stats
from chatbench.rules import judge_rule, read_condition
from domain.figures import check_figures, extract_figures
from domain.sentences import split_units

_DIGITS = re.compile(r"\d+")


def run_part_f(sentences: list[dict]) -> list[dict]:
    records = []
    for item in sentences:
        verdict = check_figures(item["sentence"], item["passages"])
        records.append(
            {
                "id": item["id"],
                "label": item["label"],
                "kind": item.get("kind", ""),
                "status": verdict.status,
                "missing": list(verdict.missing),
                "flagged": verdict.status == "mismatch",
            }
        )
    return records


def summarise_f(records: list[dict]) -> dict:
    flags = [r for r in records if r["flagged"]]
    wrong = [r for r in records if r["label"] == "wrong"]
    precision = stats.wilson(sum(1 for r in flags if r["label"] == "wrong"), len(flags))
    metrics = {
        "sentences": len(records),
        "wrong": len(wrong),
        "mismatch_precision": precision.as_dict(),
        "mismatch_recall": stats.wilson(
            sum(1 for r in wrong if r["flagged"]), len(wrong)
        ).as_dict(),
        "status": {
            s: sum(1 for r in records if r["status"] == s)
            for s in ("none", "match", "unchecked", "mismatch")
        },
        "false_mismatches": [r for r in flags if r["label"] != "wrong"],
    }
    notes = () if len(records) >= 60 else (f"{len(records)} sentences, not the 60 preregistered.",)
    rule = judge_rule(
        "F1 the figures label",
        (read_condition("mismatch precision", "level", 0.9, precision),),
        {
            "adopted": "The label stays: 'figures do not match'.",
            "rejected": "The label softens to 'figures to check'; each false mismatch is fixed in extract_figures.",
            "inconclusive": "The label stays; each false mismatch is listed with its cause for a fix.",
        },
        notes,
    )
    return {"metrics": metrics, "rules": [rule.as_dict()]}


def propose(rows, count: int, seed: int) -> list[dict]:
    """Candidate sentences for the owner to read and label: half as found in
    a passage, half with one figure moved by one unit. `label` is empty."""
    rng = random.Random(seed)
    found = []
    for row in rows:
        for handle, text in sorted(row.passages.items()):
            for unit in split_units(text, "text"):
                if extract_figures(unit.text) and len(unit.text) < 240:
                    found.append((row.id, handle, unit.text, text))
    rng.shuffle(found)
    proposals = []
    for at, (row_id, handle, sentence, passage) in enumerate(found[:count]):
        altered = at % 2 == 1
        if altered:
            match = rng.choice(list(_DIGITS.finditer(sentence)))
            changed = str(int(match.group()) + 1)
            sentence = sentence[: match.start()] + changed + sentence[match.end() :]
        proposals.append(
            {
                "id": f"f-{at + 1:03d}",
                "sentence": sentence,
                "passages": [passage],
                "label": "",
                "proposed_label": "wrong" if altered else "right",
                "kind": "digits",
                "source": f"ask-ft {row_id} E{handle}",
            }
        )
    return proposals

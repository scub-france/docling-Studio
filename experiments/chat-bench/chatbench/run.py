"""A run's folder, its config, and the check that the rules were not moved.

    runs/<part>-<name>/config.json     arguments, seed, commit, sha256 of the
                                       preregistration and of every input
    runs/<part>-<name>/results.json    raw records, metrics, rule outcomes
    runs/<part>-<name>/ledger.jsonl    every model and ranker call
    runs/<part>-<name>/report.md       generated

A real run (not `--dry-run`) refuses to start when PREREGISTRATION.md
differs from the committed file, or is not committed: numbers are only ever
read against rules that were fixed before them. Where git is not installed
(the `local` Docker image), the sha256 of the committed file is given in
`BENCH_PREREGISTRATION_SHA256` and the file must match it.
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from chatbench import BENCH_DIR, MASTER_SEED, REPO_DIR
from chatbench.datasets import sha256
from chatbench.ledger import Ledger

PREREGISTRATION = BENCH_DIR / "PREREGISTRATION.md"


class RulesMovedError(RuntimeError):
    """The preregistration is not the committed one."""


SHA_VARIABLE = "BENCH_PREREGISTRATION_SHA256"


def _git(*args: str) -> str | None:
    """Git's output, or None where git cannot be run."""
    try:
        return subprocess.run(
            ["git", *args], cwd=REPO_DIR, capture_output=True, text=True, check=False
        ).stdout.strip()
    except OSError:
        return None


def check_preregistration() -> None:
    """Raises RulesMovedError when the preregistration is uncommitted or edited."""
    relative = str(PREREGISTRATION.relative_to(REPO_DIR))
    if _git("--version") is None:
        if os.environ.get(SHA_VARIABLE) != sha256(PREREGISTRATION):
            raise RulesMovedError(
                f"No git here: set {SHA_VARIABLE} to the sha256 of the committed {relative}"
            )
        return
    if not _git("ls-files", relative):
        raise RulesMovedError(f"{relative} is not committed")
    if _git("status", "--porcelain", "--", relative):
        raise RulesMovedError(
            f"{relative} differs from the committed file: commit it, or "
            "write the change in PREREGISTRATION-ECARTS.md"
        )


@dataclass
class Run:
    part: str
    folder: Path
    dry_run: bool
    seed: int = MASTER_SEED
    inputs: dict[str, str] = field(default_factory=dict)
    ledger: Ledger = field(init=False)

    def __post_init__(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        ledger_path = self.folder / "ledger.jsonl"
        if ledger_path.exists():
            ledger_path.unlink()
        self.ledger = Ledger(ledger_path)

    def note_input(self, name: str, path: Path | None) -> None:
        if path is not None and path.exists():
            self.inputs[name] = f"{path} sha256:{sha256(path)}"

    def write_config(self, arguments: dict[str, Any]) -> None:
        config = {
            "part": self.part,
            "dry_run": self.dry_run,
            "seed": self.seed,
            "started_at": datetime.now(UTC).isoformat(),
            "commit": _git("rev-parse", "HEAD") or os.environ.get("BENCH_COMMIT"),
            "branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
            "worktree_clean": _git("status", "--porcelain", "--", "document-parser") == "",
            "preregistration_sha256": sha256(PREREGISTRATION),
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "in_docker": Path("/.dockerenv").exists(),
            "arguments": arguments,
            "inputs": self.inputs,
        }
        self.write_json("config.json", config)

    def write_json(self, name: str, data: Any) -> Path:
        path = self.folder / name
        path.write_text(
            json.dumps(data, indent=1, ensure_ascii=False, default=str), encoding="utf-8"
        )
        return path

    def read_json(self, name: str) -> Any:
        return json.loads((self.folder / name).read_text(encoding="utf-8"))


def open_run(part: str, name: str, *, dry_run: bool, runs_dir: Path | None = None) -> Run:
    if not dry_run:
        check_preregistration()
    folder = (runs_dir or BENCH_DIR / "runs") / f"{part}-{name}"
    return Run(part=part, folder=folder, dry_run=dry_run)

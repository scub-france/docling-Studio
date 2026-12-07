#!/usr/bin/env python3
"""Print a feature-flag lifecycle and blast-radius report across backend and frontend."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

_REPO_ROOT = Path(__file__).resolve().parents[1]
_BACKEND_DIR = _REPO_ROOT / "document-parser"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from domain.feature_flags import FLAG_CATALOG, FlagBlastRadius, FlagSpec  # noqa: E402
from infra.feature_flags.blast_radius import scan_flag_blast_radius  # noqa: E402

if TYPE_CHECKING:
    from collections.abc import Mapping


def _build_payload(
    catalog: Mapping[str, FlagSpec],
    results: Mapping[str, FlagBlastRadius],
) -> dict[str, object]:
    flags: list[dict[str, object]] = []
    for key, spec in catalog.items():
        radius = results.get(key, FlagBlastRadius())
        flags.append(
            {
                "key": key,
                "lifecycle": spec.lifecycle,
                "removeBy": spec.remove_by,
                "lifecycleNote": spec.lifecycle_note,
                "consumerCount": radius.consumer_count,
                "plumbingCount": radius.plumbing_count,
                "testCount": radius.test_count,
                "consumerFiles": list(radius.consumer_files),
                "plumbingFiles": list(radius.plumbing_files),
                "testFiles": list(radius.test_files),
            }
        )
    return {
        "totalFlags": len(flags),
        "deprecatedFlags": sum(1 for item in flags if item["lifecycle"] != "permanent"),
        "zeroConsumerDeprecated": [
            item["key"]
            for item in flags
            if item["lifecycle"] == "deprecated" and item["consumerCount"] == 0
        ],
        "flags": flags,
    }


def _print_table(
    catalog: Mapping[str, FlagSpec],
    results: Mapping[str, FlagBlastRadius],
) -> None:
    rows: list[tuple[str, str, str, str, str, str, str]] = [
        ("FLAG", "LIFECYCLE", "REMOVE_BY", "CONSUMERS", "PLUMBING", "TESTS", "CONSUMER_FILES"),
    ]
    for key, spec in catalog.items():
        radius = results.get(key, FlagBlastRadius())
        files_preview = ", ".join(radius.consumer_files) if radius.consumer_files else "-"
        rows.append(
            (
                key,
                spec.lifecycle,
                spec.remove_by or "-",
                str(radius.consumer_count),
                str(radius.plumbing_count),
                str(radius.test_count),
                files_preview,
            )
        )

    widths = [max(len(row[i]) for row in rows) for i in range(6)]
    for idx, row in enumerate(rows):
        prefix = "  ".join(row[i].ljust(widths[i]) for i in range(6))
        print(f"{prefix}  {row[6]}")
        if idx == 0:
            print("  ".join("-" * w for w in widths) + "  --------------")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inspect Docling Studio feature-flag lifecycle and blast radius.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit structured JSON instead of a human-readable table.",
    )
    parser.add_argument(
        "--lifecycle",
        choices=("permanent", "migration", "deprecated"),
        default=None,
        help="Filter report output to a single lifecycle stage.",
    )
    args = parser.parse_args(argv)

    results = scan_flag_blast_radius(repo_root=_REPO_ROOT)
    selected_catalog = (
        {k: v for k, v in FLAG_CATALOG.items() if v.lifecycle == args.lifecycle}
        if args.lifecycle is not None
        else FLAG_CATALOG
    )

    if args.json:
        print(json.dumps(_build_payload(selected_catalog, results), indent=2))
    else:
        _print_table(selected_catalog, results)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

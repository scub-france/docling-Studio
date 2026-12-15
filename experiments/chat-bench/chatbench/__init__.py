"""The Chat bench (#494): offline measurements of the Chat tab, outside CI.

Drives the product's domain and services in-process, from the
`document-parser` folder of the same checkout: importing this package puts
that folder first on the import path, so the code measured is the code of the
commit the bench runs at.
"""

from __future__ import annotations

import sys
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BENCH_DIR.parents[1]
PARSER_DIR = REPO_DIR / "document-parser"

if str(PARSER_DIR) not in sys.path:
    sys.path.insert(0, str(PARSER_DIR))

MASTER_SEED = 494

"""The bench's own tests: not part of the CI suite. Run from this folder:

    ../../document-parser/.venv/bin/python -m pytest
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import chatbench  # noqa: E402,F401  (puts document-parser on the path)

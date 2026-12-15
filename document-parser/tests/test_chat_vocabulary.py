"""Chat (#491): every word the API can say that a reader is shown.

A status, a reason or a code is a word of the contract: the client gives
each a label in every language and an entry in its keys. They are listed in
`fixtures/chat_vocabulary.json`, which the tests of the client read
(`frontend/src/features/chat/vocabulary.test.ts`): a word added here and
not there fails on that side, not in front of a reader.

The file is held equal to the types of the domain, as the golden streams
are to the pipeline (`test_chat_golden.py`), and written the same way:
`CHAT_FIXTURES=record`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import get_args

from api.errors import CHAT_ERRORS
from domain.chat import EmptyReason, TurnLevel, TurnStatus
from domain.chat_failures import FailureCode
from domain.chat_view import KeptReason, SelectionConfidence, SkippedReason
from domain.evidence import Anchoring
from domain.extraction import EXTRACTION_REASONS, Extraction
from domain.figures import FiguresCheck
from domain.perimeter import PerimeterKind
from domain.proof import (
    AnchorState,
    CertaintyLevel,
    Reason,
    Recheck,
    Relates,
    RelatesMethod,
)

VOCABULARY = Path(__file__).parent / "fixtures" / "chat_vocabulary.json"
RECORD = os.environ.get("CHAT_FIXTURES") == "record"


def _say_vocabulary() -> dict[str, list[str]]:
    return {
        "turnStatuses": list(get_args(TurnStatus)),
        "turnLevels": list(get_args(TurnLevel)),
        "perimeterKinds": list(get_args(PerimeterKind)),
        "selectionConfidences": list(get_args(SelectionConfidence)),
        "keptReasons": list(get_args(KeptReason)),
        "skippedReasons": list(get_args(SkippedReason)),
        "failureCodes": list(get_args(FailureCode)),
        "refusalCodes": [code for _, _, code in CHAT_ERRORS],
        "emptyReasons": list(get_args(EmptyReason)),
        "anchorings": list(get_args(Anchoring)),
        "figuresChecks": list(get_args(FiguresCheck)),
        "relatesStatuses": list(get_args(Relates)),
        "relatesMethods": list(get_args(RelatesMethod)),
        "extractionStatuses": list(get_args(Extraction)),
        "extractionReasons": list(EXTRACTION_REASONS),
        "certaintyLevels": list(get_args(CertaintyLevel)),
        "certaintyReasons": list(get_args(Reason)),
        "anchorStates": list(get_args(AnchorState)),
        "recheckResults": list(get_args(Recheck)),
    }


def test_the_vocabulary_file_says_every_word_of_the_domain():
    content = json.dumps(_say_vocabulary(), indent=1) + "\n"
    if RECORD:
        VOCABULARY.write_text(content)
    assert content == VOCABULARY.read_text(), "chat_vocabulary.json is no longer what Chat says"


def test_every_word_is_said_once_in_its_list():
    for name, words in _say_vocabulary().items():
        assert words, name
        assert len(words) == len(set(words)), name

"""How the proof of a citation and the sentences of an answer are read back
from the row of a chat turn (#490).

Key by key, with a default for each, as the rest of a turn is
(`persistence/chat_turn_codec.py`). What cannot be read never reads as
better than it was: a proof without its passage is a mismatch, one without
its extraction is unmeasured, and a certainty that is missing is judged
again from the links that are there.
"""

from __future__ import annotations

from typing import Any

from domain.claims import Claim
from domain.evidence import PassageProof
from domain.extraction import ExtractionProof
from domain.proof import (
    Certainty,
    CitationProof,
    CloserPassage,
    RelatesProof,
    judge_certainty,
)

_PASSAGE = {"anchoring": "mismatch", "passage_hash": "", "on_page": False, "claimed": ""}
_EXTRACTION = {"status": "unmeasured", "ocr": False, "block": None}
_CLAIM = {"index": 0, "text": "", "start": 0, "end": 0}


def _object(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _pick(data: dict[str, Any], defaults: dict[str, Any]) -> dict[str, Any]:
    return {key: data.get(key, default) for key, default in defaults.items()}


def _to_relates(data: Any) -> RelatesProof | None:
    if not isinstance(data, dict):
        return None
    closer = data.get("closer")
    return RelatesProof(
        status=data.get("status", "unmeasured"),
        closer=CloserPassage(closer.get("ref", ""), closer.get("label", ""))
        if isinstance(closer, dict)
        else None,
    )


def load_proof(data: Any) -> CitationProof:
    """The links of a citation as stored."""
    proof = _object(data)
    extraction = _object(proof.get("extraction"))
    return CitationProof(
        passage=PassageProof(**_pick(_object(proof.get("passage")), _PASSAGE)),
        extraction=ExtractionProof(
            **_pick(extraction, _EXTRACTION),
            reasons=tuple(extraction.get("reasons") or ()),
            scores=dict(_object(extraction.get("scores"))),
        ),
        figures=proof.get("figures"),
        missing_figures=tuple(proof.get("missing_figures") or ()),
        relates=_to_relates(proof.get("relates")),
    )


def load_certainty(data: Any, proof: CitationProof) -> Certainty:
    """The certainty of a citation as it was judged; judged from its proof
    when the row holds none."""
    if not isinstance(data, dict):
        return judge_certainty(proof)
    return Certainty(data.get("level", "uncertain"), tuple(data.get("reasons") or ()))


def load_claims(items: Any) -> tuple[Claim, ...]:
    claims = [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []
    return tuple(
        Claim(**_pick(item, _CLAIM), cites=tuple(item.get("cites") or ())) for item in claims
    )

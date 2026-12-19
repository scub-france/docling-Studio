"""Cross-encoder section ranker (#462): a `transformers` sequence classifier.

Scores every (question, passage) pair with one logit, the way the Granite
reranker is used: pairs truncated at 512 tokens, in batches. The model is a
Hugging Face id or a local folder, from settings.

`torch` and `transformers` come with Docling in the `local` image and are
absent from the `remote` one, so they are imported on first use, never at
module import. The model is loaded on the first question, off the event loop
(the caller runs `rank` in a thread), and kept. A model that cannot be loaded
raises `RankerLoadError`, which is what lets another ranker take over; a
failure while scoring is raised as it is.
"""

from __future__ import annotations

import importlib.util
import logging
import threading
from typing import Any

from domain.ask import RankerLoadError, Ranking

logger = logging.getLogger(__name__)

MAX_PAIR_TOKENS = 512
BATCH_SIZE = 64


def has_cross_encoder_deps() -> bool:
    """Whether `torch` and `transformers` are installed, without importing them."""
    return all(importlib.util.find_spec(name) is not None for name in ("torch", "transformers"))


class CrossEncoderRanker:
    """`transformers` implementation of the `SectionRanker` port."""

    def __init__(self, model_id: str, *, local_files_only: bool = False) -> None:
        self._model_id = model_id
        self._local_files_only = local_files_only
        # One load, one inference at a time: the model is not shared safely.
        self._lock = threading.Lock()
        self._loaded: tuple[Any, Any, Any, str] | None = None

    @property
    def model_id(self) -> str:
        return self._model_id

    def rank(self, question: str, passages: list[str]) -> Ranking:
        if not passages:
            return Ranking(scores=())
        with self._lock:
            torch, tokenizer, model, device = self._load()
            scores: list[float] = []
            for start in range(0, len(passages), BATCH_SIZE):
                pairs = [[question, passage] for passage in passages[start : start + BATCH_SIZE]]
                encoded = tokenizer(
                    pairs,
                    padding=True,
                    truncation=True,
                    max_length=MAX_PAIR_TOKENS,
                    return_tensors="pt",
                ).to(device)
                with torch.no_grad():
                    logits = model(**encoded).logits
                # One logit per pair; a two-class head scores with its last.
                scores.extend(logits[:, -1].float().cpu().tolist())
        # A published reranker has no score for "no section answers".
        return Ranking(scores=tuple(scores))

    def _load(self) -> tuple[Any, Any, Any, str]:
        if self._loaded is None:
            try:
                import torch
                from transformers import AutoModelForSequenceClassification, AutoTokenizer

                tokenizer = AutoTokenizer.from_pretrained(
                    self._model_id, local_files_only=self._local_files_only
                )
                model = AutoModelForSequenceClassification.from_pretrained(
                    self._model_id, local_files_only=self._local_files_only
                )
                device = _pick_device(torch)
                model.to(device).eval()
            except Exception as exc:
                # Whatever `from_pretrained` raises for it (no network, not a
                # model, a device that refuses it): one error to tell apart
                # from a failure while scoring.
                raise RankerLoadError(
                    f"The section ranker {self._model_id} could not be loaded"
                ) from exc
            logger.info("Section ranker %s loaded on %s", self._model_id, device)
            self._loaded = (torch, tokenizer, model, device)
        return self._loaded


def _pick_device(torch: Any) -> str:
    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"

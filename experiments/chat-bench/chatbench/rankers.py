"""The rankers a run can use, by name, all behind the product's
`SectionRanker` port.

    lexical               the product's BM25 (`infra.rankers.lexical`)
    granite               the product's cross-encoder with its default model,
                          ibm-granite/granite-embedding-reranker-english-r2
    cross-encoder:<id>    the product's cross-encoder with another model
                          (e.g. BAAI/bge-reranker-v2-m3)
    qwen3-reranker        Qwen/Qwen3-Reranker-0.6B, scored as its model card
                          says: logit("yes") − logit("no") at the last token.
                          A bench adapter: the product has none (§14 Q9)

Models are read from the local Hugging Face cache only, unless the run says
`--allow-download`: a download is the owner's decision. `--device` forces
the device the product's cross-encoder would otherwise pick.
"""

from __future__ import annotations

import threading
from typing import Any

from infra.rankers import cross_encoder
from infra.rankers.cross_encoder import CrossEncoderRanker
from infra.rankers.lexical import LexicalRanker
from infra.rankers.prefilter import PrefilteredRanker

from chatbench import PARSER_DIR  # noqa: F401
from domain.ask import Ranking

GRANITE = "ibm-granite/granite-embedding-reranker-english-r2"
QWEN3_RERANKER = "Qwen/Qwen3-Reranker-0.6B"
RANKER_NAMES = ("lexical", "granite", "qwen3-reranker", "cross-encoder:<model id>")


def force_device(device: str | None) -> None:
    """Make the product's cross-encoder load on `device` (cpu, mps, cuda)."""
    if device:
        cross_encoder._pick_device = lambda torch: device


def build_ranker(name: str, *, allow_download: bool = False, device: str | None = None) -> Any:
    """A `SectionRanker` by its name in a run's arguments."""
    offline = not allow_download
    if name == "lexical":
        return LexicalRanker()
    if name == "granite":
        return CrossEncoderRanker(GRANITE, local_files_only=offline)
    if name.startswith("cross-encoder:"):
        return CrossEncoderRanker(name.split(":", 1)[1], local_files_only=offline)
    if name == "qwen3-reranker":
        return QwenReranker(QWEN3_RERANKER, local_files_only=offline, device=device)
    raise ValueError(f"Unknown ranker {name!r}; one of {RANKER_NAMES}")


def scores_meaning(name: str) -> bool:
    """Whether the product would look at the relation with this ranker:
    never with a lexical one (`services.chat_proof_service`)."""
    return name != "lexical"


def with_prefilter(ranker: Any, limit: int | None) -> Any:
    """The card ranker as the product builds it: BM25 keeps `limit` cards
    for the ranker proper. None: every card is scored (arm R-GR-ALL)."""
    if limit is None or isinstance(ranker, LexicalRanker):
        return ranker
    return PrefilteredRanker(ranker, LexicalRanker(), limit=limit)


_PREFIX = (
    "<|im_start|>system\nJudge whether the Document meets the requirements based on the Query and "
    'the Instruct provided. Note that the answer can only be "yes" or "no".<|im_end|>\n'
    "<|im_start|>user\n"
)
_SUFFIX = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
_INSTRUCT = "Given a question or a sentence, judge whether this passage answers or states it"
_BATCH = 16
_MAX_TOKENS = 1024


class QwenReranker:
    """`SectionRanker` over Qwen3-Reranker, pointwise, no score for "none"."""

    def __init__(self, model_id: str, *, local_files_only: bool, device: str | None) -> None:
        self._model_id = model_id
        self._offline = local_files_only
        self._device = device
        self._lock = threading.Lock()
        self._loaded: tuple[Any, ...] | None = None

    def _load(self) -> tuple[Any, ...]:
        if self._loaded is None:
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer

            tokenizer = AutoTokenizer.from_pretrained(
                self._model_id, padding_side="left", local_files_only=self._offline
            )
            model = AutoModelForCausalLM.from_pretrained(
                self._model_id, local_files_only=self._offline
            )
            device = self._device or (
                "cuda"
                if torch.cuda.is_available()
                else "mps"
                if torch.backends.mps.is_available()
                else "cpu"
            )
            model.to(device).eval()
            yes = tokenizer.convert_tokens_to_ids("yes")
            no = tokenizer.convert_tokens_to_ids("no")
            self._loaded = (torch, tokenizer, model, device, yes, no)
        return self._loaded

    def rank(self, question: str, passages: list[str]) -> Ranking:
        if not passages:
            return Ranking(scores=())
        with self._lock:
            torch, tokenizer, model, device, yes, no = self._load()
            scores: list[float] = []
            for start in range(0, len(passages), _BATCH):
                texts = [
                    f"{_PREFIX}<Instruct>: {_INSTRUCT}\n<Query>: {question}\n<Document>: {p}{_SUFFIX}"
                    for p in passages[start : start + _BATCH]
                ]
                encoded = tokenizer(
                    texts,
                    padding=True,
                    truncation=True,
                    max_length=_MAX_TOKENS,
                    return_tensors="pt",
                ).to(device)
                with torch.no_grad():
                    logits = model(**encoded).logits[:, -1, :]
                scores.extend((logits[:, yes] - logits[:, no]).float().cpu().tolist())
        return Ranking(scores=tuple(scores))

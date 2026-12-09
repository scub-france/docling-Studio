"""Ask (#462), the adapters: the rankers, the Ollama chat client against a
recorded stream, the stub model, and the factories that choose among them."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from bootstrap import factories
from domain.app_config import ReasoningConfig
from domain.ask import ChatMessage, ChatModelError, Ranking
from domain.ask_ranking import judge_confidence, order_by_score
from domain.ports import ChatModel, SectionRanker
from infra.llm.ollama_chat import OllamaChatModel
from infra.llm.stub_chat import StubChatModel
from infra.rankers.cross_encoder import CrossEncoderRanker, has_cross_encoder_deps
from infra.rankers.fallback import FallbackRanker
from infra.rankers.lexical import LexicalRanker
from infra.settings import settings

PASSAGES = [
    "Heat pump manual: This manual covers the installation and the upkeep of the unit.",
    "1 Installation: Fix the unit on a level base. Tighten the four bolts.",
    "2 Maintenance: Replace the water filter every six months. Clean the fins.",
    "3 Warranty: The compressor is covered for five years.",
]
QUESTION = "How often should the water filter be replaced?"


async def _say(model, *messages: ChatMessage, **options) -> list[str]:
    return [piece async for piece in model.stream(list(messages), **options)]


# --- The lexical ranker ---------------------------------------------------------


def test_the_lexical_ranker_puts_first_the_passage_that_shares_the_rare_words():
    ranking = LexicalRanker().rank(QUESTION, PASSAGES)

    assert len(ranking.scores) == len(PASSAGES)
    assert order_by_score(ranking.scores)[0] == 2
    assert judge_confidence(ranking) == "ok"


def test_the_title_of_a_section_counts_as_its_text():
    assert order_by_score(LexicalRanker().rank("warranty", PASSAGES).scores)[0] == 3


@pytest.mark.parametrize(
    ("question", "passage"),
    [
        ("FILTER", "the filter"),
        ("filters", "one filter"),
        ("reference", "la référence du modèle"),
        ("référence", "the reference of the model"),
    ],
    ids=["case", "plural", "accent in the text", "accent in the question"],
)
def test_case_accents_and_a_plural_s_do_not_hide_a_word(question, passage):
    scores = LexicalRanker().rank(question, [passage, "nothing in common here"]).scores

    assert scores[0] > scores[1] == 0


def test_a_question_sharing_no_word_scores_nothing_and_says_so():
    ranking = LexicalRanker().rank("Quelle heure est-il ?", PASSAGES)

    assert ranking == Ranking(scores=(0.0, 0.0, 0.0, 0.0), none_score=0.0)
    assert judge_confidence(ranking) == "low"


def test_the_lexical_ranker_answers_for_no_passage_and_for_an_empty_one():
    assert LexicalRanker().rank(QUESTION, []).scores == ()
    assert LexicalRanker().rank(QUESTION, ["", "water filter"]).scores[0] == 0


def test_the_rankers_are_section_rankers():
    assert isinstance(LexicalRanker(), SectionRanker)
    assert isinstance(CrossEncoderRanker("some/model"), SectionRanker)
    assert isinstance(FallbackRanker(LexicalRanker(), LexicalRanker()), SectionRanker)


# --- The fallback ---------------------------------------------------------------


class _Broken:
    def __init__(self) -> None:
        self.calls = 0

    def rank(self, question: str, passages: list[str]) -> Ranking:
        self.calls += 1
        raise OSError("no such model")


def test_a_ranker_that_fails_is_replaced_for_good_with_a_warning(caplog):
    broken = _Broken()
    ranker = FallbackRanker(broken, LexicalRanker())

    with caplog.at_level(logging.WARNING, logger="infra.rankers.fallback"):
        first = ranker.rank(QUESTION, PASSAGES)
        second = ranker.rank(QUESTION, PASSAGES)

    assert first == second == LexicalRanker().rank(QUESTION, PASSAGES)
    assert (broken.calls, ranker.is_degraded) == (1, True)
    assert caplog.text.count("falls back to the lexical ranker") == 1


def test_a_ranker_that_works_is_never_replaced():
    class Fixed:
        def rank(self, question, passages):
            return Ranking(scores=(1.0,) * len(passages))

    ranker = FallbackRanker(Fixed(), LexicalRanker())

    assert ranker.rank(QUESTION, PASSAGES).scores == (1.0, 1.0, 1.0, 1.0)
    assert ranker.is_degraded is False


# --- The cross-encoder ----------------------------------------------------------

_RANKER_MODEL = settings.ask_ranker_model


def _is_cached(model_id: str) -> bool:
    """Whether the model is in the local Hugging Face cache: the test never
    downloads it."""
    if not has_cross_encoder_deps():
        return False
    from huggingface_hub import try_to_load_from_cache

    return isinstance(try_to_load_from_cache(model_id, "config.json"), str)


def test_the_cross_encoder_loads_nothing_until_it_is_asked():
    ranker = CrossEncoderRanker("no/such-model", local_files_only=True)

    assert ranker.model_id == "no/such-model"
    assert ranker.rank(QUESTION, []) == Ranking(scores=())


@pytest.mark.skipif(not has_cross_encoder_deps(), reason="torch is not installed")
def test_a_model_that_cannot_be_loaded_raises_and_auto_falls_back(tmp_path):
    ranker = CrossEncoderRanker(str(tmp_path / "not-a-model"), local_files_only=True)

    with pytest.raises(Exception):  # noqa: B017 — whatever transformers raises for it
        ranker.rank(QUESTION, PASSAGES)
    fallback = FallbackRanker(ranker, LexicalRanker())
    assert order_by_score(fallback.rank(QUESTION, PASSAGES).scores)[0] == 2
    assert fallback.is_degraded is True


@pytest.mark.skipif(
    not _is_cached(_RANKER_MODEL), reason=f"{_RANKER_MODEL} is not in the local cache"
)
def test_the_cross_encoder_ranks_the_passage_that_answers_first():
    ranker = CrossEncoderRanker(_RANKER_MODEL, local_files_only=True)

    ranking = ranker.rank(QUESTION, PASSAGES)
    again = ranker.rank("How long is the compressor covered?", PASSAGES + PASSAGES * 20)

    assert len(ranking.scores) == 4
    assert all(isinstance(score, float) for score in ranking.scores)
    assert order_by_score(ranking.scores)[0] == 2
    # A published reranker has no score for "no section answers".
    assert ranking.none_score is None
    # More passages than one batch holds, scored in order.
    assert len(again.scores) == 84
    assert order_by_score(again.scores)[0] % 4 == 3


# --- The stub model -------------------------------------------------------------

_EXCERPTS = (
    "<document-content>\nSection: 2 Maintenance\n"
    "[E1] Replace the water filter every six months. Clean the fins.\n"
    "[E2] | Task | Interval |\n| --- | --- |\n</document-content>\n\n"
)


async def test_the_stub_quotes_the_first_sentence_of_the_first_excerpt():
    model = StubChatModel()

    pieces = await _say(model, ChatMessage("user", f"{_EXCERPTS}Question: {QUESTION}"))

    assert model.model_id == "stub"
    assert isinstance(model, ChatModel)
    assert "".join(pieces) == (
        "FOUND\nReplace the water filter every six months. "
        '[E1: "Replace the water filter every six months."]'
    )
    # Word by word, as a model streams.
    assert pieces[:2] == ["FOUND\n", "Replace "]


async def test_the_stub_finds_nothing_when_the_question_holds_the_word_nowhere():
    reply = await _say(
        StubChatModel(), ChatMessage("user", f"{_EXCERPTS}Question: Sold NOWHERE else?")
    )

    assert "".join(reply) == "NOT FOUND\nThe sections read do not answer this question."


async def test_nowhere_inside_another_word_or_inside_the_excerpts_does_not_count():
    excerpts = _EXCERPTS.replace("Clean the fins.", "Sold nowhere else.")

    reply = await _say(StubChatModel(), ChatMessage("user", f"{excerpts}Question: Somenowhereish?"))

    assert "".join(reply).startswith("FOUND\n")


async def test_the_stub_repeats_a_question_it_is_asked_to_make_stand_alone():
    prompt = "Conversation:\nQ: First?\nA: Yes.\n\nQuestion: And the compressor?"

    assert (
        "".join(await _say(StubChatModel(), ChatMessage("user", prompt))) == "And the compressor?"
    )


async def test_the_stub_quotes_a_table_by_its_first_row_and_a_long_passage_cut():
    table = "<document-content>\n[E4] | Task | Interval |\n| --- | --- |\n</document-content>\n\nQuestion: ?"
    long = f"<document-content>\n[E1] {'word ' * 100}\n</document-content>\n\nQuestion: ?"

    assert '[E4: "| Task | Interval |"]' in "".join(
        await _say(StubChatModel(), ChatMessage("user", table))
    )
    quoted = "".join(await _say(StubChatModel(), ChatMessage("user", long)))
    assert len(quoted) < 450
    assert quoted.endswith('word"]')


# --- The Ollama chat client -----------------------------------------------------

# What `POST /api/chat` answers with `"stream": true`: one JSON object a line.
_RECORDED = (Path(__file__).parent / "fixtures" / "ollama_chat_stream.ndjson").read_bytes()
_MESSAGES = (ChatMessage("system", "Rules."), ChatMessage("user", "Question: why?"))


def _ollama(handler, *, capabilities=("completion",)) -> OllamaChatModel:
    """A model on a host played by `handler`; the host describes the model
    with `capabilities` when asked what it can do."""

    def host(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": list(capabilities)})
        return handler(request)

    return OllamaChatModel("http://ollama:11434/", "qwen3:4b", transport=httpx.MockTransport(host))


async def test_the_reply_is_read_piece_by_piece_from_the_recorded_stream():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=_RECORDED)

    model = _ollama(handler)
    pieces = await _say(model, *_MESSAGES)

    assert model.model_id == "qwen3:4b"
    assert isinstance(model, ChatModel)
    assert pieces == [
        "FOUND",
        "\n",
        "Every",
        " six",
        " months",
        ' [E1: "',
        "every six months",
        '"]',
        ".",
    ]
    (request,) = seen
    assert (request.method, str(request.url)) == ("POST", "http://ollama:11434/api/chat")
    assert json.loads(request.content) == {
        "model": "qwen3:4b",
        "messages": [
            {"role": "system", "content": "Rules."},
            {"role": "user", "content": "Question: why?"},
        ],
        "stream": True,
        "options": {"temperature": 0, "num_ctx": 8192},
        "think": False,
    }


async def test_a_schema_is_passed_as_the_format_of_the_reply():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, content=_RECORDED)

    await _say(_ollama(handler), *_MESSAGES, json_schema={"type": "object"})

    assert seen[0]["format"] == {"type": "object"}


async def test_a_reasoning_model_thinks_apart_and_only_its_answer_is_read():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(
            200,
            content=_lines(
                {"message": {"content": "", "thinking": "Let me look at E1."}},
                {"message": {"content": "FOUND\nYes."}, "done": True},
            ),
        )

    model = _ollama(handler, capabilities=("completion", "thinking"))

    assert await _say(model, *_MESSAGES) == ["FOUND\nYes."]
    assert await _say(model, *_MESSAGES) == ["FOUND\nYes."]
    # Told to think, so the thinking stays out of the answer; asked once what it is.
    assert [body["think"] for body in seen] == [True, True]


async def test_a_host_that_does_not_describe_its_model_is_told_not_to_think():
    seen: list[dict] = []

    def host(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            return httpx.Response(404, json={"error": "not found"})
        seen.append(json.loads(request.content))
        return httpx.Response(200, content=_lines({"message": {"content": "Yes."}, "done": True}))

    model = OllamaChatModel("http://ollama:11434", "old", transport=httpx.MockTransport(host))

    assert await _say(model, *_MESSAGES) == ["Yes."]
    assert seen[0]["think"] is False


def _lines(*chunks: dict) -> bytes:
    return "".join(json.dumps(chunk) + "\n" for chunk in chunks).encode()


async def test_a_model_thinking_aloud_first_is_not_part_of_the_reply():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=_lines(
                {"message": {"content": "<thi"}, "done": False},
                {"message": {"content": "nk>let me see"}, "done": False},
                {"message": {"content": " …</think>\n\nFOUND"}, "done": False},
                {"message": {"content": "\nYes <think> is a tag."}, "done": False},
                {"message": {"content": ""}, "done": True},
            ),
        )

    assert "".join(await _say(_ollama(handler), *_MESSAGES)) == "FOUND\nYes <think> is a tag."


async def test_nothing_is_read_after_the_stream_says_done():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=_lines(
                {"message": {"content": "Yes."}, "done": True},
                {"message": {"content": " And more."}, "done": False},
            ),
        )

    assert await _say(_ollama(handler), *_MESSAGES) == ["Yes."]


async def test_a_host_that_refuses_the_think_switch_is_asked_again_without_it():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        if "think" in body:
            return httpx.Response(400, json={"error": "model does not support thinking (think)"})
        return httpx.Response(200, content=_lines({"message": {"content": "Yes."}, "done": True}))

    assert await _say(_ollama(handler), *_MESSAGES) == ["Yes."]
    assert ["think" in body for body in seen] == [True, False]


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (
            httpx.Response(404, json={"error": 'model "qwen3:4b" not found, try pulling it first'}),
            "The model qwen3:4b is not installed on http://ollama:11434",
        ),
        (httpx.Response(500, json={"error": "out of memory"}), "answered 500: out of memory"),
        (
            httpx.Response(502, content=b"<html>bad gateway</html>"),
            "answered 502: <html>bad gateway",
        ),
        (httpx.Response(400, json={"error": "invalid options"}), "answered 400: invalid options"),
        (httpx.Response(200, content=b"<html>not ollama</html>\n"), "not an Ollama stream"),
        (httpx.Response(200, content=b"[1, 2]\n"), "not an Ollama stream"),
        (
            httpx.Response(200, content=_lines({"error": "model runner has unexpectedly stopped"})),
            "The model failed: model runner has unexpectedly stopped",
        ),
    ],
    ids=[
        "model not installed",
        "server error",
        "not json",
        "bad request",
        "not a stream",
        "not an object",
        "error in the stream",
    ],
)
async def test_what_the_host_answers_wrong_is_an_error_a_reader_can_act_on(response, message):
    with pytest.raises(ChatModelError, match=message):
        await _say(_ollama(lambda request: response), *_MESSAGES)


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (httpx.ConnectError("refused"), "The model host http://ollama:11434 did not answer."),
        (httpx.ReadTimeout("slow"), "The model qwen3:4b took too long to answer"),
    ],
    ids=["unreachable", "too slow"],
)
async def test_a_host_that_does_not_answer_is_an_error_too(failure, message):
    def handler(request: httpx.Request) -> httpx.Response:
        raise failure

    with pytest.raises(ChatModelError, match=message):
        await _say(_ollama(handler), *_MESSAGES)


async def test_pieces_already_read_are_kept_when_the_stream_breaks():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=_lines({"message": {"content": "Yes."}, "done": False}) + b"{broken\n"
        )

    pieces: list[str] = []
    with pytest.raises(ChatModelError):
        async for piece in _ollama(handler).stream(list(_MESSAGES)):
            pieces.append(piece)

    assert pieces == ["Yes."]


# --- The factories --------------------------------------------------------------

_CONFIG = ReasoningConfig(
    enabled=True, ollama_host="http://ollama:11434", model_id="qwen3:4b", max_iterations=3
)


def _with(monkeypatch, **changes) -> None:
    monkeypatch.setattr(factories, "settings", replace(settings, **changes))


def test_lexical_is_built_when_asked_for(monkeypatch):
    _with(monkeypatch, ask_ranker="lexical")

    ranker = factories.build_section_ranker()

    assert isinstance(ranker, LexicalRanker)
    assert factories.describe_section_ranker(ranker) == "sections ranked lexically (BM25)"


def test_auto_prefers_the_cross_encoder_with_lexical_behind_it(monkeypatch):
    _with(monkeypatch, ask_ranker="auto", ask_ranker_model="some/model")
    monkeypatch.setattr(factories, "has_cross_encoder_deps", lambda: True)

    ranker = factories.build_section_ranker()

    assert isinstance(ranker, FallbackRanker)
    assert factories.describe_section_ranker(ranker) == "sections ranked by some/model"


def test_auto_says_so_once_the_model_could_not_be_loaded(monkeypatch):
    _with(monkeypatch, ask_ranker="auto", ask_ranker_model="some/model")
    ranker = FallbackRanker(_Broken(), LexicalRanker())
    ranker.rank(QUESTION, PASSAGES)

    assert factories.describe_section_ranker(ranker) == (
        "sections ranked lexically (BM25): some/model could not be loaded"
    )


def test_auto_is_lexical_where_torch_is_not_installed(monkeypatch, caplog):
    _with(monkeypatch, ask_ranker="auto")
    monkeypatch.setattr(factories, "has_cross_encoder_deps", lambda: False)

    with caplog.at_level(logging.INFO, logger=factories.__name__):
        ranker = factories.build_section_ranker()

    assert isinstance(ranker, LexicalRanker)
    assert "torch is not installed" in caplog.text


def test_the_cross_encoder_asked_for_by_name_is_built_alone(monkeypatch):
    _with(monkeypatch, ask_ranker="cross-encoder", ask_ranker_model="/models/granite")
    monkeypatch.setattr(factories, "has_cross_encoder_deps", lambda: True)

    ranker = factories.build_section_ranker()

    assert isinstance(ranker, CrossEncoderRanker)
    assert ranker.model_id == "/models/granite"


def test_the_cross_encoder_asked_for_without_torch_leaves_ask_off(monkeypatch, caplog):
    _with(monkeypatch, ask_ranker="cross-encoder")
    monkeypatch.setattr(factories, "has_cross_encoder_deps", lambda: False)

    with caplog.at_level(logging.WARNING, logger=factories.__name__):
        ranker = factories.build_section_ranker()

    assert ranker is None
    assert "Ask is off" in caplog.text
    assert factories.describe_section_ranker(None) == "no section ranker"


def test_no_model_is_built_while_answers_are_off(monkeypatch):
    _with(monkeypatch, ask_chat_model="ollama", llm_provider_type="ollama")

    assert factories.build_chat_model(replace(_CONFIG, enabled=False)) is None


def test_the_model_is_built_on_the_configured_host(monkeypatch):
    _with(monkeypatch, ask_chat_model="ollama", llm_provider_type="ollama")

    model = factories.build_chat_model(_CONFIG)

    assert isinstance(model, OllamaChatModel)
    assert (model.model_id, model._host) == ("qwen3:4b", "http://ollama:11434")


def test_the_stub_is_built_whatever_the_model_settings_say(monkeypatch, caplog):
    _with(monkeypatch, ask_chat_model="stub", llm_provider_type="openai")

    with caplog.at_level(logging.WARNING, logger=factories.__name__):
        model = factories.build_chat_model(replace(_CONFIG, enabled=False))

    assert isinstance(model, StubChatModel)
    assert "ASK_CHAT_MODEL=stub" in caplog.text


def test_a_provider_other_than_ollama_leaves_ask_without_a_model(monkeypatch, caplog):
    _with(monkeypatch, ask_chat_model="ollama", llm_provider_type="openai")

    with caplog.at_level(logging.WARNING, logger=factories.__name__):
        model = factories.build_chat_model(_CONFIG)

    assert model is None
    assert "Unsupported LLM_PROVIDER_TYPE=openai" in caplog.text

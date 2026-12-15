"""Ask (#462), the adapters: the rankers, the Ollama chat client against a
recorded stream, the stub model, and the factories that choose among them."""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from bootstrap import factories
from domain.app_config import AskModelConfig
from domain.ask import ANSWER_MAX_TOKENS, ChatMessage, ChatModelError, RankerLoadError, Ranking
from domain.ask_ranking import judge_confidence, order_by_score
from domain.ports import ChatModel, SectionRanker
from infra.llm import stub_chat
from infra.llm.ollama_chat import OllamaChatModel
from infra.llm.stub_chat import MISQUOTED, StubChatModel
from infra.rankers.cross_encoder import CrossEncoderRanker, has_cross_encoder_deps
from infra.rankers.fallback import FallbackRanker
from infra.rankers.lexical import LexicalRanker
from infra.rankers.prefilter import PREFILTER_LIMIT, PrefilteredRanker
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
    assert isinstance(PrefilteredRanker(LexicalRanker(), LexicalRanker()), SectionRanker)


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


@pytest.mark.parametrize(
    "failure",
    [ImportError("No module named 'torch'"), RankerLoadError("not a model")],
    ids=["nothing to import", "nothing to load"],
)
def test_whatever_says_the_model_is_not_there_is_a_reason_to_fall_back(failure):
    class Unloadable:
        def rank(self, question, passages):
            raise failure

    ranker = FallbackRanker(Unloadable(), LexicalRanker())

    assert ranker.rank(QUESTION, PASSAGES) == LexicalRanker().rank(QUESTION, PASSAGES)
    assert ranker.is_degraded is True


def test_a_failure_while_scoring_is_raised_and_replaces_nothing():
    """Falling back there would rank the two wordings of a follow-up with two
    rankers, and hide the fault for good."""

    class Failing:
        calls = 0

        def rank(self, question, passages):
            self.calls += 1
            raise RuntimeError("out of memory on the device")

    failing = Failing()
    ranker = FallbackRanker(failing, LexicalRanker())

    for _ in range(2):
        with pytest.raises(RuntimeError, match="out of memory"):
            ranker.rank(QUESTION, PASSAGES)
    assert (failing.calls, ranker.is_degraded) == (2, False)


# --- The prefilter --------------------------------------------------------------


class _Counting:
    """Scores a passage by its length, and keeps what it was given."""

    def __init__(self) -> None:
        self.seen: list[list[str]] = []

    def rank(self, question: str, passages: list[str]) -> Ranking:
        self.seen.append(passages)
        return Ranking(scores=tuple(float(len(p)) for p in passages), none_score=-1.0)


def test_a_short_outline_goes_to_the_ranker_whole():
    inner = _Counting()
    ranker = PrefilteredRanker(inner, LexicalRanker(), limit=10)

    assert ranker.rank(QUESTION, PASSAGES) == inner.rank(QUESTION, PASSAGES)
    assert inner.seen[0] == PASSAGES


def test_a_long_outline_is_narrowed_lexically_before_the_ranker_reads_it():
    filler = [f"Annex {number}: nothing of interest here" for number in range(20)]
    passages = [*filler[:10], PASSAGES[2], *filler[10:], PASSAGES[3] + " The water filter too."]
    inner = _Counting()
    ranker = PrefilteredRanker(inner, LexicalRanker(), limit=2)

    ranking = ranker.rank(QUESTION, passages)

    # The two passages that share the question's words, in reading order.
    assert inner.seen == [[passages[10], passages[21]]]
    assert len(ranking.scores) == len(passages)
    assert (ranking.scores[10], ranking.scores[21]) == (len(passages[10]), len(passages[21]))
    # The others keep the lowest score the ranker gave, and its "none" is passed on.
    assert set(ranking.scores) == {float(len(passages[10])), float(len(passages[21]))}
    assert ranking.scores[0] == min(ranking.scores)
    assert ranking.none_score == -1.0
    assert PREFILTER_LIMIT == 150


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

    with pytest.raises(RankerLoadError, match="could not be loaded"):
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


_TWO_DOCUMENTS = (
    "<document-content>\nDocument D1 \u203a Section: 2 Maintenance\n"
    "[E1] Replace the water filter every six months. Clean the fins.\n\n"
    "Document D1 \u203a Section: 3 Warranty\n[E2] Five years.\n\n"
    "Document D2 \u203a Section: Exclusions\n[E3] Frost damage is excluded. So is a surge.\n"
    "</document-content>\n\n"
)


async def _reply(question: str, excerpts: str = _EXCERPTS, rules: str = "Rules.") -> str:
    messages = [
        ChatMessage("system", rules),
        ChatMessage("user", f"{excerpts}Question: {question}"),
    ]
    return "".join(await _say(StubChatModel(), *messages))


async def test_the_stub_writes_a_sentence_for_each_document_it_is_given_excerpts_of():
    """The first quoted word for word, the others pointed at by their handle."""
    assert await _reply("And the frost?", _TWO_DOCUMENTS) == (
        "FOUND\nReplace the water filter every six months. "
        '[E1: "Replace the water filter every six months."] '
        "Frost damage is excluded. [E3]"
    )


async def test_the_stub_points_without_words_when_the_question_holds_the_word_bare():
    assert await _reply("The bare handle?") == (
        "FOUND\nReplace the water filter every six months. [E1]"
    )


async def test_the_stub_gives_words_no_passage_holds_when_the_question_holds_misquote():
    reply = await _reply("Please misquote it.", _TWO_DOCUMENTS)

    assert reply == (
        f'FOUND\nReplace the water filter every six months. [E1: "{MISQUOTED}"] '
        f'Frost damage is excluded. [E3: "{MISQUOTED}"]'
    )
    assert MISQUOTED not in _TWO_DOCUMENTS


async def test_the_stub_writes_an_answer_to_doubt_when_the_question_holds_doubtful():
    """Words no passage holds, then a figure of its own under the same
    handle, then a sentence that cites nothing."""
    assert await _reply("Is it doubtful?", _TWO_DOCUMENTS) == (
        f'FOUND\nReplace the water filter every six months. [E1: "{MISQUOTED}"] '
        "It says so 30 times. [E1] Nothing else is said."
    )


async def test_the_stub_asks_for_the_section_the_question_names_while_it_may():
    offered = "- After NOT FOUND, name up to three of them: READ S4, S12."

    assert await _reply("Nowhere? Try S2.", rules=offered) == "NOT FOUND\nREAD S2"
    # In the last round nothing is offered, and nothing is asked for.
    assert await _reply("Nowhere? Try S2.") == (
        "NOT FOUND\nThe sections read do not answer this question."
    )


async def test_the_stub_fails_after_its_first_sentence_when_the_question_holds_unplugged():
    messages = [ChatMessage("user", f"{_TWO_DOCUMENTS}Question: Is it unplugged?")]
    pieces: list[str] = []

    with pytest.raises(ChatModelError, match="The model stub stopped answering"):
        async for piece in StubChatModel().stream(messages):
            pieces.append(piece)

    assert "".join(pieces) == (
        "FOUND\nReplace the water filter every six months. "
        '[E1: "Replace the water filter every six months."]'
    )


async def test_the_stub_waits_before_each_piece_when_the_question_holds_slowly(monkeypatch):
    waits: list[float] = []

    async def wait(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(stub_chat.asyncio, "sleep", wait)
    asked = ChatMessage("user", f"{_EXCERPTS}Question: How often, slowly?")

    pieces = await _say(StubChatModel(), asked)
    assert "".join(pieces).startswith("FOUND\nReplace the water filter")
    assert waits == [stub_chat.SLOW_PIECE_SECONDS] * len(pieces)
    # Asked to make the question stand alone, it does not keep the turn waiting.
    waits.clear()
    await _say(StubChatModel(), ChatMessage("user", "Question: How often, slowly?"))
    assert waits == []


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
        "options": {"temperature": 0.6, "num_ctx": 8192, "num_predict": ANSWER_MAX_TOKENS},
        "think": False,
    }


async def test_the_temperature_handed_in_is_the_one_sent():
    seen: list[dict] = []

    def host(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": ["completion"]})
        seen.append(json.loads(request.content))
        return httpx.Response(200, content=_RECORDED)

    model = OllamaChatModel(
        "http://ollama:11434", "qwen3:4b", temperature=0.0, transport=httpx.MockTransport(host)
    )
    await _say(model, *_MESSAGES)

    assert seen[0]["options"]["temperature"] == 0.0


async def test_the_window_asked_for_is_the_caller_s_and_the_reply_is_bounded():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, content=_RECORDED)

    await _say(_ollama(handler), *_MESSAGES, context_tokens=12000)
    await _say(
        _ollama(handler, capabilities=("completion", "thinking")), *_MESSAGES, context_tokens=12000
    )

    plain, reasoning = (body["options"] for body in seen)
    assert (plain["num_ctx"], plain["num_predict"]) == (12000, 1024)
    # A reasoning model thinks within the same limits: it is given room for it.
    assert reasoning["num_ctx"] > 12000
    assert reasoning["num_predict"] > 1024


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


async def test_a_host_that_could_not_say_what_the_model_is_is_asked_again():
    """A model still loading, a host restarting: "no" for this call only."""
    answers = [
        httpx.Response(503, json={"error": "loading model"}),
        httpx.ConnectError("refused"),
        httpx.Response(200, json={"capabilities": ["completion", "thinking"]}),
    ]
    probes: list[int] = []
    seen: list[dict] = []

    def host(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            probes.append(1)
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        seen.append(json.loads(request.content))
        return httpx.Response(200, content=_lines({"message": {"content": "Yes."}, "done": True}))

    model = OllamaChatModel("http://ollama:11434", "qwen3:4b", transport=httpx.MockTransport(host))

    for _ in range(4):
        await _say(model, *_MESSAGES)

    # Asked until the host answered; kept from then on.
    assert len(probes) == 3
    assert [body["think"] for body in seen] == [False, False, True, True]


async def test_questions_arriving_together_share_one_probe():
    probes: list[int] = []

    async def host(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/show":
            probes.append(1)
            await asyncio.sleep(0.01)
            return httpx.Response(200, json={"capabilities": ["completion"]})
        return httpx.Response(200, content=_lines({"message": {"content": "Yes."}, "done": True}))

    model = OllamaChatModel("http://ollama:11434", "qwen3:4b", transport=httpx.MockTransport(host))

    replies = await asyncio.gather(*(_say(model, *_MESSAGES) for _ in range(5)))

    assert replies == [["Yes."]] * 5
    assert len(probes) == 1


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


_SECRET = "/root/.ollama/models/blobs/sha256-1234"


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (
            httpx.Response(404, json={"error": f'model "qwen3:4b" not found in {_SECRET}'}),
            "The model qwen3:4b is not installed on the model host. Pull it there",
        ),
        (
            httpx.Response(500, json={"error": f"out of memory loading {_SECRET}"}),
            r"refused the request for qwen3:4b \(HTTP 500\)",
        ),
        (
            httpx.Response(502, content=f"<html>bad gateway {_SECRET}</html>".encode()),
            r"refused the request for qwen3:4b \(HTTP 502\)",
        ),
        (
            httpx.Response(400, json={"error": "invalid options"}),
            r"refused the request for qwen3:4b \(HTTP 400\)",
        ),
        (
            httpx.Response(200, content=f"<html>{_SECRET}</html>\n".encode()),
            "The host of the model qwen3:4b sent a reply that is not an Ollama stream",
        ),
        (httpx.Response(200, content=b"[1, 2]\n"), "not an Ollama stream"),
        (
            httpx.Response(200, content=_lines({"error": f"runner stopped at {_SECRET}"})),
            "The model qwen3:4b failed while answering",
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
async def test_what_the_host_answers_wrong_is_an_error_a_reader_can_act_on(
    response, message, caplog
):
    with (
        caplog.at_level(logging.WARNING, logger="infra.llm.ollama_chat"),
        pytest.raises(ChatModelError, match=message) as raised,
    ):
        await _say(_ollama(lambda request: response), *_MESSAGES)

    # The reader is told which model; where the host is and what it said is
    # for the log.
    assert "ollama:11434" not in str(raised.value)
    assert _SECRET not in str(raised.value)
    assert "http://ollama:11434" in caplog.text


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        (httpx.ConnectError("refused"), "The host of the model qwen3:4b did not answer."),
        (httpx.ReadTimeout("slow"), "The model qwen3:4b took too long to answer"),
    ],
    ids=["unreachable", "too slow"],
)
async def test_a_host_that_does_not_answer_is_an_error_too(failure, message):
    def handler(request: httpx.Request) -> httpx.Response:
        raise failure

    with pytest.raises(ChatModelError, match=message) as raised:
        await _say(_ollama(handler), *_MESSAGES)

    assert "ollama:11434" not in str(raised.value)


class _Endless(httpx.AsyncByteStream):
    """A reply the host never finishes, and whether the request was closed."""

    def __init__(self) -> None:
        self.closed = False

    async def __aiter__(self):
        while True:
            yield _lines({"message": {"content": "again "}, "done": False})

    async def aclose(self) -> None:
        self.closed = True


async def test_closing_the_reply_closes_the_request_to_the_host():
    body = _Endless()
    stream = _ollama(lambda request: httpx.Response(200, stream=body)).stream(list(_MESSAGES))

    assert await anext(stream) == "again "
    await stream.aclose()

    # Nobody reads any more: the model is not left writing.
    assert body.closed is True


@pytest.mark.parametrize(
    "model",
    [StubChatModel(), OllamaChatModel("http://ollama:11434", "qwen3:4b")],
    ids=["stub", "ollama"],
)
async def test_a_reply_is_a_generator_its_reader_can_close(model):
    stream = model.stream([ChatMessage("user", "Question: why?")], context_tokens=8192)

    assert inspect.isasyncgen(stream)
    await stream.aclose()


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

_CONFIG = AskModelConfig(enabled=True, ollama_host="http://ollama:11434", ollama_model="qwen3:4b")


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

    # Alone: no lexical ranker to fall back on, only one to narrow a long
    # outline before the model reads it.
    assert isinstance(ranker, PrefilteredRanker)
    assert isinstance(ranker._ranker, CrossEncoderRanker)
    assert ranker._ranker.model_id == "/models/granite"


def test_the_cross_encoder_asked_for_without_torch_leaves_ask_off(monkeypatch, caplog):
    _with(monkeypatch, ask_ranker="cross-encoder")
    monkeypatch.setattr(factories, "has_cross_encoder_deps", lambda: False)

    with caplog.at_level(logging.WARNING, logger=factories.__name__):
        ranker = factories.build_section_ranker()

    assert ranker is None
    assert "Ask is off" in caplog.text
    assert factories.describe_section_ranker(None) == "no section ranker"


def test_no_model_is_built_while_answers_are_off(monkeypatch):
    _with(monkeypatch, ask_provider="ollama")

    assert factories.build_chat_model(replace(_CONFIG, enabled=False)) is None


def test_the_model_is_built_on_the_configured_host(monkeypatch):
    _with(monkeypatch, ask_provider="ollama")

    model = factories.build_chat_model(_CONFIG)

    assert isinstance(model, OllamaChatModel)
    assert (model.model_id, model._host) == ("qwen3:4b", "http://ollama:11434")


def test_the_stub_is_built_whatever_the_model_settings_say(monkeypatch, caplog):
    _with(monkeypatch, ask_provider="stub")

    with caplog.at_level(logging.WARNING, logger=factories.__name__):
        model = factories.build_chat_model(replace(_CONFIG, enabled=False))

    assert isinstance(model, StubChatModel)
    assert "ASK_CHAT_MODEL=stub" in caplog.text

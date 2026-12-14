"""What went wrong with a model provider, said once for every adapter.

A failure is first told apart: the key refused, the model unknown, the rate
limit, too slow, out of reach, overloaded, or anything else. The adapters
then say it with `describe_failure`, from the table of whom it concerns:
the reader of an answer (`ANSWER_WORDING`), or the admin checking a key in
Settings (`CHECK_WORDING`), each worded again where a provider differs.
Neither says what the provider answered: that goes to the log, read with
`read_error_body`.
"""

from __future__ import annotations

import json
from enum import Enum, auto

import anthropic
import httpx

# Everything httpx raises for a request that did not go through: a bad
# address is not an `HTTPError`.
TRANSPORT_ERRORS = (httpx.HTTPError, httpx.InvalidURL)
# What the log keeps of an error body.
_LOG_CHARS = 200


class Failure(Enum):
    KEY_REFUSED = auto()
    MODEL_UNKNOWN = auto()
    RATE_LIMITED = auto()
    TIMEOUT = auto()
    UNREACHABLE = auto()
    OVERLOADED = auto()
    OTHER = auto()


def classify_status(status: int) -> Failure:
    """The failure an HTTP status from an OpenAI-style API stands for."""
    if status in (401, 403):
        return Failure.KEY_REFUSED
    if status == 404:
        return Failure.MODEL_UNKNOWN
    if status == 429:
        return Failure.RATE_LIMITED
    if status >= 500:
        return Failure.OVERLOADED
    return Failure.OTHER


def classify_transport_error(exc: Exception) -> Failure:
    """A request that did not go through: too slow, or out of reach."""
    return Failure.TIMEOUT if isinstance(exc, httpx.TimeoutException) else Failure.UNREACHABLE


def classify_anthropic_error(exc: anthropic.APIError) -> Failure:
    """The failure an error of Anthropic's SDK stands for. A timeout is a
    connection error to the SDK: it is told apart first."""
    if isinstance(exc, anthropic.APITimeoutError):
        return Failure.TIMEOUT
    if isinstance(exc, anthropic.APIConnectionError):
        return Failure.UNREACHABLE
    if isinstance(exc, anthropic.APIStatusError):
        return classify_status(exc.status_code)
    return Failure.OTHER


# Said to the reader of an answer. `{name}` is who runs the model.
ANSWER_WORDING: dict[Failure, str] = {
    Failure.KEY_REFUSED: (
        "{name} refused the API key for the model {model}. Check the key in Settings."
    ),
    Failure.MODEL_UNKNOWN: "{name} does not know the model {model}. Check the model in Settings.",
    Failure.RATE_LIMITED: (
        "The model {model} is rate limited for this key. Ask again in a moment."
    ),
    Failure.TIMEOUT: "The model {model} took too long to answer.",
    Failure.UNREACHABLE: (
        "{name} could not be reached for the model {model}. Check the network of the server."
    ),
    Failure.OVERLOADED: "{name} is overloaded ({model}). Ask again in a moment.",
    Failure.OTHER: "The model {model} failed while answering. See the server log.",
}

# Said to the admin who checks a key and a model in Settings.
CHECK_WORDING: dict[Failure, str] = {
    Failure.KEY_REFUSED: "{name} refused this API key.",
    Failure.MODEL_UNKNOWN: "{name} does not know the model {model}.",
    Failure.RATE_LIMITED: "This key is rate limited. Try again in a moment.",
    Failure.TIMEOUT: "{name} took too long to answer.",
    Failure.UNREACHABLE: "{name} could not be reached from the server.",
    Failure.OVERLOADED: "{name} could not check this key. See the server log.",
    Failure.OTHER: "{name} could not check this key. See the server log.",
}

# An OpenAI-style API answers 404 for a model the key cannot use as well,
# and 429 for an account out of quota: both are said.
OPENAI_ANSWER_WORDING: dict[Failure, str] = {
    **ANSWER_WORDING,
    Failure.MODEL_UNKNOWN: (
        "{name} does not know the model {model}, or this key cannot use it. "
        "Check the model in Settings."
    ),
    Failure.RATE_LIMITED: (
        "The model {model} is rate limited or out of quota for this key. "
        "Ask again in a moment, or check the account's billing."
    ),
}
OPENAI_CHECK_WORDING: dict[Failure, str] = {
    **CHECK_WORDING,
    Failure.MODEL_UNKNOWN: "{name} does not know the model {model}, or this key cannot use it.",
    Failure.RATE_LIMITED: "This key is rate limited or out of quota. Try again in a moment.",
}


# A local runtime is no provider out there: its host is the admin's to check.
LOCAL_ANSWER_WORDING: dict[Failure, str] = {
    **ANSWER_WORDING,
    Failure.UNREACHABLE: (
        "The host of the model {model} did not answer. Check the model host in Settings."
    ),
}


def describe_failure(
    failure: Failure, wording: dict[Failure, str], *, name: str, model: str
) -> str:
    """The failure in the words of `wording`: who runs the model, the model,
    and what to do. Never the key, nor what the provider answered."""
    return wording[failure].format(name=name, model=model)


def describe_transport_error(exc: Exception) -> str:
    """A request that did not go through, as a local runtime's step or
    result says it: httpx's own words, else the kind of error."""
    return str(exc) or type(exc).__name__


def read_error_message(body: bytes) -> str:
    """The message an error body carries: Ollama's `{"error": "…"}`, or
    OpenAI's `{"error": {"message": "…"}}`, which Gemini wraps in a list.
    Empty when it carries none or is not JSON."""
    try:
        payload = json.loads(body)
    except ValueError:
        return ""
    if isinstance(payload, list) and payload:
        payload = payload[0]
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, dict):
        error = error.get("message")
    return str(error) if error else ""


def read_error_body(body: bytes) -> str:
    """An error body for the log: its message, else its text, cut short."""
    message = read_error_message(body) or body.decode("utf-8", errors="replace").strip()
    return message[:_LOG_CHARS]

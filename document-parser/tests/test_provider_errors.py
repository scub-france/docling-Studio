"""The failures of a model provider, told apart and said once (audit 05-5.1)."""

from __future__ import annotations

import anthropic
import httpx
import pytest

from infra.llm.provider_errors import (
    ANSWER_WORDING,
    CHECK_WORDING,
    LOCAL_ANSWER_WORDING,
    OPENAI_ANSWER_WORDING,
    OPENAI_CHECK_WORDING,
    Failure,
    classify_anthropic_error,
    classify_status,
    classify_transport_error,
    describe_failure,
    describe_transport_error,
    read_error_body,
    read_error_message,
)

_REQUEST = httpx.Request("POST", "https://api.example.com/v1/chat")


@pytest.mark.parametrize(
    ("status", "failure"),
    [
        (401, Failure.KEY_REFUSED),
        (403, Failure.KEY_REFUSED),
        (404, Failure.MODEL_UNKNOWN),
        (429, Failure.RATE_LIMITED),
        (500, Failure.OVERLOADED),
        (529, Failure.OVERLOADED),
        (400, Failure.OTHER),
        (422, Failure.OTHER),
    ],
)
def test_a_status_says_what_failed(status, failure):
    assert classify_status(status) is failure


def test_a_request_that_did_not_go_through_was_too_slow_or_out_of_reach():
    assert classify_transport_error(httpx.ReadTimeout("slow")) is Failure.TIMEOUT
    assert classify_transport_error(httpx.ConnectError("down")) is Failure.UNREACHABLE
    assert classify_transport_error(httpx.InvalidURL("bad")) is Failure.UNREACHABLE


def _status_error(cls, status: int) -> anthropic.APIStatusError:
    return cls("api said no", response=httpx.Response(status, request=_REQUEST), body=None)


@pytest.mark.parametrize(
    ("error", "failure"),
    [
        (anthropic.APITimeoutError(request=_REQUEST), Failure.TIMEOUT),
        (anthropic.APIConnectionError(request=_REQUEST), Failure.UNREACHABLE),
        (_status_error(anthropic.AuthenticationError, 401), Failure.KEY_REFUSED),
        (_status_error(anthropic.PermissionDeniedError, 403), Failure.KEY_REFUSED),
        (_status_error(anthropic.NotFoundError, 404), Failure.MODEL_UNKNOWN),
        (_status_error(anthropic.RateLimitError, 429), Failure.RATE_LIMITED),
        (_status_error(anthropic.InternalServerError, 503), Failure.OVERLOADED),
        (_status_error(anthropic.BadRequestError, 400), Failure.OTHER),
    ],
)
def test_an_anthropic_error_says_what_failed(error, failure):
    assert classify_anthropic_error(error) is failure


@pytest.mark.parametrize(
    "wording",
    [
        ANSWER_WORDING,
        CHECK_WORDING,
        OPENAI_ANSWER_WORDING,
        OPENAI_CHECK_WORDING,
        LOCAL_ANSWER_WORDING,
    ],
)
def test_every_failure_has_its_words(wording):
    assert set(wording) == set(Failure)
    for failure in Failure:
        said = describe_failure(failure, wording, name="Acme", model="m-1")
        assert "{" not in said


def test_the_words_name_who_runs_the_model_and_the_model():
    said = describe_failure(Failure.KEY_REFUSED, ANSWER_WORDING, name="Acme", model="m-1")

    assert said == "Acme refused the API key for the model m-1. Check the key in Settings."


def test_an_openai_style_provider_says_more_about_a_404_and_a_429():
    model = describe_failure(Failure.MODEL_UNKNOWN, OPENAI_CHECK_WORDING, name="Acme", model="m")
    quota = describe_failure(Failure.RATE_LIMITED, OPENAI_ANSWER_WORDING, name="Acme", model="m")

    assert model == "Acme does not know the model m, or this key cannot use it."
    assert "out of quota" in quota


def test_a_check_that_meets_an_overloaded_provider_could_not_check():
    overloaded = describe_failure(Failure.OVERLOADED, CHECK_WORDING, name="Acme", model="m")

    assert overloaded == describe_failure(Failure.OTHER, CHECK_WORDING, name="Acme", model="m")


def test_a_local_host_out_of_reach_is_the_admin_s_to_check():
    said = describe_failure(Failure.UNREACHABLE, LOCAL_ANSWER_WORDING, name="Ollama", model="m")

    assert said == "The host of the model m did not answer. Check the model host in Settings."


def test_a_transport_error_says_httpx_s_words_or_its_kind():
    assert describe_transport_error(httpx.ConnectError("refused")) == "refused"
    assert describe_transport_error(httpx.ConnectError("")) == "ConnectError"


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (b'{"error": "model not found"}', "model not found"),
        (b'{"error": {"message": "bad key", "type": "auth"}}', "bad key"),
        (b'[{"error": {"message": "quota"}}]', "quota"),
        (b'{"detail": "nope"}', ""),
        (b"<html>502</html>", ""),
        (b"\xff\xfe", ""),
    ],
)
def test_the_message_of_an_error_body_in_any_of_its_shapes(body, message):
    assert read_error_message(body) == message


def test_an_error_body_for_the_log_is_its_message_else_its_text_cut_short():
    assert read_error_body(b'{"error": "model not found"}') == "model not found"
    assert read_error_body(b"  Bad Gateway \n") == "Bad Gateway"
    assert read_error_body(b"x" * 500) == "x" * 200
    assert read_error_body(b"") == ""

"""Tests for retries: which errors are retried, how long each wait is, and when to stop.

The errors are the Groq SDK's own classes, built the way the SDK builds them from an HTTP response.
Sleeps are recorded, never slept, and the random jitter is fixed, so each test is instant and exact.
"""

import httpx
import pytest
from groq import APITimeoutError, BadRequestError, InternalServerError, RateLimitError

from feedgap.gateway.retry import RateLimited, RetriesExhausted, RetryPolicy, call_with_retries

REQUEST = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")


def rate_limit(retry_after: str | None = None) -> RateLimitError:
    headers = {"retry-after": retry_after} if retry_after is not None else {}
    response = httpx.Response(429, headers=headers, request=REQUEST)
    return RateLimitError("Rate limit reached", response=response, body=None)


def server_error(status: int = 503) -> InternalServerError:
    response = httpx.Response(status, request=REQUEST)
    return InternalServerError("Service unavailable", response=response, body=None)


def bad_request() -> BadRequestError:
    response = httpx.Response(400, request=REQUEST)
    return BadRequestError("tool call validation failed", response=response, body=None)


def bad_request_with_code(code: str) -> BadRequestError:
    """A 400 whose JSON body names an error code, as Groq sends it and its SDK parses it."""
    body = {"error": {"message": "Parsing failed.", "type": "invalid_request_error", "code": code}}
    response = httpx.Response(400, json=body, request=REQUEST)
    return BadRequestError(f"Error code: 400 - {body}", response=response, body=body)


def unparsable_reply() -> BadRequestError:
    return bad_request_with_code("output_parse_failed")


class Script:
    """Raises or returns from `items` in order, counting calls."""

    def __init__(self, *items: object) -> None:
        self.items = list(items)
        self.calls = 0

    def __call__(self) -> str:
        item = self.items[self.calls]
        self.calls += 1
        if isinstance(item, Exception):
            raise item
        return str(item)


class Sleeps:
    def __init__(self) -> None:
        self.seconds: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.seconds.append(seconds)


POLICY = RetryPolicy(retries=3, max_wait_seconds=60)


def _call(script: Script, sleeps: Sleeps, policy: RetryPolicy = POLICY) -> tuple[str, int]:
    return call_with_retries(script, policy, sleep=sleeps, random=lambda: 0.5)


def test_two_rate_limits_then_a_reply_take_three_attempts_with_growing_waits() -> None:
    script, sleeps = Script(rate_limit(), rate_limit(), "reply"), Sleeps()

    value, attempts = _call(script, sleeps)

    assert value == "reply"
    assert attempts == 3
    assert len(sleeps.seconds) == 2
    assert sleeps.seconds[0] < sleeps.seconds[1]


def test_each_wait_is_at_least_the_providers_retry_after() -> None:
    script, sleeps = Script(rate_limit("7"), rate_limit("0.5"), "reply"), Sleeps()

    _call(script, sleeps)

    assert sleeps.seconds[0] >= 7
    assert sleeps.seconds[1] >= 2  # the backoff (1 s, then 2 s) when retry-after is shorter


def test_a_bad_request_is_not_retried() -> None:
    script, sleeps = Script(bad_request(), "never"), Sleeps()

    with pytest.raises(BadRequestError):
        _call(script, sleeps)

    assert script.calls == 1
    assert sleeps.seconds == []


def test_a_bad_request_with_another_error_code_is_not_retried() -> None:
    script, sleeps = Script(bad_request_with_code("tool_use_failed"), "never"), Sleeps()

    with pytest.raises(BadRequestError):
        _call(script, sleeps)

    assert script.calls == 1


def test_an_unparsable_reply_is_retried_once() -> None:
    script, sleeps = Script(unparsable_reply(), "reply"), Sleeps()

    assert _call(script, sleeps) == ("reply", 2)
    assert len(sleeps.seconds) == 1


def test_a_second_unparsable_reply_ends_the_call_with_retries_to_spare() -> None:
    script, sleeps = Script(unparsable_reply(), unparsable_reply(), "never"), Sleeps()

    with pytest.raises(RetriesExhausted) as raised:
        _call(script, sleeps)

    assert script.calls == 2
    assert raised.value.attempts == 2
    assert "output_parse_failed" in str(raised.value)


def test_an_unparsable_reply_after_a_rate_limit_still_gets_its_one_retry() -> None:
    script, sleeps = Script(rate_limit("1"), unparsable_reply(), "reply"), Sleeps()

    assert _call(script, sleeps) == ("reply", 3)


def test_with_no_retries_an_unparsable_reply_is_not_retried() -> None:
    script, sleeps = Script(unparsable_reply(), "never"), Sleeps()

    with pytest.raises(RetriesExhausted, match="1 attempt"):
        _call(script, sleeps, RetryPolicy(retries=0, max_wait_seconds=60))


def test_a_server_error_past_the_retry_limit_names_the_attempts_and_the_error() -> None:
    script, sleeps = Script(*[server_error()] * 4), Sleeps()

    with pytest.raises(RetriesExhausted) as raised:
        _call(script, sleeps)

    assert script.calls == 4
    assert raised.value.attempts == 4
    assert "4 attempts" in str(raised.value)
    assert "InternalServerError" in str(raised.value)
    assert "Service unavailable" in str(raised.value)


def test_a_timeout_is_retried() -> None:
    script, sleeps = Script(APITimeoutError(request=REQUEST), "reply"), Sleeps()

    assert _call(script, sleeps) == ("reply", 2)


def test_a_retry_after_longer_than_the_longest_wait_fails_at_once_naming_it() -> None:
    script, sleeps = Script(rate_limit("3600"), "never"), Sleeps()

    with pytest.raises(RateLimited) as raised:
        _call(script, sleeps)

    assert script.calls == 1
    assert sleeps.seconds == []
    assert raised.value.retry_after_seconds == 3600
    assert "3600" in str(raised.value)


def test_with_no_retries_a_rate_limit_is_raised_after_one_attempt() -> None:
    script, sleeps = Script(rate_limit("1"), "never"), Sleeps()

    with pytest.raises(RetriesExhausted, match="1 attempt"):
        _call(script, sleeps, RetryPolicy(retries=0, max_wait_seconds=60))


def test_each_retry_is_reported_with_its_attempt_error_and_wait() -> None:
    script, sleeps = Script(rate_limit("3"), "reply"), Sleeps()
    retries: list[tuple[int, str, float]] = []

    call_with_retries(
        script,
        POLICY,
        sleep=sleeps,
        random=lambda: 0.5,
        on_retry=lambda attempt, error, wait: retries.append((attempt, error, wait)),
    )

    assert len(retries) == 1
    attempt, error, wait = retries[0]
    assert attempt == 1
    assert "RateLimitError" in error
    assert wait == sleeps.seconds[0]

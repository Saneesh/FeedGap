"""Retries: try a failed model call again when the failure is likely to pass.

A rate limit (HTTP 429), a server error (5xx) and a timeout are retried; anything else, such as a
bad request (400), fails the same way every time, so it is raised at once. The one exception is a
400 with the error code `output_parse_failed`: the provider couldn't parse the model's reply (a
malformed tool call, say), and since the model writes something different each time, one more try
often works. It gets one retry per call, so a model that keeps failing this way still fails.

Each wait is `max(retry-after, base × 2^(attempt - 1))`, plus up to a quarter more at random
("jitter"), so parallel runs that failed together don't all retry at the same moment.

A `retry-after` longer than the longest wait means a daily limit: waiting it out would leave the
terminal hanging for hours, so the call fails at once with `RateLimited`, and a swarm stops its
batch to resume later.

The provider's error is read by its attributes, not its class, so no provider SDK is imported here.
The Groq SDK, like OpenAI's and Anthropic's, sets `status_code` and `response` (an httpx response
whose headers hold `retry-after`) and `body` (the parsed JSON of the error) on an HTTP error, and
names its timeout `APITimeoutError`.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

# The error code a provider sends with HTTP 400 when it couldn't parse the model's reply.
UNPARSABLE_CODE = "output_parse_failed"


class RateLimited(Exception):
    """The provider asked to wait longer than the gateway will: a daily limit, say."""

    def __init__(self, retry_after_seconds: float, error: str) -> None:
        super().__init__(
            f"The provider asks to wait {retry_after_seconds:g} seconds, longer than the gateway "
            f"waits; this is likely a daily limit. ({error})"
        )
        self.retry_after_seconds = retry_after_seconds


class RetriesExhausted(Exception):
    """The call still failed after every attempt the retry limit allows."""

    def __init__(self, attempts: int, error: str) -> None:
        noun = "attempt" if attempts == 1 else "attempts"
        super().__init__(f"The model call failed after {attempts} {noun}; last error: {error}")
        self.attempts = attempts


@dataclass(frozen=True)
class RetryPolicy:
    """`retries` more attempts after the first; waits from `base_seconds`, doubling each time.

    A `retry-after` above `max_wait_seconds` fails at once. The default, no retries and no limit
    on waits, is what a plain gateway uses.
    """

    retries: int = 0
    max_wait_seconds: float = math.inf
    base_seconds: float = 1.0
    jitter: float = 0.25


def call_with_retries[T](
    send: Callable[[], T],
    policy: RetryPolicy,
    *,
    sleep: Callable[[float], None],
    random: Callable[[], float],
    on_retry: Callable[[int, str, float], None] | None = None,
) -> tuple[T, int]:
    """Call `send` until it works, the error isn't retryable, or the retries run out.

    Returns the value and the number of attempts. `sleep` and `random` (a number from 0 to 1) are
    passed in so tests run instantly and exactly. `on_retry(attempt, error, wait)` is told about
    each retry before its wait, for the log. (`[T]` makes this generic: it returns whatever type
    `send` returns.)
    """
    attempt = 1
    unparsable_seen = False
    while True:
        try:
            return send(), attempt
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            if unparsable_reply(exc):
                if unparsable_seen:
                    raise RetriesExhausted(attempt, error) from exc
                unparsable_seen = True
            elif not retryable(exc):
                raise
            retry_after = retry_after_seconds(exc)
            if retry_after is not None and retry_after > policy.max_wait_seconds:
                raise RateLimited(retry_after, error) from exc
            if attempt > policy.retries:
                raise RetriesExhausted(attempt, error) from exc
            wait = _wait(policy, attempt, retry_after, random())
            if on_retry is not None:
                on_retry(attempt, error, wait)
            sleep(wait)
            attempt += 1


def retryable(error: BaseException) -> bool:
    """Whether a failure is worth retrying: a 429, a 5xx or a timeout."""
    status = status_code(error)
    if status is not None:
        return status == 429 or 500 <= status <= 599
    # A timeout has no HTTP status. The SDK's `APITimeoutError`, httpx's `TimeoutException` and
    # Python's `TimeoutError` all have "Timeout" in a class name on their way up (their MRO, the
    # list of classes they inherit from).
    return any("Timeout" in cls.__name__ for cls in type(error).__mro__)


def unparsable_reply(error: BaseException) -> bool:
    """Whether the provider couldn't parse the model's reply: HTTP 400 `output_parse_failed`.

    The SDK keeps the response's parsed JSON as `body`; Groq puts the code under `error.code`.
    """
    if status_code(error) != 400:
        return False
    body = _as_dict(getattr(error, "body", None))
    inner = _as_dict(body.get("error")) or body
    return inner.get("code") == UNPARSABLE_CODE


def _as_dict(value: object) -> dict[str, object]:
    """`value` if it is a dict, else an empty one. (`cast` tells pyright the key and value types,
    which a JSON body doesn't declare; it changes nothing at run time.)"""
    return cast(dict[str, object], value) if isinstance(value, dict) else {}


def status_code(error: BaseException) -> int | None:
    """The HTTP status of an error from a provider's SDK, or None when it has none."""
    status = getattr(error, "status_code", None)
    return status if isinstance(status, int) else None


def retry_after_seconds(error: BaseException) -> float | None:
    """The wait the provider asked for in its `retry-after` header, in seconds, if any.

    `retry-after-ms` is read first, as the SDKs do. A `retry-after` given as a date isn't used.
    """
    headers = getattr(getattr(error, "response", None), "headers", None)
    if headers is None:
        return None
    for name, scale in (("retry-after-ms", 1000.0), ("retry-after", 1.0)):
        text = headers.get(name)
        if text is None:
            continue
        try:
            seconds = float(text) / scale
        except ValueError:
            continue
        if math.isfinite(seconds) and seconds >= 0:
            return seconds
    return None


def _wait(policy: RetryPolicy, attempt: int, retry_after: float | None, random: float) -> float:
    backoff = policy.base_seconds * 2 ** (attempt - 1)
    return max(retry_after or 0.0, backoff) * (1 + policy.jitter * random)

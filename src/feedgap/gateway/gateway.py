"""The gateway's one entry point: `Gateway.call`.

A run makes every model call through `call`, never by calling the model itself. One `Gateway` is
shared by every run in the process, so whatever it keeps (the rate-limit window, the cache, each
run's spending) covers all runs together. The parts are added in turn: retries (`retry.py`), the
rate limit (`rate_limit.py`), the response cache (`cache.py`) and the budget (`budget.py`).

A `Gateway()` made with no parts just calls the model and prices the reply: what a run without a
gateway did before stage 5, and what most tests use.
"""

import random as random_module
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from langchain_core.messages import AIMessage, BaseMessage

from feedgap.config.model_ref import ModelRef
from feedgap.gateway.retry import RetryPolicy, call_with_retries
from feedgap.pricing.cost import call_cost
from feedgap.pricing.prices import ModelPrice
from feedgap.shop.run_context import RunContext


class ChatCall(Protocol):
    """What the gateway calls: a chat model with its tools bound, as `bind_tools` returns it.

    Any object with this `invoke` fits (a Protocol is matched by shape, not by base class), so tests
    pass a small fake.
    """

    def invoke(self, input: list[BaseMessage]) -> AIMessage: ...  # noqa: A002 - Runnable's name


@dataclass(frozen=True)
class CallContext:
    """Who is calling: the run and its context, plus the model and its tools.

    The model and the tools' fingerprint are part of what makes two calls the same call, for the
    cache; the rest labels the call in logs and spans.
    """

    run_id: str
    model: ModelRef
    tools_fingerprint: str
    run: RunContext


@dataclass(frozen=True)
class TokenCounts:
    """The tokens a reply reports. None when the provider didn't report a count."""

    input: int | None
    output: int | None
    reasoning: int | None
    cache_read: int | None


@dataclass(frozen=True)
class CallResult:
    """The reply and what it took to get it.

    `attempts` is how many times the call was sent: 1 when it worked first time, 0 when the reply
    came from the cache. `rate_limit_wait_seconds` is the time spent waiting for the shared rate
    limit. `cost` is in US dollars: None when the model is unpriced or a count is missing, 0 for a
    cached reply.
    """

    reply: AIMessage
    tokens: TokenCounts
    cost: Decimal | None
    attempts: int
    rate_limit_wait_seconds: float
    cached: bool


def token_counts(reply: AIMessage) -> TokenCounts:
    """The token counts in a reply's usage metadata, as langchain-core reports them."""
    usage = reply.usage_metadata
    if usage is None:
        return TokenCounts(input=None, output=None, reasoning=None, cache_read=None)
    output_details = usage.get("output_token_details")
    input_details = usage.get("input_token_details")
    return TokenCounts(
        input=usage["input_tokens"],
        output=usage["output_tokens"],
        reasoning=output_details.get("reasoning") if output_details else None,
        cache_read=input_details.get("cache_read") if input_details else None,
    )


class Gateway:
    """The one point every model call goes through. Shared by every run in the process.

    `sleep` and `random` are passed in so that tests never wait and their jitter is fixed.
    """

    def __init__(
        self,
        *,
        retry: RetryPolicy | None = None,
        sleep: Callable[[float], None] = time.sleep,
        random: Callable[[], float] = random_module.random,
    ) -> None:
        self._retry = retry or RetryPolicy()
        self._sleep = sleep
        self._random = random

    def call(
        self,
        model: ChatCall,
        messages: Sequence[BaseMessage],
        context: CallContext,
        price: ModelPrice | None,
    ) -> CallResult:
        """Send `messages` to `model` and return the reply with its cost and how it was got.

        `price` is the model's price, or None when it is unpriced. An error the call can't get past
        is raised to the caller, which ends the run.
        """
        # A lambda wraps the call so the retry loop can make it again with the same messages.
        reply, attempts = call_with_retries(
            lambda: model.invoke(list(messages)),
            self._retry,
            sleep=self._sleep,
            random=self._random,
        )
        tokens = token_counts(reply)
        return CallResult(
            reply=reply,
            tokens=tokens,
            cost=call_cost(
                price,
                input_tokens=tokens.input,
                output_tokens=tokens.output,
                cache_read_tokens=tokens.cache_read,
            ),
            attempts=attempts,
            rate_limit_wait_seconds=0.0,
            cached=False,
        )

"""The gateway's one entry point: `Gateway.call`.

A run makes every model call through `call`, never by calling the model itself. One `Gateway` is
shared by every run in the process, so whatever it keeps (the rate-limit window, the cache, each
run's spending) covers all runs together. The parts are added in turn: retries (`retry.py`), the
rate limit (`rate_limit.py`), the response cache (`cache.py`) and the budget (`budget.py`).

In replay mode (stage 6) the gateway answers every call from recorded replies by cache key and
never calls the model, so CI can rerun the chosen setup with no network and no API key.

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

from feedgap.gateway.budget import RunBudget, most_call_cost
from feedgap.gateway.cache import ResponseCache, cache_key
from feedgap.gateway.context import CallContext
from feedgap.gateway.estimate import estimated_input_tokens, image_tokens_for
from feedgap.gateway.rate_limit import RateLimiter
from feedgap.gateway.retry import RetryPolicy, call_with_retries
from feedgap.models.clients import MAX_OUTPUT_TOKENS, TEMPERATURE
from feedgap.pricing.cost import call_cost
from feedgap.pricing.prices import ModelPrice


class ChatCall(Protocol):
    """What the gateway calls: a chat model with its tools bound, as `bind_tools` returns it.

    Any object with this `invoke` fits (a Protocol is matched by shape, not by base class), so tests
    pass a small fake.
    """

    def invoke(self, input: list[BaseMessage]) -> AIMessage: ...  # noqa: A002 - Runnable's name


class CallObserver(Protocol):
    """Told, as they happen, what a call goes through before its reply: for the run's log.

    The model-call telemetry is one, so the events land between the call's start and its reply.
    """

    def waited(self, wait_seconds: float) -> None:
        """An attempt waited this long for room in the shared rate limit."""
        ...

    def retried(self, attempt: int, error: str, wait_seconds: float) -> None:
        """Attempt `attempt` failed with `error`; the next is sent after `wait_seconds`."""
        ...


class ReplySource(Protocol):
    """Recorded replies by cache key: a dict of them, or the response cache itself."""

    def get(self, key: str, /) -> AIMessage | None: ...


class Unrecorded(Exception):
    """Replay found no recorded reply for a call: what the model reads has changed since the
    recording, so the recorded conversation no longer happens."""

    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        super().__init__(
            f"No recorded reply for this call of run {run_id}: the recordings are out of date."
        )


# Told of every reply with its cache key and the call's context, whether replayed, cached or
# live: how `feedgap evals record` collects the chosen setup's replies.
ReplyHook = Callable[[str, CallContext, AIMessage], None]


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

    Each part is optional: without `limiter` there is no rate limit, and without `cache` every call
    goes to the provider, and without `budget` no run is capped. `max_output_tokens` is the client's
    cap on a reply, the most output a call can use. `sleep` and `random` are passed in so
    that tests never wait and their jitter is fixed.

    With `replay`, every call is answered from it by cache key, and the rate limit, retries, cache
    and budget are not used. `on_reply`, if given, is told of every reply with its cache key.
    """

    def __init__(
        self,
        *,
        retry: RetryPolicy | None = None,
        limiter: RateLimiter | None = None,
        cache: ResponseCache | None = None,
        budget: RunBudget | None = None,
        replay: ReplySource | None = None,
        on_reply: ReplyHook | None = None,
        max_output_tokens: int = MAX_OUTPUT_TOKENS,
        sleep: Callable[[float], None] = time.sleep,
        random: Callable[[], float] = random_module.random,
    ) -> None:
        self._retry = retry or RetryPolicy()
        self._limiter = limiter
        self._cache = cache
        self._budget = budget
        self._replay = replay
        self._on_reply = on_reply
        self._max_output_tokens = max_output_tokens
        # The settings every client is built with; part of what makes a call the same call.
        self._call_settings = {"temperature": TEMPERATURE, "max_tokens": max_output_tokens}
        self._sleep = sleep
        self._random = random

    def call_key(self, messages: Sequence[BaseMessage], context: CallContext) -> str:
        """The cache key of a call: the hash of everything the model reads, as `call` uses it."""
        return cache_key(messages, context, self._call_settings)

    def check_budget(
        self, messages: Sequence[BaseMessage], context: CallContext, price: ModelPrice | None
    ) -> None:
        """Raise `BudgetReached` if this call could take the run past its cap.

        `call` checks too; a run calls this first so that a refused call opens no model-call span.
        An unpriced model has no cap: its cost can't be known.
        """
        if self._budget is None or price is None or self._replay is not None:
            return
        most = most_call_cost(
            messages,
            tools_chars=context.tools_chars,
            max_output_tokens=self._max_output_tokens,
            price=price,
            image_tokens=image_tokens_for(context.model),
        )
        self._budget.check(context.run_id, most)

    def call(
        self,
        model: ChatCall,
        messages: Sequence[BaseMessage],
        context: CallContext,
        price: ModelPrice | None,
        observer: CallObserver | None = None,
    ) -> CallResult:
        """Send `messages` to `model` and return the reply with its cost and how it was got.

        `price` is the model's price, or None when it is unpriced. `observer`, if given, is told of
        each rate-limit wait and each retry. An error the call can't get past
        is raised to the caller, which ends the run; so is `BudgetReached`, before any call.
        In replay mode a call with no recorded reply raises `Unrecorded`.
        """
        if self._replay is not None:
            key = self.call_key(messages, context)
            return self._told(key, context, _replayed(self._replay, key, context, price))
        key = self.call_key(messages, context) if self._cache or self._on_reply else None
        if self._cache and key:
            cached = self._cache.get(key)
            if cached is not None:
                return self._told(key, context, _from_cache(cached))
        # A cached reply costs nothing, so only a call that will reach the provider is checked.
        self.check_budget(messages, context, price)
        estimate = (
            estimated_input_tokens(
                messages,
                tools_chars=context.tools_chars,
                image_tokens=image_tokens_for(context.model),
            )
            + self._max_output_tokens
        )
        waits: list[float] = []

        def attempt() -> AIMessage:
            """One try: wait for room in the rate limit, then send. Retries repeat this."""
            ticket = self._limiter.acquire(estimate) if self._limiter else None
            if ticket is not None:
                waits.append(ticket.wait_seconds)
                if observer and ticket.wait_seconds > 0:
                    observer.waited(ticket.wait_seconds)
            try:
                reply = model.invoke(list(messages))
            except Exception:
                # A failed try still counts as a request, but its tokens weren't used.
                if self._limiter and ticket:
                    self._limiter.settle(ticket, 0)
                raise
            if self._limiter and ticket:
                self._limiter.settle(ticket, _reported_total(token_counts(reply)))
            return reply

        reply, attempts = call_with_retries(
            attempt,
            self._retry,
            sleep=self._sleep,
            random=self._random,
            on_retry=observer.retried if observer else None,
        )
        if self._cache and key:
            self._cache.put(key, reply)
        tokens = token_counts(reply)
        cost = call_cost(
            price,
            input_tokens=tokens.input,
            output_tokens=tokens.output,
            cache_read_tokens=tokens.cache_read,
        )
        if self._budget and cost is not None:
            self._budget.add(context.run_id, cost)
        result = CallResult(
            reply=reply,
            tokens=tokens,
            cost=cost,
            attempts=attempts,
            rate_limit_wait_seconds=sum(waits),
            cached=False,
        )
        return self._told(key, context, result)

    def _told(self, key: str | None, context: CallContext, result: CallResult) -> CallResult:
        """`result`, after telling `on_reply` of it."""
        if self._on_reply and key:
            self._on_reply(key, context, result.reply)
        return result


def _replayed(
    replay: ReplySource, key: str, context: CallContext, price: ModelPrice | None
) -> CallResult:
    """A recorded reply, as if sent once with no wait, priced at today's `price` from the tokens
    it recorded: so a price change shows in replayed costs."""
    reply = replay.get(key)
    if reply is None:
        raise Unrecorded(context.run_id)
    tokens = token_counts(reply)
    cost = call_cost(
        price,
        input_tokens=tokens.input,
        output_tokens=tokens.output,
        cache_read_tokens=tokens.cache_read,
    )
    return CallResult(
        reply=reply, tokens=tokens, cost=cost, attempts=1, rate_limit_wait_seconds=0.0, cached=False
    )


def _reported_total(tokens: TokenCounts) -> int | None:
    """Input plus output tokens, as rate limits count them; None when either is unreported."""
    if tokens.input is None or tokens.output is None:
        return None
    return tokens.input + tokens.output


def _from_cache(reply: AIMessage) -> CallResult:
    """A cached reply: no attempt, no wait, no cost, but its own token counts, so a report can
    still say how big the call was."""
    return CallResult(
        reply=reply,
        tokens=token_counts(reply),
        cost=Decimal(0),
        attempts=0,
        rate_limit_wait_seconds=0.0,
        cached=True,
    )

"""Tests that a run's model calls go through the gateway, with the run's context."""

from collections.abc import Sequence
from decimal import Decimal

import httpx
from groq import InternalServerError
from langchain_core.messages import AIMessage, BaseMessage
from scripted_model import ScriptedChatModel, tool_reply
from test_agent_run import MISSION, MODEL, PICK, PROMPT, READ, SEARCH, fake_clock, fake_timer
from test_run_cost import PRICES

from feedgap.gateway.budget import RunBudget
from feedgap.gateway.context import CallContext
from feedgap.gateway.gateway import CallObserver, CallResult, ChatCall, Gateway
from feedgap.gateway.rate_limit import RateLimiter
from feedgap.gateway.retry import RetryPolicy
from feedgap.pricing.prices import ModelPrice
from feedgap.shop.agent import Outcome, run_shopper
from feedgap.shop.view import FeedView


def server_error() -> InternalServerError:
    """A 503 as the Groq SDK raises it."""
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    response = httpx.Response(503, request=request)
    return InternalServerError("Service unavailable", response=response, body=None)


class RecordingGateway(Gateway):
    """A plain gateway that also keeps each call's context and price."""

    def __init__(self) -> None:
        super().__init__()
        self.contexts: list[CallContext] = []
        self.prices: list[ModelPrice | None] = []

    def call(
        self,
        model: ChatCall,
        messages: Sequence[BaseMessage],
        context: CallContext,
        price: ModelPrice | None,
        observer: CallObserver | None = None,
    ) -> CallResult:
        self.contexts.append(context)
        self.prices.append(price)
        return super().call(model, messages, context, price, observer)


def test_every_model_call_goes_through_the_gateway_with_the_runs_context(view: FeedView) -> None:
    gateway = RecordingGateway()
    model = ScriptedChatModel(
        replies=[
            tool_reply(SEARCH, input_tokens=1200, output_tokens=60),
            tool_reply(READ, input_tokens=1000, output_tokens=500),
            tool_reply(PICK, input_tokens=800, output_tokens=40),
        ]
    )

    record = run_shopper(
        model,
        MODEL,
        PROMPT,
        MISSION,
        view,
        prices=PRICES,
        clock=fake_clock(),
        timer=fake_timer(),
        gateway=gateway,
    )

    assert len(gateway.contexts) == len(record.steps) == 3
    for context in gateway.contexts:
        assert context.run_id == record.run_id
        assert context.model == MODEL
        assert context.tools_fingerprint == record.tools_fingerprint
        assert context.run.merchant_id == "demo"
        assert context.run.runner == "agent"
    assert gateway.prices == [PRICES.price_for("groq", "test-model")] * 3
    # The step's cost is the gateway's.
    assert record.steps[0].cost == Decimal("0.00072")
    assert [step.attempts for step in record.steps] == [1, 1, 1]


def test_a_server_error_past_the_retry_limit_ends_the_run_naming_the_attempts(
    view: FeedView,
) -> None:
    errors: list[AIMessage | Exception] = [server_error(), server_error(), server_error()]
    gateway = Gateway(
        retry=RetryPolicy(retries=2, max_wait_seconds=60), sleep=lambda _: None, random=lambda: 0
    )

    record = run_shopper(
        ScriptedChatModel(replies=[tool_reply(SEARCH), *errors]),
        MODEL,
        PROMPT,
        MISSION,
        view,
        clock=fake_clock(),
        timer=fake_timer(),
        gateway=gateway,
    )

    assert record.outcome is Outcome.ERROR
    assert len(record.steps) == 1
    assert record.error is not None
    assert "3 attempts" in record.error
    assert "InternalServerError" in record.error


def test_a_wait_for_the_rate_limit_is_recorded_on_its_step(view: FeedView) -> None:
    now = [0.0]

    def sleep(seconds: float) -> None:
        now[0] += seconds

    limiter = RateLimiter(rpm=2, tpm=1_000_000, clock=lambda: now[0], sleep=sleep)
    model = ScriptedChatModel(replies=[tool_reply(SEARCH), tool_reply(READ), tool_reply(PICK)])

    record = run_shopper(
        model,
        MODEL,
        PROMPT,
        MISSION,
        view,
        clock=fake_clock(),
        timer=fake_timer(),
        gateway=Gateway(limiter=limiter),
    )

    assert [step.rate_limit_wait_seconds for step in record.steps] == [0, 0, 60]


def test_a_run_stopped_by_its_cap_ends_budget_keeping_its_steps(view: FeedView) -> None:
    price = ModelPrice(input=Decimal("0.50"), output=Decimal("2.00"))
    prices = PRICES.model_copy(update={"models": {"groq:test-model": price}})
    gateway = Gateway(budget=RunBudget(Decimal("0.001")), max_output_tokens=100)
    model = ScriptedChatModel(
        replies=[tool_reply(SEARCH, input_tokens=1000, output_tokens=150), tool_reply(READ)]
    )

    record = run_shopper(
        model,
        MODEL,
        PROMPT,
        MISSION,
        view,
        prices=prices,
        clock=fake_clock(),
        timer=fake_timer(),
        gateway=gateway,
    )

    assert record.outcome is Outcome.BUDGET
    assert len(record.steps) == 1
    assert len(model.received) == 1
    assert record.error is not None
    assert "budget" in record.error

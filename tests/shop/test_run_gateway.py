"""Tests that a run's model calls go through the gateway, with the run's context."""

from collections.abc import Sequence
from decimal import Decimal

from langchain_core.messages import BaseMessage
from scripted_model import ScriptedChatModel, tool_reply
from test_agent_run import MISSION, MODEL, PICK, PROMPT, READ, SEARCH, fake_clock, fake_timer
from test_run_cost import PRICES

from feedgap.gateway.gateway import CallContext, CallResult, ChatCall, Gateway
from feedgap.pricing.prices import ModelPrice
from feedgap.shop.agent import run_shopper
from feedgap.shop.view import FeedView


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
    ) -> CallResult:
        self.contexts.append(context)
        self.prices.append(price)
        return super().call(model, messages, context, price)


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

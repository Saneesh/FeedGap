"""A minimal stand-in for a chat model with tools bound: replies, or raises, from a script.

The gateway only calls `invoke`, so these tests need nothing more. Every list is the script, in
order; an exception in it is raised instead of replied.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from langchain_core.messages import AIMessage, BaseMessage

from feedgap.config.model_ref import ModelRef
from feedgap.gateway.context import CallContext
from feedgap.pricing.prices import ModelPrice
from feedgap.shop.run_context import RunContext

MODEL = ModelRef(provider="groq", model_id="test-model")
PRICE = ModelPrice(input=Decimal("0.50"), cached_input=Decimal("0.25"), output=Decimal("2.00"))


def reply(text: str = "ok", input_tokens: int = 1000, output_tokens: int = 100) -> AIMessage:
    return AIMessage(
        content=text,
        usage_metadata={
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
        },
    )


@dataclass
class FakeModel:
    script: list[AIMessage | Exception]
    received: list[list[BaseMessage]] = field(default_factory=list)

    def invoke(self, input: list[BaseMessage]) -> AIMessage:  # noqa: A002 - Runnable's own name
        self.received.append(list(input))
        item = self.script[len(self.received) - 1]
        if isinstance(item, Exception):
            raise item
        return item


def context(
    run_id: str = "run-1", repeat: int | None = None, reasoning_effort: str | None = None
) -> CallContext:
    return CallContext(
        run_id=run_id,
        model=MODEL,
        tools_fingerprint="t" * 64,
        tools_chars=0,
        run=RunContext(
            runner="agent", persona_id=None, batch_id=None, repeat=repeat, merchant_id="demo"
        ),
        reasoning_effort=reasoning_effort,
    )

"""Fake models and listings for the fix tests, so no test calls a real model.

`ScriptedModel` replies from a script, one reply per call, as `tests/shop/scripted_model.py` does
for the shopper. It is repeated here because pytest puts only each test's own folder on the import
path.
"""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import ConfigDict, Field, SkipValidation

from feedgap.catalog.product import Attribute, Product
from feedgap.config.model_ref import ModelRef
from feedgap.fix.critic import CRITIC_PROMPT_ID
from feedgap.fix.fixer import FIXER_PROMPT_ID
from feedgap.fix.jobs import FixJob
from feedgap.fix.loop import RoleModel
from feedgap.gateway.retry import RateLimited
from feedgap.pricing.prices import ModelPrice, PriceFile
from feedgap.prompts.loader import load_prompt
from feedgap.scan.gaps import GapKind

FIXER_REF = ModelRef(provider="groq", model_id="openai/gpt-oss-20b")
CRITIC_REF = ModelRef(provider="groq", model_id="critic-model")

PRODUCT = Product(
    product_id="DW-016",
    category="dishwasher",
    title="Brightwell Studio Dishwasher",
    bullets=("Noise: 42 dB",),
    description="It fits a W565×H870×D600mm space. Place settings 11.",
    attributes={"width": Attribute()},
)
JOB = FixJob(merchant_id="demo", product_id="DW-016", field="width", gap_kind=GapKind.MISSING)

GOOD = {
    "found": True,
    "value": "565",
    "unit": "mm",
    "source": "description",
    "quote": "W565×H870×D600mm",
}
DEPTH = GOOD | {"value": "600"}
NOT_FOUND = {"found": False, "reason": "No width is stated."}


class ScriptedModel(BaseChatModel):
    """Returns `replies` in order, one per call; an exception in the list is raised instead."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    replies: SkipValidation[list[AIMessage | Exception]]
    received: list[list[BaseMessage]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "ScriptedModel":
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        call = len(self.received)
        self.received.append(list(messages))
        if call >= len(self.replies):
            raise AssertionError(
                f"Model called {call + 1} times; the script has {len(self.replies)}."
            )
        reply = self.replies[call]
        if isinstance(reply, Exception):
            raise reply
        return ChatResult(generations=[ChatGeneration(message=reply)])


def call_reply(
    name: str, args: dict[str, Any], *, tokens: tuple[int, int] = (100, 20)
) -> AIMessage:
    """A reply calling tool `name` once, with usage shaped the way langchain-groq reports it."""
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": "call-1", "type": "tool_call"}],
        usage_metadata={
            "input_tokens": tokens[0],
            "output_tokens": tokens[1],
            "total_tokens": sum(tokens),
        },
    )


def answer(args: dict[str, Any]) -> AIMessage:
    return call_reply("submit_answer", args)


def verdict(accept: bool, reason: str = "Because.") -> AIMessage:
    return call_reply("submit_verdict", {"accept": accept, "reason": reason})


def roles(
    fixer: list[AIMessage | Exception], critic: list[AIMessage | Exception]
) -> tuple[RoleModel, RoleModel, ScriptedModel, ScriptedModel]:
    """The two roles with scripted models, and the models, to count and read their calls."""
    fixer_model = ScriptedModel(replies=fixer)
    critic_model = ScriptedModel(replies=critic)
    return (
        RoleModel(model=fixer_model, ref=FIXER_REF, prompt=load_prompt(FIXER_PROMPT_ID)),
        RoleModel(model=critic_model, ref=CRITIC_REF, prompt=load_prompt(CRITIC_PROMPT_ID)),
        fixer_model,
        critic_model,
    )


def prices(input_price: str = "0.075", output_price: str = "0.30") -> PriceFile:
    """A price file pricing both fake models, in dollars per million tokens."""
    price = ModelPrice(input=Decimal(input_price), output=Decimal(output_price))
    return PriceFile(
        version="test",
        checked_on=date(2026, 12, 28),
        source="test",
        models={"groq:openai/gpt-oss-20b": price, "groq:critic-model": price},
    )


class ListingFixer(BaseChatModel):
    """A Fixer that proposes the width from `W565×H870×D600mm`, and answers not found otherwise.

    With `limited_at`, that call (counting from 1) fails as the provider's daily limit.
    """

    calls: list[str] = Field(default_factory=list)
    limited_at: int | None = None

    @property
    def _llm_type(self) -> str:
        return "listing-fixer"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "ListingFixer":
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        request = str(messages[1].content)
        self.calls.append(request.splitlines()[0])
        if self.limited_at == len(self.calls):
            raise RateLimited(864, "429 Too Many Requests")
        stated = "Field: width" in request and "W565×H870×D600mm" in request
        reply = answer(GOOD if stated else NOT_FOUND)
        return ChatResult(generations=[ChatGeneration(message=reply)])


class AcceptingCritic(BaseChatModel):
    """A Critic that accepts every claim."""

    @property
    def _llm_type(self) -> str:
        return "accepting-critic"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "AcceptingCritic":
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=verdict(True, "Stated."))])

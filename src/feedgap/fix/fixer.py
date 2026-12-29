"""The Fixer's side of a fix job: what it is shown, and how round 2 tells it what was wrong.

The Fixer sees only what a merchant's listing shows a shopper: the title, bullet points and
description, plus the field it must find. It never sees the product's other attribute values, the
gap scan's detail or an answer key, so a value it proposes can only come from the text it can quote
(fixer spec, "What the Fixer is shown").

The Fixer answers by calling one tool, `submit_answer`, whose arguments are `SubmitAnswer`. One
tool with a `found` flag is simpler for a small model than a choice of two tools (design.md,
decision 2). An answer that can't be read is `Unreadable`: the loop treats it as a failed evidence
check, so round 2 can correct it.

Libraries:
- `langchain-core`'s message classes are the conversation the gateway sends. A `ToolMessage`
  answers one tool call by its ID, which is how the model is told its `submit_answer` was refused.
- `pydantic` checks the tool's arguments and gives each problem a readable message.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Self

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from feedgap.catalog.product import Product
from feedgap.fix.claim import Answer, Claim, NotFound
from feedgap.fix.vision import Transcript
from feedgap.packs.pack import FieldSpec
from feedgap.prompts.loader import Prompt

FIXER_PROMPT_ID = "fixer/v1"
# An image job's Fixer prompt (stage 8): fixer/v1 plus the `image` source. A text job keeps v1, so
# stage 7's calls replay from the response cache unchanged (design.md, decision 6).
FIXER_IMAGE_PROMPT_ID = "fixer/v2"
# The heading the transcript sits under: the Fixer is told a model made that text, not the merchant.
TRANSCRIPT_HEADING = (
    "Spec image transcript (a model transcribed this text from the product's spec image):"
)
SUBMIT_ANSWER = "submit_answer"
_FOUND_PARTS = ("value", "unit", "source", "quote")


class SubmitAnswer(BaseModel):
    """Submit the field's value with its evidence, or say that the text doesn't state it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    found: bool = Field(description="true if the text states the value, false if it doesn't.")
    value: Decimal | None = Field(default=None, description="The number, such as 59.5.")
    unit: str | None = Field(default=None, description="The unit the text uses, such as cm.")
    source: str | None = Field(default=None, description="title, bullets or description.")
    quote: str | None = Field(
        default=None, description="The text that states the value, copied exactly."
    )
    reason: str | None = Field(default=None, description="When not found: one sentence saying why.")

    # `mode="after"` runs once every field is checked, so it can check the fields together.
    @model_validator(mode="after")
    def _parts_for_the_answer(self) -> Self:
        if self.found:
            missing = [name for name in _FOUND_PARTS if getattr(self, name) is None]
            if missing:
                needed = " and ".join(f"a {name}" for name in missing)
                raise ValueError(f"a found answer needs {needed}")
        elif not self.reason:
            raise ValueError("a not found answer needs a reason")
        return self


class SubmitImageAnswer(SubmitAnswer):
    """Submit the field's value with its evidence, or say that the text doesn't state it."""

    # Only the description changes: the model is told `image` is a source too. The text job's
    # schema keeps its own description, so its tool fingerprint, and stage 7's cache keys, hold.
    source: str | None = Field(
        default=None, description="title, bullets, description or image (the transcript)."
    )


def answer_schema(*, image_job: bool) -> type[SubmitAnswer]:
    """The `submit_answer` tool's arguments for a text job or an image job."""
    return SubmitImageAnswer if image_job else SubmitAnswer


@dataclass(frozen=True)
class Unreadable:
    """A reply the loop can't use as an answer, and why: it counts as a failed check."""

    reason: str


def parse_answer(reply: AIMessage) -> Answer | Unreadable:
    """The Fixer's answer from its reply's one `submit_answer` call."""
    calls = [call for call in reply.tool_calls if call["name"] == SUBMIT_ANSWER]
    if not calls:
        return Unreadable(reason=f"The answer has no {SUBMIT_ANSWER} call.")
    if len(calls) > 1:
        return Unreadable(reason=f"Call {SUBMIT_ANSWER} once, not {len(calls)} times.")
    try:
        answer = SubmitAnswer.model_validate(calls[0]["args"])
    except ValidationError as error:
        return Unreadable(reason=f"Invalid {SUBMIT_ANSWER} arguments: {describe_errors(error)}.")
    if not answer.found:
        return NotFound(reason=answer.reason or "")
    # The validator above has made sure these are set; the `or` only satisfies the type checker.
    return Claim(
        value=answer.value or Decimal(0),
        unit=answer.unit or "",
        source=answer.source or "",
        quote=answer.quote or "",
    )


def describe_errors(error: ValidationError) -> str:
    """Each problem as `field: message`, or just the message for a rule over several fields."""
    parts: list[str] = []
    for detail in error.errors():
        message = str(detail["msg"]).removeprefix("Value error, ")
        location = ".".join(str(part) for part in detail["loc"])
        parts.append(f"{location}: {message}" if location else message)
    return "; ".join(parts)


def fixer_messages(
    prompt: Prompt, spec: FieldSpec, product: Product, transcript: Transcript | None = None
) -> tuple[BaseMessage, ...]:
    """Round 1: the Fixer's prompt, then one message with the field and the listing's text.

    In an image job (stage 8) the message ends with the image's transcript under a heading saying a
    model made it. The image itself is never sent to the Fixer: it stays on the text model, and its
    quote can be checked against the transcript by code.
    """
    request = _request(spec, product)
    if transcript is not None:
        request += f"\n\n{TRANSCRIPT_HEADING}\n{transcript.text}"
    return (SystemMessage(content=prompt.text), HumanMessage(content=request))


def retry_messages(
    messages: tuple[BaseMessage, ...], reply: AIMessage, reasons: tuple[str, ...]
) -> tuple[BaseMessage, ...]:
    """Round 2: round 1's conversation, its reply, and every reason the answer was refused.

    Keeping round 1 in the conversation lets the Fixer correct its claim rather than start over
    (design.md, decision 6). Each tool call in the reply gets an answer, since the provider refuses
    a conversation with an unanswered tool call. A reply with no tool call gets a user message.
    """
    refusal = (
        "Your answer was refused:\n"
        + "\n".join(f"- {reason}" for reason in reasons)
        + "\nAnswer again with submit_answer: correct the claim, or answer not found."
    )
    if not reply.tool_calls:
        return (*messages, reply, HumanMessage(content=refusal))
    answers = tuple(
        ToolMessage(content=refusal, tool_call_id=call["id"] or "") for call in reply.tool_calls
    )
    return (*messages, reply, *answers)


def field_line(spec: FieldSpec) -> str:
    """The field as both the Fixer and the Critic see it, such as `width, a length, in cm`."""
    return f"{spec.name.replace('_', ' ')}, a {spec.kind}, in {spec.unit}"


def listing_text(product: Product) -> str:
    """The parts of the listing a shopper reads, labelled as the claim's `source` names them."""
    bullets = "\n".join(f"- {bullet}" for bullet in product.bullets) or "(none)"
    return (
        f"Title: {product.title}\n"
        f"Bullet points:\n{bullets}\n"
        f"Description:\n{product.description or '(none)'}"
    )


def _request(spec: FieldSpec, product: Product) -> str:
    category = product.category.replace("_", " ")
    return (
        f"Product {product.product_id}, a {category}.\n"
        f"Field: {field_line(spec)}.\n"
        "\n"
        f"{listing_text(product)}"
    )

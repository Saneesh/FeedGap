"""The Critic: an independent second reading of a claim that passed the evidence check.

The Critic starts a fresh conversation. It sees the field, the claim, its quote and the listing's
text, and nothing of the Fixer's messages or reasoning: a judge that reads the Fixer's argument
tends to agree with it (design.md, decision 4). It answers by calling one tool, `submit_verdict`.

A verdict that can't be read counts as a reject, because the safe failure is no proposal.

The image Critic (stage 8) judges a claim quoting the spec image's transcript. It sees the field,
the claim and the image itself, never the transcript: the transcript is what a misread would
corrupt, so a fresh reading of the image is the independent check (design.md, decision 3). It runs
on the `vision` role's model, records its calls under the role `critic`, and gives the same verdict.
"""

from dataclasses import dataclass

from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from feedgap.catalog.product import Product
from feedgap.config.roles import Role
from feedgap.fix.claim import Claim
from feedgap.fix.fixer import describe_errors, field_line, listing_text
from feedgap.fix.vision import SpecImage, image_block
from feedgap.packs.pack import FieldSpec
from feedgap.packs.units import plain
from feedgap.prompts.loader import Prompt

CRITIC_PROMPT_ID = "critic/v1"
SUBMIT_VERDICT = "submit_verdict"

IMAGE_CRITIC_PROMPT_ID = "image_critic/v1"
# The image Critic reads images, so it runs on the vision role's model; its calls are still the
# Critic's, so the proposals file and the traces record them under the role `critic`.
IMAGE_CRITIC_MODEL_ROLE = Role.VISION
IMAGE_CRITIC_RECORD_ROLE = "critic"
# Whether the image Critic is made to call `submit_verdict` (True), or left to choose ("auto").
# Groq documents tool calls with images only with "auto", but the live probe (task 5.1, design.md
# decision 4) found it accepts a forced tool with an image, so the verdict is forced. With "auto" a
# reply with no tool call would be a reject, so either way the safe failure is no proposal.
IMAGE_CRITIC_FORCES_TOOL = True


class SubmitVerdict(BaseModel):
    """Accept or reject the claimed value, with one sentence saying why."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    accept: bool = Field(description="true to accept the claim, false to reject it.")
    reason: str = Field(description="One sentence saying why.")


@dataclass(frozen=True)
class Verdict:
    """The Critic's decision on one claim."""

    accept: bool
    reason: str


def critic_messages(
    prompt: Prompt, spec: FieldSpec, claim: Claim, product: Product
) -> tuple[BaseMessage, ...]:
    """The Critic's prompt, then one message with the field, the claim and the listing's text."""
    category = product.category.replace("_", " ")
    request = (
        f"Product {product.product_id}, a {category}.\n"
        f"Field: {field_line(spec)}.\n"
        f"Claimed value: {plain(claim.value)} {claim.unit}, from the {claim.source}.\n"
        f'Quote: "{claim.quote}"\n'
        "\n"
        f"{listing_text(product)}"
    )
    return (SystemMessage(content=prompt.text), HumanMessage(content=request))


def image_critic_messages(
    prompt: Prompt, spec: FieldSpec, claim: Claim, product: Product, image: SpecImage
) -> tuple[BaseMessage, ...]:
    """The image Critic's prompt, then one message: the field and the claim, then the image.

    No transcript, listing text or earlier round goes in, only the claim's own quote.
    """
    category = product.category.replace("_", " ")
    request = (
        f"Product {product.product_id}, a {category}.\n"
        f"Field: {field_line(spec)}.\n"
        f"Claimed value: {plain(claim.value)} {claim.unit}, from the spec image.\n"
        f'Quote: "{claim.quote}"'
    )
    content: list[str | dict[str, object]] = [
        {"type": "text", "text": request},
        image_block(image),
    ]
    return (SystemMessage(content=prompt.text), HumanMessage(content=content))


def bind_tool(
    model: BaseChatModel, tool: BaseTool, *, forced: bool = True
) -> Runnable[LanguageModelInput, AIMessage]:
    """The model bound to its one tool, made to call it (`forced`) or left to choose ("auto").

    The Fixer and the stage 7 Critic are always forced, so each call gets its one answer. The
    image Critic is forced only if `IMAGE_CRITIC_FORCES_TOOL` says so.
    """
    return model.bind_tools([tool], tool_choice=tool.name if forced else "auto")


def parse_verdict(reply: AIMessage) -> Verdict:
    """The verdict from the reply's one `submit_verdict` call; anything else is a reject."""
    calls = [call for call in reply.tool_calls if call["name"] == SUBMIT_VERDICT]
    if len(calls) != 1:
        problem = f"no {SUBMIT_VERDICT} call" if not calls else f"{len(calls)} verdicts"
        return _unreadable(problem)
    try:
        verdict = SubmitVerdict.model_validate(calls[0]["args"])
    except ValidationError as error:
        return _unreadable(describe_errors(error))
    return Verdict(accept=verdict.accept, reason=verdict.reason)


def _unreadable(problem: str) -> Verdict:
    return Verdict(accept=False, reason=f"The Critic's verdict couldn't be read: {problem}.")

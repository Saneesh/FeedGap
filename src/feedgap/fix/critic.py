"""The Critic: an independent second reading of a claim that passed the evidence check.

The Critic starts a fresh conversation. It sees the field, the claim, its quote and the listing's
text, and nothing of the Fixer's messages or reasoning: a judge that reads the Fixer's argument
tends to agree with it (design.md, decision 4). It answers by calling one tool, `submit_verdict`.

A verdict that can't be read counts as a reject, because the safe failure is no proposal.
"""

from dataclasses import dataclass

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from feedgap.catalog.product import Product
from feedgap.fix.claim import Claim
from feedgap.fix.fixer import describe_errors, field_line, listing_text
from feedgap.packs.pack import FieldSpec
from feedgap.packs.units import plain
from feedgap.prompts.loader import Prompt

CRITIC_PROMPT_ID = "critic/v1"
SUBMIT_VERDICT = "submit_verdict"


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

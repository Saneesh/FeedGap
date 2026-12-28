"""The Fixer's side of a fix job: what it is shown, and how round 2 tells it what was wrong.

The Fixer sees only what a merchant's listing shows a shopper: the title, bullet points and
description, plus the field it must find. It never sees the product's other attribute values, the
gap scan's detail or an answer key, so a value it proposes can only come from the text it can quote
(fixer spec, "What the Fixer is shown").

Libraries: `langchain-core`'s message classes are the conversation the gateway sends. A
`ToolMessage` answers one tool call by its ID, which is how the model is told its `submit_answer`
was refused.
"""

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from feedgap.catalog.product import Product
from feedgap.packs.pack import FieldSpec
from feedgap.prompts.loader import Prompt

FIXER_PROMPT_ID = "fixer/v1"


def fixer_messages(prompt: Prompt, spec: FieldSpec, product: Product) -> tuple[BaseMessage, ...]:
    """Round 1: the Fixer's prompt, then one message with the field and the listing's text."""
    return (SystemMessage(content=prompt.text), HumanMessage(content=_request(spec, product)))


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

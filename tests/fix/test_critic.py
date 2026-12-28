from decimal import Decimal
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from feedgap.catalog.product import Product
from feedgap.fix.claim import Claim
from feedgap.fix.critic import (
    CRITIC_PROMPT_ID,
    SubmitVerdict,
    Verdict,
    critic_messages,
    parse_verdict,
)
from feedgap.fix.fixer import parse_answer
from feedgap.packs.pack import load_packs
from feedgap.prompts.loader import load_prompt

PROMPT = load_prompt(CRITIC_PROMPT_ID)
WIDTH = load_packs()["dishwasher"].field("width")
PRODUCT = Product(
    product_id="DW-005",
    category="dishwasher",
    title="Brightwell Studio Dishwasher",
    bullets=("Noise: 42 dB",),
    description="It fits a W565×H870×D600mm space.",
)
CLAIM = Claim(value=Decimal("565"), unit="mm", source="description", quote="W565×H870×D600mm")


def verdict_reply(*calls: dict[str, Any]) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {"name": "submit_verdict", "args": args, "id": f"v-{n}"} for n, args in enumerate(calls)
        ],
    )


def test_the_critic_sees_the_prompt_then_the_field_the_claim_and_the_listing() -> None:
    system, request = critic_messages(PROMPT, WIDTH, CLAIM, PRODUCT)

    assert isinstance(system, SystemMessage)
    assert system.content == PROMPT.text
    assert isinstance(request, HumanMessage)
    assert request.content == (
        "Product DW-005, a dishwasher.\n"
        "Field: width, a length, in cm.\n"
        "Claimed value: 565 mm, from the description.\n"
        'Quote: "W565×H870×D600mm"\n'
        "\n"
        "Title: Brightwell Studio Dishwasher\n"
        "Bullet points:\n"
        "- Noise: 42 dB\n"
        "Description:\n"
        "It fits a W565×H870×D600mm space."
    )


def test_none_of_the_fixers_reasoning_reaches_the_critic() -> None:
    fixer_reply = AIMessage(
        content="FIXER-THOUGHT: the width is surely 565.",
        additional_kwargs={"reasoning_content": "FIXER-REASONING"},
        tool_calls=[
            {
                "name": "submit_answer",
                "args": {
                    "found": True,
                    "value": "565",
                    "unit": "mm",
                    "source": "description",
                    "quote": "W565×H870×D600mm",
                },
                "id": "call-1",
            }
        ],
    )
    claim = parse_answer(fixer_reply)
    assert isinstance(claim, Claim)

    sent = "\n".join(str(message) for message in critic_messages(PROMPT, WIDTH, claim, PRODUCT))

    assert "FIXER" not in sent


def test_the_verdict_tool_needs_accept_and_reason() -> None:
    assert set(SubmitVerdict.model_json_schema()["required"]) == {"accept", "reason"}


def test_an_accept() -> None:
    reply = verdict_reply({"accept": True, "reason": "The quote gives W565 as the width."})

    assert parse_verdict(reply) == Verdict(accept=True, reason="The quote gives W565 as the width.")


def test_a_reject() -> None:
    reply = verdict_reply({"accept": False, "reason": "The quote gives the depth, not the width."})

    assert parse_verdict(reply) == Verdict(
        accept=False, reason="The quote gives the depth, not the width."
    )


def test_an_unreadable_verdict_is_a_reject_saying_so() -> None:
    assert parse_verdict(verdict_reply({"accept": "maybe"})) == Verdict(
        accept=False,
        reason="The Critic's verdict couldn't be read: accept: Input should be a valid boolean, "
        "unable to interpret input; reason: Field required.",
    )


def test_no_verdict_call_is_a_reject_saying_so() -> None:
    assert parse_verdict(AIMessage(content="Looks fine.")) == Verdict(
        accept=False, reason="The Critic's verdict couldn't be read: no submit_verdict call."
    )

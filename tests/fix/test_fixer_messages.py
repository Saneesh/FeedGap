from decimal import Decimal

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from feedgap.catalog.product import Attribute, Product
from feedgap.fix.fixer import FIXER_PROMPT_ID, fixer_messages, retry_messages
from feedgap.fix.jobs import fix_jobs
from feedgap.packs.pack import load_packs
from feedgap.prompts.loader import load_prompt
from feedgap.synth.generate import generate_catalog
from feedgap.synth.plant import ProblemKind

PACKS = load_packs()
PROMPT = load_prompt(FIXER_PROMPT_ID)
PRODUCT = Product(
    product_id="WM-014",
    category="washing_machine",
    title="Brightwell Drum Washer",
    bullets=("Capacity: 9 kg", "Quick wash"),
    description="A big drum for a family.",
    attributes={
        "height": Attribute(value=Decimal("84.37"), unit="cm"),
        "width": Attribute(),
    },
)


def text_of(messages: tuple[BaseMessage, ...]) -> str:
    return "\n".join(str(message.content) for message in messages)


def test_round_one_is_the_prompt_then_the_field_and_the_listing() -> None:
    system, request = fixer_messages(PROMPT, PACKS["washing_machine"].field("width"), PRODUCT)

    assert isinstance(system, SystemMessage)
    assert system.content == PROMPT.text
    assert isinstance(request, HumanMessage)
    assert request.content == (
        "Product WM-014, a washing machine.\n"
        "Field: width, a length, in cm.\n"
        "\n"
        "Title: Brightwell Drum Washer\n"
        "Bullet points:\n"
        "- Capacity: 9 kg\n"
        "- Quick wash\n"
        "Description:\n"
        "A big drum for a family."
    )


def test_other_attribute_values_are_not_shown() -> None:
    messages = fixer_messages(PROMPT, PACKS["washing_machine"].field("width"), PRODUCT)

    assert "84.37" not in text_of(messages)


def test_no_answer_key_value_reaches_the_fixer_on_a_generated_catalog() -> None:
    catalog = generate_catalog(seed=7, count=60)
    products = {product.product_id: product for product in catalog.products}
    hidden = [
        problem
        for problem in catalog.problems
        if problem.kind in (ProblemKind.MISSING_IMAGE, ProblemKind.MISSING_NOWHERE)
    ]
    jobs = {(job.product_id, job.field) for job in fix_jobs(catalog.products, PACKS)}

    for problem in hidden:
        assert (problem.product_id, problem.field) in jobs
        product = products[problem.product_id]
        spec = PACKS[product.category].field(problem.field)
        sent = text_of(fixer_messages(PROMPT, spec, product))
        assert f"{problem.true_value} {spec.unit}" not in sent, problem


def test_round_two_adds_round_ones_reply_and_every_reason_as_the_tool_result() -> None:
    first = fixer_messages(PROMPT, PACKS["washing_machine"].field("width"), PRODUCT)
    reply = AIMessage(
        content="",
        tool_calls=[{"name": "submit_answer", "args": {"found": True}, "id": "call-1"}],
    )

    messages = retry_messages(first, reply, ("The quote is empty.", "'kg' is a mass."))

    assert messages[:3] == (*first, reply)
    (result,) = messages[3:]
    assert isinstance(result, ToolMessage)
    assert result.tool_call_id == "call-1"
    assert result.content == (
        "Your answer was refused:\n"
        "- The quote is empty.\n"
        "- 'kg' is a mass.\n"
        "Answer again with submit_answer: correct the claim, or answer not found."
    )


def test_round_two_after_a_reply_with_no_tool_call_asks_in_a_user_message() -> None:
    first = fixer_messages(PROMPT, PACKS["washing_machine"].field("width"), PRODUCT)
    reply = AIMessage(content="The width is 60 cm.")

    messages = retry_messages(first, reply, ("No submit_answer call.",))

    assert messages[2] == reply
    assert isinstance(messages[3], HumanMessage)
    assert "- No submit_answer call." in str(messages[3].content)

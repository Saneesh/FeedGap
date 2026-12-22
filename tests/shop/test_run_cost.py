"""The run record's cost per step, price version, fingerprints and code version."""

from datetime import date
from decimal import Decimal

from scripted_model import ScriptedChatModel, tool_reply
from test_agent_run import MISSION, MODEL, PICK, PROMPT, READ, SEARCH, fake_clock, fake_timer

from feedgap.pricing.prices import ModelPrice, PriceFile
from feedgap.prompts.loader import Prompt
from feedgap.shop.agent import RunRecord, run_shopper
from feedgap.shop.agent_tools import shopper_tools
from feedgap.shop.view import FeedView
from feedgap.telemetry.fingerprints import prompt_fingerprint, tools_fingerprint

PRICES = PriceFile(
    version="test-prices-1",
    checked_on=date(2026, 12, 22),
    source="https://example.com/pricing",
    models={
        "groq:test-model": ModelPrice(
            input=Decimal("0.50"), cached_input=Decimal("0.25"), output=Decimal("2.00")
        )
    },
)


def _replies() -> ScriptedChatModel:
    return ScriptedChatModel(
        replies=[
            tool_reply(SEARCH, input_tokens=1200, output_tokens=60, cache_read_tokens=1000),
            tool_reply(READ, input_tokens=1000, output_tokens=500),
            tool_reply(PICK),  # no usage reported
        ]
    )


def _run(view: FeedView, prices: PriceFile | None, prompt: Prompt = PROMPT) -> RunRecord:
    return run_shopper(
        _replies(),
        MODEL,
        prompt,
        MISSION,
        view,
        prices=prices,
        clock=fake_clock(),
        timer=fake_timer(),
        code_version=lambda: "0.1.0@1a2b3c4+dirty",
    )


def test_each_step_costs_its_tokens_at_the_models_price(view: FeedView) -> None:
    record = _run(view, PRICES)

    assert [step.cost for step in record.steps] == [
        Decimal("0.00047"),
        Decimal("0.0015"),
        None,
    ]
    assert record.price_version == "test-prices-1"


def test_without_prices_every_cost_is_empty(view: FeedView) -> None:
    record = _run(view, None)

    assert all(step.cost is None for step in record.steps)
    assert record.price_version is None


def test_an_unlisted_model_has_empty_costs(view: FeedView) -> None:
    unlisted = PRICES.model_copy(update={"models": {}})

    record = _run(view, unlisted)

    assert all(step.cost is None for step in record.steps)
    assert record.price_version == "test-prices-1"


def test_record_holds_fingerprints_and_code_version(view: FeedView) -> None:
    record = _run(view, PRICES)

    assert record.prompt_fingerprint == prompt_fingerprint(PROMPT.text)
    assert record.tools_fingerprint == tools_fingerprint(shopper_tools(view, MISSION))
    assert record.code_version == "0.1.0@1a2b3c4+dirty"


def test_prompt_text_one_word_apart_changes_only_the_prompt_fingerprint(view: FeedView) -> None:
    edited = Prompt(id=PROMPT.id, text=PROMPT.text.replace("AI", "online"))

    first, second = _run(view, PRICES), _run(view, PRICES, prompt=edited)

    assert first.prompt_fingerprint != second.prompt_fingerprint
    assert first.tools_fingerprint == second.tools_fingerprint
    assert _run(view, PRICES).prompt_fingerprint == first.prompt_fingerprint

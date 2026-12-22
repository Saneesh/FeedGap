"""Tests for building the gateway from its settings."""

from decimal import Decimal
from pathlib import Path

from fake_model import PRICE, FakeModel, context, reply
from langchain_core.messages import HumanMessage

from feedgap.gateway.build import build_gateway
from feedgap.gateway.settings import GatewaySettings


def settings(tmp_path: Path, *, cache: bool) -> GatewaySettings:
    return GatewaySettings(
        run_budget=Decimal("0.02"),
        batch_budget=Decimal("0.50"),
        rate_rpm=30,
        rate_tpm=8000,
        retries=3,
        max_wait_seconds=60,
        cache=cache,
        cache_path=tmp_path / "cache" / "responses.sqlite",
    )


def test_the_cache_setting_turns_the_cache_on_and_off(tmp_path: Path) -> None:
    messages = [HumanMessage("A 45 cm dishwasher, please.")]
    for cache, calls in ((True, 1), (False, 2)):
        gateway = build_gateway(settings(tmp_path / str(cache), cache=cache))
        model = FakeModel([reply(), reply()])

        gateway.call(model, messages, context(), PRICE)
        gateway.call(model, messages, context(), PRICE)

        assert len(model.received) == calls

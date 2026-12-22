"""`feedgap prices`: the prices to enter in Phoenix so it shows FeedGap's cost."""

import re
import socket
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from typer.testing import CliRunner

from feedgap import cli
from feedgap.pricing.prices import ModelPrice, PriceFile, load_shipped_prices

runner = CliRunner()

PRICES = PriceFile(
    version="test-1",
    checked_on=date(2026, 12, 22),
    source="https://example.com/pricing",
    models={
        "groq:vendor/model-3.8b": ModelPrice(
            input=Decimal("0.80"), cached_input=Decimal("0.40"), output=Decimal("4.00")
        ),
        "groq:plain-model": ModelPrice(input=Decimal("0.17"), output=Decimal("0.36")),
    },
)


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test that opens a network connection."""

    def refuse_connection(*args: Any, **kwargs: Any) -> socket.socket:
        raise AssertionError("feedgap prices must not open a network connection")

    monkeypatch.setattr(socket, "socket", refuse_connection)
    monkeypatch.setattr(socket, "create_connection", refuse_connection)


@pytest.fixture
def test_prices(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "load_shipped_prices", lambda: PRICES)


@pytest.mark.usefixtures("test_prices")
def test_prices_prints_version_date_and_one_line_per_model() -> None:
    result = runner.invoke(cli.app, ["prices"])

    assert result.exit_code == 0, result.output
    assert "test-1" in result.output
    assert "2026-12-22" in result.output
    model_lines = [line for line in result.output.splitlines() if line.lstrip().startswith("^")]
    assert len(model_lines) == 2
    dotted = next(line for line in model_lines if "model-3" in line)
    assert dotted.split()[0] == r"^vendor/model-3\.8b$"
    assert "groq" in dotted
    assert all(price in dotted for price in ("0.80", "0.40", "4.00"))
    plain = next(line for line in model_lines if "plain-model" in line)
    assert plain.split()[0] == "^plain-model$"
    assert all(price in plain for price in ("0.17", "0.36"))


@pytest.mark.usefixtures("test_prices")
def test_each_pattern_matches_only_its_own_model_id() -> None:
    result = runner.invoke(cli.app, ["prices"])

    pattern = next(line.split()[0] for line in result.output.splitlines() if "model-3" in line)
    assert re.fullmatch(pattern, "vendor/model-3.8b")
    assert not re.fullmatch(pattern, "vendor/model-3x8b")
    assert not re.search(pattern, "vendor/model-3.8b-preview")


def test_prices_lists_every_shipped_model() -> None:
    result = runner.invoke(cli.app, ["prices"])

    assert result.exit_code == 0, result.output
    model_lines = [line for line in result.output.splitlines() if line.lstrip().startswith("^")]
    assert len(model_lines) == len(load_shipped_prices().models)

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from feedgap.pricing.prices import PriceError, load_price_file


def _write(folder: Path, models: dict[str, Any]) -> Path:
    path = folder / "prices.json"
    document = {
        "version": "2026-12-22",
        "checked_on": "2026-12-22",
        "source": "https://example.com/pricing",
        "currency": "USD",
        "models": models,
    }
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_valid_file_loads(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "groq:model-a": {"input": "0.50", "cached_input": "0.25", "output": "2.00"},
            "groq:model-b": {"input": "0.10", "output": "0.30"},
        },
    )

    prices = load_price_file(path)

    assert prices.version == "2026-12-22"
    assert prices.checked_on == date(2026, 12, 22)
    assert prices.source == "https://example.com/pricing"
    model_a = prices.models["groq:model-a"]
    assert model_a.input == Decimal("0.50")
    assert model_a.cached_input == Decimal("0.25")
    assert model_a.output == Decimal("2.00")
    assert prices.models["groq:model-b"].cached_input is None


def test_price_for_looks_up_by_provider_and_model_id(tmp_path: Path) -> None:
    path = _write(tmp_path, {"groq:model-a": {"input": "0.50", "output": "2.00"}})

    prices = load_price_file(path)

    assert prices.price_for("groq", "model-a") == prices.models["groq:model-a"]
    assert prices.price_for("groq", "unknown") is None


def test_negative_and_missing_prices_are_all_reported(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        {
            "groq:negative": {"input": "0.50", "output": "-1"},
            "groq:no-input": {"output": "2.00"},
        },
    )

    with pytest.raises(PriceError) as caught:
        load_price_file(path)

    problems = "\n".join(caught.value.problems)
    assert len(caught.value.problems) == 2
    assert "groq:negative" in problems
    assert "output" in problems
    assert "groq:no-input" in problems
    assert "input" in problems


def test_model_without_provider_fails(tmp_path: Path) -> None:
    path = _write(tmp_path, {"model-a": {"input": "0.50", "output": "2.00"}})

    with pytest.raises(PriceError) as caught:
        load_price_file(path)

    assert caught.value.problems == ("Model 'model-a' must be written <provider>:<model-id>.",)

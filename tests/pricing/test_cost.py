from decimal import Decimal

from feedgap.pricing.cost import call_cost, decimal_text, total_cost
from feedgap.pricing.prices import ModelPrice

PRICE = ModelPrice(input=Decimal("0.50"), cached_input=Decimal("0.25"), output=Decimal("2.00"))


def test_cost_with_cache_reads_is_exact() -> None:
    cost = call_cost(PRICE, input_tokens=1200, output_tokens=60, cache_read_tokens=1000)

    # 200 × 0.50 + 1,000 × 0.25 + 60 × 2.00 = 470, per million tokens.
    assert cost == Decimal("0.00047")


def test_cost_without_cache_reads() -> None:
    cost = call_cost(PRICE, input_tokens=1000, output_tokens=500, cache_read_tokens=None)

    assert cost == Decimal("0.0015")


def test_cache_reads_cost_the_input_price_when_no_cached_price() -> None:
    price = ModelPrice(input=Decimal("0.50"), output=Decimal("2.00"))

    cost = call_cost(price, input_tokens=1200, output_tokens=60, cache_read_tokens=1000)

    # 200 × 0.50 + 1,000 × 0.50 + 60 × 2.00 = 720, per million tokens.
    assert cost == Decimal("0.00072")


def test_unpriced_model_has_no_cost() -> None:
    assert call_cost(None, input_tokens=1200, output_tokens=60, cache_read_tokens=0) is None


def test_missing_token_counts_give_no_cost() -> None:
    assert call_cost(PRICE, input_tokens=None, output_tokens=60, cache_read_tokens=0) is None
    assert call_cost(PRICE, input_tokens=1200, output_tokens=None, cache_read_tokens=0) is None


def test_total_cost_adds_step_costs() -> None:
    assert total_cost([Decimal("0.00047"), Decimal("0.0015")]) == Decimal("0.00197")


def test_total_cost_is_empty_when_any_step_has_no_cost() -> None:
    assert total_cost([Decimal("0.00047"), None]) is None
    assert total_cost([]) is None


def test_decimal_text_has_no_trailing_zeros_or_exponent() -> None:
    assert decimal_text(Decimal("0.0004700")) == "0.00047"
    assert decimal_text(Decimal("1E-7")) == "0.0000001"
    assert decimal_text(Decimal("12.50")) == "12.5"

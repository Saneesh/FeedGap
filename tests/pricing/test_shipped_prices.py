from feedgap.pricing.prices import load_shipped_prices


def test_shipped_price_file_loads_with_groq_models() -> None:
    prices = load_shipped_prices()

    assert prices.version
    assert prices.source.startswith("https://")
    assert prices.currency == "USD"
    assert any(name.startswith("groq:") for name in prices.models)


def test_shipped_cached_prices_are_below_input_prices() -> None:
    prices = load_shipped_prices()

    for price in prices.models.values():
        if price.cached_input is not None:
            assert price.cached_input < price.input

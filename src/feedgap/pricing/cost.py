"""The cost in US dollars of one model call, from its token counts and the model's price."""

from decimal import Decimal

from feedgap.pricing.prices import ModelPrice

TOKENS_PER_PRICE_UNIT = Decimal(1_000_000)


def call_cost(
    price: ModelPrice | None,
    *,
    input_tokens: int | None,
    output_tokens: int | None,
    cache_read_tokens: int | None,
) -> Decimal | None:
    """The call's cost, or None when the model is unpriced or a token count is missing.

    Uncached input tokens cost the input price, cache reads the cached input price (the input
    price when none is listed), and output tokens, which include reasoning, the output price.
    """
    if price is None or input_tokens is None or output_tokens is None:
        return None
    cached = cache_read_tokens or 0
    cached_price = price.input if price.cached_input is None else price.cached_input
    total = (
        (input_tokens - cached) * price.input + cached * cached_price + output_tokens * price.output
    )
    return total / TOKENS_PER_PRICE_UNIT

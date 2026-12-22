"""The cost in US dollars of one model call, from its token counts and the model's price."""

from collections.abc import Iterable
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


def total_cost(costs: Iterable[Decimal | None]) -> Decimal | None:
    """The sum of step costs, or None when there are none or any one is unknown."""
    known = list(costs)
    if not known or any(cost is None for cost in known):
        return None
    return sum((cost for cost in known if cost is not None), Decimal(0))


def decimal_text(value: Decimal) -> str:
    """A cost as plain decimal text, such as "0.00047": no trailing zeros and no exponent."""
    # `normalize` drops trailing zeros (0.0004700 → 0.00047) but may switch to an exponent
    # (1E-7); format "f" always writes plain digits.
    return format(value.normalize(), "f")

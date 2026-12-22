"""The text `feedgap prices` prints: FeedGap's prices, ready to enter in Phoenix."""

from feedgap.pricing.prices import ModelPrice, PriceFile

# Characters with a special meaning in a regular expression. Only these are escaped, so a
# pattern stays readable: "qwen3.8" becomes "qwen3\.8", and "-" or "/" are left as they are.
_REGEX_SPECIAL = set(r".^$*+?()[]{}|\\")


def phoenix_pattern(model_id: str) -> str:
    """A name pattern that matches exactly `model_id`, for Phoenix's Settings → Models."""
    escaped = "".join(f"\\{char}" if char in _REGEX_SPECIAL else char for char in model_id)
    return f"^{escaped}$"


def prices_report(prices: PriceFile) -> list[str]:
    """One header block, then one line per model: pattern, provider and the three prices."""
    rows = [_row(name, price) for name, price in sorted(prices.models.items())]
    widths = [max(len(row[column]) for row in rows) for column in range(2)] if rows else [0, 0]
    return [
        f"Prices version {prices.version}, checked {prices.checked_on.isoformat()}",
        f"Source: {prices.source}",
        f"{prices.currency} per million tokens. In Phoenix, open Settings → Models and add one",
        "model per line, with this name pattern, provider and prices:",
        "",
        *(
            f"  {pattern:<{widths[0]}}  {provider:<{widths[1]}}  {prices_text}"
            for pattern, provider, prices_text in rows
        ),
    ]


def _row(name: str, price: ModelPrice) -> tuple[str, str, str]:
    provider, _, model_id = name.partition(":")
    cached = "none" if price.cached_input is None else str(price.cached_input)
    prices_text = f"input {price.input}  cached input {cached}  output {price.output}"
    return phoenix_pattern(model_id), provider, prices_text

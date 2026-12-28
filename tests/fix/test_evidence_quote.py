from decimal import Decimal

import pytest

from feedgap.catalog.product import Product
from feedgap.fix.claim import Claim
from feedgap.fix.evidence import quote_reason


def product() -> Product:
    return Product(
        product_id="DW-005",
        category="dishwasher",
        title="Brightwell Studio Dishwasher 60 cm",
        bullets=("Noise: 42 dB", "Place settings: 12"),
        description="It fits a w565 ×  d600mm space.\nPlace settings 11.",
    )


def claim(source: str, quote: str) -> Claim:
    return Claim(value=Decimal("565"), unit="mm", source=source, quote=quote)


@pytest.mark.parametrize(
    ("source", "quote"),
    [
        ("description", "W565 × D600mm"),
        ("description", "space. place settings"),
        ("title", "Dishwasher 60 cm"),
        ("bullets", "Noise: 42 dB"),
    ],
)
def test_a_quote_in_its_source_is_found_ignoring_case_and_spacing(source: str, quote: str) -> None:
    assert quote_reason(claim(source, quote), product()) is None


def test_a_quote_that_isnt_in_its_source_fails_naming_the_source() -> None:
    reason = quote_reason(claim("description", "Width: 60 cm"), product())

    assert reason == "The quote 'Width: 60 cm' isn't in the description."


def test_a_quote_from_another_source_fails() -> None:
    reason = quote_reason(claim("title", "Noise: 42 dB"), product())

    assert reason == "The quote 'Noise: 42 dB' isn't in the title."


def test_a_bullets_quote_must_sit_within_one_bullet() -> None:
    reason = quote_reason(claim("bullets", "42 dB Place settings"), product())

    assert reason == "The quote '42 dB Place settings' isn't in any one bullet point."


def test_an_unknown_source_fails() -> None:
    reason = quote_reason(claim("price", "Noise: 42 dB"), product())

    assert reason == "'price' isn't a source; use title, bullets or description."


def test_an_empty_quote_fails() -> None:
    assert quote_reason(claim("description", "  "), product()) == "The quote is empty."

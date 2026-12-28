from decimal import Decimal

import pytest

from feedgap.fix.claim import Claim
from feedgap.fix.evidence import number_reason


def claim(value: str, quote: str) -> Claim:
    return Claim(value=Decimal(value), unit="cm", source="description", quote=quote)


@pytest.mark.parametrize(
    ("value", "quote"),
    [
        ("600", "W600×D650mm"),
        ("600.0", "W600×D650mm"),
        ("600", "Width: 600.0 mm"),
        ("86", "86 cm"),
        ("57.5", "Depth 57.5 cm"),
        ("650", "W600×D650mm"),
    ],
)
def test_the_claimed_number_is_in_the_quote(value: str, quote: str) -> None:
    assert number_reason(claim(value, quote)) is None


@pytest.mark.parametrize(
    ("value", "quote"),
    [
        ("60", "W600×D650mm"),
        ("60", "600 mm"),
        ("57", "Depth 57.5 cm"),
        ("5", "Depth 57.5 cm"),
        ("60", "Width: sixty cm"),
    ],
)
def test_a_number_the_quote_doesnt_state_fails(value: str, quote: str) -> None:
    assert number_reason(claim(value, quote)) == f"The quote doesn't state {value}."

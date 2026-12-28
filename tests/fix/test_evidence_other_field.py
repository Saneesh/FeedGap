from decimal import Decimal

import pytest

from feedgap.fix.claim import Claim
from feedgap.fix.evidence import other_field_reason
from feedgap.packs.pack import load_packs

PACK = load_packs()["dishwasher"]


def claim(value: str, unit: str, quote: str) -> Claim:
    return Claim(value=Decimal(value), unit=unit, source="description", quote=quote)


def test_a_width_claim_quoting_the_height_fails_naming_height() -> None:
    reason = other_field_reason(claim("85", "cm", "Height: 85 cm"), PACK.field("width"), PACK)

    assert reason == "The quote gives 85 cm as the height, not the width."


def test_a_width_claim_quoting_the_depth_of_a_compact_form_fails() -> None:
    reason = other_field_reason(claim("650", "mm", "W600×D650mm"), PACK.field("width"), PACK)

    assert reason == "The quote gives 650 mm as the depth, not the width."


@pytest.mark.parametrize(
    ("field", "value", "unit", "quote"),
    [
        ("width", "600", "mm", "W600×D650mm"),
        ("depth", "65", "cm", "W600×D650mm"),
        ("width", "60", "cm", "W60 x D60 cm"),
        ("width", "86", "cm", "86 cm"),
        ("width", "85", "inch", "Height: 85 cm"),
    ],
)
def test_claims_this_rule_lets_through(field: str, value: str, unit: str, quote: str) -> None:
    assert other_field_reason(claim(value, unit, quote), PACK.field(field), PACK) is None

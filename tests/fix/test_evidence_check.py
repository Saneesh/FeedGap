from decimal import Decimal

from feedgap.catalog.product import Product
from feedgap.fix.claim import Claim, NotFound
from feedgap.fix.evidence import CheckResult, check_claim
from feedgap.packs.pack import load_packs

PACK = load_packs()["dishwasher"]
PRODUCT = Product(
    product_id="DW-005",
    category="dishwasher",
    title="Brightwell Studio Dishwasher",
    description="It fits a W565×H870×D600mm space.",
)


def test_a_claim_with_good_evidence_passes() -> None:
    claim = Claim(value=Decimal("565"), unit="mm", source="description", quote="W565×H870×D600mm")

    result = check_claim(claim, PRODUCT, PACK, "width")

    assert result == CheckResult(reasons=())
    assert result.passed


def test_not_found_passes_with_nothing_checked() -> None:
    assert check_claim(NotFound(reason="No width given."), PRODUCT, PACK, "width").passed


def test_every_reason_is_listed_in_rule_order() -> None:
    claim = Claim(value=Decimal("60"), unit="kg", source="description", quote="Width: 60 cm")

    result = check_claim(claim, PRODUCT, PACK, "width")

    assert not result.passed
    assert result.reasons == (
        "The quote 'Width: 60 cm' isn't in the description.",
        "'kg' is a mass, not a length.",
    )


def test_the_depth_given_as_width_fails_on_the_other_field_rule() -> None:
    claim = Claim(value=Decimal("600"), unit="mm", source="description", quote="W565×H870×D600mm")

    result = check_claim(claim, PRODUCT, PACK, "width")

    assert result.reasons == ("The quote gives 600 mm as the depth, not the width.",)


def test_the_same_input_twice_gives_equal_results() -> None:
    claim = Claim(value=Decimal("9"), unit="cm", source="title", quote="nothing")

    assert check_claim(claim, PRODUCT, PACK, "width") == check_claim(claim, PRODUCT, PACK, "width")

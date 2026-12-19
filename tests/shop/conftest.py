"""A small hand-written feed for the shopper tool tests.

pytest loads `conftest.py` automatically: its fixtures are available to every test in this folder.
"""

from decimal import Decimal

import pytest

from feedgap.catalog.product import Attribute, Product
from feedgap.packs.pack import load_packs
from feedgap.shop.view import FeedView


def _dishwasher(product_id: str, width: Attribute, **extra: object) -> Product:
    return Product.model_validate(
        {
            "product_id": product_id,
            "category": "dishwasher",
            "title": f"Dishwasher {product_id}",
            "attributes": {"width": width, "noise": Attribute(value=Decimal(44), unit="dB")},
        }
        | extra
    )


def _cm(value: str) -> Attribute:
    return Attribute(value=Decimal(value), unit="cm")


@pytest.fixture
def view() -> FeedView:
    products = (
        _dishwasher("DW-005", _cm("60")),
        _dishwasher("DW-001", _cm("44.5")),
        _dishwasher("DW-003", _cm("45")),
        _dishwasher("DW-002", _cm("45.5")),
        # Width only in the description: the attribute is empty.
        _dishwasher("DW-004", Attribute(), description="Compact: W450×D600mm, 9 place settings."),
        # Implausible: 4.5 cm is outside the pack's 40-65 cm range.
        _dishwasher("DW-006", _cm("4.5")),
        # Unusable unit: a width in kilograms.
        _dishwasher("DW-007", Attribute(value=Decimal(44), unit="kg")),
        _dishwasher(
            "DW-008",
            _cm("42"),
            bullets=("Quiet: 44 dB", "Fits a 45 cm gap"),
            description="A slimline dishwasher.",
            images=("images/DW-008-spec.png",),
        ),
        Product(product_id="RF-001", category="refrigerator", title="Fridge freezer"),
    )
    return FeedView.of(products, load_packs())

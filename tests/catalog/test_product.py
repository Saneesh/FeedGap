from decimal import Decimal

import pytest
from pydantic import ValidationError

from feedgap.catalog.product import Attribute, Product


def make_product(**overrides: object) -> Product:
    fields: dict[str, object] = {
        "product_id": "DW-001",
        "category": "dishwasher",
        "title": "Quiet dishwasher",
        "description": "A quiet dishwasher.",
        "bullets": ("Height: 85 cm",),
        "images": ("images/DW-001.png",),
        "attributes": {
            "width": Attribute(),
            "height": Attribute(value=Decimal("85"), unit="cm"),
        },
    }
    return Product.model_validate(fields | overrides)


def test_product_with_empty_attribute_is_valid() -> None:
    product = make_product()

    assert product.merchant_id == "demo"
    assert product.attribute("width").is_empty
    assert not product.attribute("height").is_empty


def test_field_missing_from_attributes_reads_as_empty() -> None:
    assert make_product().attribute("depth").is_empty


def test_with_attribute_returns_new_product_and_keeps_original() -> None:
    original = make_product()

    updated = original.with_attribute("width", Attribute(value=Decimal("60"), unit="cm"))

    assert updated.attribute("width") == Attribute(value=Decimal("60"), unit="cm")
    assert original.attribute("width").is_empty
    assert updated.attribute("height") == original.attribute("height")


def test_product_fields_cannot_be_reassigned() -> None:
    product = make_product()

    with pytest.raises(ValidationError, match="frozen"):
        product.title = "Changed"  # type: ignore[misc]


def test_attributes_cannot_be_changed_in_place() -> None:
    product = make_product()

    with pytest.raises(TypeError):
        product.attributes["width"] = Attribute(value=Decimal("1"), unit="cm")  # type: ignore[index]


def test_title_is_required() -> None:
    with pytest.raises(ValidationError, match="title"):
        make_product(title="")

import json
from decimal import Decimal
from pathlib import Path

from feedgap.catalog.product import Attribute, Product
from feedgap.feed.jsonl import export_feed, feed_text

KEY_ORDER = [
    "merchant_id",
    "product_id",
    "category",
    "title",
    "description",
    "bullets",
    "images",
    "attributes",
]


def product(product_id: str, **attributes: Attribute) -> Product:
    return Product(
        product_id=product_id,
        category="dishwasher",
        title=f"Dishwasher {product_id}",
        description="Fits W600×D650mm spaces.",
        bullets=("Quiet",),
        images=(f"images/{product_id}.png",),
        attributes=attributes,
    )


PRODUCTS = (
    product("DW-002", width=Attribute(value=Decimal("85.5"), unit="cm")),
    product("DW-001", width=Attribute(), height=Attribute(value=Decimal("1E+2"), unit="cm")),
)


def test_same_products_give_byte_identical_files(tmp_path: Path) -> None:
    first, second = tmp_path / "a.jsonl", tmp_path / "b.jsonl"

    export_feed(PRODUCTS, first)
    export_feed(tuple(reversed(PRODUCTS)), second)

    assert first.read_bytes() == second.read_bytes()


def test_one_line_per_product_sorted_by_id_with_fixed_key_order() -> None:
    lines = feed_text(PRODUCTS).splitlines()

    records = [json.loads(line) for line in lines]
    assert [record["product_id"] for record in records] == ["DW-001", "DW-002"]
    assert all(list(record) == KEY_ORDER for record in records)
    assert list(records[0]["attributes"]) == ["height", "width"]


def test_decimals_are_written_exactly_as_strings() -> None:
    records = [json.loads(line) for line in feed_text(PRODUCTS).splitlines()]

    assert records[1]["attributes"]["width"] == {"value": "85.5", "unit": "cm"}
    assert records[0]["attributes"]["height"] == {"value": "100", "unit": "cm"}
    assert records[0]["attributes"]["width"] == {"value": None, "unit": None}


def test_file_is_utf8_and_keeps_non_ascii_text(tmp_path: Path) -> None:
    path = tmp_path / "feed.jsonl"

    export_feed(PRODUCTS, path)

    assert "W600×D650mm" in path.read_text(encoding="utf-8")
    assert path.read_text(encoding="utf-8").endswith("\n")

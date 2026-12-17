import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from feedgap.catalog.product import Attribute, Product
from feedgap.feed.jsonl import FeedError, export_feed, import_feed


def record(product_id: str, **overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "product_id": product_id,
        "category": "dishwasher",
        "title": f"Dishwasher {product_id}",
        "description": "",
        "bullets": [],
        "images": [],
        "attributes": {"width": {"value": "60", "unit": "cm"}},
    }
    return base | overrides


def write_lines(path: Path, lines: list[str]) -> Path:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def line(product_id: str, **overrides: Any) -> str:
    return json.dumps(record(product_id, **overrides))


def test_export_then_import_gives_equal_products(tmp_path: Path) -> None:
    products = (
        Product(
            product_id="DW-001",
            category="dishwasher",
            title="Slim dishwasher",
            description="Fits W450×D600mm.",
            bullets=("Height: 85 cm", "Quiet"),
            images=("images/DW-001.png",),
            attributes={
                "width": Attribute(),
                "height": Attribute(value=Decimal("85.5"), unit="cm"),
                "noise": Attribute(value=Decimal("44"), unit=None),
            },
        ),
        Product(product_id="WM-001", category="washing_machine", title="Washer"),
    )
    path = tmp_path / "feed.jsonl"

    export_feed(products, path)

    assert import_feed(path) == products


def test_bad_lines_are_reported_together_with_line_numbers(tmp_path: Path) -> None:
    lines = [line(f"DW-00{n}") for n in range(1, 8)]
    lines[2] = "{not json"
    lines[6] = line("DW-007", title="")
    path = write_lines(tmp_path / "feed.jsonl", lines)

    with pytest.raises(FeedError) as error:
        import_feed(path)

    message = str(error.value)
    assert "Line 3" in message
    assert "JSON" in message
    assert "Line 7" in message
    assert "title" in message
    assert len(error.value.problems) == 2


def test_duplicate_product_id_names_both_lines(tmp_path: Path) -> None:
    path = write_lines(tmp_path / "feed.jsonl", [line("DW-001"), line("DW-002"), line("DW-001")])

    with pytest.raises(FeedError, match="DW-001") as error:
        import_feed(path)
    assert "lines 1, 3" in error.value.problems[0]


def test_unknown_category_names_the_line(tmp_path: Path) -> None:
    path = write_lines(
        tmp_path / "feed.jsonl", [line("DW-001"), line("TS-001", category="toaster")]
    )

    with pytest.raises(FeedError, match="Line 2.*toaster"):
        import_feed(path)


def test_blank_lines_are_ignored(tmp_path: Path) -> None:
    path = write_lines(tmp_path / "feed.jsonl", ["", line("DW-001"), "   ", line("DW-002"), ""])

    assert [product.product_id for product in import_feed(path)] == ["DW-001", "DW-002"]


def test_a_line_that_is_not_an_object_is_reported(tmp_path: Path) -> None:
    path = write_lines(tmp_path / "feed.jsonl", ["[1, 2]"])

    with pytest.raises(FeedError, match="Line 1"):
        import_feed(path)

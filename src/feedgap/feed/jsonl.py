"""JSON Lines feeds: one product per line, in a fixed order, so a catalog always gives one file."""

import json
from collections.abc import Iterable
from decimal import Decimal
from pathlib import Path
from typing import Any

from feedgap.catalog.product import Attribute, Product


def export_feed(products: Iterable[Product], path: Path) -> None:
    """Write `products` to `path` as a UTF-8 JSON Lines feed."""
    path.write_text(feed_text(products), encoding="utf-8", newline="\n")


def feed_text(products: Iterable[Product]) -> str:
    """The feed file's text: products sorted by ID, one JSON object per line."""
    ordered = sorted(products, key=lambda product: product.product_id)
    return "".join(json.dumps(_record(product), ensure_ascii=False) + "\n" for product in ordered)


def _record(product: Product) -> dict[str, Any]:
    return {
        "merchant_id": product.merchant_id,
        "product_id": product.product_id,
        "category": product.category,
        "title": product.title,
        "description": product.description,
        "bullets": list(product.bullets),
        "images": list(product.images),
        "attributes": {
            name: _attribute(product.attributes[name]) for name in sorted(product.attributes)
        },
    }


def _attribute(attribute: Attribute) -> dict[str, str | None]:
    return {"value": _decimal_text(attribute.value), "unit": attribute.unit}


def _decimal_text(value: Decimal | None) -> str | None:
    """Plain decimal notation, never exponent form: 1E+2 is written as "100"."""
    return None if value is None else format(value, "f")

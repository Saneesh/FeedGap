"""JSON Lines feeds: one product per line, in a fixed order, so a catalog always gives one file."""

import json
from collections import defaultdict
from collections.abc import Collection, Iterable
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from feedgap.catalog.product import Attribute, Product
from feedgap.packs.pack import load_packs


class FeedError(Exception):
    """Raised when a feed file can't be imported. Carries every problem found."""

    def __init__(self, problems: tuple[str, ...]) -> None:
        lines = "\n".join(f"  - {problem}" for problem in problems)
        super().__init__(f"The feed can't be imported:\n{lines}")
        self.problems = problems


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


def import_feed(path: Path, categories: Collection[str] | None = None) -> tuple[Product, ...]:
    """Read a JSON Lines feed. `categories` defaults to those with a shipped category pack."""
    known = categories if categories is not None else tuple(load_packs())
    return parse_feed(path.read_text(encoding="utf-8"), known)


def parse_feed(text: str, categories: Collection[str]) -> tuple[Product, ...]:
    """Parse feed text, reporting every bad line, duplicate ID and unknown category at once."""
    parsed: list[tuple[int, Product]] = []
    problems: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        product, problem = _parse_line(number, line)
        if problem:
            problems.append(problem)
        elif product:
            parsed.append((number, product))
    problems += _duplicate_ids(parsed)
    problems += _unknown_categories(parsed, categories)
    if problems:
        raise FeedError(tuple(problems))
    return tuple(product for _, product in parsed)


def _parse_line(number: int, line: str) -> tuple[Product | None, str | None]:
    try:
        data = json.loads(line)
    except json.JSONDecodeError as error:
        return None, f"Line {number}: not valid JSON ({error.msg})."
    if not isinstance(data, dict):
        return None, f"Line {number}: expected a JSON object."
    try:
        return Product.model_validate(data), None
    except ValidationError as error:
        details = "; ".join(
            f"{'.'.join(str(part) for part in detail['loc'])}: {detail['msg']}"
            for detail in error.errors()
        )
        return None, f"Line {number}: {details}."


def _duplicate_ids(parsed: list[tuple[int, Product]]) -> list[str]:
    lines_by_id: defaultdict[str, list[int]] = defaultdict(list)
    for number, product in parsed:
        lines_by_id[product.product_id].append(number)
    return [
        f"Product ID {product_id!r} appears on lines {', '.join(map(str, numbers))}."
        for product_id, numbers in lines_by_id.items()
        if len(numbers) > 1
    ]


def _unknown_categories(
    parsed: list[tuple[int, Product]], categories: Collection[str]
) -> list[str]:
    known = ", ".join(sorted(categories))
    return [
        f"Line {number}: unknown category {product.category!r}. Known categories: {known}."
        for number, product in parsed
        if product.category not in categories
    ]

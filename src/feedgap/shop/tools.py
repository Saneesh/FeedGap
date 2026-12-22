"""What the shopper's tools do, as plain functions over a `FeedView`.

Each function returns a JSON-ready dict: the result the model will read. A problem is a result too,
`{"error": "..."}`, so a bad call teaches the model instead of ending the run. The LangChain
wrappers that the model actually calls are in `agent_tools.py`.
"""

from collections.abc import Mapping, Sequence
from decimal import Decimal

from pydantic import ValidationError

from feedgap.catalog.product import Attribute, Product
from feedgap.packs.pack import CategoryPack
from feedgap.packs.units import plain
from feedgap.retrieval.index import QueryError
from feedgap.retrieval.text_search import TextSearch
from feedgap.shop.filters import Filter, filter_problem
from feedgap.shop.view import FeedView

# A tool result: JSON-ready data, keyed by name.
ToolResult = dict[str, object]

# The most products one search returns, so a broad search can't flood the model's context.
MAX_LIMIT = 25


def list_fields(view: FeedView, category: str) -> ToolResult:
    """The fields the shopper can filter `category` on, with unit, kind and plausible range."""
    pack = view.packs.get(category)
    if pack is None:
        return _unknown_category(view, category)
    return {
        "category": category,
        "fields": [
            {
                "name": spec.name,
                "kind": str(spec.kind),
                "unit": spec.unit,
                "min": number(spec.min),
                "max": number(spec.max),
            }
            for spec in pack.fields
        ],
    }


def search_products(
    view: FeedView,
    category: str,
    filters: Sequence[Filter | Mapping[str, object]],
    limit: int = 10,
) -> ToolResult:
    """The products of `category` whose attributes meet every filter, sorted by ID.

    Only structured attributes are searched, and only values the gap scan would accept: a product
    whose filtered attribute is empty, has an unusable unit or is implausible never matches, even
    when its description states a matching value. The index enforces this by storing such values
    as NULL. The result doesn't say such products exist, just as a real merchant's search wouldn't.
    """
    pack = view.packs.get(category)
    if pack is None:
        return _unknown_category(view, category)
    if not 1 <= limit <= MAX_LIMIT:
        return {"error": f"limit must be between 1 and {MAX_LIMIT}; got {limit}."}
    checked = _checked_filters(filters, pack)
    if isinstance(checked, str):
        return {"error": checked}
    matches = tuple(
        view.products[product_id] for product_id in view.index.filter_ids(category, checked)
    )
    return {
        "category": category,
        "matched": len(matches),
        "products": [_summary(product, checked) for product in matches[:limit]],
    }


def search_text(
    view: FeedView,
    query: str,
    category: str | None = None,
    text_search: TextSearch | None = None,
    *,
    limit: int = 10,
) -> ToolResult:
    """Products ranked by how well their listing text matches `query`, best first.

    It reads titles, bullet points and descriptions, never structured attributes, so it can find a
    product whose attribute the feed leaves empty; confirming a requirement still needs the
    listing to state a value. `text_search` decides the method (keyword by default; hybrid and
    reranked when the run turned those on), and the result names it.
    """
    if category is not None and category not in view.packs:
        return _unknown_category(view, category)
    if not 1 <= limit <= MAX_LIMIT:
        return {"error": f"limit must be between 1 and {MAX_LIMIT}; got {limit}."}
    search = text_search or TextSearch(view.index)
    try:
        ranking = search.search(query, category)
    except QueryError as error:
        return {"error": str(error)}
    return {
        "query": query,
        "category": category,
        "method": ranking.method,
        "products": [_listed(view, product_id) for product_id in ranking.product_ids[:limit]],
    }


def _listed(view: FeedView, product_id: str) -> ToolResult:
    product = view.products[product_id]
    return {"product_id": product_id, "category": product.category, "title": product.title}


def get_product(view: FeedView, product_id: str) -> ToolResult:
    """One product's listing: its text and attributes, and how many images it has.

    Images are counted but never shown, not even their file names: the shopper can't see images
    until stage 8 gives it a vision model.
    """
    product = view.products.get(product_id)
    if product is None:
        return {"error": f"There is no product {product_id!r} in the catalog."}
    return {
        "product_id": product.product_id,
        "category": product.category,
        "title": product.title,
        "bullets": list(product.bullets),
        "description": product.description,
        "attributes": {name: quantity(attribute) for name, attribute in product.attributes.items()},
        "images": _images(len(product.images)),
    }


def _images(count: int) -> str:
    if count == 0:
        return "no images"
    return f"{count} image{'' if count == 1 else 's'} (not viewable)"


def _checked_filters(
    filters: Sequence[Filter | Mapping[str, object]], pack: CategoryPack
) -> tuple[Filter, ...] | str:
    """The filters, validated against the pack, or the first problem as text."""
    checked: list[Filter] = []
    for index, raw in enumerate(filters, start=1):
        try:
            condition = Filter.model_validate(raw)
        except ValidationError as error:
            return f"Filter {index} is invalid: {describe_validation(error)}."
        problem = filter_problem(condition, pack)
        if problem is not None:
            return f"Filter {index}: {problem}"
        checked.append(condition)
    return tuple(checked)


def _summary(product: Product, filters: tuple[Filter, ...]) -> ToolResult:
    """A search hit: ID, title, and the value of each filtered field as the feed states it."""
    summary: ToolResult = {"product_id": product.product_id, "title": product.title}
    for condition in filters:
        summary[condition.field] = quantity(product.attribute(condition.field))
    return summary


def quantity(attribute: Attribute) -> str | None:
    """An attribute as text, `44.5 cm`, or None when it's empty."""
    if attribute.value is None:
        return None
    text = format(plain(attribute.value), "f")
    return f"{text} {attribute.unit}" if attribute.unit else text


def describe_validation(error: ValidationError) -> str:
    """A validation error in one line: `operator: Input should be 'max', 'min' or 'equals'`."""
    return "; ".join(
        f"{'.'.join(str(part) for part in detail['loc'])}: {detail['msg']}"
        for detail in error.errors()
    )


def number(value: Decimal) -> int | float:
    """`value` as a JSON number: 60 rather than 60.0, and 44.5 as is."""
    exact = plain(value)
    return int(exact) if exact == exact.to_integral_value() else float(exact)


def _unknown_category(view: FeedView, category: str) -> ToolResult:
    return {"error": f"Unknown category {category!r}. Known: {', '.join(sorted(view.packs))}."}

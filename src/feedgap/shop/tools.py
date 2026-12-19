"""What the shopper's tools do, as plain functions over a `FeedView`.

Each function returns a JSON-ready dict: the result the model will read. A problem is a result too,
`{"error": "..."}`, so a bad call teaches the model instead of ending the run. The LangChain
wrappers that the model actually calls are in `agent_tools.py`.
"""

from decimal import Decimal

from feedgap.packs.units import plain
from feedgap.shop.view import FeedView

# A tool result: JSON-ready data, keyed by name.
ToolResult = dict[str, object]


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


def number(value: Decimal) -> int | float:
    """`value` as a JSON number: 60 rather than 60.0, and 44.5 as is."""
    exact = plain(value)
    return int(exact) if exact == exact.to_integral_value() else float(exact)


def _unknown_category(view: FeedView, category: str) -> ToolResult:
    return {"error": f"Unknown category {category!r}. Known: {', '.join(sorted(view.packs))}."}

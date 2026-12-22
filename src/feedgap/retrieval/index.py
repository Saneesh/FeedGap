"""The product index: one feed in an in-memory SQLite database, for the length of a run.

`sqlite3` is Python's built-in driver for SQLite, a database that lives in one file, or here only in
memory (`":memory:"`). It lets the shopper's structured search be an SQL query, so filters run on a
real query engine, as they would on a merchant's search service.

Each attribute is stored once, already converted to its category pack's unit. A value the gap
scan rejects (empty, unusable unit, implausible) is stored as NULL. In SQL, a comparison with NULL
is never true, so a rejected value can never meet a filter: the rule from stage 2, kept by the data
itself.
"""

import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from feedgap.catalog.product import Product
from feedgap.packs.pack import CategoryPack
from feedgap.packs.units import convert
from feedgap.scan.gaps import scan_gaps
from feedgap.shop.filters import Filter

_SCHEMA = """
CREATE TABLE products (
    product_id TEXT PRIMARY KEY,
    category   TEXT NOT NULL,
    title      TEXT NOT NULL
);
CREATE TABLE attribute_values (
    product_id TEXT NOT NULL REFERENCES products (product_id),
    field      TEXT NOT NULL,
    value      REAL,  -- in the pack's unit; NULL when the gap scan rejects the attribute
    PRIMARY KEY (product_id, field)
);
"""

# The SQL comparison for each filter operator. Only these fixed strings are ever put into a query;
# every value goes in through a `?` placeholder.
_COMPARISONS = {"max": "<=", "min": ">=", "equals": "="}


@dataclass(frozen=True)
class ProductIndex:
    """A searchable copy of one feed. Build it with `ProductIndex.build`."""

    connection: sqlite3.Connection
    packs: Mapping[str, CategoryPack]

    @classmethod
    def build(
        cls, products: Iterable[Product], packs: Mapping[str, CategoryPack]
    ) -> "ProductIndex":
        """Index `products`, storing each pack field in the pack's unit, or NULL if rejected."""
        connection = sqlite3.connect(":memory:")
        connection.executescript(_SCHEMA)
        # `with connection:` makes the inserts one transaction, committed at the end of the block.
        with connection:
            for product in products:
                connection.execute(
                    "INSERT INTO products VALUES (?, ?, ?)",
                    (product.product_id, product.category, product.title),
                )
                pack = packs.get(product.category)
                if pack is not None:
                    connection.executemany(
                        "INSERT INTO attribute_values VALUES (?, ?, ?)",
                        _attribute_rows(product, pack),
                    )
        return cls(connection=connection, packs=packs)

    def value(self, product_id: str, field: str) -> float | None:
        """A product's stored value for `field`, in the pack's unit, or None when it's empty."""
        row = self.connection.execute(
            "SELECT value FROM attribute_values WHERE product_id = ? AND field = ?",
            (product_id, field),
        ).fetchone()
        return None if row is None else row[0]

    def listing(self, product_id: str) -> tuple[str, str] | None:
        """A product's category and title, or None for an unknown ID."""
        row = self.connection.execute(
            "SELECT category, title FROM products WHERE product_id = ?", (product_id,)
        ).fetchone()
        return None if row is None else (row[0], row[1])

    def filter_ids(self, category: str, filters: Sequence[Filter]) -> tuple[str, ...]:
        """The IDs of `category`'s products whose stored values meet every filter, sorted by ID.

        The filters must already be valid for the category's pack (see `filter_problem`).
        """
        pack = self.packs[category]
        sql = ["SELECT product_id FROM products WHERE category = ?"]
        params: list[object] = [category]
        for condition in filters:
            # One EXISTS per filter: the product must have a row for the field whose value passes.
            sql.append(
                "AND EXISTS (SELECT 1 FROM attribute_values AS a"
                " WHERE a.product_id = products.product_id AND a.field = ?"
                f" AND a.value {_COMPARISONS[condition.operator]} ?)"
            )
            unit = pack.field(condition.field).unit
            params += [condition.field, float(convert(condition.value, condition.unit, unit))]
        sql.append("ORDER BY product_id")
        rows = self.connection.execute(" ".join(sql), params).fetchall()
        return tuple(row[0] for row in rows)


def _attribute_rows(product: Product, pack: CategoryPack) -> list[tuple[str, str, float | None]]:
    """One row per pack field: its value in the pack's unit, or None if the gap scan rejects it."""
    flagged = {gap.field for gap in scan_gaps(product, pack)}
    rows: list[tuple[str, str, float | None]] = []
    for spec in pack.fields:
        attribute = product.attribute(spec.name)
        value: float | None = None
        if spec.name not in flagged and attribute.value is not None and attribute.unit is not None:
            value = float(convert(attribute.value, attribute.unit, spec.unit))
        rows.append((product.product_id, spec.name, value))
    return rows

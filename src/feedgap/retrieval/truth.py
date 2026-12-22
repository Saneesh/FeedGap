"""True values and relevance: the right answer for each retrieval query.

The answer key records every problem the generator planted, with the field's true value. So a
product's true value for a field is the key's value when the key has a problem for that product and
field, and the feed's value otherwise (the feed is right wherever nothing was planted).

A product is relevant to a query when it is in the query's category and its true values meet every
requirement. Relevance never looks at the feed alone: a dishwasher whose width the feed leaves empty
still fits a 45 cm gap if it is truly 44 cm wide. Those are the products FeedGap is about.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal

from feedgap.catalog.product import Product
from feedgap.packs.pack import CategoryPack
from feedgap.packs.units import UnitError, convert
from feedgap.retrieval.queries import RetrievalQuery
from feedgap.shop.filters import meets
from feedgap.synth.answer_key import AnswerKey, KeyEntry
from feedgap.synth.plant import ProblemKind

# A (product ID, field) pair, the key of one value.
Cell = tuple[str, str]


@dataclass(frozen=True)
class Truth:
    """Every product's true value for each pack field, in the pack's unit, and the problem kind of
    each (product, field) whose feed value hides or garbles the truth. Build it with `Truth.of`."""

    categories: Mapping[str, str]
    values: Mapping[Cell, Decimal | None]
    hidden: Mapping[Cell, ProblemKind]
    packs: Mapping[str, CategoryPack]

    @classmethod
    def of(
        cls, products: Iterable[Product], key: AnswerKey, packs: Mapping[str, CategoryPack]
    ) -> "Truth":
        """The true values of `products`: the key's where it has a problem, the feed's elsewhere."""
        entries = {(entry.product_id, entry.field): entry for entry in key.entries}
        categories: dict[str, str] = {}
        values: dict[Cell, Decimal | None] = {}
        hidden: dict[Cell, ProblemKind] = {}
        for product in products:
            categories[product.product_id] = product.category
            pack = packs.get(product.category)
            for spec in pack.fields if pack is not None else ():
                cell = (product.product_id, spec.name)
                entry = entries.get(cell)
                feed_value = _from_feed(product, spec.name, spec.unit)
                if entry is None:
                    values[cell] = feed_value
                    continue
                values[cell] = _from_key(entry, spec.unit)
                # A fact is hidden only when the feed's own value isn't the truth. A conflict whose
                # feed value is right (only the listing text is wrong) hides nothing from a filter.
                if feed_value != values[cell]:
                    hidden[cell] = entry.kind
        return cls(categories=categories, values=values, hidden=hidden, packs=packs)

    def value(self, product_id: str, field: str) -> Decimal | None:
        """A product's true value for `field` in the pack's unit, or None when it has none."""
        return self.values.get((product_id, field))

    def is_relevant(self, product_id: str, query: RetrievalQuery) -> bool:
        """True when the product is in the query's category and its true values meet every
        requirement."""
        if self.categories.get(product_id) != query.category:
            return False
        pack = self.packs[query.category]
        return all(
            meets(
                condition, self.value(product_id, condition.field), pack.field(condition.field).unit
            )
            for condition in query.requirements
        )

    def relevant_ids(self, query: RetrievalQuery) -> tuple[str, ...]:
        """The IDs of every product relevant to `query`, sorted by ID."""
        return tuple(
            sorted(
                product_id for product_id in self.categories if self.is_relevant(product_id, query)
            )
        )

    def hidden_kinds(self, product_id: str, query: RetrievalQuery) -> tuple[ProblemKind, ...]:
        """The problem kinds on the fields `query` requires whose feed value isn't the true value:
        why the feed hides a fact the query needs. Empty when the feed states every required field
        correctly."""
        return tuple(
            kind
            for condition in query.requirements
            if (kind := self.hidden.get((product_id, condition.field))) is not None
        )


def _from_key(entry: KeyEntry, unit: str) -> Decimal:
    return convert(Decimal(entry.true_value), entry.unit, unit)


def _from_feed(product: Product, field: str, unit: str) -> Decimal | None:
    attribute = product.attribute(field)
    if attribute.value is None or attribute.unit is None:
        return None
    try:
        return convert(attribute.value, attribute.unit, unit)
    except UnitError:
        return None

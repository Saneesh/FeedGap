"""What the shopper's tools can see: one merchant's feed and the category packs."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from feedgap.catalog.product import Product
from feedgap.packs.pack import CategoryPack


@dataclass(frozen=True)
class FeedView:
    """The feed's products by ID, and the packs that say which fields each category needs."""

    products: Mapping[str, Product]
    packs: Mapping[str, CategoryPack]

    # `@classmethod` makes a function called on the class itself (`FeedView.of(...)`); it receives
    # the class as `cls`. It's the usual way to offer a second constructor.
    @classmethod
    def of(cls, products: Iterable[Product], packs: Mapping[str, CategoryPack]) -> "FeedView":
        """A view of `products`. The mappings are read-only, so a tool can't change the feed."""
        by_id = {product.product_id: product for product in products}
        return cls(products=MappingProxyType(by_id), packs=MappingProxyType(dict(packs)))

    def in_category(self, category: str) -> tuple[Product, ...]:
        """The products of `category`, sorted by product ID."""
        return tuple(
            sorted(
                (product for product in self.products.values() if product.category == category),
                key=lambda product: product.product_id,
            )
        )

"""What the shopper's tools can see: one merchant's feed, the category packs, and its index."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from feedgap.catalog.product import Product
from feedgap.feed.identity import feed_fingerprint, single_merchant
from feedgap.packs.pack import CategoryPack
from feedgap.retrieval.index import ProductIndex


@dataclass(frozen=True)
class FeedView:
    """The feed's products by ID, the packs that say which fields each category needs, and the
    searchable index built from them. `merchant_id` and `fingerprint` identify the feed in a run's
    record (see `feed/identity.py`)."""

    products: Mapping[str, Product]
    packs: Mapping[str, CategoryPack]
    index: ProductIndex
    merchant_id: str
    fingerprint: str

    # `@classmethod` makes a function called on the class itself (`FeedView.of(...)`); it receives
    # the class as `cls`. It's the usual way to offer a second constructor.
    @classmethod
    def of(cls, products: Iterable[Product], packs: Mapping[str, CategoryPack]) -> "FeedView":
        """A view of `products`, with its index. The mappings are read-only, so a tool can't
        change the feed. Raises `FeedError` for a feed with no products or several merchants."""
        by_id = {product.product_id: product for product in products}
        merchant_id = single_merchant(by_id.values())
        read_only = MappingProxyType(dict(packs))
        return cls(
            products=MappingProxyType(by_id),
            packs=read_only,
            index=ProductIndex.build(by_id.values(), read_only),
            merchant_id=merchant_id,
            fingerprint=feed_fingerprint(by_id.values()),
        )

    def in_category(self, category: str) -> tuple[Product, ...]:
        """The products of `category`, sorted by product ID."""
        return tuple(
            sorted(
                (product for product in self.products.values() if product.category == category),
                key=lambda product: product.product_id,
            )
        )

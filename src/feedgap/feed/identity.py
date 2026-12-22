"""What identifies a feed in a run's record: its fingerprint and its one merchant.

The fingerprint lets a later report tell whether two runs searched the same products, which matters
when results are compared or losses are judged against an answer key. It is taken over the
products, not the file's bytes, so reformatting or reordering the file doesn't change it.
"""

import hashlib
import json
from collections.abc import Iterable

from feedgap.catalog.product import Product
from feedgap.feed.jsonl import FeedError


def feed_fingerprint(products: Iterable[Product]) -> str:
    """The SHA-256 of the products' canonical JSON, as 64 hex characters.

    Canonical means sorted by product ID, with keys sorted and no extra spaces, so the same products
    always give the same text whatever order or formatting they came in.
    """
    # `mode="json"` turns Decimals and other values into plain JSON types first.
    rows = sorted(
        (product.model_dump(mode="json") for product in products),
        key=lambda row: str(row["product_id"]),
    )
    text = json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def single_merchant(products: Iterable[Product]) -> str:
    """The one merchant every product belongs to. A shopper searches one merchant's feed, so a feed
    with several merchants, or none, is refused."""
    merchants = sorted({product.merchant_id for product in products})
    if not merchants:
        raise FeedError(("The feed has no products.",))
    if len(merchants) > 1:
        raise FeedError(
            (f"The feed mixes merchants {', '.join(merchants)}; a run searches one merchant's.",)
        )
    return merchants[0]

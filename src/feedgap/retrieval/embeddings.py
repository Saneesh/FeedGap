"""Embedding search: rank products by how close their listing's meaning is to the query's.

An embedding model turns a text into a vector, a list of numbers (384 for `bge-small`), placed so
that texts with similar meaning point in similar directions. "Whisper-quiet" and "silent" share no
word, but their vectors are close. Closeness is measured by cosine similarity: the cosine of the
angle between two vectors, 1 for the same direction and 0 for unrelated ones.

The model sits behind the small `Embedder` interface, so tests use a fake and the rest of FeedGap
never sees the model library or its numpy arrays. Vectors here are plain tuples of floats; with 60
products, plain Python is fast enough.
"""

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from feedgap.catalog.product import Product

Vector = tuple[float, ...]

# Scores are rounded before sorting, so two vectors pointing the same way (one the double of the
# other) tie exactly, instead of differing in the last bit of a float, and the tie goes to the ID.
_SCORE_DIGITS = 12


class Embedder(Protocol):
    """Anything that turns texts into vectors. Listings and queries may be embedded differently.

    A `Protocol` lists the methods a class must have, without the class having to inherit from it:
    the fastembed adapter and the test fake both fit.
    """

    @property
    def model_name(self) -> str: ...

    def embed_passages(self, texts: Sequence[str]) -> tuple[Vector, ...]: ...

    def embed_query(self, text: str) -> Vector: ...


def listing_text(product: Product) -> str:
    """The text a listing is searched by: title, bullet points and description, one per line."""
    return join_listing(product.title, "\n".join(product.bullets), product.description)


def join_listing(title: str, bullets: str, description: str) -> str:
    """The parts of a listing that aren't empty, one per line: the one definition of its text."""
    return "\n".join(part for part in (title, bullets, description) if part)


@dataclass(frozen=True)
class EmbeddingIndex:
    """Each product's normalised listing vector, embedded once when the index is built."""

    embedder: Embedder
    vectors: Mapping[str, Vector]
    categories: Mapping[str, str]

    @classmethod
    def build(cls, products: Iterable[Product], embedder: Embedder) -> "EmbeddingIndex":
        """Embed every product's listing text, in one call to the model."""
        products = tuple(products)
        vectors = embedder.embed_passages([listing_text(product) for product in products])
        return cls(
            embedder=embedder,
            vectors={p.product_id: normalised(v) for p, v in zip(products, vectors, strict=True)},
            categories={product.product_id: product.category for product in products},
        )

    def ranked_ids(self, query: str, category: str | None = None) -> tuple[str, ...]:
        """Every product (of `category`, if given), most similar to `query` first, ties by ID."""
        target = normalised(self.embedder.embed_query(query))
        scores = {
            product_id: round(_dot(vector, target), _SCORE_DIGITS)
            for product_id, vector in self.vectors.items()
            if category is None or self.categories[product_id] == category
        }
        return tuple(sorted(scores, key=lambda product_id: (-scores[product_id], product_id)))


def normalised(vector: Vector) -> Vector:
    """`vector` scaled to length 1, so a dot product is the cosine. A zero vector stays zero."""
    length = math.sqrt(sum(x * x for x in vector))
    return vector if length == 0 else tuple(x / length for x in vector)


def _dot(a: Vector, b: Vector) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))

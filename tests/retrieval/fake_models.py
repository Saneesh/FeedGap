"""Fake local models for tests: fixed vectors and scores, no download, no ONNX runtime."""

from collections.abc import Mapping, Sequence

Vector = tuple[float, ...]


class FakeEmbedder:
    """Gives each text the vector of the first key it contains, and records every call.

    A text that contains no key gets a zero vector.
    """

    def __init__(self, vectors: Mapping[str, Vector], model_name: str = "fake/embedder") -> None:
        self.vectors = dict(vectors)
        self.model_name = model_name
        self.passages: list[str] = []
        self.queries: list[str] = []

    def _vector(self, text: str) -> Vector:
        size = len(next(iter(self.vectors.values())))
        return next((v for key, v in self.vectors.items() if key in text), (0.0,) * size)

    def embed_passages(self, texts: Sequence[str]) -> tuple[Vector, ...]:
        self.passages += texts
        return tuple(self._vector(text) for text in texts)

    def embed_query(self, text: str) -> Vector:
        self.queries.append(text)
        return self._vector(text)

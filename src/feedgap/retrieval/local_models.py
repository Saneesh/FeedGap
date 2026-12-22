"""The adapters for fastembed's embedder and reranker; the only module that imports fastembed.

fastembed (from Qdrant, Apache-2.0) runs small embedding and reranking models on the CPU with ONNX
Runtime, without PyTorch. It is an optional extra (`uv sync --extra embeddings`), so it is imported
only when a setting turns a model on: with the settings off, FeedGap never imports it, loads nothing
and downloads nothing. Its numpy arrays are turned into plain tuples here, so no other module deals
with numpy.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import cast

from feedgap.config.errors import ConfigError
from feedgap.retrieval.embeddings import Embedder, Vector
from feedgap.retrieval.rerank import Reranker
from feedgap.retrieval.settings import RetrievalSettings

_INSTALL = "uv sync --extra embeddings"


class FastEmbedder:
    """An `Embedder` backed by a fastembed text model, downloaded on first use into `cache`."""

    def __init__(self, model_name: str, cache: Path) -> None:
        # Imported here, not at the top of the module, so FeedGap works without the extra.
        try:
            from fastembed import TextEmbedding
        except ImportError as error:
            raise ConfigError(
                f"FEEDGAP_EMBEDDINGS is on, but fastembed is not installed. Run `{_INSTALL}`, "
                "or set FEEDGAP_EMBEDDINGS=off."
            ) from error
        self.model_name = model_name
        self._model = TextEmbedding(model_name=model_name, cache_dir=str(cache))

    def embed_passages(self, texts: Sequence[str]) -> tuple[Vector, ...]:
        """One vector per listing text, in order."""
        return tuple(_plain(array.tolist()) for array in self._model.passage_embed(texts))

    def embed_query(self, text: str) -> Vector:
        """The vector of one query."""
        (array,) = self._model.query_embed(text)
        return _plain(array.tolist())


class FastReranker:
    """A `Reranker` backed by a fastembed cross-encoder, downloaded on first use into `cache`."""

    def __init__(self, model_name: str, cache: Path) -> None:
        try:
            from fastembed.rerank.cross_encoder import TextCrossEncoder
        except ImportError as error:
            raise ConfigError(
                f"FEEDGAP_RERANKER is on, but fastembed is not installed. Run `{_INSTALL}`, "
                "or set FEEDGAP_RERANKER=off."
            ) from error
        self.model_name = model_name
        self._model = TextCrossEncoder(model_name=model_name, cache_dir=str(cache))

    def scores(self, query: str, texts: Sequence[str]) -> tuple[float, ...]:
        """One relevance score per text, in order: higher is a better match for `query`."""
        return tuple(float(score) for score in self._model.rerank(query, texts))


def load_reranker(settings: RetrievalSettings) -> Reranker | None:
    """The configured reranker, or None when the reranker is off."""
    if not settings.reranker:
        return None
    return FastReranker(settings.reranker_model, settings.model_cache)


def load_embedder(settings: RetrievalSettings) -> Embedder | None:
    """The configured embedder, or None when embeddings are off."""
    if not settings.embeddings:
        return None
    return FastEmbedder(settings.embedding_model, settings.model_cache)


def _plain(values: object) -> Vector:
    """A numpy array's `tolist()` as a tuple of floats."""
    if not isinstance(values, list):
        raise TypeError(f"Expected a list of numbers from the model, got {type(values).__name__}.")
    # numpy's `tolist()` has no element type pyright can see; `cast` states what the model returns.
    return tuple(float(value) for value in cast(list[float], values))

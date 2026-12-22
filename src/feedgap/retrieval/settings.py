"""Settings for the optional local models used by text search, read like the telemetry settings.

Embeddings are off unless `FEEDGAP_EMBEDDINGS=on`, and the reranker unless `FEEDGAP_RERANKER=on`,
so the default setup downloads and loads no model and still needs only a Groq key. The two are
independent: the reranker can rescore keyword results with embeddings off.
"""

from dataclasses import dataclass
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from feedgap.config.errors import ConfigError
from feedgap.config.settings import ENV_FILE

DEFAULT_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
# The smallest cross-encoder fastembed offers: about 80 MB, Apache-2.0.
DEFAULT_RERANKER_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
# Downloaded model files are kept here, so each model downloads once. The folder is git-ignored.
DEFAULT_MODEL_CACHE = Path("data/models")
_SWITCH = {"on": True, "off": False}


@dataclass(frozen=True)
class RetrievalSettings:
    """Whether to embed listings and rerank results, with which models, and where model files are
    kept (both models share the cache folder)."""

    embeddings: bool
    embedding_model: str
    model_cache: Path
    reranker: bool = False
    reranker_model: str = DEFAULT_RERANKER_MODEL


class _EnvironmentSettings(BaseSettings):
    """The raw text of each setting, from the environment, then from the .env file."""

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    feedgap_embeddings: str = "off"
    feedgap_embedding_model: str = DEFAULT_EMBEDDING_MODEL
    feedgap_embedding_cache: str = str(DEFAULT_MODEL_CACHE)
    feedgap_reranker: str = "off"
    feedgap_reranker_model: str = DEFAULT_RERANKER_MODEL


def load_retrieval_settings(env_file: Path = ENV_FILE) -> RetrievalSettings:
    """Load and check the settings; raise one ConfigError listing every problem found."""
    # `_env_file` is a real pydantic-settings argument that pyright can't see in its signature.
    raw = _EnvironmentSettings(_env_file=env_file)  # pyright: ignore[reportCallIssue]
    embeddings = raw.feedgap_embeddings.strip().lower()
    model = raw.feedgap_embedding_model.strip()
    reranker = raw.feedgap_reranker.strip().lower()
    reranker_model = raw.feedgap_reranker_model.strip()
    problems = [
        problem
        for problem in (
            _switch_problem("FEEDGAP_EMBEDDINGS", raw.feedgap_embeddings, embeddings),
            _empty_problem("FEEDGAP_EMBEDDING_MODEL", model, DEFAULT_EMBEDDING_MODEL),
            _switch_problem("FEEDGAP_RERANKER", raw.feedgap_reranker, reranker),
            _empty_problem("FEEDGAP_RERANKER_MODEL", reranker_model, DEFAULT_RERANKER_MODEL),
        )
        if problem
    ]
    if problems:
        raise ConfigError(*problems)
    return RetrievalSettings(
        embeddings=_SWITCH[embeddings],
        embedding_model=model,
        model_cache=Path(raw.feedgap_embedding_cache.strip()),
        reranker=_SWITCH[reranker],
        reranker_model=reranker_model,
    )


def _switch_problem(setting: str, raw: str, value: str) -> str | None:
    if value in _SWITCH:
        return None
    return f"{setting} is {raw!r}; use one of: {', '.join(_SWITCH)}."


def _empty_problem(setting: str, value: str, example: str) -> str | None:
    return None if value else f"{setting} is empty; for example {example}."

"""Settings for the optional local models used by text search, read like the telemetry settings.

Embeddings are off unless `FEEDGAP_EMBEDDINGS=on`, so the default setup downloads and loads no model
and still needs only a Groq key.
"""

from dataclasses import dataclass
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from feedgap.config.errors import ConfigError
from feedgap.config.settings import ENV_FILE

DEFAULT_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
# Downloaded model files are kept here, so each model downloads once. The folder is git-ignored.
DEFAULT_MODEL_CACHE = Path("data/models")
_SWITCH = {"on": True, "off": False}


@dataclass(frozen=True)
class RetrievalSettings:
    """Whether to embed listings, with which model, and where model files are kept."""

    embeddings: bool
    embedding_model: str
    model_cache: Path


class _EnvironmentSettings(BaseSettings):
    """The raw text of each setting, from the environment, then from the .env file."""

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    feedgap_embeddings: str = "off"
    feedgap_embedding_model: str = DEFAULT_EMBEDDING_MODEL
    feedgap_embedding_cache: str = str(DEFAULT_MODEL_CACHE)


def load_retrieval_settings(env_file: Path = ENV_FILE) -> RetrievalSettings:
    """Load and check the settings; raise one ConfigError listing every problem found."""
    # `_env_file` is a real pydantic-settings argument that pyright can't see in its signature.
    raw = _EnvironmentSettings(_env_file=env_file)  # pyright: ignore[reportCallIssue]
    embeddings = raw.feedgap_embeddings.strip().lower()
    model = raw.feedgap_embedding_model.strip()
    problems: list[str] = []
    if embeddings not in _SWITCH:
        problems.append(
            f"FEEDGAP_EMBEDDINGS is {raw.feedgap_embeddings!r}; use one of: {', '.join(_SWITCH)}."
        )
    if not model:
        problems.append(f"FEEDGAP_EMBEDDING_MODEL is empty; for example {DEFAULT_EMBEDDING_MODEL}.")
    if problems:
        raise ConfigError(*problems)
    return RetrievalSettings(
        embeddings=_SWITCH[embeddings],
        embedding_model=model,
        model_cache=Path(raw.feedgap_embedding_cache.strip()),
    )

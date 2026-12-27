"""Build a chat model client for a pipeline role.

Every agent asks this module for its model by role ("persona", "critic", ...) and never names a
provider or model itself. Changing the shopper's model is a configuration change
(`FEEDGAP_MODEL_PERSONA`), not a code change.

Libraries:
- `langchain-core` defines `BaseChatModel`, the provider-neutral interface every chat model follows.
  The agent loop is written against it, so it works with any provider's model and with the tests'
  scripted fake.
- `langchain-groq` provides `ChatGroq`, the `BaseChatModel` for Groq, FeedGap's default provider.
"""

from importlib.resources import files
from pathlib import Path

from langchain_core.language_models import BaseChatModel
from langchain_groq import ChatGroq
from pydantic import BaseModel, ConfigDict

from feedgap.config.errors import ConfigError
from feedgap.config.model_ref import ModelRef
from feedgap.config.roles import Role
from feedgap.config.settings import Settings

# How long to wait for one reply, in seconds.
TIMEOUT_SECONDS = 60.0

# The client makes no retries of its own: the model gateway retries, so every retry is counted on
# the step and logged (see `gateway/retry.py`).
MAX_RETRIES = 0

# The longest reply one call may produce, in tokens. This bounds the cost of a call.
MAX_OUTPUT_TOKENS = 1024

# Temperature 0 asks for the most likely reply every time, so a simulation repeats as far as the
# provider allows. ChatGroq sends 1e-8 instead of exactly 0 (a Groq API workaround).
TEMPERATURE = 0

# Providers the configuration accepts but that have no client yet, and the package to add one.
_PACKAGE_FOR_PROVIDER: dict[str, str] = {
    "openai": "langchain-openai",
    "anthropic": "langchain-anthropic",
    "google": "langchain-google-genai",
}


class ModelCapabilities(BaseModel):
    """What one model accepts, beyond what every chat model does."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    reasoning_efforts: tuple[str, ...] = ()


class CapabilitiesFile(BaseModel):
    """The shipped capabilities file: per `provider:model`, what the model accepts."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    checked_on: str
    source: str
    models: dict[str, ModelCapabilities]

    def efforts_of(self, model: ModelRef) -> tuple[str, ...]:
        """The reasoning efforts `model` accepts; none for a model the file doesn't list."""
        listed = self.models.get(f"{model.provider}:{model.model_id}")
        return listed.reasoning_efforts if listed else ()


def capabilities_path() -> Path:
    """The capabilities file inside the installed package (found from a source tree or a wheel)."""
    return Path(str(files("feedgap.models") / "data" / "capabilities.json"))


def load_capabilities() -> CapabilitiesFile:
    """Load the shipped capabilities file."""
    return CapabilitiesFile.model_validate_json(capabilities_path().read_text(encoding="utf-8"))


def chat_model_for(role: Role, settings: Settings) -> BaseChatModel:
    """The chat model the role should use, ready to bind tools to.

    Building it sends no request. Raises `ConfigError` when the role's provider has no client yet,
    or when a reasoning effort is set for a model that doesn't accept it. A provider would refuse
    such a call with a 400 on every call of a batch; checked here, it fails before the first.
    """
    model = settings.models[role]
    check_reasoning_effort(model, settings.reasoning_effort)
    if model.provider == "groq":
        return _groq(model, settings)
    package = _PACKAGE_FOR_PROVIDER.get(model.provider, f"a LangChain package for {model.provider}")
    raise ConfigError(
        f"The {role.value!r} role uses provider {model.provider!r}, which has no client yet. "
        f"Adding one needs the {package} package; until then, use a groq: model for this role."
    )


def _groq(model: ModelRef, settings: Settings) -> ChatGroq:
    # Stage 0's settings check guarantees a key for every provider in use. The key is a `SecretStr`,
    # so printing the client shows `**********`, never the key.
    return ChatGroq(
        model=model.model_id,
        api_key=settings.api_keys["groq"],
        temperature=TEMPERATURE,
        timeout=TIMEOUT_SECONDS,
        max_retries=MAX_RETRIES,
        max_tokens=MAX_OUTPUT_TOKENS,
        # None sends no effort, so the provider's default applies.
        reasoning_effort=settings.reasoning_effort,
    )


def check_reasoning_effort(model: ModelRef, effort: str | None) -> None:
    """Raise `ConfigError` unless `model` accepts `effort`; None (send none) always passes."""
    if effort is None:
        return
    accepted = load_capabilities().efforts_of(model)
    if effort in accepted:
        return
    name = f"{model.provider}:{model.model_id}"
    if not accepted:
        raise ConfigError(
            f"{name} accepts no reasoning effort, but effort {effort!r} is set. "
            "Unset FEEDGAP_REASONING_EFFORT (or --effort) for this model."
        )
    raise ConfigError(f"{name} accepts reasoning effort {', '.join(accepted)}, not {effort!r}.")

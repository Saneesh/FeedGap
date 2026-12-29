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
from pydantic import BaseModel, ConfigDict, model_validator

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
    """What one model accepts, beyond what every chat model does.

    `vision` says whether the model reads images, and `image_tokens` how many input tokens the
    provider counts for one image (stage 8). The gateway's estimate uses that number instead of the
    image's encoded size. An entry may name its own `source` and `checked_on` date when its facts
    come from a different page than the file's.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    reasoning_efforts: tuple[str, ...] = ()
    vision: bool = False
    image_tokens: int | None = None
    source: str | None = None
    checked_on: str | None = None

    # `model_validator(mode="after")` runs once the fields are set, so it can check them together.
    @model_validator(mode="after")
    def _vision_needs_image_tokens(self) -> "ModelCapabilities":
        if self.vision and self.image_tokens is None:
            raise ValueError("a model with vision must give image_tokens")
        return self


class CapabilitiesFile(BaseModel):
    """The shipped capabilities file: per `provider:model`, what the model accepts."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    checked_on: str
    source: str
    models: dict[str, ModelCapabilities]

    def efforts_of(self, model: ModelRef) -> tuple[str, ...]:
        """The reasoning efforts `model` accepts; none for a model the file doesn't list."""
        listed = self._entry(model)
        return listed.reasoning_efforts if listed else ()

    def reads_images(self, model: ModelRef) -> bool:
        """Whether `model` reads images; False for a model the file doesn't list."""
        listed = self._entry(model)
        return listed.vision if listed else False

    def image_tokens_of(self, model: ModelRef) -> int | None:
        """Input tokens one image counts as on `model`; None for a model that reads no images."""
        listed = self._entry(model)
        return listed.image_tokens if listed and listed.vision else None

    def vision_models(self) -> tuple[str, ...]:
        """Every listed `provider:model` that reads images, in the file's order."""
        return tuple(name for name, entry in self.models.items() if entry.vision)

    def _entry(self, model: ModelRef) -> ModelCapabilities | None:
        return self.models.get(f"{model.provider}:{model.model_id}")


def capabilities_path() -> Path:
    """The capabilities file inside the installed package (found from a source tree or a wheel)."""
    return Path(str(files("feedgap.models") / "data" / "capabilities.json"))


def load_capabilities() -> CapabilitiesFile:
    """Load the shipped capabilities file."""
    return CapabilitiesFile.model_validate_json(capabilities_path().read_text(encoding="utf-8"))


def chat_model_for(role: Role, settings: Settings) -> BaseChatModel:
    """The chat model the role should use, ready to bind tools to.

    Building it sends no request. Raises `ConfigError` when the role's provider has no client yet,
    when a reasoning effort is set for a model that doesn't accept it, or when the `vision` role's
    model reads no images. A provider would refuse such a call on every call of a batch; checked
    here, it fails before the first.
    """
    model = settings.models[role]
    check_reasoning_effort(model, settings.reasoning_effort)
    check_role_capabilities(role, model)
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


# The environment variable that sets the vision role's model, named in its error message.
VISION_SETTING = "FEEDGAP_MODEL_VISION"


def check_role_capabilities(role: Role, model: ModelRef) -> None:
    """Raise `ConfigError` when `role` needs something `model` can't do.

    Only the `vision` role needs a capability today: its model must read images. Every other role
    takes text, which every chat model reads.
    """
    if role is not Role.VISION:
        return
    capabilities = load_capabilities()
    if capabilities.reads_images(model):
        return
    name = f"{model.provider}:{model.model_id}"
    readers = ", ".join(capabilities.vision_models()) or "none listed"
    raise ConfigError(
        f"The {role.value!r} role's model {name} doesn't read images. "
        f"Set {VISION_SETTING} to a model that does, such as: {readers}."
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

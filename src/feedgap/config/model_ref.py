from dataclasses import dataclass

from feedgap.config.errors import ConfigError

EXPECTED_FORM = "<provider>:<model-id>"
SUPPORTED_PROVIDERS: tuple[str, ...] = ("groq", "openai", "anthropic", "google")


@dataclass(frozen=True)
class ModelRef:
    """A model chosen in configuration, such as provider "groq" and model ID "some-model"."""

    provider: str
    model_id: str


def parse_model_ref(value: str, setting: str) -> ModelRef:
    """Parse a `<provider>:<model-id>` string; `setting` names its source in error messages."""
    provider, separator, model_id = value.partition(":")
    if not separator or not provider or not model_id:
        raise ConfigError(f"{setting} must have the form {EXPECTED_FORM}, got {value!r}.")
    if provider not in SUPPORTED_PROVIDERS:
        supported = ", ".join(SUPPORTED_PROVIDERS)
        raise ConfigError(
            f"{setting} uses unsupported provider {provider!r}. Supported providers: {supported}."
        )
    return ModelRef(provider=provider, model_id=model_id)

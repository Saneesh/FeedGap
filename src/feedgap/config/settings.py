import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from dotenv import dotenv_values
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from feedgap.config.errors import ConfigError
from feedgap.config.keys import missing_key_problems
from feedgap.config.model_ref import EXPECTED_FORM, ModelRef, parse_model_ref
from feedgap.config.roles import Role, parse_role_overrides, resolve_models

DEFAULT_MODEL_SETTING = "FEEDGAP_DEFAULT_MODEL"
ENV_FILE = Path(".env")


class _EnvironmentSettings(BaseSettings):
    """Typed values read from environment variables, then from the .env file."""

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    feedgap_default_model: str = ""
    groq_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    google_api_key: SecretStr | None = None

    def present_keys(self) -> dict[str, SecretStr]:
        """Keys that are set and non-empty, by provider name."""
        keys = {
            "groq": self.groq_api_key,
            "openai": self.openai_api_key,
            "anthropic": self.anthropic_api_key,
            "google": self.google_api_key,
        }
        return {provider: key for provider, key in keys.items() if key and key.get_secret_value()}


@dataclass(frozen=True)
class Settings:
    """Validated configuration: models per role, and the API key of each provider in use."""

    default_model: ModelRef
    models: Mapping[Role, ModelRef]
    api_keys: Mapping[str, SecretStr]


def load_settings(env_file: Path = ENV_FILE) -> Settings:
    """Load and validate settings; raise one ConfigError listing every problem found."""
    # `_env_file` is a real pydantic-settings argument that pyright can't see in its signature.
    raw = _EnvironmentSettings(_env_file=env_file)  # pyright: ignore[reportCallIssue]
    api_keys = MappingProxyType(raw.present_keys())
    problems: list[str] = []
    default = _collect(problems, lambda: _parse_default(raw.feedgap_default_model))
    overrides = _collect(problems, lambda: parse_role_overrides(_all_variables(env_file)))
    if problems or default is None or overrides is None:
        raise _without_keys(problems, api_keys)
    models = resolve_models(default, overrides)
    key_problems = missing_key_problems(default, models, api_keys)
    if key_problems:
        raise _without_keys(key_problems, api_keys)
    return Settings(default_model=default, models=models, api_keys=api_keys)


def _without_keys(problems: Sequence[str], api_keys: Mapping[str, SecretStr]) -> ConfigError:
    """Build the error with every configured key value hidden, in case one was pasted elsewhere."""
    secrets = [key.get_secret_value() for key in api_keys.values()]
    return ConfigError(*(_hide(problem, secrets) for problem in problems))


def _hide(text: str, secrets: Sequence[str]) -> str:
    for secret in secrets:
        text = text.replace(secret, "[hidden key]")
    return text


def _parse_default(value: str) -> ModelRef:
    if not value:
        raise ConfigError(f"{DEFAULT_MODEL_SETTING} is not set. Set it to {EXPECTED_FORM}.")
    return parse_model_ref(value, DEFAULT_MODEL_SETTING)


def _all_variables(env_file: Path) -> dict[str, str]:
    """Every variable from the .env file and the environment; the environment wins."""
    from_file = {name.upper(): value for name, value in dotenv_values(env_file).items()}
    from_environment = {name.upper(): value for name, value in os.environ.items()}
    merged = from_file | from_environment
    return {name: value for name, value in merged.items() if value is not None}


def _collect[T](problems: list[str], load: Callable[[], T]) -> T | None:
    """Run `load`; on ConfigError add its problems to `problems` and return None."""
    try:
        return load()
    except ConfigError as error:
        problems.extend(error.problems)
        return None

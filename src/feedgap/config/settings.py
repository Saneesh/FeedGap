import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values
from pydantic_settings import BaseSettings, SettingsConfigDict

from feedgap.config.errors import ConfigError
from feedgap.config.model_ref import EXPECTED_FORM, ModelRef, parse_model_ref
from feedgap.config.roles import Role, parse_role_overrides, resolve_models

DEFAULT_MODEL_SETTING = "FEEDGAP_DEFAULT_MODEL"
ENV_FILE = Path(".env")


class _EnvironmentSettings(BaseSettings):
    """Typed values read from environment variables, then from the .env file."""

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    feedgap_default_model: str = ""


@dataclass(frozen=True)
class Settings:
    """Validated configuration: the default model and the model each role resolves to."""

    default_model: ModelRef
    models: Mapping[Role, ModelRef]


def load_settings(env_file: Path = ENV_FILE) -> Settings:
    """Load and validate settings; raise one ConfigError listing every problem found."""
    # `_env_file` is a real pydantic-settings argument that pyright can't see in its signature.
    raw = _EnvironmentSettings(_env_file=env_file)  # pyright: ignore[reportCallIssue]
    problems: list[str] = []
    default = _collect(problems, lambda: _parse_default(raw.feedgap_default_model))
    overrides = _collect(problems, lambda: parse_role_overrides(_all_variables(env_file)))
    if problems or default is None or overrides is None:
        raise ConfigError(*problems)
    return Settings(default_model=default, models=resolve_models(default, overrides))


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

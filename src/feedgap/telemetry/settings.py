"""Settings for tracing and logging, read like stage 0's model settings.

They live in their own class so that `feedgap config check` and the model settings stay as they are:
tracing has nothing to do with which model a role uses.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from pydantic_settings import BaseSettings, SettingsConfigDict

from feedgap.config.errors import ConfigError
from feedgap.config.settings import ENV_FILE

# Where a local Phoenix (`phoenix serve`) accepts spans over OTLP HTTP.
DEFAULT_TRACES_ENDPOINT = "http://127.0.0.1:6006/v1/traces"

LogLevel = Literal["debug", "info", "warning", "error"]
LOG_LEVELS: tuple[LogLevel, ...] = ("debug", "info", "warning", "error")
_SWITCH = {"on": True, "off": False}


@dataclass(frozen=True)
class TelemetrySettings:
    """Whether to send spans, where to send them, and which log lines to write."""

    tracing: bool
    traces_endpoint: str
    log_level: LogLevel


class _EnvironmentSettings(BaseSettings):
    """The raw text of each setting, from the environment, then from the .env file."""

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    feedgap_tracing: str = "on"
    feedgap_traces_endpoint: str = DEFAULT_TRACES_ENDPOINT
    feedgap_log_level: str = "info"


def load_telemetry_settings(env_file: Path = ENV_FILE) -> TelemetrySettings:
    """Load and check the settings; raise one ConfigError listing every problem found."""
    # `_env_file` is a real pydantic-settings argument that pyright can't see in its signature.
    raw = _EnvironmentSettings(_env_file=env_file)  # pyright: ignore[reportCallIssue]
    tracing = raw.feedgap_tracing.strip().lower()
    endpoint = raw.feedgap_traces_endpoint.strip()
    level = raw.feedgap_log_level.strip().lower()
    problems = [
        problem
        for problem in (
            _choice_problem("FEEDGAP_TRACING", raw.feedgap_tracing, tracing, tuple(_SWITCH)),
            _endpoint_problem(endpoint),
            _choice_problem("FEEDGAP_LOG_LEVEL", raw.feedgap_log_level, level, LOG_LEVELS),
        )
        if problem
    ]
    if problems:
        raise ConfigError(*problems)
    # `cast` tells pyright what the check above already proved: `level` is one of LOG_LEVELS.
    return TelemetrySettings(
        tracing=_SWITCH[tracing], traces_endpoint=endpoint, log_level=cast(LogLevel, level)
    )


def _choice_problem(setting: str, raw: str, value: str, allowed: tuple[str, ...]) -> str | None:
    if value in allowed:
        return None
    return f"{setting} is {raw!r}; use one of: {', '.join(allowed)}."


def _endpoint_problem(endpoint: str) -> str | None:
    if endpoint.startswith(("http://", "https://")):
        return None
    return (
        f"FEEDGAP_TRACES_ENDPOINT is {endpoint!r}; it must be a URL starting with http:// or "
        f"https://, such as {DEFAULT_TRACES_ENDPOINT}."
    )

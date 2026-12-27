"""Settings for the model gateway, read from the environment, then from `.env`.

Every setting has a default that suits Groq's free tier, so none is required. Each value is read as
text and checked here, so a bad value is named with the setting it came from, all problems together.
"""

import math
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from feedgap.config.errors import ConfigError
from feedgap.config.settings import ENV_FILE

DEFAULT_CACHE_PATH = Path("data/cache/responses.sqlite")
_SWITCH = {"on": True, "off": False}


@dataclass(frozen=True)
class GatewaySettings:
    """Budgets in US dollars; rates per minute; waits in seconds.

    `retries` is how many times a failed call is tried again (so at most `retries + 1` attempts).
    `rate_rpd` is the provider's daily request limit. It only estimates how many days a batch
    needs; nothing waits for it, since a day is far longer than any wait worth making.
    `max_wait_seconds` is the longest `retry-after` the gateway waits out; a longer one means a
    daily limit, and the call fails at once instead.
    """

    run_budget: Decimal
    batch_budget: Decimal
    rate_rpm: int
    rate_tpm: int
    retries: int
    max_wait_seconds: float
    cache: bool
    cache_path: Path
    rate_rpd: int = 100


class _EnvironmentSettings(BaseSettings):
    """The raw text of each setting, from the environment, then from the .env file."""

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    feedgap_run_budget: str = "0.02"
    feedgap_batch_budget: str = "0.50"
    feedgap_rate_rpm: str = "30"
    feedgap_rate_tpm: str = "8000"
    feedgap_rate_rpd: str = "100"
    feedgap_gateway_retries: str = "3"
    feedgap_gateway_max_wait: str = "60"
    feedgap_cache: str = "on"
    feedgap_cache_path: str = str(DEFAULT_CACHE_PATH)


def load_gateway_settings(env_file: Path = ENV_FILE) -> GatewaySettings:
    """Load and check the settings; raise one ConfigError listing every problem found."""
    # `_env_file` is a real pydantic-settings argument that pyright can't see in its signature.
    raw = _EnvironmentSettings(_env_file=env_file)  # pyright: ignore[reportCallIssue]
    problems: list[str] = []
    # Each reader returns the value, or a placeholder after adding a problem to `problems`. A
    # placeholder is never used: any problem raises below, before the settings are built.
    run_budget = _money("FEEDGAP_RUN_BUDGET", raw.feedgap_run_budget, problems)
    batch_budget = _money("FEEDGAP_BATCH_BUDGET", raw.feedgap_batch_budget, problems)
    rate_rpm = _whole("FEEDGAP_RATE_RPM", raw.feedgap_rate_rpm, 1, problems)
    rate_tpm = _whole("FEEDGAP_RATE_TPM", raw.feedgap_rate_tpm, 1, problems)
    rate_rpd = _whole("FEEDGAP_RATE_RPD", raw.feedgap_rate_rpd, 1, problems)
    retries = _whole("FEEDGAP_GATEWAY_RETRIES", raw.feedgap_gateway_retries, 0, problems)
    max_wait = _seconds("FEEDGAP_GATEWAY_MAX_WAIT", raw.feedgap_gateway_max_wait, problems)
    cache = _switch("FEEDGAP_CACHE", raw.feedgap_cache, problems)
    cache_path = raw.feedgap_cache_path.strip()
    if not cache_path:
        problems.append(f"FEEDGAP_CACHE_PATH is empty; for example {DEFAULT_CACHE_PATH}.")
    if problems:
        raise ConfigError(*problems)
    return GatewaySettings(
        run_budget=run_budget,
        batch_budget=batch_budget,
        rate_rpm=rate_rpm,
        rate_tpm=rate_tpm,
        retries=retries,
        max_wait_seconds=max_wait,
        cache=cache,
        cache_path=Path(cache_path),
        rate_rpd=rate_rpd,
    )


def _money(name: str, text: str, problems: list[str]) -> Decimal:
    try:
        value = Decimal(text.strip())
    except InvalidOperation:
        value = None
    # `is_finite` rules out "NaN" and "Infinity", which Decimal also accepts.
    if value is None or not value.is_finite() or value < 0:
        problems.append(f"{name} is {text!r}; give US dollars, 0 or more, such as 0.02.")
        return Decimal(0)
    return value


def _whole(name: str, text: str, least: int, problems: list[str]) -> int:
    try:
        value = int(text.strip())
    except ValueError:
        value = None
    if value is None or value < least:
        problems.append(f"{name} is {text!r}; give a whole number of {least} or more.")
        return least
    return value


def _seconds(name: str, text: str, problems: list[str]) -> float:
    try:
        value = float(text.strip())
    except ValueError:
        value = None
    # `math.isfinite` rules out "nan" and "inf", which float() also accepts.
    if value is None or not math.isfinite(value) or value < 0:
        problems.append(f"{name} is {text!r}; give a number of seconds, 0 or more.")
        return 0.0
    return value


def _switch(name: str, text: str, problems: list[str]) -> bool:
    value = _SWITCH.get(text.strip().lower())
    if value is None:
        problems.append(f"{name} is {text!r}; use one of: {', '.join(_SWITCH)}.")
        return False
    return value

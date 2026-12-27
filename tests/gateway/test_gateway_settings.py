"""Tests for the gateway settings: budgets, rate limits, retries, the longest wait and the cache."""

from decimal import Decimal
from pathlib import Path

import pytest

from feedgap.config.errors import ConfigError
from feedgap.gateway.settings import load_gateway_settings


def test_defaults_without_any_setting(tmp_path: Path) -> None:
    settings = load_gateway_settings(env_file=tmp_path / "missing.env")

    assert settings.run_budget == Decimal("0.02")
    assert settings.batch_budget == Decimal("0.50")
    assert settings.rate_rpm == 30
    assert settings.rate_tpm == 8000
    assert settings.retries == 3
    assert settings.max_wait_seconds == 60
    assert settings.cache is True
    assert settings.cache_path == Path("data/cache/responses.sqlite")


def test_each_setting_is_read_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for name, value in {
        "FEEDGAP_RUN_BUDGET": "0.05",
        "FEEDGAP_BATCH_BUDGET": "2",
        "FEEDGAP_RATE_RPM": "10",
        "FEEDGAP_RATE_TPM": "6000",
        "FEEDGAP_GATEWAY_RETRIES": "0",
        "FEEDGAP_GATEWAY_MAX_WAIT": "90",
        "FEEDGAP_CACHE": "Off",
        "FEEDGAP_CACHE_PATH": "elsewhere/cache.sqlite",
    }.items():
        monkeypatch.setenv(name, value)

    settings = load_gateway_settings(env_file=tmp_path / "missing.env")

    assert settings.run_budget == Decimal("0.05")
    assert settings.batch_budget == Decimal(2)
    assert settings.rate_rpm == 10
    assert settings.rate_tpm == 6000
    assert settings.retries == 0
    assert settings.max_wait_seconds == 90
    assert settings.cache is False
    assert settings.cache_path == Path("elsewhere/cache.sqlite")


def test_settings_are_read_from_the_env_file(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("FEEDGAP_RUN_BUDGET=0.01\nFEEDGAP_RATE_RPM=12\n", encoding="utf-8")

    settings = load_gateway_settings(env_file=env)

    assert settings.run_budget == Decimal("0.01")
    assert settings.rate_rpm == 12


def test_every_invalid_setting_is_named_together(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FEEDGAP_RUN_BUDGET", "-1")
    monkeypatch.setenv("FEEDGAP_RATE_RPM", "0")
    monkeypatch.setenv("FEEDGAP_CACHE", "maybe")

    with pytest.raises(ConfigError) as raised:
        load_gateway_settings(env_file=tmp_path / "missing.env")

    problems = raised.value.problems
    assert len(problems) == 3
    assert any("FEEDGAP_RUN_BUDGET" in problem for problem in problems)
    assert any("FEEDGAP_RATE_RPM" in problem for problem in problems)
    assert any("FEEDGAP_CACHE" in problem and "on, off" in problem for problem in problems)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("FEEDGAP_BATCH_BUDGET", "lots"),
        ("FEEDGAP_RATE_TPM", "-5"),
        ("FEEDGAP_RATE_TPM", "8k"),
        ("FEEDGAP_GATEWAY_RETRIES", "-1"),
        ("FEEDGAP_GATEWAY_MAX_WAIT", "soon"),
        ("FEEDGAP_CACHE_PATH", "  "),
    ],
)
def test_an_invalid_value_names_its_setting(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ConfigError, match=name):
        load_gateway_settings(env_file=tmp_path / "missing.env")


def test_daily_request_limit_defaults_to_100(tmp_path: Path) -> None:
    assert load_gateway_settings(env_file=tmp_path / "missing.env").rate_rpd == 100


def test_a_daily_request_limit_of_0_fails(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("FEEDGAP_RATE_RPD", "0")

    with pytest.raises(ConfigError, match="FEEDGAP_RATE_RPD"):
        load_gateway_settings(env_file=tmp_path / "missing.env")

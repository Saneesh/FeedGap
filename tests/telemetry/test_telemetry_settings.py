"""Tests for the tracing and logging settings."""

from pathlib import Path

import pytest

from feedgap.config.errors import ConfigError
from feedgap.telemetry.settings import DEFAULT_TRACES_ENDPOINT, load_telemetry_settings


def test_defaults_turn_tracing_on_for_a_local_phoenix() -> None:
    settings = load_telemetry_settings()

    assert settings.tracing is True
    assert settings.traces_endpoint == "http://127.0.0.1:6006/v1/traces" == DEFAULT_TRACES_ENDPOINT
    assert settings.log_level == "info"


def test_tracing_can_be_turned_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_TRACING", "off")

    assert load_telemetry_settings().tracing is False


def test_tracing_accepts_on_in_any_case(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_TRACING", "ON")

    assert load_telemetry_settings().tracing is True


def test_the_endpoint_can_be_replaced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_TRACES_ENDPOINT", "http://phoenix.local:6006/v1/traces")

    assert load_telemetry_settings().traces_endpoint == "http://phoenix.local:6006/v1/traces"


def test_log_level_can_be_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_LOG_LEVEL", "Warning")

    assert load_telemetry_settings().log_level == "warning"


def test_every_bad_value_is_reported_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_TRACING", "maybe")
    monkeypatch.setenv("FEEDGAP_LOG_LEVEL", "loud")

    with pytest.raises(ConfigError) as excinfo:
        load_telemetry_settings()

    tracing, log_level = excinfo.value.problems
    assert "FEEDGAP_TRACING" in tracing
    assert "'maybe'" in tracing
    assert "on, off" in tracing
    assert "FEEDGAP_LOG_LEVEL" in log_level
    assert "debug, info, warning, error" in log_level


def test_an_endpoint_without_http_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_TRACES_ENDPOINT", "localhost:6006")

    with pytest.raises(ConfigError) as excinfo:
        load_telemetry_settings()

    assert "FEEDGAP_TRACES_ENDPOINT" in str(excinfo.value)
    assert "http://" in str(excinfo.value)


def test_settings_are_read_from_the_env_file(isolated_settings: Path) -> None:
    (isolated_settings / ".env").write_text("FEEDGAP_TRACING=off\nFEEDGAP_LOG_LEVEL=debug\n")

    settings = load_telemetry_settings()

    assert settings.tracing is False
    assert settings.log_level == "debug"


def test_the_environment_wins_over_the_env_file(
    isolated_settings: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (isolated_settings / ".env").write_text("FEEDGAP_TRACING=off\n")
    monkeypatch.setenv("FEEDGAP_TRACING", "on")

    assert load_telemetry_settings().tracing is True

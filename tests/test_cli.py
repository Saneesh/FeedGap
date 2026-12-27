import socket
from typing import Any

import pytest
from typer.testing import CliRunner

from feedgap.cli import app

runner = CliRunner()


def test_check_lists_each_role_with_model_and_key_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:default-model")
    monkeypatch.setenv("FEEDGAP_MODEL_CRITIC", "anthropic:strong-model")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test-secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-secret")

    result = runner.invoke(app, ["config", "check"])

    assert result.exit_code == 0
    for role in ("persona", "fixer", "vision", "guard"):
        assert f"{role}" in result.stdout
    assert "groq:default-model" in result.stdout
    assert "anthropic:strong-model" in result.stdout
    assert "key present" in result.stdout
    assert "gsk-test-secret" not in result.stdout
    assert "sk-ant-test-secret" not in result.stdout


def test_check_reports_problems_and_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:default-model")

    result = runner.invoke(app, ["config", "check"])

    assert result.exit_code != 0
    assert "GROQ_API_KEY" in result.output


def test_check_makes_no_network_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse_connection(*args: Any, **kwargs: Any) -> socket.socket:
        raise AssertionError("config check must not open a network connection")

    monkeypatch.setattr(socket, "socket", refuse_connection)
    monkeypatch.setattr(socket, "create_connection", refuse_connection)
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:default-model")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test-secret")

    result = runner.invoke(app, ["config", "check"])

    assert result.exit_code == 0, result.output


def test_check_shows_the_reasoning_effort_and_the_daily_request_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:default-model")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test-secret")

    result = runner.invoke(app, ["config", "check"])

    assert result.exit_code == 0, result.output
    assert "provider default" in result.stdout
    assert "100 requests a day, for estimates only" in result.stdout


def test_check_shows_a_set_reasoning_effort(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:default-model")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test-secret")
    monkeypatch.setenv("FEEDGAP_REASONING_EFFORT", "high")

    result = runner.invoke(app, ["config", "check"])

    assert result.exit_code == 0, result.output
    assert "high" in result.stdout
    assert "provider default" not in result.stdout

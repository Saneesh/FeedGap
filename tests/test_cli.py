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


# The vision line (stage 8): whether the vision role's model reads images. A model that doesn't is
# a warning, not a failure, since the shopper and the text fix pass need no vision model.


def _vision_line(stdout: str) -> str:
    return next(line for line in stdout.splitlines() if line.startswith("vision "))


def test_check_says_the_default_model_reads_no_images_and_still_exits_0(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:openai/gpt-oss-20b")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test-secret")

    result = runner.invoke(app, ["config", "check"])

    assert result.exit_code == 0, result.output
    line = _vision_line(result.stdout)
    assert "reads no images" in line
    assert "FEEDGAP_MODEL_VISION" in line
    assert "image fix runs refuse to start" in line


def test_check_says_a_vision_model_reads_images(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:openai/gpt-oss-20b")
    monkeypatch.setenv("FEEDGAP_MODEL_VISION", "groq:qwen/qwen3.8-27b")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test-secret")

    result = runner.invoke(app, ["config", "check"])

    assert result.exit_code == 0, result.output
    line = _vision_line(result.stdout)
    assert "groq:qwen/qwen3.8-27b" in line
    assert "reads images" in line
    assert "reads no images" not in line


def test_only_the_vision_line_talks_about_images(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:openai/gpt-oss-20b")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test-secret")

    result = runner.invoke(app, ["config", "check"])

    other = [line for line in result.stdout.splitlines() if not line.startswith("vision ")]
    assert not any("images" in line for line in other)

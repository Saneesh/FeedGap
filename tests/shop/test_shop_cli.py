"""Tests for `feedgap shop`, with the scripted model in place of the real client.

`monkeypatch.setattr(cli, "chat_model_for", ...)` replaces the function the command uses to build
its client, for this test only, so no test reaches Groq.
"""

import socket
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models import BaseChatModel
from scripted_model import ScriptedChatModel, tool_reply
from typer.testing import CliRunner

from feedgap import cli
from feedgap.catalog.product import Attribute, Product
from feedgap.config.roles import Role
from feedgap.config.settings import Settings
from feedgap.feed.jsonl import export_feed

runner = CliRunner()

MISSION = "slim-quiet-dishwasher"
SLIM = {"field": "width", "operator": "max", "value": 45, "unit": "cm"}
SEARCH = ("search_products", {"category": "dishwasher", "filters": [SLIM]})
PICK = (
    "submit_pick",
    {"product_id": "DW-001", "confirmed": ["width 44.5 cm"], "reasons": "It fits the gap."},
)


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test that opens a network connection."""

    def refuse_connection(*args: Any, **kwargs: Any) -> socket.socket:
        raise AssertionError("feedgap shop tests must not open a network connection")

    monkeypatch.setattr(socket, "socket", refuse_connection)
    monkeypatch.setattr(socket, "create_connection", refuse_connection)


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:test-model")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test-secret")


@pytest.fixture
def feed(tmp_path: Path) -> Path:
    def dishwasher(product_id: str, width: str) -> Product:
        return Product(
            product_id=product_id,
            category="dishwasher",
            title=f"Dishwasher {product_id}",
            attributes={
                "width": Attribute(value=Decimal(width), unit="cm"),
                "noise": Attribute(value=Decimal(44), unit="dB"),
            },
        )

    path = tmp_path / "feed.jsonl"
    export_feed((dishwasher("DW-001", "44.5"), dishwasher("DW-002", "60")), path)
    return path


def use_model(monkeypatch: pytest.MonkeyPatch, model: BaseChatModel) -> list[Role]:
    """Make the command use `model`; return the list of roles it asked for a client for."""
    roles: list[Role] = []

    def fake_chat_model_for(role: Role, settings: Settings) -> BaseChatModel:
        roles.append(role)
        return model

    monkeypatch.setattr(cli, "chat_model_for", fake_chat_model_for)
    return roles


def refuse_model(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_client(role: Role, settings: Settings) -> BaseChatModel:
        raise AssertionError("this run must stop before building a model client")

    monkeypatch.setattr(cli, "chat_model_for", no_client)


@pytest.mark.usefixtures("configured")
def test_shop_prints_the_run_and_the_pick(monkeypatch: pytest.MonkeyPatch, feed: Path) -> None:
    model = ScriptedChatModel(
        replies=[
            tool_reply(SEARCH, input_tokens=900, output_tokens=40),
            tool_reply(PICK, input_tokens=1100, output_tokens=60),
        ]
    )
    roles = use_model(monkeypatch, model)

    result = runner.invoke(cli.app, ["shop", MISSION, "--feed", str(feed)])

    assert result.exit_code == 0, result.output
    assert roles == [Role.PERSONA]
    out = result.stdout
    header = [out.index("groq:test-model"), out.index("shopper/v1"), out.index("at most 8")]
    assert max(header) < out.index("Step 1")
    assert out.index("Step 1") < out.index("search_products") < out.index("Step 2")
    assert out.index("Step 2") < out.index("submit_pick")
    assert "picked" in out
    assert "DW-001" in out
    assert "It fits the gap." in out
    assert "gsk-test-secret" not in result.output


@pytest.mark.usefixtures("configured")
def test_shop_passes_the_step_limit_on(monkeypatch: pytest.MonkeyPatch, feed: Path) -> None:
    model = ScriptedChatModel(replies=[tool_reply(SEARCH), tool_reply(SEARCH)])
    use_model(monkeypatch, model)

    result = runner.invoke(cli.app, ["shop", MISSION, "--feed", str(feed), "--max-steps", "2"])

    assert result.exit_code == 0, result.output
    assert "at most 2" in result.stdout
    assert "step_limit" in result.stdout
    assert len(model.received) == 2


@pytest.mark.usefixtures("configured")
def test_unknown_mission_lists_the_known_ones(monkeypatch: pytest.MonkeyPatch, feed: Path) -> None:
    refuse_model(monkeypatch)

    result = runner.invoke(cli.app, ["shop", "no-such-mission", "--feed", str(feed)])

    assert result.exit_code != 0
    assert "no-such-mission" in result.output
    assert "slim-quiet-dishwasher" in result.output
    assert "shallow-washer" in result.output


@pytest.mark.usefixtures("configured")
def test_missing_feed_says_how_to_make_one(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    refuse_model(monkeypatch)
    missing = tmp_path / "nowhere" / "feed.jsonl"

    result = runner.invoke(cli.app, ["shop", MISSION, "--feed", str(missing)])

    assert result.exit_code != 0
    assert "feedgap data generate" in result.output


@pytest.mark.usefixtures("configured")
def test_invalid_feed_names_the_problem(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    refuse_model(monkeypatch)
    bad = tmp_path / "feed.jsonl"
    bad.write_text("not json\n", encoding="utf-8")

    result = runner.invoke(cli.app, ["shop", MISSION, "--feed", str(bad)])

    assert result.exit_code != 0
    assert "Line 1" in result.output


def test_invalid_configuration_fails_before_any_model(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:test-model")  # but no GROQ_API_KEY
    refuse_model(monkeypatch)

    result = runner.invoke(cli.app, ["shop", MISSION, "--feed", str(feed)])

    assert result.exit_code != 0
    assert "GROQ_API_KEY" in result.output


def test_provider_without_a_client_fails_cleanly(
    feed: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "anthropic:some-model")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-secret")

    result = runner.invoke(cli.app, ["shop", MISSION, "--feed", str(feed)])

    assert result.exit_code == 1
    assert "langchain-anthropic" in result.output
    assert "sk-ant-test-secret" not in result.output


@pytest.mark.usefixtures("configured")
def test_a_failed_model_call_exits_1(monkeypatch: pytest.MonkeyPatch, feed: Path) -> None:
    use_model(
        monkeypatch, ScriptedChatModel(replies=[tool_reply(SEARCH), RuntimeError("rate limited")])
    )

    result = runner.invoke(cli.app, ["shop", MISSION, "--feed", str(feed)])

    assert result.exit_code == 1
    assert "Step 1" in result.stdout
    assert "Outcome:  error" in result.stdout
    assert "RuntimeError: rate limited" in result.stdout


@pytest.mark.usefixtures("configured")
def test_no_pick_exits_0(monkeypatch: pytest.MonkeyPatch, feed: Path) -> None:
    no_pick = ("submit_pick", {"unconfirmed": ["noise"], "reasons": "None lists its noise."})
    use_model(monkeypatch, ScriptedChatModel(replies=[tool_reply(no_pick)]))

    result = runner.invoke(cli.app, ["shop", MISSION, "--feed", str(feed)])

    assert result.exit_code == 0, result.output
    assert "Outcome:  no_pick" in result.stdout

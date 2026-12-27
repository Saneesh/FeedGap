"""The reasoning effort and step limit of a run (stage 6): sent with every call, kept on the
record, carried by the run span, and chosen with `feedgap shop --effort`."""

import json
from pathlib import Path

import pytest
from langchain_core.language_models import BaseChatModel
from openinference.semconv.trace import SpanAttributes
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from scripted_model import ScriptedChatModel, tool_reply
from test_agent_run import MISSION, MODEL, PICK, PROMPT, fake_clock, fake_timer
from test_run_gateway import RecordingGateway
from test_shop_cli import MISSION as CLI_MISSION
from test_shop_cli import PICK as CLI_PICK
from test_shop_cli import SLIM
from test_workflow_run import PROMPT as WORKFLOW_PROMPT
from test_workflow_run import pick, plan, width_at_most
from typer.testing import CliRunner

from feedgap import cli
from feedgap.config.roles import Role
from feedgap.config.settings import Settings
from feedgap.shop.agent import RunRecord, run_shopper
from feedgap.shop.view import FeedView
from feedgap.shop.workflow import run_workflow
from feedgap.telemetry.spans import SpanTelemetry

runner = CliRunner()


def test_an_agent_run_records_its_effort_and_max_steps_and_its_span_carries_them(
    view: FeedView,
) -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    gateway = RecordingGateway()

    record = run_shopper(
        ScriptedChatModel(replies=[tool_reply(PICK)]),
        MODEL,
        PROMPT,
        MISSION,
        view,
        max_steps=4,
        reasoning_effort="medium",
        clock=fake_clock(),
        timer=fake_timer(),
        telemetry=SpanTelemetry(provider.get_tracer("feedgap")),
        gateway=gateway,
    )

    assert (record.reasoning_effort, record.max_steps) == ("medium", 4)
    assert [context.reasoning_effort for context in gateway.contexts] == ["medium"]
    [run_span] = [span for span in exporter.get_finished_spans() if span.name == "shopper_run"]
    metadata = json.loads(str((run_span.attributes or {})[SpanAttributes.METADATA]))
    assert (metadata["reasoning_effort"], metadata["max_steps"]) == ("medium", 4)


def test_an_agent_run_without_effort_records_none(view: FeedView) -> None:
    record = run_shopper(
        ScriptedChatModel(replies=[tool_reply(PICK)]),
        MODEL,
        PROMPT,
        MISSION,
        view,
        clock=fake_clock(),
        timer=fake_timer(),
    )

    assert (record.reasoning_effort, record.max_steps) == (None, 8)


def test_a_workflow_run_sends_its_effort_on_both_calls_and_records_max_steps_3(
    view: FeedView,
) -> None:
    gateway = RecordingGateway()

    record = run_workflow(
        ScriptedChatModel(replies=[plan(width_at_most(45)), pick("DW-001")]),
        MODEL,
        WORKFLOW_PROMPT,
        MISSION,
        view,
        reasoning_effort="low",
        clock=fake_clock(),
        timer=fake_timer(),
        gateway=gateway,
    )

    assert [context.reasoning_effort for context in gateway.contexts] == ["low", "low"]
    assert (record.reasoning_effort, record.max_steps) == ("low", 3)


# The command, with the scripted model in place of the real client (see test_shop_cli.py).


def capture(monkeypatch: pytest.MonkeyPatch, model: BaseChatModel) -> dict[str, object]:
    """Make the command use `model`; return what it built the client with, and the record."""
    seen: dict[str, object] = {}

    def fake_chat_model_for(role: Role, settings: Settings) -> BaseChatModel:
        seen["effort"] = settings.reasoning_effort
        return model

    def keep_record(record: RunRecord, store: Path) -> bool:
        seen["record"] = record
        return True

    monkeypatch.setattr(cli, "chat_model_for", fake_chat_model_for)
    monkeypatch.setattr(cli, "_save", keep_record)
    return seen


@pytest.mark.usefixtures("no_network", "isolated", "configured")
def test_shop_effort_builds_the_client_with_it_shows_it_and_records_it(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    seen = capture(monkeypatch, ScriptedChatModel(replies=[tool_reply(CLI_PICK)]))

    result = runner.invoke(cli.app, ["shop", CLI_MISSION, "--feed", str(feed), "--effort", "low"])

    assert result.exit_code == 0, result.output
    assert seen["effort"] == "low"
    assert "Effort:   low" in result.stdout
    record = seen["record"]
    assert isinstance(record, RunRecord)
    assert (record.reasoning_effort, record.max_steps) == ("low", 8)


@pytest.mark.usefixtures("no_network", "isolated", "configured")
def test_shop_without_effort_shows_the_provider_default(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    seen = capture(monkeypatch, ScriptedChatModel(replies=[tool_reply(CLI_PICK)]))

    result = runner.invoke(cli.app, ["shop", CLI_MISSION, "--feed", str(feed)])

    assert result.exit_code == 0, result.output
    assert seen["effort"] is None
    assert "Effort:   provider default" in result.stdout


@pytest.mark.usefixtures("no_network", "isolated", "configured")
def test_shop_with_an_unknown_effort_fails_before_building_a_client(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    seen = capture(monkeypatch, ScriptedChatModel(replies=[]))

    result = runner.invoke(cli.app, ["shop", CLI_MISSION, "--feed", str(feed), "--effort", "max"])

    assert result.exit_code != 0
    assert "effort" not in seen
    for effort in ("low", "medium", "high"):
        assert effort in result.output


@pytest.mark.usefixtures("no_network", "isolated", "configured")
def test_a_workflow_shop_records_its_effort_and_3_steps(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    plan_reply = tool_reply(
        ("make_plan", {"category": "dishwasher", "filters": [SLIM], "words": "slim quiet"})
    )
    seen = capture(monkeypatch, ScriptedChatModel(replies=[plan_reply, tool_reply(CLI_PICK)]))

    result = runner.invoke(
        cli.app,
        ["shop", CLI_MISSION, "--feed", str(feed), "--runner", "workflow", "--effort", "low"],
    )

    assert result.exit_code == 0, result.output
    record = seen["record"]
    assert isinstance(record, RunRecord)
    assert (record.reasoning_effort, record.max_steps) == ("low", 3)

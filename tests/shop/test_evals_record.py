"""Tests for `feedgap evals record` (task 7.3): the chosen setup's replies are taken from the
response cache into the recordings file, with no live call; a call missing from the cache stops it
and leaves the old file; `--allow-live` runs only after a confirmation naming the model and caps.
The only model is a scripted one."""

from pathlib import Path

import pytest
from langchain_core.language_models import BaseChatModel
from scripted_model import ScriptedChatModel, tool_reply
from test_shop_cli import MISSION, PICK, SEARCH
from typer.testing import CliRunner

from feedgap import cli
from feedgap.config.roles import Role
from feedgap.config.settings import Settings
from feedgap.evals import command as evals_command
from feedgap.evals.chosen import ChosenEvalSet, ChosenScores, ChosenSetup, ChosenSetupSpec
from feedgap.feed.jsonl import import_feed
from feedgap.gateway.cache import ResponseCache
from feedgap.gateway.gateway import Gateway, ReplyHook
from feedgap.gateway.settings import GatewaySettings
from feedgap.packs.pack import load_packs
from feedgap.shop.view import FeedView

runner = CliRunner()

pytestmark = pytest.mark.usefixtures("no_network", "isolated", "configured")

# Two runs (repeats 1 and 2) of two calls each: a search, then a pick.
RUNS = 2


def a_chosen(feed: Path, *, repeats: int = RUNS) -> ChosenSetup:
    """The baseline chosen on the test feed, with made-up scores: recording doesn't read them."""
    return ChosenSetup(
        setup=ChosenSetupSpec(
            runner="agent",
            effort=None,
            max_steps=8,
            prompt_id="shopper/v2",
            model="groq:test-model",
        ),
        scores=ChosenScores(
            runs=repeats,
            passed=repeats,
            pass_rate=1.0,
            interval_low=0.3,
            interval_high=1.0,
            cost_per_completed="0.001",  # pyright: ignore[reportArgumentType]
            median_calls=2,
            median_latency_seconds=1.0,
            p95_latency_seconds=1.0,
        ),
        eval_set=ChosenEvalSet(personas=(None,), missions=(MISSION,), repeats=repeats),
        feed_fingerprint=FeedView.of(import_feed(feed), load_packs()).fingerprint,
        bar_id="bar/v1",
        batch_id="sweep-1",
        cost_tolerance=0.1,
        chosen_on="2026-12-27",  # pyright: ignore[reportArgumentType]
    )


@pytest.fixture
def files(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, feed: Path) -> Path:
    """The chosen setup file written, and the recordings file's path, both in `tmp_path`."""
    chosen = tmp_path / "evals_data" / "chosen_setup.json"
    chosen.parent.mkdir()
    chosen.write_text(a_chosen(feed).model_dump_json(), encoding="utf-8")
    recordings = tmp_path / "evals_data" / "recordings.jsonl"
    monkeypatch.setattr(evals_command, "chosen_path", lambda: chosen)
    monkeypatch.setattr(evals_command, "recordings_path", lambda: recordings)
    return recordings


def no_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """A live recording's gateway with the response cache but no rate limit, so no test waits
    for real for room in the provider's per-minute limits."""

    def build(settings: GatewaySettings, *, on_reply: ReplyHook | None = None) -> Gateway:
        return Gateway(cache=ResponseCache(settings.cache_path), on_reply=on_reply)

    monkeypatch.setattr(evals_command, "build_gateway", build)


def scripted(monkeypatch: pytest.MonkeyPatch) -> list[Role]:
    """A live model that searches then picks, for each run; returns the roles it was built for."""
    model = ScriptedChatModel(replies=[tool_reply(SEARCH), tool_reply(PICK)] * RUNS)
    built: list[Role] = []

    def fake(role: Role, settings: Settings) -> BaseChatModel:
        built.append(role)
        return model

    monkeypatch.setattr(evals_command, "chat_model_for", fake)
    no_rate_limit(monkeypatch)
    return built


def refuse(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_client(role: Role, settings: Settings) -> BaseChatModel:
        raise AssertionError("recording from the cache must build no model client")

    monkeypatch.setattr(evals_command, "chat_model_for", no_client)


def record(feed: Path, *options: str, answer: str | None = None) -> tuple[int, str]:
    result = runner.invoke(
        cli.app, ["evals", "record", "--feed", str(feed), *options], input=answer
    )
    return result.exit_code, result.output


def test_a_filled_cache_is_recorded_with_no_live_call(
    monkeypatch: pytest.MonkeyPatch, feed: Path, files: Path
) -> None:
    # Fill the response cache as the sweep would have: one live recording.
    scripted(monkeypatch)
    code, output = record(feed, "--allow-live", answer="y\n")
    assert code == 0, output
    live = files.read_text(encoding="utf-8")
    files.unlink()
    refuse(monkeypatch)

    code, output = record(feed)

    assert code == 0, output
    assert f"Recorded 4 calls from {RUNS} runs of agent/default/8" in output
    assert files.read_text(encoding="utf-8") == live


def test_a_call_missing_from_the_cache_stops_it_and_keeps_the_old_file(
    monkeypatch: pytest.MonkeyPatch, feed: Path, files: Path
) -> None:
    refuse(monkeypatch)
    files.write_text("old\n", encoding="utf-8")

    code, output = record(feed)

    assert code == 1
    assert f"no persona × {MISSION} (repeat 1): call 1 is not in the response cache" in output
    assert "--allow-live" in output
    assert files.read_text(encoding="utf-8") == "old\n"


def test_allow_live_asks_first_naming_the_model_and_caps(
    monkeypatch: pytest.MonkeyPatch, feed: Path, files: Path
) -> None:
    built = scripted(monkeypatch)

    code, output = record(feed, "--allow-live", answer="n\n")

    assert code == 1
    assert "groq:test-model" in output
    assert "$0.02 per run" in output
    assert "$0.50 in all" in output
    assert "Nothing was recorded." in output
    assert built == []
    assert not files.exists()


def test_with_no_chosen_setup_it_says_to_choose_one(
    monkeypatch: pytest.MonkeyPatch, feed: Path, tmp_path: Path
) -> None:
    monkeypatch.setattr(evals_command, "chosen_path", lambda: tmp_path / "none.json")

    code, output = record(feed)

    assert code == 1
    assert "feedgap evals choose" in output


def test_a_feed_other_than_the_chosen_setups_is_refused(
    monkeypatch: pytest.MonkeyPatch, full_feed: Path, files: Path
) -> None:
    refuse(monkeypatch)

    code, output = record(full_feed)

    assert code == 1
    assert "not the feed the setup was chosen on" in output

"""Tests for `feedgap evals gate` (task 7.4): the chosen setup's recordings are replayed on the
clean feed, judged and scored, and the gate fails on a pass rate below the bar, a cost above the
tolerance, or recordings out of date. The recordings come from a scripted model; the gate itself
builds no model and needs no key."""

from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from scripted_model import ScriptedChatModel, tool_reply
from test_evals_record import a_chosen, no_rate_limit
from test_shop_cli import MISSION, PICK, SEARCH
from typer.testing import CliRunner

from feedgap import cli
from feedgap.config.roles import Role
from feedgap.config.settings import Settings
from feedgap.evals import command as evals_command
from feedgap.evals import replay as evals_replay
from feedgap.feed.jsonl import import_feed
from feedgap.losses.classify import Judgement, Verdict, judge
from feedgap.pricing.prices import ModelPrice, PriceFile, load_shipped_prices
from feedgap.prompts.loader import Prompt, load_prompt

runner = CliRunner()

pytestmark = pytest.mark.usefixtures("no_network", "isolated", "configured")

RUNS = 3
# Each call: 1000 input tokens at $0.50 and 100 output at $2.00 per million, $0.0007; two calls a
# run, so $0.0014 per completed mission when every run passes.
COST = Decimal("0.0014")
REPLIES: list[AIMessage | Exception] = [
    tool_reply(SEARCH, input_tokens=1000, output_tokens=100),
    tool_reply(PICK, input_tokens=1000, output_tokens=100),
]
LABEL = f"no persona × {MISSION}"


def prices(input_price: str = "0.50") -> PriceFile:
    shipped = load_shipped_prices()
    price = ModelPrice(input=Decimal(input_price), output=Decimal("2.00"))
    return shipped.model_copy(update={"models": {**shipped.models, "groq:test-model": price}})


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, feed: Path, configured: None) -> Path:
    """A chosen baseline with 3 passing runs at $0.0014 each, its recordings made by a scripted
    model, a 0.9 bar, and the gate's clean feed set to the test feed. Returns the recordings. It
    asks for `configured` so the model is set before the recording runs."""
    folder = tmp_path / "evals_data"
    folder.mkdir()
    chosen = folder / "chosen_setup.json"
    base = a_chosen(feed, repeats=RUNS)
    scores = base.scores.model_copy(update={"cost_per_completed": COST})
    chosen.write_text(base.model_copy(update={"scores": scores}).model_dump_json())
    recordings = folder / "recordings.jsonl"
    bar = folder / "quality_bar.json"
    bar.write_text('{"id": "bar/v1", "min_pass_rate": 0.9, "reason": "a test bar"}')
    monkeypatch.setattr(evals_command, "chosen_path", lambda: chosen)
    monkeypatch.setattr(evals_command, "recordings_path", lambda: recordings)
    monkeypatch.setattr(evals_command, "bar_path", lambda: bar)
    monkeypatch.setattr(evals_command, "load_shipped_prices", prices)
    monkeypatch.setattr(evals_command, "clean_products", lambda packs: import_feed(feed))

    model = ScriptedChatModel(replies=REPLIES * RUNS)
    monkeypatch.setattr(evals_command, "chat_model_for", lambda role, settings: model)
    no_rate_limit(monkeypatch)
    made = runner.invoke(
        cli.app, ["evals", "record", "--feed", str(feed), "--allow-live"], input="y\n"
    )
    assert made.exit_code == 0, made.output

    def no_client(role: Role, settings: Settings) -> BaseChatModel:
        raise AssertionError("the gate must build no model client")

    monkeypatch.setattr(evals_command, "chat_model_for", no_client)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    return recordings


def gate() -> tuple[int, str]:
    result = runner.invoke(cli.app, ["evals", "gate"])
    return result.exit_code, result.output


@pytest.mark.usefixtures("recorded")
def test_the_gate_passes_with_no_key_and_prints_the_scores_next_to_the_chosen() -> None:
    code, output = gate()

    assert code == 0, output
    assert "Pass rate:   1.00 (chosen 1.00; bar/v1 needs at least 0.9)" in output
    assert "Cost per completed mission: $0.0014 (chosen $0.0014, at most $0.00154)" in output
    assert "The gate passes." in output


@pytest.mark.usefixtures("recorded")
def test_a_judge_counting_two_picks_wrong_fails_naming_the_rate_bar_and_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    judged: list[int] = []

    def strict_judge(record: object, mission: object, truth: object) -> Judgement:
        judged.append(1)
        if len(judged) <= 2:
            return Judgement(verdict=Verdict.WRONG_PICK)
        return judge(record, mission, truth)  # pyright: ignore[reportArgumentType]

    monkeypatch.setattr(evals_command, "judge", strict_judge)

    code, output = gate()

    assert code == 1
    assert "Pass rate 0.33 is below bar/v1's minimum of 0.9" in output
    assert f"{LABEL} (repeat 1): wrong_pick" in output
    assert f"{LABEL} (repeat 2): wrong_pick" in output


@pytest.mark.usefixtures("recorded")
def test_a_price_raised_20_percent_fails_on_cost(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(evals_command, "load_shipped_prices", lambda: prices("0.60"))

    code, output = gate()

    # 1000 × $0.60 + 100 × $2.00 per million is $0.0008 a call, $0.0016 a mission.
    assert code == 1
    assert (
        "Cost per completed mission $0.0016 is above the chosen $0.0014 plus its 10% tolerance"
    ) in output


@pytest.mark.usefixtures("recorded")
def test_a_changed_prompt_fails_saying_the_recordings_are_out_of_date(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def changed(prompt_id: str) -> Prompt:
        prompt = load_prompt(prompt_id)
        return replace(prompt, text=prompt.text + "\nBe brief.")

    monkeypatch.setattr(evals_replay, "load_prompt", changed)

    code, output = gate()

    assert code == 1
    assert "The recordings are out of date" in output
    assert f"{LABEL} (repeat 1): call 1 has no recording" in output
    assert "needs approval" in output


def test_with_no_chosen_setup_the_gate_passes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(evals_command, "chosen_path", lambda: tmp_path / "none.json")

    code, output = gate()

    assert code == 0, output
    assert "no setup chosen yet" in output


def test_a_chosen_setup_with_no_recordings_fails_naming_the_file(recorded: Path) -> None:
    recorded.unlink()

    code, output = gate()

    assert code == 1
    assert str(recorded) in output
    assert "feedgap evals record" in output


@pytest.mark.usefixtures("recorded")
def test_a_different_clean_feed_fails_saying_the_feed_changed(
    monkeypatch: pytest.MonkeyPatch, full_feed: Path
) -> None:
    monkeypatch.setattr(evals_command, "clean_products", lambda packs: import_feed(full_feed))

    code, output = gate()

    assert code == 1
    assert "The clean feed changed" in output


@pytest.mark.usefixtures("recorded")
def test_in_github_actions_each_failure_is_also_an_error_annotation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(evals_command, "load_shipped_prices", lambda: prices("0.60"))
    monkeypatch.setenv("GITHUB_ACTIONS", "true")

    code, output = gate()

    assert code == 1
    annotations = [line for line in output.splitlines() if line.startswith("::error")]
    assert len(annotations) == 1
    assert "Cost per completed mission" in annotations[0]


@pytest.mark.usefixtures("recorded")
def test_outside_github_actions_there_are_no_annotations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(evals_command, "load_shipped_prices", lambda: prices("0.60"))

    _, output = gate()

    assert "::error" not in output

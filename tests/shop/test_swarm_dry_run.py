"""Tests for `feedgap swarm --dry-run`: the plan, its most calls and cost, and nothing run."""

from pathlib import Path

import pytest
from scripted_model import ScriptedChatModel, tool_reply
from test_shop_cli import MISSION, PICK, SEARCH, price_test_model, refuse_model, use_model
from typer.testing import CliRunner

from feedgap import cli
from feedgap.personas import loader

runner = CliRunner()

pytestmark = pytest.mark.usefixtures("no_network", "isolated", "configured")


def dry_run(feed: Path, *options: str) -> str:
    result = runner.invoke(cli.app, ["swarm", "--feed", str(feed), "--dry-run", *options])
    assert result.exit_code == 0, result.output
    return result.stdout


def test_the_default_dry_run_plans_18_cells_and_runs_nothing(
    monkeypatch: pytest.MonkeyPatch, full_feed: Path, tmp_path: Path
) -> None:
    refuse_model(monkeypatch)
    price_test_model(monkeypatch)
    # The free-tier defaults, not the test fixture's large limits.
    monkeypatch.delenv("FEEDGAP_RATE_RPM")
    monkeypatch.delenv("FEEDGAP_RATE_TPM")

    out = dry_run(full_feed)

    assert "Cells:       18 (3 personas × 6 missions × 1 repeat × 1 runner)" in out
    assert "Skipped" not in out
    assert "careful/v1, hurried/v1, text_first/v1" in out
    assert "Most calls:  144 (18 cells × at most 8 steps)" in out
    assert "Estimate:    at most $0.36: the $0.02 run cap for each cell" in out
    assert "Run cap:     $0.02" in out
    assert "Batch cap:   $0.50" in out
    assert "Rate limits: 30 requests and 8000 tokens a minute" in out
    assert "Nothing was run or saved." in out
    assert not (tmp_path / "data" / "runs" / "runs.sqlite").exists()


def test_one_mission_two_repeats_both_runners_is_12_cells(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    refuse_model(monkeypatch)

    out = dry_run(feed, "--missions", MISSION, "--repeats", "2", "--runner", "both")

    assert "Cells:       12 (3 personas × 1 mission × 2 repeats × 2 runners)" in out


def test_all_missions_is_90_cells(monkeypatch: pytest.MonkeyPatch, full_feed: Path) -> None:
    refuse_model(monkeypatch)

    assert "Cells:       90 " in dry_run(full_feed, "--missions", "all")


def test_a_fourth_persona_folder_makes_24_cells(
    monkeypatch: pytest.MonkeyPatch, full_feed: Path, tmp_path: Path
) -> None:
    refuse_model(monkeypatch)
    personas = tmp_path / "personas"
    for name in ("careful", "hurried", "text_first", "bargain_hunter"):
        (personas / name).mkdir(parents=True)
        (personas / name / "v1.md").write_text(f"prompt: {name}/v1\n\nShop {name}.\n")
    monkeypatch.setattr(loader, "shipped_personas_folder", lambda: personas)

    assert "Cells:       24 (4 personas" in dry_run(full_feed)


def test_the_estimate_uses_stored_runs_on_the_same_model(
    monkeypatch: pytest.MonkeyPatch, feed: Path, full_feed: Path
) -> None:
    price_test_model(monkeypatch)
    # The same run twice: the cache would make the second free, which isn't what is measured here.
    monkeypatch.setenv("FEEDGAP_CACHE", "off")
    for _ in range(2):
        # $0.0009 + $0.0003 = $0.0012 a run, at $0.50 and $2.00 per million tokens.
        use_model(
            monkeypatch,
            ScriptedChatModel(
                replies=[
                    tool_reply(SEARCH, input_tokens=1200, output_tokens=150),
                    tool_reply(PICK, input_tokens=400, output_tokens=50),
                ]
            ),
        )
        shop = runner.invoke(cli.app, ["shop", MISSION, "--feed", str(feed)])
        assert shop.exit_code == 0, shop.output
    refuse_model(monkeypatch)

    # 18 cells: the feed with every category, so no mission is skipped.
    out = dry_run(full_feed)

    assert "Estimate:    $0.0216: the mean cost of 2 stored runs on this model, per cell" in out


def test_an_unpriced_model_has_no_estimate_or_cap(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    refuse_model(monkeypatch)

    out = dry_run(feed)

    assert "Estimate:    cost unknown, uncapped (the model has no price)" in out


@pytest.mark.parametrize(
    ("option", "value", "named"),
    [
        ("--personas", "careful/v1,grumpy/v1", "grumpy/v1"),
        ("--missions", "no-such-mission", "no-such-mission"),
        ("--runner", "robot", "robot"),
    ],
)
def test_an_unknown_name_fails_before_any_model(
    monkeypatch: pytest.MonkeyPatch, feed: Path, option: str, value: str, named: str
) -> None:
    refuse_model(monkeypatch)

    result = runner.invoke(cli.app, ["swarm", "--feed", str(feed), option, value])

    assert result.exit_code != 0
    assert named in result.output


def test_a_dishwasher_feed_plans_only_dishwasher_missions_and_says_what_it_skipped(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    refuse_model(monkeypatch)

    out = dry_run(feed)

    assert "Cells:       6 (3 personas × 2 missions × 1 repeat × 1 runner)" in out
    assert "Missions:    slim-quiet-dishwasher, family-dishwasher" in out
    assert (
        "Skipped:     4 missions: the feed has no refrigerator or washing machine products" in out
    )


def test_a_named_mission_of_a_category_the_feed_lacks_fails(
    monkeypatch: pytest.MonkeyPatch, feed: Path
) -> None:
    refuse_model(monkeypatch)

    result = runner.invoke(
        cli.app, ["swarm", "--feed", str(feed), "--missions", "narrow-fridge-freezer", "--dry-run"]
    )

    assert result.exit_code != 0
    assert "narrow-fridge-freezer" in result.output
    assert "refrigerator" in result.output


def test_the_dry_run_shows_requests_and_days_from_the_step_limits(
    monkeypatch: pytest.MonkeyPatch, full_feed: Path
) -> None:
    refuse_model(monkeypatch)
    monkeypatch.setenv("FEEDGAP_RATE_RPD", "100")

    out = dry_run(full_feed, "--runner", "both")

    # 18 agent cells at 8 steps and 18 workflow cells at 3 calls; no stored runs yet.
    assert "Requests:    198 (step limits), about 2 days at 100 requests a day" in out

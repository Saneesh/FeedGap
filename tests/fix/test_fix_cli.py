from pathlib import Path

import pytest
from fix_fakes import AcceptingCritic, ListingFixer
from langchain_core.language_models import BaseChatModel
from typer.testing import CliRunner

from feedgap import cli
from feedgap.catalog.product import Product
from feedgap.config.roles import Role
from feedgap.config.settings import Settings
from feedgap.feed.jsonl import export_feed
from feedgap.fix import command as fix_command
from feedgap.fix.proposals import read_proposals
from feedgap.synth.answer_key import AnswerKey, KeyEntry
from feedgap.synth.plant import ProblemKind

runner = CliRunner()

pytestmark = pytest.mark.usefixtures("no_network", "isolated", "configured")

DEFAULT_OUT = Path("data") / "fixes" / "proposals.jsonl"


@pytest.fixture
def fixer(monkeypatch: pytest.MonkeyPatch) -> ListingFixer:
    """Each role gets a fake: the Fixer reads the listing, the Critic accepts."""
    listing_fixer = ListingFixer()

    def fake_chat_model_for(role: Role, settings: Settings) -> BaseChatModel:
        return listing_fixer if role is Role.FIXER else AcceptingCritic()

    monkeypatch.setattr(fix_command, "chat_model_for", fake_chat_model_for)
    return listing_fixer


def test_fix_writes_the_proposals_file_and_counts_the_outcomes(
    fixer: ListingFixer, fix_feed: Path
) -> None:
    result = runner.invoke(cli.app, ["fix", str(fix_feed)])

    assert result.exit_code == 0, result.output
    lines = read_proposals(DEFAULT_OUT)
    assert [(line.product_id, line.field, line.outcome) for line in lines] == [
        ("DW-016", "width", "proposed"),
        ("DW-020", "width", "not_found"),
        ("DW-021", "noise", "not_found"),
    ]
    assert "3 jobs to run, 0 already done" in result.output
    assert "[1/3] DW-016 width: proposed 565 mm" in result.output
    assert "Outcomes: proposed 1, not_found 2, rejected 0, error 0" in result.output
    assert "Cost:" in result.output


def test_out_writes_elsewhere(fixer: ListingFixer, fix_feed: Path, tmp_path: Path) -> None:
    out = tmp_path / "elsewhere.jsonl"

    result = runner.invoke(cli.app, ["fix", str(fix_feed), "--out", str(out)])

    assert result.exit_code == 0, result.output
    assert len(read_proposals(out)) == 3
    assert not DEFAULT_OUT.exists()


def test_limit_runs_only_the_first_jobs(fixer: ListingFixer, fix_feed: Path) -> None:
    result = runner.invoke(cli.app, ["fix", str(fix_feed), "--limit", "2"])

    assert result.exit_code == 0, result.output
    assert len(read_proposals(DEFAULT_OUT)) == 2


def test_a_second_run_skips_the_done_jobs(fixer: ListingFixer, fix_feed: Path) -> None:
    runner.invoke(cli.app, ["fix", str(fix_feed), "--limit", "2"])
    fixer.calls.clear()

    result = runner.invoke(cli.app, ["fix", str(fix_feed)])

    assert result.exit_code == 0, result.output
    assert "1 job to run, 2 already done" in result.output
    assert fixer.calls == ["Product DW-021, a dishwasher."]
    assert len(read_proposals(DEFAULT_OUT)) == 3


def test_a_feed_with_two_merchants_is_refused_before_any_call(
    fixer: ListingFixer, tmp_path: Path
) -> None:
    feed = tmp_path / "two.jsonl"
    export_feed(
        (
            Product(merchant_id="demo", product_id="DW-001", category="dishwasher", title="A"),
            Product(merchant_id="acme", product_id="DW-002", category="dishwasher", title="B"),
        ),
        feed,
    )

    result = runner.invoke(cli.app, ["fix", str(feed)])

    assert result.exit_code == 1
    assert "acme" in result.output
    assert "demo" in result.output
    assert fixer.calls == []


def test_a_missing_feed_is_refused(fixer: ListingFixer) -> None:
    result = runner.invoke(cli.app, ["fix", "nowhere.jsonl"])

    assert result.exit_code == 1
    assert "There is no feed at nowhere.jsonl" in result.output


def test_answer_key_counts_the_proposals_against_it(
    fixer: ListingFixer, fix_feed: Path, tmp_path: Path
) -> None:
    key = tmp_path / "answer_key.json"
    key.write_text(
        AnswerKey(
            format_version=1,
            seed=7,
            product_count=4,
            problems=(
                KeyEntry(
                    product_id="DW-016",
                    field="width",
                    kind=ProblemKind.MISSING_TEXT,
                    true_value="56.5",
                    unit="cm",
                    feed_value=None,
                    sources=("description", "image"),
                    stated_values={},
                ),
            ),
        ).model_dump_json(),
        encoding="utf-8",
    )

    result = runner.invoke(cli.app, ["fix", str(fix_feed), "--answer-key", str(key)])

    assert result.exit_code == 0, result.output
    assert (
        "Answer key: right 1, wrong 0, missed 0, right not found 0, unkeyed 2, not judged 0"
        in result.output
    )


def test_a_missing_answer_key_is_refused_before_any_call(
    fixer: ListingFixer, fix_feed: Path
) -> None:
    result = runner.invoke(cli.app, ["fix", str(fix_feed), "--answer-key", "none.json"])

    assert result.exit_code == 1
    assert fixer.calls == []

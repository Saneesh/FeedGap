from pathlib import Path

import pytest
from fix_fakes import AcceptingCritic, ListingFixer
from langchain_core.language_models import BaseChatModel
from typer.testing import CliRunner

from feedgap import cli
from feedgap.config.roles import Role
from feedgap.config.settings import Settings
from feedgap.feed.jsonl import export_feed
from feedgap.fix import command as fix_command
from feedgap.synth.generate import generate_catalog
from feedgap.synth.write import DEFAULT_COUNT, DEFAULT_SEED

runner = CliRunner()

pytestmark = pytest.mark.usefixtures("no_network", "isolated", "configured")


@pytest.fixture
def fixer(monkeypatch: pytest.MonkeyPatch) -> ListingFixer:
    listing_fixer = ListingFixer()

    def fake_chat_model_for(role: Role, settings: Settings) -> BaseChatModel:
        return listing_fixer if role is Role.FIXER else AcceptingCritic()

    monkeypatch.setattr(fix_command, "chat_model_for", fake_chat_model_for)
    return listing_fixer


@pytest.fixture
def default_feed(tmp_path: Path) -> Path:
    path = tmp_path / "default.jsonl"
    export_feed(generate_catalog(seed=DEFAULT_SEED, count=DEFAULT_COUNT).products, path)
    return path


def test_dry_run_on_the_default_catalog_lists_32_jobs_and_at_most_128_calls(
    monkeypatch: pytest.MonkeyPatch, fixer: ListingFixer, default_feed: Path
) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:openai/gpt-oss-20b")

    result = runner.invoke(cli.app, ["fix", str(default_feed), "--dry-run"])

    assert result.exit_code == 0, result.output
    assert "Dry run: 32 jobs, at most 128 calls" in result.output
    assert "  DW-001 width (missing)" in result.output
    assert "Cost:     at most $" in result.output
    assert "Requests: at most 128, 2 days at 100 requests a day" in result.output
    assert fixer.calls == []
    assert not Path("data").exists()


def test_dry_run_with_an_unpriced_model_says_the_cost_isnt_known(
    fixer: ListingFixer, fix_feed: Path
) -> None:
    result = runner.invoke(cli.app, ["fix", str(fix_feed), "--dry-run"])

    assert result.exit_code == 0, result.output
    assert "Dry run: 3 jobs, at most 12 calls" in result.output
    assert "Cost:     not known: groq:test-model has no price" in result.output
    assert fixer.calls == []


def test_dry_run_counts_only_the_jobs_not_done(fixer: ListingFixer, fix_feed: Path) -> None:
    runner.invoke(cli.app, ["fix", str(fix_feed), "--limit", "2"])
    fixer.calls.clear()

    result = runner.invoke(cli.app, ["fix", str(fix_feed), "--dry-run"])

    assert "Dry run: 1 job, at most 4 calls" in result.output
    assert fixer.calls == []

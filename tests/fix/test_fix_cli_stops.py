from pathlib import Path

import pytest
from fix_fakes import AcceptingCritic, ListingFixer
from langchain_core.language_models import BaseChatModel
from typer.testing import CliRunner

from feedgap import cli
from feedgap.config.roles import Role
from feedgap.config.settings import Settings
from feedgap.fix import command as fix_command
from feedgap.fix.proposals import read_proposals

runner = CliRunner()

pytestmark = pytest.mark.usefixtures("no_network", "isolated", "configured")

OUT = Path("data") / "fixes" / "proposals.jsonl"


def use(monkeypatch: pytest.MonkeyPatch, fixer: ListingFixer) -> None:
    def fake_chat_model_for(role: Role, settings: Settings) -> BaseChatModel:
        return fixer if role is Role.FIXER else AcceptingCritic()

    monkeypatch.setattr(fix_command, "chat_model_for", fake_chat_model_for)


def test_a_daily_limit_keeps_the_jobs_done_starts_no_more_and_says_how_to_resume(
    monkeypatch: pytest.MonkeyPatch, fix_feed: Path
) -> None:
    fixer = ListingFixer(limited_at=2)
    use(monkeypatch, fixer)

    result = runner.invoke(cli.app, ["fix", str(fix_feed)])

    assert result.exit_code == 1
    assert [line.product_id for line in read_proposals(OUT)] == ["DW-016"]
    assert len(fixer.calls) == 2
    assert "daily limit" in result.output
    assert f"Finish it later with: feedgap fix {fix_feed} --out {OUT}" in result.output


def test_a_job_whose_cap_would_pass_the_run_cap_doesnt_start(
    monkeypatch: pytest.MonkeyPatch, fix_feed: Path
) -> None:
    # A priced model, so costs are known: each fake call costs $0.0000135.
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:openai/gpt-oss-20b")
    monkeypatch.setenv("FEEDGAP_RUN_BUDGET", "0.02")
    monkeypatch.setenv("FEEDGAP_BATCH_BUDGET", "0.02")
    fixer = ListingFixer()
    use(monkeypatch, fixer)

    result = runner.invoke(cli.app, ["fix", str(fix_feed)])

    assert result.exit_code == 1
    assert len(read_proposals(OUT)) == 1
    assert len(fixer.calls) == 1
    assert "FEEDGAP_BATCH_BUDGET" in result.output


def test_jobs_that_fit_the_run_cap_all_run(monkeypatch: pytest.MonkeyPatch, fix_feed: Path) -> None:
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:openai/gpt-oss-20b")
    monkeypatch.setenv("FEEDGAP_RUN_BUDGET", "0.02")
    monkeypatch.setenv("FEEDGAP_BATCH_BUDGET", "0.50")
    use(monkeypatch, ListingFixer())

    result = runner.invoke(cli.app, ["fix", str(fix_feed)])

    assert result.exit_code == 0, result.output
    assert len(read_proposals(OUT)) == 3


def test_a_daily_limit_on_the_first_call_says_nothing_was_spent_or_written(
    monkeypatch: pytest.MonkeyPatch, fix_feed: Path
) -> None:
    # The live run on 2026-12-28 hit the limit on its first call and printed "Cost: unknown" and
    # "Written: <file>", though nothing was spent and no file was created.
    monkeypatch.setenv("FEEDGAP_DEFAULT_MODEL", "groq:openai/gpt-oss-20b")
    use(monkeypatch, ListingFixer(limited_at=1))

    result = runner.invoke(cli.app, ["fix", str(fix_feed)])

    assert result.exit_code == 1
    assert not OUT.exists()
    assert "Cost:     $0\n" in result.output
    assert "Written:  nothing, no job finished\n" in result.output
    assert f"Written:  {OUT}" not in result.output


def test_a_run_that_finished_jobs_still_names_the_file(
    monkeypatch: pytest.MonkeyPatch, fix_feed: Path
) -> None:
    use(monkeypatch, ListingFixer(limited_at=2))

    result = runner.invoke(cli.app, ["fix", str(fix_feed)])

    assert f"Written:  {OUT}\n" in result.output

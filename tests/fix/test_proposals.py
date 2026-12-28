import json
from decimal import Decimal
from pathlib import Path

import pytest
from fix_fakes import GOOD, JOB, NOT_FOUND, PRODUCT, answer, prices, roles, verdict

from feedgap.fix.loop import JobResult, run_fix_job
from feedgap.fix.proposals import (
    ProposalsError,
    append_result,
    done_jobs,
    read_proposals,
)
from feedgap.gateway.gateway import Gateway
from feedgap.packs.pack import load_packs

PACK = load_packs()["dishwasher"]


def proposed() -> JobResult:
    fixer, critic, _, _ = roles([answer(GOOD)], [verdict(True, "W565 is the width.")])
    return run_fix_job(
        JOB, PRODUCT, PACK, fixer=fixer, critic=critic, gateway=Gateway(), prices=prices()
    )


def test_a_proposed_job_is_one_line_with_its_evidence_and_rounds(tmp_path: Path) -> None:
    path = tmp_path / "fixes" / "proposals.jsonl"
    result = proposed()

    append_result(path, result)

    (line,) = path.read_text(encoding="utf-8").splitlines()
    data = json.loads(line)
    assert data["format_version"] == 1
    assert {key: data[key] for key in ("merchant_id", "product_id", "field", "gap_kind")} == {
        "merchant_id": "demo",
        "product_id": "DW-016",
        "field": "width",
        "gap_kind": "missing",
    }
    assert (data["outcome"], data["run_id"], data["trace_id"]) == ("proposed", result.run_id, None)
    assert (data["value"], data["unit"], data["source"], data["quote"]) == (
        "565",
        "mm",
        "description",
        "W565×H870×D600mm",
    )
    (round_one,) = data["rounds"]
    assert round_one["check"] == {"passed": True, "reasons": []}
    assert round_one["verdict"] == {"accept": True, "reason": "W565 is the width."}
    fixer_call, critic_call = round_one["calls"]
    assert {key: fixer_call[key] for key in ("role", "prompt_id", "model", "cached")} == {
        "role": "fixer",
        "prompt_id": "fixer/v1",
        "model": "groq:openai/gpt-oss-20b",
        "cached": False,
    }
    assert (fixer_call["input_tokens"], fixer_call["output_tokens"]) == (100, 20)
    assert fixer_call["cost"] == "0.0000135"
    assert critic_call["role"] == "critic"
    assert critic_call["answer"] == {"accept": True, "reason": "W565 is the width."}


def test_a_not_found_job_has_no_evidence(tmp_path: Path) -> None:
    fixer, critic, _, _ = roles([answer(NOT_FOUND)], [])
    path = tmp_path / "proposals.jsonl"

    append_result(path, run_fix_job(JOB, PRODUCT, PACK, fixer=fixer, critic=critic))

    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["outcome"] == "not_found"
    assert data["value"] is None
    assert data["rounds"][0]["calls"][0]["answer"] == NOT_FOUND


def test_reading_back_gives_the_lines_and_the_done_jobs(tmp_path: Path) -> None:
    path = tmp_path / "proposals.jsonl"
    append_result(path, proposed())
    append_result(path, proposed())

    lines = read_proposals(path)

    assert [line.outcome for line in lines] == ["proposed", "proposed"]
    assert lines[0].value == Decimal("565")
    assert done_jobs(lines) == {("demo", "DW-016", "width")}


def test_a_missing_file_has_no_lines(tmp_path: Path) -> None:
    assert read_proposals(tmp_path / "none.jsonl") == ()


def test_an_unreadable_line_stops_naming_its_number(tmp_path: Path) -> None:
    path = tmp_path / "proposals.jsonl"
    append_result(path, proposed())
    with path.open("a", encoding="utf-8") as file:
        file.write('{"format_version": 1, "outcome": "proposed"\n')

    with pytest.raises(ProposalsError, match=r"proposals\.jsonl line 2"):
        read_proposals(path)

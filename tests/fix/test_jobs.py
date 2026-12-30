from decimal import Decimal
from pathlib import Path

import pytest

from feedgap.catalog.product import Attribute, Product
from feedgap.fix.jobs import FixJob, fix_jobs, image_jobs
from feedgap.fix.proposals import ProposalLine, read_proposals
from feedgap.packs.pack import load_packs
from feedgap.scan.gaps import GapKind
from feedgap.synth.generate import generate_catalog
from feedgap.synth.plant import ProblemKind
from feedgap.synth.write import DEFAULT_COUNT, DEFAULT_SEED

PACKS = load_packs()

CLEAN = {
    "width": Attribute(value=Decimal("60"), unit="cm"),
    "height": Attribute(value=Decimal("85"), unit="cm"),
    "depth": Attribute(value=Decimal("60"), unit="cm"),
    "place_settings": Attribute(value=Decimal("12"), unit="pcs"),
    "noise": Attribute(value=Decimal("44"), unit="dB"),
}


def dishwasher(product_id: str, **changes: Attribute) -> Product:
    return Product(
        product_id=product_id, category="dishwasher", title="Dishwasher", attributes=CLEAN | changes
    )


def test_jobs_on_the_default_catalog_are_its_planted_gaps_and_no_conflict() -> None:
    catalog = generate_catalog(seed=DEFAULT_SEED, count=DEFAULT_COUNT)
    gap_problems = {
        (problem.product_id, problem.field)
        for problem in catalog.problems
        if problem.kind is not ProblemKind.CONFLICT
    }

    jobs = fix_jobs(catalog.products, PACKS)

    assert len(jobs) == 32
    assert {(job.product_id, job.field) for job in jobs} == gap_problems


def test_a_product_with_no_gaps_has_no_job() -> None:
    assert fix_jobs([dishwasher("DW-001")], PACKS) == ()


def test_an_invalid_unit_makes_a_job() -> None:
    (job,) = fix_jobs(
        [dishwasher("DW-001", noise=Attribute(value=Decimal("44"), unit="kg"))], PACKS
    )

    assert job == FixJob(
        merchant_id="demo", product_id="DW-001", field="noise", gap_kind=GapKind.INVALID_UNIT
    )


def test_jobs_are_in_product_order_then_pack_field_order() -> None:
    products = [
        dishwasher("DW-002", noise=Attribute(), width=Attribute()),
        dishwasher("DW-001", depth=Attribute()),
    ]

    jobs = fix_jobs(products, PACKS)

    assert [(job.product_id, job.field) for job in jobs] == [
        ("DW-001", "depth"),
        ("DW-002", "width"),
        ("DW-002", "noise"),
    ]


# Image jobs (stage 8): the text pass's `not_found` jobs, in the text results' order. A job the
# text pass settled (proposed, rejected) or must rerun (error) makes no image job.

STAGE_7_FILE = Path(__file__).resolve().parents[2] / "data" / "fixes" / "proposals.jsonl"


def _line(product_id: str, field: str, outcome: str, gap_kind: str = "missing") -> ProposalLine:
    return ProposalLine(
        merchant_id="demo",
        product_id=product_id,
        field=field,
        gap_kind=gap_kind,
        outcome=outcome,
        run_id="run",
        trace_id=None,
        value=None,
        unit=None,
        source=None,
        quote=None,
        error=None,
        rounds=(),
    )


def test_image_jobs_are_the_text_passs_not_found_jobs_in_their_order() -> None:
    lines = (
        _line("WM-002", "width", "not_found", "invalid_unit"),
        _line("DW-001", "width", "proposed"),
        _line("DW-003", "height", "rejected"),
        _line("DW-004", "noise", "error"),
        _line("DW-001", "depth", "not_found"),
    )

    assert image_jobs(lines) == (
        FixJob(
            merchant_id="demo", product_id="WM-002", field="width", gap_kind=GapKind.INVALID_UNIT
        ),
        FixJob(merchant_id="demo", product_id="DW-001", field="depth", gap_kind=GapKind.MISSING),
    )


def test_a_job_missing_from_the_text_results_makes_no_image_job() -> None:
    assert image_jobs(()) == ()


def test_image_lines_in_the_text_results_make_no_image_job() -> None:
    image_line = _line("DW-001", "width", "not_found").model_copy(update={"pass_": "image"})

    assert image_jobs((image_line,)) == ()


def test_stage_7s_results_make_24_image_jobs() -> None:
    if not STAGE_7_FILE.exists():
        pytest.skip("stage 7's live results are not in this checkout")

    jobs = image_jobs(read_proposals(STAGE_7_FILE))

    assert len(jobs) == 24
    assert len({(job.product_id, job.field) for job in jobs}) == 24

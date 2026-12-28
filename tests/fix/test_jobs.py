from decimal import Decimal

from feedgap.catalog.product import Attribute, Product
from feedgap.fix.jobs import FixJob, fix_jobs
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

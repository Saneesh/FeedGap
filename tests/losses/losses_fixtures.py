"""A small feed, its answer key and stored runs, for the losses report and command tests."""

import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from test_verdict import RECORD

from feedgap.catalog.product import Attribute, Product
from feedgap.feed.identity import feed_fingerprint
from feedgap.feed.jsonl import export_feed
from feedgap.runs.store import RunStore
from feedgap.shop.agent import Outcome, RunRecord
from feedgap.shop.pick import Pick
from feedgap.synth.answer_key import FORMAT_VERSION

MISSION = "slim-quiet-dishwasher"  # width at most 45 cm, noise at most 46 dB


def _dishwasher(product_id: str, width_cm: str | None) -> Product:
    width = Attribute(value=Decimal(width_cm), unit="cm") if width_cm else Attribute()
    return Product(
        product_id=product_id,
        category="dishwasher",
        title=f"Dishwasher {product_id}",
        attributes={"width": width, "noise": Attribute(value=Decimal(44), unit="dB")},
    )


# DW-001 fits and is fully described; DW-004's width is only in the description; DW-005's feed
# width is wrong against its text; DW-009 is too wide.
PRODUCTS = (
    _dishwasher("DW-001", "44"),
    _dishwasher("DW-004", None),
    _dishwasher("DW-005", "60"),
    _dishwasher("DW-009", "60"),
)
FINGERPRINT = feed_fingerprint(PRODUCTS)


def _problem(product_id: str, kind: str) -> dict[str, object]:
    return {
        "product_id": product_id,
        "field": "width",
        "kind": kind,
        "true_value": "44",
        "unit": "cm",
        "feed_value": None,
        "sources": ["description"],
        "stated_values": {},
    }


def write_feed_and_key(folder: Path) -> tuple[Path, Path]:
    """Write the feed and its answer key into `folder`; return their paths."""
    folder.mkdir(parents=True, exist_ok=True)
    feed = folder / "feed.jsonl"
    key = folder / "answer_key.json"
    export_feed(PRODUCTS, feed)
    problems = [_problem("DW-004", "missing_text"), _problem("DW-005", "conflict")]
    key.write_text(
        json.dumps(
            {
                "format_version": FORMAT_VERSION,
                "seed": 7,
                "product_count": len(PRODUCTS),
                "problems": problems,
            }
        ),
        encoding="utf-8",
    )
    return feed, key


def a_run(run_id: str, persona: str, pick: str | None, **fields: object) -> RunRecord:
    """A run of MISSION on the fixture feed, in batch `b1`, that picked `pick` or nothing."""
    outcome = Outcome.PICKED if pick else Outcome.NO_PICK
    record = replace(
        RECORD,
        run_id=run_id,
        mission_id=MISSION,
        persona_id=persona,
        batch_id="b1",
        outcome=outcome,
        pick=Pick(product_id=pick, reasons="fits"),
        feed_fingerprint=FINGERPRINT,
    )
    return replace(record, **fields)  # type: ignore[arg-type]


def four_runs() -> tuple[RunRecord, ...]:
    """Two careful runs that pick DW-001, a hurried one that picks DW-009, and one that picks
    nothing."""
    return (
        a_run("r1", "careful/v1", "DW-001"),
        a_run("r2", "careful/v1", "DW-001"),
        a_run("r3", "hurried/v1", "DW-009"),
        a_run("r4", "hurried/v1", None),
    )


def store_with(path: Path, *records: RunRecord) -> Path:
    store = RunStore.open(path)
    for record in records:
        store.save(record)
    return path

"""Writing a generated catalog to disk: the feed, the answer key and the spec images."""

from dataclasses import dataclass
from pathlib import Path

from feedgap.feed.jsonl import export_feed
from feedgap.packs.pack import load_packs
from feedgap.synth.answer_key import write_answer_key
from feedgap.synth.generate import generate_catalog
from feedgap.synth.images import write_spec_images

DEFAULT_OUT = Path("data/generated")
DEFAULT_SEED = 7
DEFAULT_COUNT = 60


@dataclass(frozen=True)
class WrittenCatalog:
    """Where each part of a generated catalog was written."""

    feed: Path
    answer_key: Path
    images: Path
    image_count: int
    problem_count: int


def write_catalog(out: Path, seed: int, count: int) -> WrittenCatalog:
    """Generate a catalog and write its feed, answer key and images under `out`."""
    packs = load_packs()
    catalog = generate_catalog(seed=seed, count=count, packs=packs)
    out.mkdir(parents=True, exist_ok=True)
    feed, answer_key = out / "feed.jsonl", out / "answer_key.json"
    export_feed(catalog.products, feed)
    write_answer_key(catalog, answer_key)
    images = write_spec_images(catalog, packs, out)
    return WrittenCatalog(
        feed=feed,
        answer_key=answer_key,
        images=out / "images",
        image_count=len(images),
        problem_count=len(catalog.problems),
    )

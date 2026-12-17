from pathlib import Path

import pytest
from PIL import Image

from feedgap.packs.pack import load_packs
from feedgap.synth.generate import Catalog, generate_catalog
from feedgap.synth.images import IMAGE_SIZE, image_rows, render_spec_image, write_spec_images
from feedgap.synth.plant import ProblemKind

PACKS = load_packs()


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return generate_catalog(seed=7, count=60)


def test_rows_show_every_field_except_missing_nowhere(catalog: Catalog) -> None:
    hidden = {
        (problem.product_id, problem.field)
        for problem in catalog.problems
        if problem.kind is ProblemKind.MISSING_NOWHERE
    }
    assert hidden
    for draft in catalog.drafts:
        pack = PACKS[draft.category]
        labels = [label for label, _ in image_rows(draft, pack)]
        expected = [
            spec.labels[0] for spec in pack.fields if (draft.product_id, spec.name) not in hidden
        ]
        assert labels == expected, draft.product_id


def test_rows_give_true_values_with_units(catalog: Catalog) -> None:
    wrong_unit = next(p for p in catalog.problems if p.kind is ProblemKind.WRONG_UNIT)
    draft = next(d for d in catalog.drafts if d.product_id == wrong_unit.product_id)
    spec = PACKS[draft.category].field(wrong_unit.field)

    rows = dict(image_rows(draft, PACKS[draft.category]))

    assert rows[spec.labels[0]] == f"{wrong_unit.true_value} cm"


def test_rendered_image_has_the_expected_size() -> None:
    image = render_spec_image("Nordvik Calm Dishwasher", (("Width", "60 cm"), ("Height", "85 cm")))

    assert image.size == IMAGE_SIZE
    assert image.mode == "RGB"


def test_rendered_image_is_not_blank() -> None:
    image = render_spec_image("Nordvik Calm Dishwasher", (("Width", "60 cm"),))

    assert image.getextrema() != ((255, 255), (255, 255), (255, 255))


def test_every_image_reference_names_an_existing_png(tmp_path: Path) -> None:
    catalog = generate_catalog(seed=7, count=9)

    written = write_spec_images(catalog, PACKS, tmp_path)

    assert len(written) == 9
    for product in catalog.products:
        (reference,) = product.images
        path = tmp_path / reference
        assert path.is_file()
        with Image.open(path) as image:
            assert image.format == "PNG"
            assert image.size == IMAGE_SIZE

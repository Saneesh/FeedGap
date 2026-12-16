import json
from pathlib import Path

import pytest

from feedgap.packs.pack import PackError, load_packs
from feedgap.packs.units import Kind

CATEGORIES = {"washing_machine", "refrigerator", "dishwasher"}


def test_shipped_packs_are_the_three_appliance_categories() -> None:
    packs = load_packs()

    assert set(packs) == CATEGORIES
    assert all(pack.fields for pack in packs.values())


@pytest.mark.parametrize("category", sorted(CATEGORIES))
@pytest.mark.parametrize("name", ["width", "height", "depth"])
def test_dimensions_are_required_lengths_in_cm(category: str, name: str) -> None:
    spec = load_packs()[category].field(name)

    assert spec.kind is Kind.LENGTH
    assert spec.unit == "cm"


@pytest.mark.parametrize("category", sorted(CATEGORIES))
def test_each_pack_has_five_fields_with_a_description(category: str) -> None:
    pack = load_packs()[category]

    assert len(pack.fields) == 5
    assert pack.description


def test_category_must_match_file_name(tmp_path: Path) -> None:
    pack = {
        "category": "fridge",
        "description": "Typical ranges.",
        "fields": [
            {"name": "width", "kind": "length", "unit": "cm", "min": 50, "max": 90, "labels": ["W"]}
        ],
    }
    (tmp_path / "refrigerator.json").write_text(json.dumps(pack), encoding="utf-8")

    with pytest.raises(PackError, match="fridge"):
        load_packs(tmp_path)

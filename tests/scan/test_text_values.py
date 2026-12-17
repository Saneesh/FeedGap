from decimal import Decimal

import pytest

from feedgap.packs.pack import load_packs
from feedgap.scan.text_values import find_values

PACKS = load_packs()
DISHWASHER = PACKS["dishwasher"]


def found(text: str, category: str = "dishwasher") -> set[tuple[str, Decimal]]:
    return {(value.field, value.value) for value in find_values(text, PACKS[category])}


@pytest.mark.parametrize("text", ["Height: 85 cm", "Height 85 cm", "H 85cm", "height: 850 mm"])
def test_labelled_height(text: str) -> None:
    assert found(text) == {("height", Decimal(85))}


def test_values_are_in_the_pack_unit() -> None:
    (value,) = find_values("Height: 850 mm", DISHWASHER)

    assert value.unit == "cm"
    assert value.value == Decimal(85)
    assert value.text == "Height: 850 mm"


def test_compact_width_and_depth() -> None:
    assert found("It fits a W600×D650mm space.") == {
        ("width", Decimal(60)),
        ("depth", Decimal(65)),
    }


def test_compact_with_all_three_and_plain_x() -> None:
    assert found("Fits W 600 x H 850 x D 600 mm") == {
        ("width", Decimal(60)),
        ("height", Decimal(85)),
        ("depth", Decimal(60)),
    }


def test_labelled_triple() -> None:
    assert found("Dimensions (W×H×D): 60 x 85 x 60 cm") == {
        ("width", Decimal(60)),
        ("height", Decimal(85)),
        ("depth", Decimal(60)),
    }


def test_number_without_label_is_ignored() -> None:
    assert found("Only 86 cm tall, with 12 programmes.") == set()


def test_model_codes_are_ignored() -> None:
    assert found("The WM860 and DW-450 H2 models") == set()


def test_count_without_unit() -> None:
    assert found("Place settings: 12") == {("place_settings", Decimal(12))}


def test_non_count_needs_a_unit() -> None:
    assert found("Noise: 44") == set()


def test_unit_of_another_kind_is_ignored() -> None:
    assert found("Height: 85 kg") == set()


def test_longer_label_is_preferred_and_values_are_not_repeated() -> None:
    values = find_values("Total capacity: 300 l", PACKS["refrigerator"])

    assert [(value.field, value.value) for value in values] == [("total_capacity", Decimal(300))]


def test_several_fields_in_one_text() -> None:
    text = "Dimensions: Width 52.5 cm, Height 83 cm, Depth 57.5 cm. Noise: 41 dB"

    assert found(text) == {
        ("width", Decimal("52.5")),
        ("height", Decimal(83)),
        ("depth", Decimal("57.5")),
        ("noise", Decimal(41)),
    }


def test_values_come_in_text_order() -> None:
    fields = [value.field for value in find_values("Depth 60 cm, Width 45 cm", DISHWASHER)]

    assert fields == ["depth", "width"]

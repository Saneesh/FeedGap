"""The quality bar file (task 4.3): the pass rate a setup must reach, written by the human."""

import json
from pathlib import Path

import pytest

from feedgap.evals.bar import NO_BAR, BarError, bar_path, bar_text, clears, load_bar


def write_bar(folder: Path, **fields: object) -> Path:
    path = folder / "quality_bar.json"
    path.write_text(json.dumps(fields), encoding="utf-8")
    return path


def test_a_bar_with_an_id_a_minimum_and_a_reason_loads(tmp_path: Path) -> None:
    path = write_bar(tmp_path, id="bar/v1", min_pass_rate=0.9, reason="9 in 10 shoppers served.")

    bar = load_bar(path)

    assert bar is not None
    assert (bar.id, bar.min_pass_rate, bar.reason) == ("bar/v1", 0.9, "9 in 10 shoppers served.")
    assert "bar/v1" in bar_text(bar)
    assert "0.9" in bar_text(bar)


def test_17_of_18_clears_a_0_9_bar_and_16_of_18_does_not(tmp_path: Path) -> None:
    bar = load_bar(write_bar(tmp_path, id="bar/v1", min_pass_rate=0.9, reason="r"))
    assert bar is not None

    assert clears(bar, 17 / 18)
    assert not clears(bar, 16 / 18)


def test_a_bar_with_no_id_and_a_minimum_of_1_5_fails_naming_both(tmp_path: Path) -> None:
    path = write_bar(tmp_path, min_pass_rate=1.5, reason="r")

    with pytest.raises(BarError) as excinfo:
        load_bar(path)

    message = str(excinfo.value)
    assert "id" in message
    assert "min_pass_rate" in message


def test_a_bar_id_must_read_bar_v_and_a_number(tmp_path: Path) -> None:
    with pytest.raises(BarError, match="bar/v1"):
        load_bar(write_bar(tmp_path, id="strict", min_pass_rate=0.9, reason="r"))


def test_a_missing_file_is_no_bar_set(tmp_path: Path) -> None:
    assert load_bar(tmp_path / "quality_bar.json") is None
    assert bar_text(None) == NO_BAR == "no bar set"


def test_the_shipped_bar_is_bar_v1_at_0_9() -> None:
    # The human set it after seeing the baseline (task 8.3); CI's gate reads this same file.
    bar = load_bar(bar_path())

    assert bar is not None
    assert bar.id == "bar/v1"
    assert bar.min_pass_rate == 0.9

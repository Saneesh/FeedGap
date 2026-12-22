"""Tests for the run store's format version."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from feedgap.runs.store import FORMAT_VERSION, RunStore, StoreVersionError


def stored_version(path: Path) -> str:
    with closing(sqlite3.connect(path)) as connection:
        row = connection.execute("SELECT value FROM meta WHERE key = 'format_version'").fetchone()
        return row[0]


def test_a_new_store_records_format_version_2(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"

    RunStore.open(path)

    assert FORMAT_VERSION == 2
    assert stored_version(path) == "2"


def test_opening_again_keeps_the_version(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"
    RunStore.open(path)

    RunStore.open(path)

    assert stored_version(path) == "2"


def test_a_store_from_a_newer_feedgap_fails_naming_both_versions(tmp_path: Path) -> None:
    path = tmp_path / "runs.sqlite"
    RunStore.open(path)
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("UPDATE meta SET value = '3' WHERE key = 'format_version'")
    before = path.read_bytes()

    with pytest.raises(StoreVersionError, match=r"format version 3.*version 2"):
        RunStore.open(path)

    assert path.read_bytes() == before

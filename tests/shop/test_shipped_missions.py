"""Tests for the missions that ship with FeedGap."""

import json
from collections import Counter

from feedgap.packs.pack import load_packs
from feedgap.shop.missions import load_missions, shipped_missions_path


def test_shipped_missions_load_with_two_per_category() -> None:
    missions = load_missions()

    per_category = Counter(mission.category for mission in missions.values())
    assert per_category == {category: 2 for category in load_packs()}


def test_shipped_mission_ids_are_unique() -> None:
    raw = json.loads(shipped_missions_path().read_text(encoding="utf-8"))["missions"]

    assert len(load_missions()) == len(raw)

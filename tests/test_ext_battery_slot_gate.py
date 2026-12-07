"""Phantom External Battery entities must not be created for absent hardware.

The coordinator pre-seeds slot 1 as an empty dict (to match the current_slot
default), so "slot key exists" is not evidence a battery is attached. Owner,
2026-12-05, on a Mega 1 River report: a user with no expansion packs saw seven
Unavailable rows and reasonably asked why. Entities are created per slot only
once that slot has actually carried data.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import conftest  # noqa: E402,F401

from custom_components.oupes_mega_ble import sensor as S


def test_empty_slot_creates_nothing():
    assert S._slots_with_data({1: {}}) == set()


def test_none_creates_nothing():
    assert S._slots_with_data(None) == set()
    assert S._slots_with_data({}) == set()


def test_slot_with_data_creates_its_entities():
    assert S._slots_with_data({1: {79: 5}, 2: {79: 4}}) == {1, 2}


def test_mixed_empty_and_reporting_only_counts_reporting():
    assert S._slots_with_data({1: {}, 2: {}, 3: {79: 1}}) == {3}


def test_add_new_slots_uses_the_gate():
    """Source-level guard: the creation path must go through _slots_with_data,
    not through raw dict keys."""
    src = pathlib.Path(S.__file__).read_text(encoding="utf-8")
    assert "_slots_with_data(coordinator.data[\"ext_batteries\"])" in src
    assert "set(coordinator.data[\"ext_batteries\"].keys())" not in src
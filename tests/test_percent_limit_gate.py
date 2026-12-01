"""A byte-swapped % limit must never reach Home Assistant again.

2026-11-30: dpid 66 read 167772160 (0x0A000000 = 10 shifted 24 bits) on a G6 V2. The TOU policy
compares SoC to that entity to decide "charge regardless of tariff", so the comparison was always
true and the station charged through the on-peak window at 95 %.
"""
from __future__ import annotations

import pathlib
import sys

# CI runs every test file as a plain script too: import the module, not the package.
sys.path.insert(
    0, str(pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble")
)

from protocol import sane_percent_limit  # noqa: E402


def test_plain_percentages_pass_through():
    for value in (0, 10, 15, 30, 95, 100):
        assert sane_percent_limit(value) == value


def test_byte_swapped_value_is_recovered():
    assert sane_percent_limit(167772160) == 10      # 0x0A000000
    assert sane_percent_limit(0x5F000000) == 95


def test_nonsense_is_rejected_rather_than_published():
    for value in (-1, 101, 12345, 0x0A0A0000, None, "10", True):
        assert sane_percent_limit(value) is None


def test_number_entities_use_the_gate_for_percent_only():
    src = (pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
           / "number.py").read_text(encoding="utf-8")
    assert 'native_unit_of_measurement == "%"' in src
    assert "sane_percent_limit(raw)" in src

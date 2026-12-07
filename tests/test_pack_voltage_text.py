"""Attr 78 for display: a voltage when present, an explanation when not.

The firmware emits a pack voltage only while a pack is at 100 % SoC (3,812 of 357,757 frames in a
four-day capture), so the numeric sensor reads Unknown nearly always. The text companion exists so a
user sees why instead of a blank.
"""

import sys
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "custom_components/oupes_mega_ble")
)

import protocol  # noqa: E402


def test_millivolts_render_as_volts():
    assert protocol.pack_voltage_text(53025) == "53.02 V"
    assert protocol.pack_voltage_text(51200) == "51.20 V"


def test_other_bands_explain_themselves():
    assert protocol.pack_voltage_text(5940) == "only reported at 100 %"   # runtime sentinel
    assert protocol.pack_voltage_text(450) == "only reported at 100 %"    # runtime minutes
    assert protocol.pack_voltage_text(16504) == "only reported at 100 %"  # unidentified band


def test_no_data_is_none_not_a_message():
    assert protocol.pack_voltage_text(None) is None

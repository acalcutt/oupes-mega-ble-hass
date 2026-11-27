"""Multiplexed attr 78: only the millivolt band may become a voltage.

Field note behind this: attr 78 carries a per-pack runtime in minutes most of
the time (5,940 = the 99 h charging/idle sentinel) and switches to pack voltage
in millivolts under conditions the firmware does not document. A voltage entity
that published `5,940` as volts, or read the sentinel as 59.4 V, would be worse
than no entity - so the split is pinned here rather than trusted to a range
check nobody exercised.
"""

import sys
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "custom_components/oupes_mega_ble")
)

import protocol  # noqa: E402


def test_confirmed_millivolt_readings():
    assert protocol.pack_voltage_v(53025) == 53.02      # README's confirmed sample
    assert protocol.pack_voltage_v(51200) == 51.2       # nominal 51.2 V LiFePO4
    assert protocol.pack_voltage_v(58400) == 58.4       # top of the LiFePO4 range
    assert protocol.pack_voltage_v(44000) == 44.0       # empty end
    assert protocol.pack_voltage_v(58500) == 58.5       # firmware's observed max


def test_runtime_band_is_not_a_voltage():
    assert protocol.pack_voltage_v(0) is None
    assert protocol.pack_voltage_v(152) is None         # ~2.5 h of runtime left
    assert protocol.pack_voltage_v(5940) is None        # the 99 h sentinel
    assert protocol.pack_voltage_v(5941) is None


def test_unidentified_band_is_not_a_voltage():
    assert protocol.pack_voltage_v(8000) is None
    assert protocol.pack_voltage_v(16900) is None
    assert protocol.pack_voltage_v(30000) is None


def test_band_edges_are_exclusive_of_the_neighbours():
    # one millivolt below the band and one above it: both refused
    assert protocol.pack_voltage_v(39999) is None
    assert protocol.pack_voltage_v(60001) is None


def test_non_integers_and_bools_are_refused():
    assert protocol.pack_voltage_v(None) is None
    assert protocol.pack_voltage_v(53025.0) is None     # float, not a decoded int
    assert protocol.pack_voltage_v("53025") is None
    assert protocol.pack_voltage_v(True) is None        # would read 0.001 V otherwise
    assert protocol.pack_voltage_v(False) is None

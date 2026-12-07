"""DPID 65 Night Mode window: (end << 16) | start, minutes from midnight."""

import sys
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "custom_components/oupes_mega_ble")
)

import protocol  # noqa: E402


def test_observed_app_value():
    # app showed 23:10 - 00:30 (+1 day); the station stored this
    assert protocol.pack_night_window(23 * 60 + 10, 30) == 1967470
    assert protocol.unpack_night_window(1967470) == (1390, 30)


def test_earlier_observed_value():
    # 88,212,795 = start 22:19 / end 22:26
    assert protocol.unpack_night_window(88212795) == (22 * 60 + 19, 22 * 60 + 26)


def test_round_trip_and_wrapping():
    for start, end in ((0, 0), (1390, 30), (23 * 60 + 59, 0), (60, 1380)):
        packed = protocol.pack_night_window(start, end)
        assert protocol.unpack_night_window(packed) == (start % 1440, end % 1440)


def test_refuses_junk():
    assert protocol.unpack_night_window(None) is None
    assert protocol.unpack_night_window(True) is None
    assert protocol.unpack_night_window(-1) is None
    assert protocol.unpack_night_window("1967470") is None

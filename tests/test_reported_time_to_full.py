"""Attr 83: the station's own minutes-to-full, and the words it becomes.

Evidence behind the shape (owner capture 2026-10-16 to 2026-10-20, 357,730
frames): attr 83 counts down one unit per minute while charging (114 -> 0 across
a 66 %-to-100 % run) and reads 0 whenever the station is not charging. So 0 is
"nothing to count down", not missing data - and the label follows Battery Status
so it can never contradict the sensor beside it.
"""

import sys
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "custom_components/oupes_mega_ble")
)

import protocol  # noqa: E402


def test_charging_counts_down_in_words():
    assert protocol.reported_time_to_full(114, "Charging") == "1h 54m"
    assert protocol.reported_time_to_full(38, "Charging") == "38m"
    assert protocol.reported_time_to_full(0, "Charging") == "0m"
    assert protocol.reported_time_to_full(5940, "Charging") == "99h 00m"


def test_not_charging_is_said_not_hidden():
    # attr 83 is 0 in every non-charging state; Unknown would carry no meaning
    assert protocol.reported_time_to_full(0, "Idle") == "Not charging"
    assert protocol.reported_time_to_full(0, "Discharging") == "Not charging"
    assert protocol.reported_time_to_full(634, "Discharging") == "Not charging"


def test_full_outranks_everything():
    assert protocol.reported_time_to_full(0, "Full") == "Full"
    assert protocol.reported_time_to_full(7, "Full") == "Full"


def test_no_status_means_no_label():
    assert protocol.reported_time_to_full(114, None) is None
    assert protocol.reported_time_to_full(None, "Charging") is None


def test_non_int_payload_while_charging_is_refused():
    assert protocol.reported_time_to_full("114", "Charging") is None
    assert protocol.reported_time_to_full(True, "Charging") is None

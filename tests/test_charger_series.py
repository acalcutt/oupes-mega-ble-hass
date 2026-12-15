"""A DC 800 alternator charger is not a power station, so it must not get station controls.

Issue #50 (2026-12-14): a DC 800 (`5cY3Mf`) was catalogued under the generic `other` series,
which handed it the station's switches and numbers - Car Port, AC Output, Breath Light, USB
Output, Silent Mode, the standby timeouts - none of which that device answers. Eleven entities
sat on `unknown` for good. The device itself streams fine; its own settings block is dpids
201-218, still unmapped.

The rule: a charger gets no station controls at all. The switches and numbers are already
filtered by an empty SERIES_SETTINGS row; the output switches and binary sensors are covered by
CHARGER_UNSUPPORTED_KEYS. Nothing here renames or removes an entity that a working station uses.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(
    0, str(pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble")
)

from const import (  # noqa: E402
    CHARGER_UNSUPPORTED_KEYS,
    MODEL_CATALOG,
    SERIES_SETTINGS,
    series_from_product_id,
    unsupported_on_series,
)

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"


def test_the_dc_800_is_its_own_series():
    assert MODEL_CATALOG["5cY3Mf"] == ("DC 800", "charger")
    assert series_from_product_id("5cY3Mf") == "charger"


def test_a_charger_gets_no_station_settings():
    """An empty row means the coordinator asks for no settings dpids, and neither the setting
    switches nor the numbers are created (both filter on SERIES_SETTINGS)."""
    assert SERIES_SETTINGS["charger"] == frozenset()
    for dpid in (41, 45, 46, 47, 49, 58, 63, 105, 110, 111, 112, 113):
        assert dpid not in SERIES_SETTINGS["charger"]


def test_the_output_switches_and_binary_sensors_are_not_created():
    for key in ("ac_output_switch", "dc12v_output_switch", "usb_output_switch",
                "ac_output", "dc_output", "usb_output"):
        assert unsupported_on_series("charger", key), key
        assert key in CHARGER_UNSUPPORTED_KEYS


def test_the_port_power_sensors_are_not_created():
    for key in ("ac_output_power", "total_output_power", "dc_12v_output",
                "usb_a_output", "usb_c_output"):
        assert unsupported_on_series("charger", key), key


def test_a_power_station_keeps_all_of_them():
    # ups is excluded on purpose: it has its own absent-field list (test_ups_series_unsupported).
    for series in ("guardian", "mega", "mega_1", "exodus", "lp", "portable", "other"):
        for key in CHARGER_UNSUPPORTED_KEYS:
            assert not unsupported_on_series(series, key), (series, key)


def test_the_charger_still_keeps_what_it_can_report():
    """Everything the charge path actually publishes stays: battery, temperatures, runtime,
    stored energy and the unmapped raw block are not filtered out on this series."""
    for key in ("battery_pct", "main_unit_temp", "remaining_runtime", "time_to_full",
                "stored_energy_wh", "charge_mode"):
        assert not unsupported_on_series("charger", key), key


def test_every_platform_consults_the_filter():
    for name in ("sensor.py", "binary_sensor.py", "switch.py"):
        src = (ROOT / name).read_text(encoding="utf-8")
        assert "unsupported_on_series(series, desc.key)" in src, name

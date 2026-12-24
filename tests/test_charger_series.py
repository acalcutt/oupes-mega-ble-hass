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


def test_the_charger_dpid_block_is_mapped_with_measured_units():
    """Issue #50 (2026-12-15): the reporter switched one setting at a time in the vendor app
    and compared the frames. These are the dpids the comparison pinned down; the fields it
    could not (205-207, 210, 212, 213, 215-217) stay unmapped on purpose."""
    from protocol import ATTR_MAP

    expected = {
        201: ("Charger Mode", "raw"),
        202: ("Start Work", "bool"),
        203: ("External Battery Voltage", "V/10"),
        204: ("Reverse Charge Power", "W"),
        208: ("Maximum Output Power", "W"),
        209: ("Starting Voltage", "V"),
        211: ("External Battery Current", "A/10"),
        214: ("Connected Station Voltage", "V/10"),
        218: ("Standby Timeout", "min"),
    }
    for dpid, pair in expected.items():
        assert ATTR_MAP[dpid] == pair, dpid
    for unmapped in (205, 206, 207, 210, 212, 213, 215, 216, 217):
        assert unmapped not in ATTR_MAP, f"dpid {unmapped} was never confirmed"


def test_charger_sensors_exist_and_only_on_the_charger_series():
    src = (ROOT / "sensor.py").read_text(encoding="utf-8")
    for key in ("charger_mode", "start_work_active", "external_battery_voltage",
                "reverse_charge_power", "max_output_power", "starting_voltage",
                "external_battery_current", "connected_station_voltage",
                "standby_timeout"):
        assert f'key="{key}"' in src, key
    assert '_CHARGER_ONLY_SENSOR_KEYS' in src
    # the gate is consulted in _wanted, and only the charger series passes it
    wanted = src[src.index("def _wanted("):]
    assert 'series != "charger"' in wanted and "_CHARGER_ONLY_SENSOR_KEYS" in wanted


def test_the_mode_enum_is_readable_and_never_coerced():
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import conftest  # noqa: E402,F401
    from custom_components.oupes_mega_ble import sensor as S

    assert S.charger_mode_text(1) == "Charge"
    assert S.charger_mode_text(2) == "Reverse Charge"
    assert S.charger_mode_text(4) == "Maintenance"
    assert S.charger_mode_text(3) == "Unknown (3)"
    assert S.charger_mode_text(None) is None


def test_upgrade_hides_the_old_power_station_rows():
    """Issue #50, 2026-12-16: the reporter's DC 800 page kept AC Output, Car Port, USB Output,
    Silent Mode, Breath Light, Screen Timeout and the two standby numbers as Unavailable rows
    after the charger series landed - the hide pass returned early for every series but UPS."""
    init = (ROOT / "__init__.py").read_text(encoding="utf-8")
    body = init[init.index("def _async_hide_retired_entities"):]
    body = body[:body.index("\nasync def ", 1)]
    assert 'if series != "ups":' not in body, "the ups-only guard is what kept the charger rows"
    assert "unsupported_on_series(series, key)" in body
    assert "disabled_by=er.RegistryEntryDisabler.INTEGRATION" in body


def test_the_beta8_key_is_migrated_to_start_work():
    """beta.8 shipped dpid 202 as reverse_charge_active; beta.9 renamed it. Without the rename
    migration the old row sits beside the new one as a permanently Unavailable entity."""
    init = (ROOT / "__init__.py").read_text(encoding="utf-8")
    assert "def _async_migrate_renamed_keys(" in init
    fn = init[init.index("def _async_migrate_renamed_keys("):]
    fn = fn[:fn.index("def _async_restore_legacy_object_ids")]
    assert '"reverse_charge_active": "start_work_active"' in fn
    assert "new_unique_id=new_uid" in fn
    assert "_async_migrate_renamed_keys(hass, entry)" in init


def test_the_charger_gets_controls_for_its_writable_dpids_only():
    """Issue #50, 2026-12-16: the reporter could read the charger but not set anything. The app
    writes 208 (Max Output Power), 209 (Starting Voltage) and 218 (Standby Timeout) straight
    into their dpids; 202 (Start Work) is tried too, marked experimental because the app may use
    a command frame instead of a write. Nothing else becomes writable on this series."""
    from const import CHARGER_WRITABLE_DPIDS

    assert CHARGER_WRITABLE_DPIDS == frozenset({202, 208, 209, 218})
    # the queried-settings row stays empty: these are write targets, not things to poll
    assert SERIES_SETTINGS["charger"] == frozenset()

    number = (ROOT / "number.py").read_text(encoding="utf-8")
    for dpid in (208, 209, 218):
        assert f"dpid={dpid}" in number, dpid
    assert number.count("CHARGER_WRITABLE_DPIDS") >= 2, "both import and setup must use it"
    setup = number[number.index("async def async_setup_entry"):]
    assert 'series == "charger"' in setup and "CHARGER_WRITABLE_DPIDS" in setup

    switch = (ROOT / "switch.py").read_text(encoding="utf-8")
    assert "dpid=202" in switch
    assert switch.count("CHARGER_WRITABLE_DPIDS") >= 2
    sw_setup = switch[switch.index("async def async_setup_entry"):]
    assert 'series == "charger"' in sw_setup and "CHARGER_WRITABLE_DPIDS" in sw_setup


def test_the_writable_dpids_are_accepted_by_the_parser():
    """The decoder only accepts dpids in _NUMERIC_TAG_ATTRS (SETTING_DPIDS or ATTR_MAP)."""
    from protocol import SETTING_DPIDS

    for dpid in (202, 208, 209, 218):
        assert dpid in SETTING_DPIDS, dpid


def test_power_station_setting_entities_are_suppressed_for_the_charger():
    """Issue #50, 2026-12-17: after beta.10 the reporter still saw Silent Mode, Breath Light,
    Screen Timeout, Machine Standby and AC Output Standby as Unavailable rows - old setting
    entities created while the charger was filed under "other". They were missing from
    CHARGER_UNSUPPORTED_KEYS, so the hide pass skipped them."""
    for key in ("silent_mode", "breath_light", "screen_timeout", "machine_standby",
                "ac_standby", "night_mode", "output_port_memory", "wifi_standby",
                "usb_car_standby", "xt90_standby", "ac_eco_mode", "dc_eco_mode",
                "ac_eco_threshold", "dc_eco_threshold", "ac_eco_time", "dc_eco_time",
                "ac_charge_power", "energy_backup_reserve",
                "upper_charge_limit", "lower_discharge_limit"):
        assert unsupported_on_series("charger", key), key
        assert key in CHARGER_UNSUPPORTED_KEYS


def test_the_charger_own_controls_are_not_suppressed():
    for key in ("charger_start_work", "charger_max_output_power",
                "charger_starting_voltage", "charger_standby_timeout"):
        assert not unsupported_on_series("charger", key), key


def test_the_beta8_orphan_key_is_also_suppressed():
    """Issue #50, 2026-12-18: after beta.11 the only row left was an Unavailable "Reverse
    Charge". The beta.8 row's unique_id could not be renamed when the beta.9+ start_work_active
    entity already existed, so the hide pass has to cover the old key too."""
    assert unsupported_on_series("charger", "reverse_charge_active")
    assert "reverse_charge_active" in CHARGER_UNSUPPORTED_KEYS
    # ...and it must not stop the live sensor key from being created
    assert not unsupported_on_series("charger", "start_work_active")

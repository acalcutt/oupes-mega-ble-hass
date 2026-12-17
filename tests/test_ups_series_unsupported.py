"""The UPS 1200/1800 payloads carry none of these fields, so those entities are never created.

akessel56's v1.4.35 entity dump lists eleven entities stuck on `unknown` on a UPS 1200 (AC output and
the other output bits, DC 12V, expansion count, grid/solar/total input) - unchanged since v1.4.23.
They are filtered out on that series: "not supported" must not read as "broken", and no user should
have to enable an entity to discover it can never report.
"""
from __future__ import annotations

import pathlib
import sys

# CI also runs every test file as a plain script (`python tests/test_*.py`), where conftest.py is
# never loaded: no HA stubs, so import the module itself rather than the package (whose __init__
# pulls in homeassistant).
sys.path.insert(
    0, str(pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble")
)

from const import UPS_UNSUPPORTED_KEYS, unsupported_on_series  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"


def test_ups_keys_do_not_leak_to_other_series():
    """Only the UPS and the charger have absent-field lists; a power station must keep every
    one of these entities. (The charger's own set is checked in test_charger_series.py.)"""
    assert unsupported_on_series("ups", "grid_input_power")
    assert unsupported_on_series("ups", "ac_output")
    for series in ("guardian", "mega", "mega_1", "exodus", "lp", "portable", "other",
                   "unknown", "charger"):
        assert not unsupported_on_series(series, "grid_input_power")
        assert not unsupported_on_series(series, "solar_input_power")
        assert not unsupported_on_series(series, "total_input_power")


def test_every_platform_filters_instead_of_hiding():
    """Not created at all - asking the user to enable an entity the model cannot report is worse."""
    for name in ("sensor.py", "binary_sensor.py", "switch.py"):
        src = (ROOT / name).read_text(encoding="utf-8")
        assert "unsupported_on_series(series, desc.key)" in src, name
        setup = src[src.index("async def async_setup_entry"):]
        assert "_attr_entity_registry_enabled_default" not in setup, name
    # the pairing-code sensor is the one entity that stays opt-in, on purpose
    sensor_src = (ROOT / "sensor.py").read_text(encoding="utf-8")
    assert sensor_src.count("_attr_entity_registry_enabled_default = False") == 1


def test_the_known_absent_keys_are_listed():
    for key in ("ac_output", "dc_output", "usb_output", "dc12v_output_switch",
                "usb_output_switch", "dc_12v_output", "expansion_battery_count",
                "grid_input_power", "solar_input_power", "total_input_power"):
        assert key in UPS_UNSUPPORTED_KEYS, key


def test_upgrades_hide_the_old_rows_instead_of_deleting_them():
    """Entities created by older versions must disappear from the UI, not from the registry."""
    src = (ROOT / "__init__.py").read_text(encoding="utf-8")
    assert "_async_hide_retired_entities(" in src
    body = src[src.index("def _async_hide_retired_entities"):]
    body = body[:body.index("\nasync def ", 1)]
    assert "disabled_by=er.RegistryEntryDisabler.INTEGRATION" in body
    assert "async_remove" not in body          # never deletes: history stays attached
    assert "_LOGGER.info(" in body             # and it is never silent
    # narrow: only keys the series' own filter lists (unsupported_on_series is False for every
    # series without an absent-field list); the old "ups only" guard is gone because the charger
    # needed the same hiding for rows created while it was still filed under "other" (issue #50).
    assert 'if series != "ups":' not in body
    assert "unsupported_on_series(series, key)" in body


def test_catalog_covers_the_apk_product_ids():
    """Every PID the Cleanergy app knows should name a model here, not fall through to "Power Station"."""
    sys.path.insert(0, str(ROOT.parents[1]))
    from custom_components.oupes_mega_ble.const import MODEL_CATALOG  # noqa: E402

    for pid, name in (("95haDY", "D5 V2"), ("Zr1sys", "D5 V2 Pro"), ("uAsyax", "UPS 1200"),
                      ("ZQMTK5", "UPS 800"), ("6DTHtk", "S1 V2"), ("xieIXN", "S3 V2"),
                      ("mix0yI", "S2 V2 Lite"), ("TmkCKn", "HUB")):
        assert MODEL_CATALOG.get(pid, (None,))[0] == name, pid

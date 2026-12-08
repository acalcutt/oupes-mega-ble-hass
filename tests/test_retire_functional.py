"""Functional test for the retire pass: does it disable the right rows and only those?

Runs the real function against a fake entity registry and a fake coordinator, so the decision logic
is exercised rather than just grepped. The live HA box cannot show this quickly: with every attribute
reporting, nothing is ever a candidate there.
"""
from __future__ import annotations

import datetime
import pathlib
import sys
import types

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
sys.path.insert(0, str(ROOT.parent))
sys.path.insert(0, str(ROOT))

# --- stubs for the Home Assistant bits retire.py imports ---------------------
ha = sys.modules.get("homeassistant") or types.ModuleType("homeassistant")
sys.modules.setdefault("homeassistant", ha)
cfg_entries = types.ModuleType("homeassistant.config_entries")
cfg_entries.ConfigEntry = object
sys.modules.setdefault("homeassistant.config_entries", cfg_entries)
core = types.ModuleType("homeassistant.core")
core.HomeAssistant = object
sys.modules.setdefault("homeassistant.core", core)
helpers = sys.modules.get("homeassistant.helpers") or types.ModuleType("homeassistant.helpers")
sys.modules.setdefault("homeassistant.helpers", helpers)
er = types.ModuleType("homeassistant.helpers.entity_registry")
er.async_get = lambda hass: None
er.async_entries_for_config_entry = lambda reg, entry_id: []
er.RegistryEntryDisabler = types.SimpleNamespace(INTEGRATION="integration")
sys.modules.setdefault("homeassistant.helpers.entity_registry", er)

import importlib.util  # noqa: E402

# load retire.py as part of a package so its relative imports resolve without pulling the
# integration package __init__ (which needs a full Home Assistant)
pkg = types.ModuleType("oupes_pkg")
pkg.__path__ = [str(ROOT)]
sys.modules["oupes_pkg"] = pkg
spec = importlib.util.spec_from_file_location("oupes_pkg.retire", ROOT / "retire.py")
retire = importlib.util.module_from_spec(spec)
sys.modules["oupes_pkg.retire"] = retire
spec.loader.exec_module(retire)


class FakeEntry:
    entry_id = "ENTRY1"
    title = "Test Station"


class FakeRegistry:
    def __init__(self, entries):
        self.entries = entries
        self.updated = []

    def async_update_entity(self, entity_id, **kwargs):
        self.updated.append((entity_id, kwargs))


def make_entry(key, disabled_by=None):
    return types.SimpleNamespace(
        entity_id=f"sensor.{key}", unique_id=f"ENTRY1_{key}", disabled_by=disabled_by
    )


def fake_coordinator(polls=1000, minutes=180, seen=(), stale_minutes=0):
    now = datetime.datetime.now()
    return types.SimpleNamespace(
        polls_seen=polls,
        started_at=now - datetime.timedelta(minutes=minutes),
        last_successful_poll=now - datetime.timedelta(minutes=stale_minutes),
        seen_attrs=set(seen),
        # Retiring only happens when the decoder is actually producing values (2026-12-07):
        # "parsed nothing" is evidence about the decoder, not about the firmware.
        live_values_applied=10,
    )


FAKE_MAP = {"dc_12v_output": 12, "grid_input_power": 22, "ac_output": 1}


def run(monkeypatch_entries, coordinator):
    retire._attr_backed_keys = lambda: dict(FAKE_MAP)
    registry = FakeRegistry(monkeypatch_entries)
    retire.er.async_get = lambda hass: registry
    retire.er.async_entries_for_config_entry = lambda reg, entry_id: reg.entries
    retired = retire.async_retire_silent_entities(object(), FakeEntry(), coordinator)
    return retired, registry


def test_a_field_that_never_reported_is_disabled():
    coordinator = fake_coordinator()
    entries = [make_entry("dc_12v_output")]
    retired, registry = run(entries, coordinator)
    assert retired >= 1
    assert any(e == "sensor.dc_12v_output" for e, _ in registry.updated)


def test_a_field_that_reported_even_once_is_kept():
    coordinator = fake_coordinator(seen=[12])   # attr 12 = DC 12 V output
    entries = [make_entry("dc_12v_output")]
    retired, registry = run(entries, coordinator)
    assert not any(e == "sensor.dc_12v_output" for e, _ in registry.updated)


def test_a_row_the_user_enabled_by_hand_is_left_alone():
    coordinator = fake_coordinator()
    entries = [make_entry("solar_input_power", disabled_by="user")]
    retired, registry = run(entries, coordinator)
    assert registry.updated == []


def test_a_station_that_stopped_reporting_is_not_judged():
    """Bluetooth off for two hours: no fresh data, so nothing may be retired on a partial view."""
    coordinator = fake_coordinator(stale_minutes=120)
    entries = [make_entry("dc_12v_output")]
    retired, registry = run(entries, coordinator)
    assert registry.updated == []


def test_nothing_happens_before_both_thresholds():
    entries = [make_entry("dc_12v_output")]
    for coordinator in (
        fake_coordinator(polls=1, minutes=180),
        fake_coordinator(polls=1000, minutes=5),
    ):
        retired, registry = run(entries, coordinator)
        assert registry.updated == []


def test_a_non_attribute_entity_is_never_a_candidate():
    """Numbers/times/switches carry no `attr`, so the real map builder cannot include them."""
    src = (ROOT / "retire.py").read_text(encoding="utf-8")
    body = src.split("def _attr_backed_keys")[1].split("def async_retire")[0]
    assert "SENSOR_DESCRIPTIONS" in body and "BINARY_SENSOR_DESCRIPTIONS" in body
    assert "NUMBER" not in body and "SWITCH" not in body and "TIME" not in body


def test_a_key_outside_the_map_is_ignored():
    coordinator = fake_coordinator()
    entries = [make_entry("ac_charge_power")]
    retired, registry = run(entries, coordinator)
    assert registry.updated == []


def test_a_retired_field_that_starts_reporting_is_re_enabled():
    """Retirement used to be one-way (2026-12-07, issue #18): a build whose decoder dropped those
    frames switched the sensors off for good, and the registry keeps that across updates, so the
    reporter re-enabled the same seven entities after every update. A wrong retirement should heal."""
    coordinator = fake_coordinator(seen=(12,))          # dpid 12 now reports
    entries = [make_entry("dc_12v_output")]
    entries[0].disabled_by = retire.er.RegistryEntryDisabler.INTEGRATION
    _, registry = run(entries, coordinator)
    assert ("sensor.dc_12v_output", {"disabled_by": None}) in registry.updated, (
        "a reporting attribute must re-enable its entity"
    )


def test_retirement_is_skipped_when_the_decoder_applied_nothing():
    """Zero applied values says the decoder is silent, not the station - the exact misjudgement
    that disabled the reporter's sensors on 2.0.20."""
    coordinator = fake_coordinator(polls=1000, minutes=180, seen=())
    coordinator.live_values_applied = 0
    entries = [make_entry("dc_12v_output")]
    retired, registry = run(entries, coordinator)
    assert retired == 0
    assert registry.entries[0].disabled_by is None

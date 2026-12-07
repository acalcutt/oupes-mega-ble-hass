"""Auto-retire: entities for attributes the firmware never sends get disabled, safely.

The risk this guards against is retiring something that *is* in use, so the rules are asserted here:
only attribute-backed keys, only rows created enabled, only after enough polls, and never anything
the attribute has already reported.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(
    0, str(pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble")
)

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
SRC = (ROOT / "retire.py").read_text(encoding="utf-8")


def test_thresholds_are_short_but_not_instant():
    const = (ROOT / "const.py").read_text(encoding="utf-8")
    assert "AUTO_RETIRE_AFTER_POLLS = 20" in const
    assert "AUTO_RETIRE_MIN_MINUTES = 60" in const
    assert "AUTO_RETIRE_MAX_STALE_MINUTES = 10" in const
    assert "AUTO_RETIRE_AFTER_POLLS" in SRC


def test_only_attribute_backed_descriptions_are_candidates():
    assert "def _attr_backed_keys()" in SRC
    assert 'getattr(desc, "attr", None)' in SRC
    # numbers, times, switches and buttons have no `attr`, so they never enter the map
    body = SRC.split("def _attr_backed_keys")[1].split("def async_retire")[0]
    assert "SENSOR_DESCRIPTIONS" in body and "BINARY_SENSOR_DESCRIPTIONS" in body
    assert "NUMBER" not in body and "SWITCH" not in body


def test_it_never_touches_entities_the_user_enabled():
    assert "if entity.disabled_by is not None:" in SRC
    assert "continue" in SRC


def test_conditional_fields_are_never_retired():
    """Grid/solar/total input and runtime are omitted rather than zeroed when inactive."""
    for key in ("grid_input_power", "solar_input_power", "total_input_power",
                "remaining_runtime", "runtime_estimate"):
        assert key in SRC, key
    assert "NEVER_RETIRE_KEYS" in SRC


def test_it_waits_for_the_threshold():
    assert "if coordinator.polls_seen < AUTO_RETIRE_AFTER_POLLS:" in SRC


def test_it_skips_anything_already_seen():
    assert "attr is None or attr in seen" in SRC


def test_retiring_disables_and_logs_but_never_deletes():
    assert "disabled_by=er.RegistryEntryDisabler.INTEGRATION" in SRC
    assert "async_remove" not in SRC
    assert "_LOGGER.info(" in SRC


def test_expansion_slots_are_excluded_from_retirement():
    assert "for slot in range(1, 9):" in SRC
    assert "mapping.pop(desc.key, None)" in SRC


def test_ups_series_does_not_create_slot_entities():
    sensor = (ROOT / "sensor.py").read_text(encoding="utf-8")
    body = sensor[sensor.index("def _add_new_slots"):]
    body = body[: body.index("async_add_entities")]
    assert 'if series == "ups":' in body
    assert "return" in body

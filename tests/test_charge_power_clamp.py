"""Mega 2 Pro: "Total Input Power" is AC charge power and goes stale (issue #41).

Measured 2026-12-10 on `LtQmdj`, rear switch in ADJUST, with a Kill-A-Watt on the same
cable: grid draw minus AC load is ~30 W when idle and equals the charge power while
charging. The station keeps repeating the last charge figure after charging stops, so the
sensor publishes 0 when the arithmetic says charging cannot be happening, and the
station's own value otherwise. Nothing is computed; only an impossible value is suppressed.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"))

import protocol  # noqa: E402
from const import CHARGE_POWER_IDLE_MARGIN, charge_power_idle_margin  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
SENSOR = (ROOT / "sensor.py").read_text(encoding="utf-8")


def clamp(attrs, product="LtQmdj"):
    """The rule as the sensor applies it, without Home Assistant in the way."""
    margin = charge_power_idle_margin(product)
    if margin is None:
        return attrs.get(21)
    grid = attrs.get(22)
    load = attrs.get(5) if attrs.get(5) is not None else attrs.get(4)
    if not isinstance(grid, (int, float)) or not isinstance(load, (int, float)):
        return attrs.get(21)
    if (-grid) - load < margin:
        return 0
    return attrs.get(21)


# -- the four states he measured -------------------------------------------------
def test_idle_on_grid_publishes_zero():
    """dpid 21 sat at 331 for 13 idle minutes; grid drew 84 W against a 54 W load."""
    assert clamp({21: 331, 22: -84, 5: 54, 4: 54}) == 0


def test_charging_at_300_publishes_the_station_value():
    assert clamp({21: 317, 22: -377, 5: 60, 4: 60}) == 317


def test_charging_at_900_publishes_the_station_value():
    assert clamp({21: 914, 22: -968, 5: 54, 4: 54}) == 914


def test_unplugged_publishes_zero_at_once():
    """The station repeated 914 for 20 minutes with the plug out; 0 is immediate here."""
    assert clamp({21: 914, 22: 0, 5: 51, 4: 51}) == 0


# -- the guardrails --------------------------------------------------------------
def test_other_models_are_untouched():
    """Guardian 6000, D5 V2, Mega 1/2 must keep publishing whatever the station said."""
    assert clamp({21: 331, 22: -84, 5: 54}, product="95haDY") == 331
    assert clamp({21: 331, 22: -84, 5: 54}, product="oB6OKs") == 331
    assert clamp({21: 331, 22: -84, 5: 54}, product="O44A5o") == 331
    assert clamp({21: 331, 22: -84, 5: 54}, product="YRWj81") == 331


def test_missing_inputs_fall_back_to_the_station_value():
    """Absence is not evidence of idleness."""
    assert clamp({21: 914}) == 914
    assert clamp({21: 914, 22: -968}) == 914
    assert clamp({21: 914, 5: 54}) == 914


def test_a_genuine_trickle_is_not_zeroed():
    """Above the margin the station's number stands, however small it is."""
    assert clamp({21: 90, 22: -150, 5: 54}) == 90


def test_the_table_is_one_row_and_deliberately_narrow():
    assert CHARGE_POWER_IDLE_MARGIN == {"LtQmdj": 60}
    assert charge_power_idle_margin("LtQmdj") == 60
    assert charge_power_idle_margin("95haDY") is None
    assert charge_power_idle_margin(None) is None


# -- the sensor wiring -----------------------------------------------------------
def test_the_sensor_uses_the_rule_only_for_total_input_power():
    assert 'desc.key == "total_input_power" and self._charge_margin is not None' in SENSOR
    assert "def _charge_power_or_zero" in SENSOR
    assert "self._charge_margin = charge_power_idle_margin(" in SENSOR


def test_the_entity_is_renamed_only_where_the_rule_applies():
    assert 'self._attr_name = "AC Charging Power"' in SENSOR
    # the rename is gated on the same per-product margin, never on the series
    block = SENSOR[SENSOR.index("self._charge_margin = charge_power_idle_margin("):]
    block = block[:block.index("# Last plausible pooled SoC")]
    assert "if self._charge_margin is not None" in block
    assert 'description.key == "total_input_power"' in block


def test_key_and_unique_id_are_not_renamed():
    """Only the friendly name changes: entity ids and history must survive."""
    assert 'key="total_input_power"' in SENSOR
    assert 'entity_uid(entry, description.key)' in SENSOR

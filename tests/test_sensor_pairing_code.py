"""The pairing-code sensor must stay off until someone asks for it.

It holds the station's recovery credential. Enabled by default it would land in
every user's recorder database, in dashboard screenshots and in any "share my
device page" post - for a value most people only need once. Same rule as the
per-pack voltage sensor: disabled by default, switched on deliberately.

Imported by source because sensor.py pulls the coordinator and half of Home
Assistant; the two attributes that matter are declarative.
"""

import pathlib
import re

_ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
_SENSOR = (_ROOT / "sensor.py").read_text(encoding="utf-8")


def _class_body(name):
    at = _SENSOR.index(f"class {name}")
    return _SENSOR[at:_SENSOR.index("\nclass ", at + 1)]


def test_entity_exists_and_is_disabled_by_default():
    body = _class_body("OUPESPairingCodeSensor")
    assert "_attr_entity_registry_enabled_default = False" in body
    assert "_attr_entity_category = EntityCategory.DIAGNOSTIC" in body


def test_it_is_not_a_coordinator_reading():
    """The code is a stored value; it must not go unavailable on a BLE dropout."""
    body = _class_body("OUPESPairingCodeSensor")
    assert "def available(self)" in body
    assert "coordinator.last_successful_poll" not in body


def test_it_is_only_added_for_stations_that_have_a_code():
    at = _SENSOR.index("OUPESPairingCodeSensor(coordinator, entry)")
    window = _SENSOR[max(0, at - 300):at]
    assert "wp_family" in window
    assert "CONF_USER_ID" in window


def test_it_reads_the_user_id_option():
    body = _class_body("OUPESPairingCodeSensor")
    assert re.search(r'entry\.options\.get\(CONF_USER_ID\)', body)
    assert "pairing_code" in body

"""The report button composes a GitHub issue and posts nothing.

Two invariants, both easy to break by accident:
  * the text handed to GitHub must never contain the station's BLE credentials (user id, device key,
    openId) - it is public the moment the user clicks;
  * the integration must not phone home on its own - the press only creates a local persistent
    notification carrying the URL.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(
    0, str(pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble")
)

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
SRC = (ROOT / "button.py").read_text(encoding="utf-8")


def test_no_credential_field_is_ever_rendered():
    for forbidden in ('CONF_USER_ID', 'CONF_DEVICE_KEY', 'CONF_OPEN_ID'):
        assert forbidden not in SRC, forbidden
    # the body is plain text built from data/options that are not those three
    assert "CONF_PRODUCT_ID" in SRC and "CONF_ADDRESS" in SRC


def test_the_station_address_is_shortened():
    assert "_mac_hint(" in SRC
    assert 'return "xx:xx:xx:xx:" + ":".join(parts[-2:])' in SRC


def test_pressing_only_notifies_locally():
    assert "persistent_notification" in SRC
    body = SRC[SRC.index("async def async_press"):]
    for forbidden in ("requests.", "aiohttp", "urlopen", "ClientSession", "httpx"):
        assert forbidden not in body, forbidden
    # the only URL is the GitHub new-issue form the user has to click themselves
    assert "issues/new" in SRC


def test_button_platform_is_registered():
    init = (ROOT / "__init__.py").read_text(encoding="utf-8")
    assert "Platform.BUTTON" in init


def test_diagnostics_lists_the_silent_entities():
    diag = (ROOT / "diagnostics.py").read_text(encoding="utf-8")
    assert "entities_not_reporting" in diag
    assert "async_entries_for_config_entry" in diag

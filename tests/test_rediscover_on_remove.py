"""A deleted Bluetooth station must be offered in Discovered again straight away.

2026-12-07: the owner deleted a Mega 2's entry to add it again, reset the station, and HA showed
nothing to add. HA's Bluetooth discovery offers an address once per run; an entry added by hand
carries no discovery key for HA to re-offer it by, so the integration asks for it
(bluetooth.async_rediscover_address).
"""
from __future__ import annotations

import ast
import asyncio
import pathlib
import sys
import types

_HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent))
# standalone (CI runs every test file as a script) conftest isn't loaded: import it for the HA stubs
sys.path.insert(0, str(_HERE))
import conftest  # noqa: E402,F401  (installs the Home Assistant stubs)

import custom_components.oupes_mega_ble as integration  # noqa: E402
from custom_components.oupes_mega_ble.const import (  # noqa: E402
    CONF_TRANSPORT,
    TRANSPORT_BLE,
    TRANSPORT_TCP,
)

ADDRESS = "AA:BB:CC:DD:EE:FF"


def _remove(unique_id, data):
    """Run async_remove_entry and return the addresses it asked Bluetooth to rediscover."""
    calls = []
    saved = getattr(integration.bluetooth, "async_rediscover_address", None)
    integration.bluetooth.async_rediscover_address = lambda hass, address: calls.append(address)
    try:
        entry = types.SimpleNamespace(unique_id=unique_id, data=data)
        asyncio.run(integration.async_remove_entry(object(), entry))
    finally:
        if saved is None:
            del integration.bluetooth.async_rediscover_address
        else:
            integration.bluetooth.async_rediscover_address = saved
    return calls


def test_a_ble_entry_is_rediscovered():
    assert _remove(ADDRESS, {CONF_TRANSPORT: TRANSPORT_BLE}) == [ADDRESS]


def test_an_entry_from_before_the_transport_key_counts_as_ble():
    assert _remove(ADDRESS, {}) == [ADDRESS]


def test_a_lan_entry_is_not_passed_to_bluetooth():
    assert _remove("tcp:1234567890", {CONF_TRANSPORT: TRANSPORT_TCP}) == []


def test_the_bluetooth_form_skips_stations_already_set_up():
    """The suggested address was the first TT/WP station seen, often the one already added."""
    # read, not imported: config_flow needs voluptuous, which the test venv doesn't have
    source = (pathlib.Path(integration.__file__).parent / "config_flow.py").read_text(encoding="utf-8")
    step = next(node for node in ast.walk(ast.parse(source))
                if isinstance(node, ast.AsyncFunctionDef) and node.name == "async_step_ble_manual")
    body = ast.get_source_segment(source, step)
    assert "_async_current_ids(include_ignore=False)" in body and "not in configured" in body


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"  PASS  {name}")
            except AssertionError as exc:
                failed += 1
                print("  FAIL  " + name + chr(10) + "        " + str(exc))
    print("some tests failed" if failed else "all tests passed")
    sys.exit(1 if failed else 0)

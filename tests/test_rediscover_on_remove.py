"""A deleted Bluetooth station must be offered in Discovered again straight away.

2026-12-07: the owner deleted a Mega 2's entry to add it again, reset the station, and HA showed
nothing to add. HA's Bluetooth discovery offers an address once per run; an entry added by hand
carries no discovery key for HA to re-offer it by, so the integration asks for it
(bluetooth.async_rediscover_address).
"""
from __future__ import annotations

import asyncio
import types

import custom_components.oupes_mega_ble as integration
from custom_components.oupes_mega_ble.const import CONF_TRANSPORT, TRANSPORT_BLE, TRANSPORT_TCP


def _remove(monkeypatch, unique_id, data):
    calls = []
    monkeypatch.setattr(integration.bluetooth, "async_rediscover_address",
                        lambda hass, address: calls.append(address), raising=False)
    entry = types.SimpleNamespace(unique_id=unique_id, data=data)
    asyncio.run(integration.async_remove_entry(object(), entry))
    return calls


def test_a_ble_entry_is_rediscovered(monkeypatch):
    address = "AA:BB:CC:DD:EE:FF"
    assert _remove(monkeypatch, address, {CONF_TRANSPORT: TRANSPORT_BLE}) == [address]


def test_an_entry_from_before_the_transport_key_counts_as_ble(monkeypatch):
    address = "AA:BB:CC:DD:EE:FF"
    assert _remove(monkeypatch, address, {}) == [address]


def test_a_lan_entry_is_not_passed_to_bluetooth(monkeypatch):
    assert _remove(monkeypatch, "tcp:1234567890", {CONF_TRANSPORT: TRANSPORT_TCP}) == []


def test_the_bluetooth_form_skips_stations_already_set_up():
    """The suggested address was the first TT/WP station seen, often the one already added."""
    import ast
    from pathlib import Path

    # read, not imported: config_flow needs voluptuous, which the test venv doesn't have
    source = (Path(integration.__file__).parent / "config_flow.py").read_text(encoding="utf-8")
    step = next(node for node in ast.walk(ast.parse(source))
                if isinstance(node, ast.AsyncFunctionDef) and node.name == "async_step_ble_manual")
    body = ast.get_source_segment(source, step)
    assert "_async_current_ids()" in body and "not in configured" in body

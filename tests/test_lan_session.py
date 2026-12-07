"""The read-only LAN session keeper (2026-12-06, issue #18).

Measured by the reporter: with the vendor app open on wifi and the phone's Bluetooth OFF, his
Mega 1 streamed proper BLE telemetry (values_applied 270, opcodes cmd2_resp/cmd3_resp). With the
app closed it answered BLE with an unreadable block. So the state the station needs is held by a
network session, not by any BLE frame - this feature holds one from Home Assistant.

Read-only is the invariant: it subscribes and reads. Nothing here may write to the station.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import conftest  # noqa: E402,F401

from custom_components.oupes_mega_ble import const as C
from custom_components.oupes_mega_ble import tcp_transport as T

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
TCP_SRC = (ROOT / "tcp_transport.py").read_text(encoding="utf-8")
COORD = (ROOT / "coordinator.py").read_text(encoding="utf-8")
CFG = (ROOT / "config_flow.py").read_text(encoding="utf-8")
DIAG = (ROOT / "diagnostics.py").read_text(encoding="utf-8")


def test_option_exists_and_is_off_by_default():
    assert C.CONF_LAN_SESSION == "lan_session"
    assert f"self._entry.options.get(CONF_LAN_SESSION, False)" in CFG


def test_stream_exists_and_reconnects():
    assert hasattr(T, "stream")
    body = TCP_SRC[TCP_SRC.index("async def stream("):]
    assert "while True" in body
    assert "await asyncio.sleep(reconnect_delay)" in body
    assert "cmd=subscribe&topic=device_" in body


def test_stream_is_read_only():
    """It may subscribe, ask for attributes, read and close. No writes beyond that."""
    body = TCP_SRC[TCP_SRC.index("async def stream("):]
    for forbidden in ("write_gatt", "install", "claim", "set_", "POST", "PUT"):
        assert forbidden not in body, forbidden
    # the only writes are the subscribe line and the periodic attribute queries
    assert body.count("writer.write(") == 2


def test_coordinator_merges_without_touching_ble():
    assert "def start_lan_session" in COORD
    assert "def stop_lan_session" in COORD
    assert "async_tcp_stream" in COORD
    # merged into the same snapshot the entities read, without overriding a fresh BLE value
    assert 'merged.setdefault(attr, val)' in COORD
    assert 'merged.update(attrs)' not in COORD
    # stopped on unload/shutdown, or the task outlives the entry
    assert "self.stop_lan_session()" in COORD


def test_diagnostics_report_lan_session_state():
    assert "lan_session_stats" in DIAG
    stats = COORD[COORD.index("self.lan_session_stats: dict = {"):][:400]
    for key in ("enabled", "connected", "messages", "attributes", "last_error"):
        assert key in stats, key


def test_query_cadence_and_groups_match_the_working_integration():
    """Copied from ryanbytes/ha-oupes-mega2 (read 2026-12-06), which works on this family.

    Our own groups differed and our cadence was 20 s; the station is what it is, and a client
    known to work is better evidence than our approximation of one.
    """
    import inspect

    # first two groups verbatim from the working client; the third is ours and covers the
    # car port / USB watts and the expansion pack, which that client never asks for (2.0.15)
    assert T.QUERY_GROUPS[:2] == ((1, 3, 4, 30, 32, 51, 105), (5, 21, 22, 23))
    assert set(T.QUERY_GROUPS[2]) == {6, 7, 8, 53, 54, 78, 79, 80}
    sig = inspect.signature(T.stream)
    assert sig.parameters["query_interval"].default == 3.0


def test_session_transitions_are_reported():
    """A run that shows 20 messages in 10 minutes is either dying or quiet, and the two need
    different fixes - so the caller gets transitions, not a single connected flag."""
    sig = __import__("inspect").signature(T.stream)
    assert "on_event" in sig.parameters
    body = TCP_SRC[TCP_SRC.index("async def stream("):]
    for kind in ('"connect"', '"disconnect"', '"error"'):
        assert kind in body, kind


def test_extra_group_only_asks_for_dpids_we_map():
    """Asking for a dpid we cannot decode is pointless and would hide a decode gap behind a
    query that appears to work."""
    from custom_components.oupes_mega_ble.protocol import ATTR_MAP, EXT_BATTERY_MAP

    mapped = set(ATTR_MAP) | set(EXT_BATTERY_MAP)
    for group in T.QUERY_GROUPS:
        assert set(group) <= mapped, set(group) - mapped


def test_pack_values_are_held_between_sparse_frames():
    """Expansion-pack telemetry arrives far less often than a poll (10 frames in 8 minutes,
    measured 2026-12-06), and each poll used to build a fresh dict - so the pack's entities
    flipped to Unavailable between frames while the data was fine."""
    src = (ROOT / "coordinator.py").read_text(encoding="utf-8")
    assert "def _merge_pack_hold" in src
    assert src.count("self._merge_pack_hold(ext_batteries)") == 2, (
        "both the continuous and the poll path must carry held pack values"
    )
    body = src[src.index("def _merge_pack_hold"):src.index("async def _async_update_data")]
    assert "self.stale_timeout.total_seconds()" in body
    assert "self._ext_battery_hold[slot] = (now, dict(values))" in body


def test_bluetooth_wins_outright_over_lan():
    """His 2.0.17 run: every one of 131 BLE frames read Battery Charge 100 %, and the UI still
    flipped to 32 % — because a poll that omitted attr 3 let the LAN value in, and setdefault kept
    it until the next BLE frame. An attribute Bluetooth has ever reported must never be supplied by
    the LAN channel."""
    src = (ROOT / "coordinator.py").read_text(encoding="utf-8")
    assert "self._ble_attrs_seen: set[int] = set()" in src
    assert src.count("self._ble_attrs_seen.add(attr)") == 2, "both BLE apply paths must record"
    assert "if attr in self._ble_attrs_seen:" in src

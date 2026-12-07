"""Values must survive a reconnect (2026-12-06, issue #18).

Five of the reporter's captures give the same number: `last_disconnect_after_s` is 28.2 s in every
one, with the vendor app open and closed, across five different builds. The station drops a BLE
connection about every 28 seconds by its own behaviour, so a reconnect is normal operation.

Our bug was the reset that came with it: each new connection published only what it had seen so far,
so every sensor blinked to Unavailable for most of each cycle even though the values were known.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import conftest  # noqa: E402,F401

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
SRC = (ROOT / "coordinator.py").read_text(encoding="utf-8")


def test_hold_exists_and_is_bounded_by_the_stale_timeout():
    assert "self._attr_hold: dict[int, tuple[float, int]] = {}" in SRC
    body = SRC[SRC.index("def _merge_attr_hold"):SRC.index("def _merge_pack_hold")]
    assert "self.stale_timeout.total_seconds()" in body, "holding forever would present stale data"
    assert "del self._attr_hold[attr]" in body or "self._attr_hold.pop" in body
    assert "target.setdefault(attr, val)" in body


def test_both_snapshot_builders_use_it():
    assert SRC.count("self._merge_attr_hold(attrs)") == 2, (
        "the continuous and the poll path both rebuild their snapshot"
    )


def test_the_pack_slot_marker_is_not_held():
    """dpid 101 says which pack a frame belongs to; holding it would attribute later frames to an
    old slot."""
    body = SRC[SRC.index("def _merge_attr_hold"):SRC.index("def _merge_pack_hold")]
    assert "if attr == 101:" in body

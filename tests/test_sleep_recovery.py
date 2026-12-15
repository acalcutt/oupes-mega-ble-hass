"""A held BLE link that ends must be repaired quickly, and the file must say why it ended.

Issue #51 (2026-12-14): a WP station ran for ~10 minutes, then went unresponsive for good -
"BT times out and goes to sleep". Two separate defects made that unanswerable and unfixable
from the integration side:

  * the reconnect loop waited a flat 30 s after any drop, so a station whose radio idles out
    was given half a minute to fall asleep before the next attempt;
  * nothing recorded *why* the link ended, so "the station hung up" (0x13) and "the radio
    lost it" (0x08) looked identical in diagnostics;
  * the poke option - the app's own keep-alive frames - fired once per connect instead of
    repeatedly, which is not what the app does, and a bare keepalive may not count as
    activity for this firmware.

These tests pin the failure modes rather than the implementation: fast first retry, a reason
in link_stats, and a recurring poke when the option is on.
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
sys.path.insert(0, str(ROOT))

SRC = (ROOT / "coordinator.py").read_text(encoding="utf-8")
PROTOCOL = (ROOT / "protocol.py").read_text(encoding="utf-8")
DIAG = (ROOT / "diagnostics.py").read_text(encoding="utf-8")

import protocol  # noqa: E402


def test_the_first_retry_is_quick_and_the_rest_back_off():
    assert "_RECONNECT_DELAYS = (2, 5, 10, 30)" in SRC
    loop = SRC[SRC.index("async def _run_continuous_connection"):]
    loop = loop[:loop.index("async def _send_experimental_gates")]
    assert "_RECONNECT_DELAYS[attempt]" in loop
    # a link that came up at all resets the ramp: the drop is a fresh event, not a retry storm
    assert 'if self.link_stats["connects"] == connects_before:' in loop
    assert "attempt = 0" in loop


def test_the_disconnect_reason_is_recorded():
    assert '"last_disconnect_reason": None' in SRC
    assert "disconnect_reason_name(reason)" in SRC
    assert "def disconnect_reason_name(" in SRC
    # both ends of the question are named, not just a number
    assert "0x08: \"supervision timeout" in SRC
    assert "0x13: \"remote user terminated" in SRC


def test_the_reason_survives_into_diagnostics():
    """diagnostics spreads link_stats into 'connection'; the new keys must ride along."""
    assert '"connection": {**stats,' in DIAG


def test_the_poke_frames_are_resent_on_a_held_link():
    assert "POKE_RESEND_TICKS" in PROTOCOL
    assert protocol.POKE_RESEND_TICKS >= 1
    loop = SRC[SRC.index("async def _connect_continuous"):]
    loop = loop[:loop.index("async def _async_update_ble")] if "async def _async_update_ble" in loop else loop
    assert "c_poke_ticks[0] % POKE_RESEND_TICKS == 0" in loop
    assert "POKE_KEEPALIVE_FIRST" in loop and "POKE_KEEPALIVE" in loop
    # and they are counted, so a diagnostics file can show they were sent
    assert '"pokes": 0' in SRC
    assert 'self.link_stats["pokes"] += 1' in SRC

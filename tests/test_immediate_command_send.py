"""A queued write must go out at once on a live link, not at the next keepalive tick.

Issue #51 (2026-12-16): on beta.7 a switch (USB / DC output) flipped On and straight back to
Off in the UI and the port never turned on. Two halves:

  * queue_command() only stashed the packet; the continuous loop sent it at the next keepalive
    tick, up to KEEPALIVE_INTERVAL (10 s) later;
  * the optimistic state was overwritten by the station's next telemetry (every ~1 s) while the
    write was still sitting in _pending_command.

The fix does not (and cannot) make a station honour a bit it ignores - that part is still a
question for the reporter's diagnostics. It makes the write leave within a second of the press
so the station's own next telemetry is the only thing that decides the entity's state.
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
sys.path.insert(0, str(ROOT))

SRC = (ROOT / "coordinator.py").read_text(encoding="utf-8")


def test_queue_command_wakes_the_loop():
    body = SRC[SRC.index("def queue_command"):]
    body = body[:body.index("def start_continuous_connection")]
    assert "self._pending_command = command" in body
    assert "self._command_event.set()" in body


def test_the_command_event_exists():
    assert "self._command_event = asyncio.Event()" in SRC


def test_the_keepalive_loop_sends_a_pending_command_at_the_top():
    loop = SRC[SRC.index("while not disconnected_event.is_set():"):]
    # the pending-command block comes before the keepalive write in the same iteration
    cmd = loop.index("if self._pending_command is not None:")
    keep = loop.index('self._note_exchange("tx", "keepalive"')
    assert cmd < keep, "a queued write must not wait for the keepalive below it"


def test_the_wait_wakes_on_a_command_or_a_disconnect_not_just_the_timeout():
    loop = SRC[SRC.index("while not disconnected_event.is_set():"):]
    assert "self._command_event.wait()" in loop
    assert "disconnected_event.wait()" in loop
    assert "return_when=asyncio.FIRST_COMPLETED" in loop
    assert "self._command_event.clear()" in loop


def test_the_command_is_not_sent_twice_in_one_tick():
    loop = SRC[SRC.index("while not disconnected_event.is_set():"):]
    loop = loop[:loop.index("except BleakError as exc:")]
    assert loop.count("if self._pending_command is not None:") == 1

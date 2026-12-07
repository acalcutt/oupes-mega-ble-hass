"""The raw debug CSV must never contain an outgoing payload.

2026-12-06, issue #18: the file was offered to a user as something to attach, and he was right to
refuse - the init frames carry the device key in clear, and this log was the only place the
integration could write a credential to disk. Diagnostics already keeps TX to label + size for
exactly that reason. The RX side is what analysis needs, and RX cannot contain a credential
(credentials travel host -> station).
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import conftest  # noqa: E402,F401

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
SRC = (ROOT / "coordinator.py").read_text(encoding="utf-8")


def _fn_body(name: str) -> str:
    start = SRC.index(f"def {name}(")
    nxt = SRC.find("\n    def ", start + 1)
    return SRC[start : nxt if nxt != -1 else len(SRC)]


def test_tx_rows_never_carry_the_payload():
    body = _fn_body("_debug_log_tx")
    assert "pkt.hex()" not in body, "TX payload would reach the CSV again"
    assert "payload not logged" in body
    # the row must still say which frame it was and how big, or the sequence is unreadable
    assert "len(pkt)" in body


def test_rx_rows_keep_the_payload():
    """The fix must not gut the log: received frames are the whole point of it."""
    body = _fn_body("_debug_log_packet")
    assert "raw.hex()" in body or "pkt.hex()" in body


def test_no_other_tx_write_site_logs_hex():
    """Every CSV append that marks a row TX must pass an empty hex column."""
    for chunk in SRC.split('"TX"')[1:]:
        window = chunk[:200]
        assert "hex()" not in window, (
            "a TX CSV row is written with a payload: " + window[:120].replace("\n", " ")
        )


def test_offloop_push_is_counted_not_warned():
    """107 warnings in one user's log (2026-12-06) traced to Bleak's BlueZ callback thread, which
    the stack does not name. The hop is safe by construction, so the signal belongs in the
    diagnostics counters, not in the log."""
    src = SRC
    assert 'st_l["live_push_offloop"]' in src
    assert "_LOGGER.debug(" in src[src.index("live push requested off the event loop") - 600:
                                      src.index("live push requested off the event loop") + 200]
    assert "live push was requested off the event loop (thread=%s); hopped to the loop" not in src

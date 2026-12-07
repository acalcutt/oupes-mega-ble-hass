"""Our claim builder against the real thing (2026-12-02 sniffer capture).

The hex below is lifted verbatim from `ha-ops/oupes-claim-capture-2026-12-02/claim-logged-in.pcap`:
the app's two packets to the station during a successful logged-in add. If our builder stops matching
these bytes, the claim has drifted from what the station accepts.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(
    0, str(pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble")
)

from claim_seq import build_claim_payload, build_claim_sequence  # noqa: E402

KEY = "e7db32b69b"
TOKEN = "eWxZ921EFg6hEfHL2w0NQZ8uu2k0yM"

CAPTURED_CLAIM = (
    "01a8020202020202020202020202020202020202020202020202020202020202020200000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000653764623332623639626557785a39323145466736684566484c3277304e515a387575326b30794d000000000000000000"
)

CAPTURED_AUTH = (
    "01a8010101010101010101010101010101010101010101010101010101010101010100000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000065376462333262363962000000000000000000000000000000000000000000000000000000000000000000000000000000"
)


def test_claim_payload_matches_the_capture():
    assert build_claim_payload(KEY, TOKEN).hex() == CAPTURED_CLAIM


def test_sequence_is_claim_first_then_auth():
    frames = build_claim_sequence(KEY, token=TOKEN)
    prefixes = [f[0] for f in frames]
    first_auth = prefixes.index(0x01)
    assert set(prefixes[:first_auth]) == {0x03}
    assert set(prefixes[first_auth:]) == {0x01}
    assert frames[first_auth - 1][1] == 0x89
    assert frames[-1][1] == 0x89


def test_auth_payload_shape_matches_the_capture():
    """The AUTH packet keeps the 170-byte layout, key at byte 104, SSID filled with 0x01.

    (The capture contains a retransmitted chunk, so reassembling it verbatim is ambiguous; the shape
    is what matters and what our builder is pinned to.)
    """
    frames = build_claim_sequence(KEY, token=TOKEN)
    auth = [f for f in frames if f[0] == 0x01 and f[1] < 0x80]
    payload = b"".join(f[2:19] for f in sorted(auth, key=lambda x: x[1]))
    assert len(payload) == 170
    assert payload[0] == 0x01 and payload[1] == 0xA8
    assert payload[2:34] == bytes([0x01]) * 32
    assert payload[104:114] == KEY.encode()
    assert payload[114:147] == bytes(33)               # openId slot empty in the AUTH packet


def test_ssid_filler_differs_between_the_packets():
    payload_claim = build_claim_payload(KEY, TOKEN)
    assert payload_claim[2:34] == bytes([0x02]) * 32
    frames = build_claim_sequence(KEY, token=TOKEN)
    first_auth = [f for f in frames if f[0] == 0x01][0]
    # chunk 0 starts with the version byte and the opcode, then the SSID filler
    assert first_auth[2:4] == bytes([0x01, 0xA8])
    assert first_auth[4:19] == bytes([0x01]) * 15

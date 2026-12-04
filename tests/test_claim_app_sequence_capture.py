"""Our complete claim sequence against the app's, byte for byte (2026-12-02 capture).

The 26 frames below are every write the app made during a successful logged-in add, lifted
from `ha-ops/oupes-claim-capture-2026-12-02/claim-logged-in.pcap` in order, with the capture's
retransmissions collapsed. This is the target: hello(0x03), the 9-chunk claim, hello(0x01),
the 9-chunk AUTH, three pokes, one keepalive.

What the earlier builder missed, all of which the station cares about:
  * the two hello packets (`<prefix> 80 00 04 <uint32 LE time>`)
  * the AUTH inside a claim is 153 bytes (9 chunks), not the 170-byte form used on a
    connection that is already paired
  * the pokes that follow the AUTH - the station's "accepted" answer lands 1 ms after the
    second one
  * the terminator is not all zeros; bytes 17-18 carry 0x5972
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(
    0, str(pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble")
)

from claim_seq import (  # noqa: E402
    build_app_claim_plan,
    build_claim_payload,
    build_app_claim_sequence,
    build_claim_auth,
    ts_packet,
)

KEY = "e7db32b69b"
TOKEN = "eWxZ921EFg6hEfHL2w0NQZ8uu2k0yM"
# 0x6b10f24c is the timestamp in the capture's first hello, so the frames can be compared
# without freezing time.
STAMP = 0x6B10F24C

CAPTURED = [
    "038000044cf2106b00000000000000000000004b",
    "030001a8020202020202020202020202020202da",
    "03010202020202020202020202020202020202b1",
    "0302000000000000000000000000000000000029",
    "0303000000000000000000000000000000000003",
    "03040000000000000000000000000000000000d5",
    "03050000000000000000000000000000000000ff",
    "03060000653764623332623639626557785a39d9",
    "0307323145466736684566484c3277304e515adc",
    "0308387575326b30794d0000000000000000002f",
    "0389000000000000000000000000000000597283",
    "018000044df2106b000000000000000000000055",
    "010001a8010101010101010101010101010101f0",
    "010101010101010101010101010101010101018f",
    "0102000000000000000000000000000000000082",
    "01030000000000000000000000000000000000a8",
    "010400000000000000000000000000000000007e",
    "0105000000000000000000000000000000000054",
    "01060000653764623332623639620000000000ba",
    "0107000000000000000000000000000000000000",
    "0108000000000000000000000000000000000081",
    "0189000000000000000000000000000000597228",
    "0180020101000000000000000000000000000016",
    "0180030254010000000000000000000000000076",
    "018002010300000000000000000000000000007b",
    "018002016300000000000000000000000000003a"
]


def test_whole_sequence_matches_the_capture():
    ours = [f.hex() for f in build_app_claim_sequence(KEY, token=TOKEN, now=STAMP)]
    assert len(ours) == len(CAPTURED) == 26
    for index, (got, want) in enumerate(zip(ours, CAPTURED)):
        assert got == want, f"frame {index} diverged"


def test_plan_has_the_same_frames_as_the_sequence():
    plan = [f.hex() for _, f in build_app_claim_plan(KEY, token=TOKEN, now=STAMP)]
    assert plan == CAPTURED


def test_the_two_hellos_differ_only_in_prefix_and_a_one_second_counter():
    plan = build_app_claim_plan(KEY, token=TOKEN, now=STAMP)
    hello_claim = plan[0][1]
    hello_auth = next(f for _, f in plan if f[0] == 0x01 and f[1] == 0x80 and f[2] == 0x00)
    assert hello_claim[:4] == bytes([0x03, 0x80, 0x00, 0x04])
    assert hello_auth[:4] == bytes([0x01, 0x80, 0x00, 0x04])
    assert hello_claim[4:8] == STAMP.to_bytes(4, "little")
    assert hello_auth[4:8] == (STAMP + 1).to_bytes(4, "little")


def test_claim_auth_is_153_bytes_not_the_paired_form():
    payload = build_claim_auth(KEY)
    assert len(payload) == 153
    assert payload[:2] == bytes([0x01, 0xA8])
    assert payload[2:34] == bytes([0x01]) * 32
    assert payload[104:114] == KEY.encode()
    assert payload[114:] == bytes(39)


def test_ts_packet_is_stable_for_a_fixed_time():
    assert ts_packet(0x03, STAMP).hex() == CAPTURED[0]
    assert ts_packet(0x01, STAMP + 1).hex() == CAPTURED[11]

def test_real_credentials_land_in_the_ssid_and_password_slots():
    """With ssid/psk supplied, the claim carries them instead of the 0x02 filler.

    Never verified against the station - the capture used the filler - so this pins only WHERE the
    bytes go: SSID at 2..34, password at 34..98, key still at 104..114.
    """
    payload = build_claim_payload(KEY, TOKEN, ssid="MyNet", psk="s3cret")
    assert payload[2:34] == b"MyNet".ljust(32, bytes(1))
    assert payload[34:98] == b"s3cret".ljust(64, bytes(1))
    assert payload[104:114] == KEY.encode()
    default = build_claim_payload(KEY, TOKEN)
    assert default[2:34] == bytes([0x02]) * 32
    assert default[34:98] == bytes(64)


# ---------------------------------------------------------------------------
# The app's A3 WiFi frame (captured 2026-12-04 while an add succeeded)
# ---------------------------------------------------------------------------

def test_wifi_frame_layout_matches_the_capture_offsets():
    """SSID at 2, PSK at 34, opcode 0xA3, 0x01-prefixed chunks and a 0x89 terminator.

    Only the layout is pinned: the two trailing fields in the capture are unidentified (one behaves
    like a device key, one like a token), so they are passed through and never guessed here.
    """
    from claim_seq import build_wifi_frames, build_wifi_payload

    payload = build_wifi_payload("MyNet", "s3cret", tail_a=b"\xaa\xbb", tail_b=b"deadbeef01")
    assert payload[1] == 0xA3
    assert payload[2:34] == b"MyNet".ljust(32, bytes(1))
    assert payload[34:98] == b"s3cret".ljust(64, bytes(1))
    assert payload[98:100] == b"\xaa\xbb"
    assert payload[100:110] == b"deadbeef01"

    frames = build_wifi_frames("MyNet", "s3cret", tail_a=b"\xaa\xbb", tail_b=b"deadbeef01")
    assert all(f[0] == 0x01 for f in frames)
    assert frames[-1][1] == 0x89
    rebuilt = b"".join(f[2:19] for f in frames[:-1])
    assert rebuilt.startswith(payload)


def test_wifi_payload_rejects_credentials_that_cannot_fit():
    from claim_seq import build_wifi_payload

    for ssid, psk in (("x" * 33, "p"), ("ok", "p" * 65)):
        try:
            build_wifi_payload(ssid, psk)
        except ValueError:
            continue
        raise AssertionError("oversized credentials must be rejected, not truncated silently")

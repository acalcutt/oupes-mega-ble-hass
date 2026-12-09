"""Mega 1 multi-packet tagged telemetry (issue #18, 2026-12-09).

The Mega 1 answers a Cmd2 read with an index-0 packet plus a continuation, and byte 2 of
that first packet is the first entry's tag (0x02) - the same byte a Cmd2/Cmd3 echo would
occupy. The generic reassembly treated it as an echo, then read the stream with the compact
``[len][attr][value]`` reader, so every entry was one byte off. The reporter's Battery
Charge showed 32 % / 21 % instead of the 50-54 % the station was actually sending (the LAN
channel read 54 % at the same moment).

Every frame here is copied verbatim from `oupes_mega_ble_8CD0B2A95AD0_raw*.csv` captures
posted in issue #18, so this is a replay of real data, not a synthetic guess. The expected
values come from two independent channels: the same frames parsed one packet at a time, and
the LAN session's own dpid 3 from the diagnostics captured at the same time.

protocol.py has no Home Assistant imports, so this file also runs standalone:

    python tests/test_mega1_tagged_sequence.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble")
)

import protocol  # noqa: E402


def _pkts(*hexes: str) -> list[bytearray]:
    return [bytearray(bytes.fromhex(h)) for h in hexes]


def _crc_ok(frame: str) -> bool:
    """Every capture frame ends in a CRC-8 over the preceding 19 bytes (verified on all)."""
    raw = bytes.fromhex(frame)
    return protocol._crc8(raw[:-1]) == raw[-1]


# -- Real frames, issue #18 -----------------------------------------------------
# index-0 reply, Battery Charge 0x32 = 50, Total Output 91 W, runtime sentinel 5940
RESP_SOC50 = "010002020105020203320202045b02031e341713"
# its continuation: attr 32 = 896 (temp x10), attr 51 = 1, attr 105 = 0
CONT_FULL = "018102032080030202330102026900000000006d"
# index-0 reply carrying the AC/input block: attr 5 = 92 W, attr 21 = 589, attr 22 = 589
RESP_AC92 = "01000202055c0203154d020203164d020202175b"
# its continuation: padding only
CONT_ZEROS = "0181000000000000000000000000000000000097"
# index-0 reply where the last entry (attr 23) does not fit - lone tag at the packet end
RESP_AC93_SPLIT = "01000202055d0203155302020316530202021772"
# external-battery continuation: 3-byte lead-in, then attr 78/79/80
CONT_EXT = "018102360002034e341702024f35020350ef0260"
# overnight 2026-12-09: the runtime entry does not fit, so the packet ends with a lone tag
# and the continuation starts with the *length* byte (no repeated tag)
RESP_RUNTIME_SPLIT = "010002020105020203160202044202021eff0268"
CONT_LENGTH_FIRST = "0181032087030202330102026900000000000029"


def test_captured_frames_are_internally_consistent():
    for frame in (RESP_SOC50, CONT_FULL, RESP_AC92, CONT_ZEROS, RESP_AC93_SPLIT, CONT_EXT,
                  RESP_RUNTIME_SPLIT, CONT_LENGTH_FIRST):
        assert _crc_ok(frame), frame


def test_battery_charge_survives_the_continuation():
    """The bug: attr 3 became 32 (the next entry's attr number) instead of 50."""
    parsed = protocol.parse_packet_sequence(_pkts(RESP_SOC50, CONT_FULL))
    assert parsed[3] == 0x32 == 50, parsed
    # and the entries that live in the continuation must not be swallowed
    assert parsed[32] == 896
    assert parsed[51] == 1
    assert parsed[105] == 0
    assert parsed[4] == 91
    assert parsed[30] == 5940


def test_input_power_block_keeps_its_own_dpids():
    """The bug: attr 21 (input W) became attr 3 = 21, and a phantom attr 2 appeared."""
    parsed = protocol.parse_packet_sequence(_pkts(RESP_AC92, CONT_ZEROS))
    assert 3 not in parsed, parsed
    assert parsed[5] == 92
    assert parsed[21] == 589
    assert parsed[22] == 589
    assert 2 not in parsed, "phantom attr 2 is the sign of the one-byte shift"


def test_partial_entry_is_dropped_when_the_next_packet_restarts_with_a_tag():
    """Packet ends with an incomplete attr-23 entry; the next packet starts its own tag.

    Gluing them read the next packet's tag as attr 23's value (2) and lost everything after.
    """
    parsed = protocol.parse_packet_sequence(_pkts(RESP_AC93_SPLIT, CONT_FULL))
    assert parsed.get(3) is None  # this reply carries no Battery Charge at all
    assert parsed[21] == 595
    assert parsed[22] == 595
    assert parsed[32] == 896  # the continuation's own attr 32, not 890
    assert 2 not in parsed, parsed


def test_partial_entry_is_continued_when_the_next_packet_starts_with_a_length():
    """Overnight 2026-12-09: Battery Charge sat at 32 % for an hour on this exact shape.

    The reply ends with the tag of the attr-32 entry and the continuation supplies its
    length, so the tag has to be carried. Dropped instead, the walk refused the packet and
    the fallback reader published attr 3 = 0x20 = 32 while the station counted down 22 -> 19.
    """
    parsed = protocol.parse_packet_sequence(_pkts(RESP_RUNTIME_SPLIT, CONT_LENGTH_FIRST))
    assert parsed[3] == 0x16 == 22, parsed
    assert parsed[32] == 0x0387 == 903, parsed
    assert parsed[51] == 1
    assert parsed[105] == 0
    assert parsed[30] == 0xFF  # runtime minutes, encoded in the last entry that fit
    assert 2 not in parsed, parsed


def test_carried_entry_is_completed_by_padding():
    """A partial entry met by zero padding completes there (attr 23 = 0, no solar)."""
    parsed = protocol.parse_packet_sequence(_pkts(RESP_AC92, CONT_ZEROS))
    assert parsed[23] == 0, parsed
    assert parsed[21] == 589


def test_external_battery_lead_in_is_skipped():
    parsed = protocol.parse_packet_sequence(_pkts(RESP_AC92, CONT_EXT))
    assert parsed[78] == 5940
    assert parsed[79] == 53
    assert parsed[80] == 751
    assert 2 not in parsed, parsed


def test_whole_soc_band_stays_in_range():
    """Every Battery Charge value in the capture must land in the measured band.

    The capture spans a discharge from 54 % to 50 %. The broken reader produced
    32/21/30/80 in the same window - values the station never sent.
    """
    pairs = [
        ("010002020105020203320202045b02031e341713", CONT_FULL, 50),
        ("010002020105020203330202045c02031e34a4", CONT_FULL, 51),
        ("010002020105020203340202045b02031e3464", CONT_FULL, 52),
        ("010002020105020203350202045b02031e340c", CONT_FULL, 53),
        ("010002020105020203360202045c02031e346b", CONT_FULL, 54),
        ("010002020105020203320202045e02031e349e", CONT_ZEROS, 50),
    ]
    for resp, cont, expected in pairs:
        parsed = protocol.parse_packet_sequence(_pkts(resp, cont))
        assert parsed[3] == expected, (resp, parsed)
        assert 2 not in parsed, (resp, parsed)


def test_compact_settings_replies_still_use_the_general_reader():
    """The original Mega 1's compact reply must not be mistaken for a tagged stream.

    "02 01 04" is a compact [len=2][attr=1][value=4] = AC Output 4, not a tag 0x02 of
    length 1. The strict walk refuses it and the existing reader answers.
    """
    # 01 | pkgSn 00 | echo 02 | [02][01][04] | [02][54][01] | zeros | CRC
    body = bytes.fromhex("010002" "020104" "025401") + bytes(20 - 3 - 6 - 1)
    compact = bytearray(body + bytes([protocol._crc8(body)]))
    assert len(compact) == 20
    parsed = protocol.parse_packet_sequence([compact])
    assert parsed.get(1) == 4, parsed
    assert parsed.get(0x54) == 1, parsed


def test_single_packet_path_is_unchanged():
    parsed = protocol.parse_ble_packet(bytearray(bytes.fromhex(RESP_SOC50)))
    assert parsed[3] == 50
    assert parsed[30] == 5940


if __name__ == "__main__":  # pragma: no cover - standalone convenience
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)

"""The Mega family's numeric TLV tag (issue #18, measured 2026-12-06).

The frames below are real notifications from akessel56's Mega 1s. They carried attrs 6, 7 and 8 -
car port and both USB outputs - in a [0x02][len][attr][value] layout the parser did not accept,
which is why exactly those three sensors never reported while everything else did.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import conftest  # noqa: E402,F401

from custom_components.oupes_mega_ble.protocol import parse_ble_packet, TLV_TAG_NUMERIC


def _parse(hexstr: str):
    return parse_ble_packet(bytearray(bytes.fromhex(hexstr)))


def test_main_location_frame_decodes_temp_and_settings():
    # 01 81 02 03 | 02 03 20 d9 03 | 02 02 33 01 | 02 02 69 00 | 00 00 00 00 20
    data = _parse("0181020320d90302023301020269000000000020")
    assert data[32] == 985, "main unit temperature, tenths of F"
    assert data[51] == 1
    assert data[105] == 0


def test_river_frame_decodes_car_port_and_usb_outputs():
    # 01 81 00 02 | 02 02 06 00 | 02 02 07 00 | 02 02 08 00 | 02 02 54 21 a0
    data = _parse("01810002020600020207000202080002025421a0")
    assert data[6] == 0, "car port / DC 12V output watts"
    assert data[7] == 0, "USB-C output watts"
    assert data[8] == 0, "USB-A output watts"


def test_tag_constant_is_documented():
    assert TLV_TAG_NUMERIC == 0x02


def test_the_wp_stream_still_uses_its_own_reader():
    """0x02 means something else on the WP family ([0x02][len-5][dpid][u32]); guard the dispatch
    so a Mega fix cannot reinterpret a Guardian stream."""
    src = (pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
           / "protocol.py").read_text(encoding="utf-8")
    assert "if len(data) > 5 and data[2] == WP_TLV_TAG and data[3] == WP_TLV_LEN:" in src
    assert src.index("parse_wp_stream(bytes(data[2") < src.index("TLV_TAG_NUMERIC) and i + 2")


def test_misaligned_reads_do_not_invent_attributes():
    """A settings frame whose first byte after the echo looks like an entry produced phantom
    attrs 89-97 before the known-dpid guard (measured on the reporter's main-location capture).

    Re-read 2026-12-07: byte 2 here is the first entry's tag, not a Cmd2 echo, so this frame is AC Output
    Power (attr 5) = 90 W - the 89-97 "phantoms" were that wattage read one byte off. The assertions still
    hold; tests/test_mega1_original_settings.py checks the value."""
    data = parse_ble_packet(bytearray(bytes.fromhex(
        "01800202055a02021522020216220202170000a3")))
    assert 90 not in data
    assert data.get(22) == 34
    assert all(k in {1, 2, 3, 4, 5, 6, 7, 8, 9, 21, 22, 23, 30, 32, 51, 53, 54, 78, 79, 80, 84, 105}
               for k in data), sorted(data)


def test_real_capture_keeps_every_mapped_attribute():
    """Replaying his main-location capture must still produce the attributes that worked before."""
    import csv  # noqa: F401  (kept for symmetry with the measurement script)

    data = parse_ble_packet(bytearray(bytes.fromhex(
        "0181020320d90302023301020269000000000020")))
    assert {32, 51, 105} <= set(data)

"""The original Mega 1's settings replies (8C:D0:B2:A7:EC:AF, Android btsnoop captures, 2026-04).

Its Cmd3 replies are compact, [length][attr][value] after the 0x03 echo, and a compact entry of
length 2 starts with 0x02, the same byte as the issue #18 Mega 1's numeric tag. Replaying 17
captures (about 24,000 sequences) through v1.2.0 and the merged v2.0.x showed the tag reading
winning: AC Output read as 0 or landed on AC Output Power, AC Output Control and Charge Mode were
lost, and an unmapped setting (attr 40) was stepped through byte by byte until its value turned
into a phantom USB-C Output Power of 0. Every frame below is copied from those captures.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import conftest  # noqa: E402,F401

from custom_components.oupes_mega_ble.protocol import parse_ble_packet


def _parse(hexstr: str):
    return parse_ble_packet(bytearray(bytes.fromhex(hexstr)))


def test_ac_output_reads_as_itself_not_as_ac_output_power():
    # 01 80 | 03 echo | 02 01 04 (len 2, attr 1, value 4) | 00 ...
    data = _parse("0180030201040000000000000000000000000083")
    assert data.get(1) == 4
    assert 4 not in data, "02 01 04 is not a tagged attr 4 with no value"


def test_ac_output_on():
    assert _parse("01800302010100000000000000000000000000fb").get(1) == 1


def test_ac_output_control_and_charge_mode_are_kept():
    assert _parse("0180030254010000000000000000000000000076").get(84) == 1, "AC Output Control"
    assert _parse("0180030269010000000000000000000000000009").get(105) == 1, "Charge Mode"


def test_compact_entry_at_the_start_of_a_continuation_packet():
    # 01 81 | 02 09 00 (len 2, attr 9, value 0) | 0a 02 15 00 | 0a 02 16 00 | 0a 02 17 00 | 00 00
    data = _parse("01810209000a0215000a0216000a021700000049")
    assert data.get(9) == 0
    assert (data.get(21), data.get(22), data.get(23)) == (0, 0, 0)


def test_an_unmapped_setting_does_not_turn_into_a_reading():
    # 01 80 | 03 echo | 03 28 08 07 (len 3, attr 40, value 1800) | 00 ...
    data = _parse("0180030328080700000000000000000000000000")
    assert 7 not in data, "USB-C Output Power must not be read out of attr 40's value"
    assert 40 not in data, "attr 40 isn't mapped, so it isn't published"


def test_a_single_packet_settings_reply_keeps_its_settings():
    # 01 80 | 03 echo | 03 29 08 07 (len 3, attr 41 screen timeout, value 1800) | 00 ... (issue #18, 2.0.16)
    assert _parse("01800303290807000000000000000000000000b5").get(41) == 1800
    # 01 80 | 03 echo | 04 31 80 51 01 (len 4, attr 49 AC standby timeout, value 86400)
    assert _parse("0180030431805101000000000000000000000025").get(49) == 86400


def test_every_setting_an_entity_reads_is_accepted():
    """The decoder only accepts dpids it knows; a setting missing from SETTING_DPIDS never updates."""
    import re

    from custom_components.oupes_mega_ble.const import SERIES_SETTINGS
    from custom_components.oupes_mega_ble.protocol import SETTING_DPIDS

    root = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
    written = {int(d) for name in ("number.py", "switch.py")
               for d in re.findall(r"dpid=(\d+)", (root / name).read_text(encoding="utf-8"))}
    expected = set().union(*SERIES_SETTINGS.values()) | written
    assert expected <= SETTING_DPIDS, sorted(expected - SETTING_DPIDS)


def test_a_valid_tag_that_runs_into_the_next_packet_is_not_read_as_compact():
    # issue #17 River: ".. 02 02 33 00 | 02 02 02" - attr 2's value is in the next packet
    data = _parse("010002031ec07a020320ae03020233000202" "02fb")
    assert 2 not in data
    assert (data.get(30), data.get(32), data.get(51)) == (31424, 942, 0)


def test_issue_18_telemetry_frame_reads_ac_output_bitmask():
    # issue #18 2.0.16: 01 00 | 02 02 01 05 (AC Output bitmask 5: AC + USB) | 02 02 03 64 | 02 02 04 7a | ..
    data = _parse("010002020105020203640202047a02031e4e5745")
    assert data.get(1) == 5
    assert data.get(3) == 100
    assert 5 not in data, "no phantom AC Output Power = 0"


def test_mega1_dc_load_is_not_counted_twice():
    """On the Mega 1 dpid 4 is AC + DC (issue #18: d4 122 = AC 116 + USB-A 5), so the total load is
    dpid 5 plus the DC outputs; adding dpid 4 to them counted the USB-A load twice."""
    from custom_components.oupes_mega_ble.protocol import total_load_w

    assert total_load_w({4: 122, 5: 116, 6: 0, 7: 0, 8: 5}) == 121
    assert total_load_w({4: 800, 6: 60}) == 860, "without dpid 5, dpid 4 is still the AC figure"


def test_issue_18_frame_starting_with_a_tag_is_ac_output_power():
    """Byte 2 is the first entry's tag, not a Cmd2 echo: 02 02 05 72 is AC Output Power = 114 W."""
    data = _parse("01800202057202021525020216250202170000aa")
    assert data.get(5) == 114
    assert (data.get(21), data.get(22), data.get(23)) == (37, 37, 0)
    assert 114 not in data


def test_issue_18_dc_outputs_frame():
    # 01 00 | 02 02 06 00 | 02 02 07 00 | 02 02 08 05 (USB-A 5 W) | 02 02 35 00 | 02 ..
    data = _parse("01000202060002020700020208050202350002c5")
    assert (data.get(6), data.get(7), data.get(8)) == (0, 0, 5)

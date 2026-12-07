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

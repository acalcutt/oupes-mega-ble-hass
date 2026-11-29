"""Grid input power must be able to read negative (issue #2).

A Mega 2 Pro reported 4,294,967,196 W for grid input while running in EPS mode. That is
2^32 - 100: the station sent -100 W (exporting) and the TLV decoder read it as unsigned.
Only attr 22 is sign-extended; the other sums stay unsigned so an impossible value there
stays visible instead of being masked.
"""

import pathlib

_SRC = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble" / "protocol.py"
_TEXT = _SRC.read_text(encoding="utf-8")
_START = _TEXT.index("SIGNED_ATTRS")
_END = _TEXT.index("    return value", _START) + len("    return value")
_NS: dict = {}
exec(compile(_TEXT[_START:_END], "_decode_attr_int", "exec"), _NS)
decode = _NS["_decode_attr_int"]


def test_grid_input_reads_negative_when_exporting():
    # -100 W as the firmware sends it
    assert decode(22, (0xFFFFFF9C).to_bytes(4, "little")) == -100


def test_grid_input_positive_unchanged():
    assert decode(22, (1234).to_bytes(4, "little")) == 1234


def test_grid_input_one_byte_value_is_not_sign_extended():
    """Short values are counts, not powers; leave them alone."""
    assert decode(22, bytes([0xFF])) == 255


def test_total_input_stays_unsigned():
    """A ~4.29e9 total input would be a different bug; keep it visible."""
    assert decode(21, (0xFFFFFF9C).to_bytes(4, "little")) == 4294967196


def test_signed_set_is_deliberately_small():
    assert _NS["SIGNED_ATTRS"] == frozenset({22})


def test_every_decode_site_uses_the_helper():
    """No bare int.from_bytes(...) left in the TLV parsers."""
    assert "results[attr] = int.from_bytes" not in _TEXT
    assert _TEXT.count("_decode_attr_int(attr, val_bytes)") == 4

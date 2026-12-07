"""The station's refusal frame must be recognised, and nothing else mistaken for it.

Measured 2026-12-03: a Guardian 6000 V2 holding a pair it did not get from this entry
answered every AUTH with ``03 80 01 01 01`` and dropped the link. That went unnoticed
because nothing in the integration looked for it.
"""
import pathlib
import sys

# Standalone-safe: CI runs every test file directly (`python tests/test_x.py`), where there is no
# pytest and therefore no conftest. Import it explicitly so the HA stubs and the repo root are
# installed in both modes - otherwise these tests pass under pytest and fail in the runner step.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import conftest  # noqa: E402,F401

import pytest

from custom_components.oupes_mega_ble.coordinator import is_refusal


@pytest.mark.parametrize("prefix", [0x01, 0x03])
def test_refusal_frames_are_detected(prefix):
    frame = bytes([prefix, 0x80, 0x01, 0x01, 0x01]) + bytes(15)
    assert is_refusal(frame) is True


@pytest.mark.parametrize(
    "frame",
    [
        bytes.fromhex("03 80 01 01 00") + bytes(15),  # accepted - not a refusal
        bytes.fromhex("01 80 01 01 00") + bytes(15),  # auth configured - not a refusal
        bytes.fromhex("01 00 0a 01 00") + bytes(15),  # telemetry
        bytes.fromhex("03 80 01 01"),                # too short to judge
        b"",
        bytes.fromhex("04 80 01 01 01") + bytes(15),  # wrong prefix family
        bytes.fromhex("03 80 01 02 01") + bytes(15),  # wrong tag
    ],
)
def test_other_frames_are_not_refusals(frame):
    assert is_refusal(frame) is False

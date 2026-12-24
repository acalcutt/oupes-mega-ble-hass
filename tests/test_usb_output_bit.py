"""The USB output bit is not the same on every product id.

Issue #51 (2026-12-23): the reporter's xLtGhT unit (S2 V2 / Mega 2 V2) never turned its USB
port on from Home Assistant. The switch wrote attr-1 bit 2 (0x04), which is the Mega layout;
confirmed on that exact product id through the station's own local cloud path
(oupes_local 0.8.3), the layout there is 1 = AC, 2 = car port, 8 = USB. Writing 0x04 toggles
nothing. The override is per product id - no other model changes bit.

switch.py imports Home Assistant, which the bare test runner does not have, so the wiring is
checked in the source the same way test_guardian_no_usb_switch.py does it.
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "custom_components" / "oupes_mega_ble"))

import protocol  # noqa: E402
from const import series_from_product_id  # noqa: E402

SWITCH = (ROOT / "custom_components" / "oupes_mega_ble" / "switch.py").read_text(encoding="utf-8")


def test_the_override_lists_only_xltght():
    assert protocol.USB_OUTPUT_BIT_BY_PRODUCT == {"xLtGhT": 0x08}


def test_xltght_is_catalogued_so_the_product_id_is_known():
    assert series_from_product_id("xLtGhT") == "other"


def test_the_resolver_applies_the_product_override_to_the_usb_switch():
    fn = SWITCH[SWITCH.index("def _resolve("):]
    fn = fn[:fn.index("async def async_setup_entry")]
    assert "USB_OUTPUT_BIT_BY_PRODUCT.get" in fn
    assert "replace(desc, bit=usb_bit)" in fn
    # and it is only the USB switch description that is touched
    assert 'if desc.key == "usb_output_switch":' in fn
    # setup hands the product id to the resolver
    setup = SWITCH[SWITCH.index("async def async_setup_entry"):]
    assert "_resolve(desc, series, coordinator.product_id)" in setup

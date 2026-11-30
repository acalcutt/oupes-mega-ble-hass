"""A station's nameplate comes from its product id before its firmware family.

Issue #2: a Mega 2 Pro (product id LtQmdj) filed under the WP/guardian family - correct for how
it speaks the protocol - was given the Guardian's 4608 Wh per unit and reported 4147 Wh of
stored energy on a 2048 Wh station. The family decides behaviour; the product id decides
capacity.
"""

import pathlib
import sys

_SRC = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble" / "protocol.py"
_TEXT = _SRC.read_text(encoding="utf-8")
_NS: dict = {}
# protocol.py imports only the standard library, so the whole module can be executed here.
exec(compile(_TEXT, "protocol.py", "exec"), _NS)
wh = _NS["wh_per_battery_unit"]


def test_mega_2_pro_uses_its_own_nameplate():
    assert wh("guardian", "LtQmdj") == 2048


def test_other_guardian_products_keep_the_family_value():
    assert wh("guardian", "95haDY") == 4608
    assert wh("guardian", None) == 4608


def test_the_ups_1200_uses_its_own_nameplate():
    """Vendor spec: 368.64 Wh, rounded to a whole number here."""
    assert wh("ups", "uAsyax") == 369


def test_unknown_family_stays_unknown():
    assert wh("mega", "O44A5o") is None
    # UPS 1800 shares the series but its capacity is not known yet
    assert wh("ups", "QWlryl") is None


def test_stored_energy_scales_by_the_station_s_not_the_family():
    """90 % of one 2048 Wh unit is 1843.2 Wh, not 4147.2."""
    stored = _NS["stored_energy_wh"]
    attrs = {3: 90}
    assert stored("guardian", attrs, None, "LtQmdj") == 1843.2
    assert stored("guardian", attrs, None, "95haDY") == 4147.2


def test_the_catalog_names_the_mega_2_pro():
    const = (pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble" / "const.py").read_text(encoding="utf-8")
    assert '"LtQmdj": ("Mega 2 Pro", "guardian")' in const


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("  PASS  " + name)
            except AssertionError as exc:
                failed += 1
                print("  FAIL  " + name + chr(10) + "        " + str(exc))
    print("some tests failed" if failed else "all tests passed")
    sys.exit(1 if failed else 0)

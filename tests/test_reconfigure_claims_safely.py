"""Re-pairing must own the station's Bluetooth link, and must survive failing.

The station serves one BLE client. With continuous connection enabled the coordinator holds that
slot, and its background task reconnects by itself ("reconnecting in 30s") - so a claim issued from
the reconfigure dialog competed with this integration for its own station. At the unit on
2026-11-30 the Bluetooth indicator went solid before the claim ran.

Unloading the entry stops the coordinator for good; the flow starts it again afterwards. That makes
the failure path important too: if the claim fails the flow returns to its form instead of saving,
so the entry has to be reloaded explicitly or Home Assistant stays blind until the next restart.
"""

import pathlib

_SRC = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble" / "config_flow.py"
_TEXT = _SRC.read_text(encoding="utf-8")


def _reconfigure_pairing() -> str:
    at = _TEXT.index("async def async_step_reconfigure_pairing")
    return _TEXT[at:_TEXT.index("async def async_step_reconfigure_save", at)]


def test_the_link_is_released_before_the_claim():
    body = _reconfigure_pairing()
    assert "config_entries.async_unload" in body
    assert body.index("async_unload") < body.index("async_pair_device(**kwargs)")


def test_the_coordinator_alone_is_not_enough():
    """Comment-level guard: shutting the coordinator down let it reconnect mid-claim."""
    body = _reconfigure_pairing()
    assert "reconnects on its own" in body


def test_a_failed_claim_reloads_the_entry():
    body = _reconfigure_pairing()
    assert "async_reload(entry.entry_id)" in body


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
    raise SystemExit(1 if failed else 0)

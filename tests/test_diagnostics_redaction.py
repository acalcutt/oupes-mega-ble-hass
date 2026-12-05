"""Diagnostics must not hand out the pairing pair.

A diagnostics download is what people attach to a GitHub issue, and the pairing
pair is the station's credential: the numeric user id (the key is md5 of it) and
the key itself, plus the openId that rides in the same AUTH frame. Anyone holding
the id and key can claim an unbound station in BLE range.

This runs the real function against a stand-in entry - it imports homeassistant,
which tests/conftest.py stubs - so it fails if a later edit leaks a value back in.
"""

import asyncio
import hashlib
import pathlib
import sys

_HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent))
# `diagnostics` imports the package, which imports homeassistant. Under pytest the conftest
# fixtures install lightweight stubs; standalone (CI runs every test file as a script) they
# are not loaded, so import conftest first. Both paths end up with the same stubs.
sys.path.insert(0, str(_HERE))
import conftest  # noqa: E402,F401  (installs the Home Assistant stubs)

from custom_components.oupes_mega_ble import diagnostics  # noqa: E402

UID = "24680"
KEY = hashlib.md5(UID.encode()).hexdigest()[:10]
OPEN_ID = "oZx8Yk3pQr7sT1uV5wX9yA2b"
ADDRESS = "C0:5D:89:3E:B3:72"


class Entry:
    """The slice of ConfigEntry that diagnostics touches."""

    def __init__(self, options, data=None):
        self.title = "OUPES Guardian"
        self.domain = "oupes_mega_ble"
        self.version = 1
        self.state = "loaded"
        self.entry_id = "abc123"
        self.options = options
        self.data = data or {
            "address": ADDRESS,
            "name": "OUPES Guardian",
            "device_key": KEY,
            "device_id": "",
            "product_id": "95haDY",
        }


def _export(options, data=None):
    entry = Entry(options, data)
    return asyncio.run(diagnostics.async_get_config_entry_diagnostics(None, entry))


def test_no_secret_value_survives():
    payload = _export({
        "user_id": 24680,
        "open_id": OPEN_ID,
        "device_key": KEY,
        "identity_source": "derived",
    })
    text = repr(payload)
    assert UID not in text
    assert KEY not in text
    assert OPEN_ID not in text
    assert diagnostics.REDACTED in text


def test_the_useful_clues_stay():
    payload = _export({
        "user_id": 24680,
        "device_key": KEY,
        "identity_source": "derived",
    })
    assert payload["pairing"]["identity_source"] == "derived"
    assert payload["pairing"]["user_id"] == diagnostics.REDACTED
    assert payload["pairing"]["device_key"] == diagnostics.REDACTED
    assert payload["entry"]["data"]["product_id"] == "95haDY"


def test_derivation_is_reported_without_the_values():
    payload = _export({"user_id": 24680, "device_key": KEY})
    assert payload["pairing"]["key_derives_from_user_id"] is True

    payload = _export({"user_id": 24680, "device_key": "ffffffffff"})
    assert payload["pairing"]["key_derives_from_user_id"] is False


def test_empty_values_stay_empty_rather_than_redacted():
    payload = _export({"user_id": 0, "open_id": "", "device_key": ""}, data={
        "address": ADDRESS, "name": "OUPES Mega", "device_key": "", "product_id": "TT",
    })
    assert payload["pairing"]["user_id"] == ""
    assert payload["pairing"]["device_key"] == ""
    assert payload["pairing"]["open_id"] == ""


def test_user_id_hint_shows_presence_without_the_value():
    """Support can tell "no user id" from "cannot find it"; only the last digit leaks."""
    payload = _export({"user_id": 24680, "device_key": KEY})
    assert payload["pairing"]["user_id"] == diagnostics.REDACTED
    assert payload["pairing"]["user_id_hint"] == "...0"
    assert UID not in repr(payload)

    empty = _export({"user_id": 0, "device_key": ""})
    assert empty["pairing"]["user_id_hint"] == ""


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"  PASS  {name}")
            except AssertionError as exc:
                failed += 1
                print("  FAIL  " + name + chr(10) + "        " + str(exc))
    print("some tests failed" if failed else "all tests passed")
    sys.exit(1 if failed else 0)


# ---------------------------------------------------------------------------
# The attribute map, added 2026-12-04 because three separate Mega symptoms all
# reduced to "which registers actually arrived" - and the old diagnostics could
# not answer that, costing a round trip and a 10-minute CSV.
# ---------------------------------------------------------------------------

class _Coordinator:
    data = {"attrs": {3: 88, 105: 1, 78: 53600},
            "ext_batteries": {1: {"charge": 100}, 2: {"charge": 97}}}
    seen_attrs = {3, 4, 78, 105, "charge"}
    polls_seen = 42


class _Hass:
    data = {"oupes_mega_ble": {"abc123": _Coordinator()}}


def test_attributes_are_included_and_carry_no_identity():
    payload = asyncio.run(
        diagnostics.async_get_config_entry_diagnostics(
            _Hass(), Entry({"user_id": 24680, "device_key": KEY})
        )
    )
    attrs = payload["attributes"]
    assert attrs["last_poll"] == {"3": 88, "78": 53600, "105": 1}
    # dpids and per-pack keys live in the same set on the coordinator; they must not be sorted
    # together (that raises on mixed str/int, measured live 2026-12-04).
    assert attrs["seen_in_this_session"] == {"dpids": [3, 4, 78, 105], "other_keys": ["charge"]}
    assert attrs["polls_seen"] == 42
    assert attrs["external_battery_slots"] == {"1": ["charge"], "2": ["charge"]}
    text = repr(payload)
    assert UID not in text and KEY not in text


def test_hardware_ids_keep_the_vendor_prefix_only():
    """A public issue gets the OUI, not the station's full address.

    Not a credential (claiming needs the user id/key pair), but a stable identifier that names the
    owner's radios; maintainers identify a case from product id + BLE name + attribute map.
    """
    payload = _export({"user_id": 24680, "device_key": KEY})
    entry_data = payload["entry"]["data"]
    assert entry_data["address"] == "C0:5D:89:xx:xx:xx"
    text = repr(payload)
    assert ADDRESS not in text
    assert "3E:B3:72" not in text
    assert diagnostics._mask_hardware("933ea02c9ec425e46906") == "933ea0**************"
    assert diagnostics._mask_hardware("") == ""


class _LinkCoordinator(_Coordinator):
    link_stats = {
        "connected": True, "connects": 1, "reconnects": 0, "keepalives": 7,
        "notifications": 34, "bytes_rx": 1972, "sequences_parsed": 12,
        "sequences_empty": 3, "values_applied": 88, "opcodes": {"cmd1": 20, "cmd2_resp": 14},
        "last_error": "", "last_notification_ago_s": None,
    }


class _LinkHass:
    data = {"oupes_mega_ble": {"abc123": _LinkCoordinator()}}


def test_connection_telemetry_is_reported():
    """"Connected but silent" and "dropping the link" must not look the same in a report.

    Measured need 2026-12-04: a diagnostics file showed 39 silent entities and could not say
    whether the station was silent, unparseable or disconnected.
    """
    payload = asyncio.run(
        diagnostics.async_get_config_entry_diagnostics(
            _LinkHass(), Entry({"user_id": 24680, "device_key": KEY})
        )
    )
    link = payload["connection"]
    assert link["connected"] is True
    assert link["notifications"] == 34
    assert link["opcodes"] == {"cmd1": 20, "cmd2_resp": 14}
    assert link["sequences_parsed"] == 12
    text = repr(payload)
    assert UID not in text and KEY not in text


class _ChurnCoordinator(_Coordinator):
    """A link that has re-established repeatedly: 9 connects, 8 disconnects."""
    link_stats = {
        "connected": True, "connects": 9, "reconnects": 0, "keepalives": 40,
        "disconnects": 8, "notifications": 900, "bytes_rx": 41000,
        "sequences_parsed": 300, "sequences_empty": 2, "values_applied": 2400,
        "opcodes": {"cmd1": 400}, "last_error": "", "last_notification_ago_s": None,
        "link_up_since": None, "link_uptime_s": None,
    }


class _ChurnHass:
    data = {"oupes_mega_ble": {"abc123": _ChurnCoordinator()}}


def test_reconnects_counts_every_reestablishment_not_only_errors():
    """"connects 40, reconnects 0" must not read as healthy after 39 drops.

    Measured 2026-12-04: reconnects was only incremented in the BLE error path, so a radio move, a
    proxy reboot or a dongle death left it at 0 while the link was actually churning. It is now
    derived from connects, and disconnects are counted explicitly.
    """
    payload = asyncio.run(
        diagnostics.async_get_config_entry_diagnostics(
            _ChurnHass(), Entry({"user_id": 24680, "device_key": KEY})
        )
    )
    link = payload["connection"]
    assert link["connects"] == 9
    assert link["reconnects"] == 8          # derived, not the stale 0 the coordinator held
    assert link["disconnects"] == 8


def test_silent_station_is_named_in_one_field():
    """connects > 0 with 0 notifications is the "link up, station mute" case from issue #16."""
    class _Silent(_Coordinator):
        link_stats = {
            "connected": False, "connects": 2, "reconnects": 0, "keepalives": 2,
            "disconnects": 1, "notifications": 0, "bytes_rx": 0, "sequences_parsed": 0,
            "sequences_empty": 0, "values_applied": 0, "opcodes": {}, "last_error": "",
            "last_notification_ago_s": None, "link_up_since": None, "link_uptime_s": None,
        }

    class _SilentHass:
        data = {"oupes_mega_ble": {"abc123": _Silent()}}

    payload = asyncio.run(
        diagnostics.async_get_config_entry_diagnostics(
            _SilentHass(), Entry({"user_id": 24680, "device_key": KEY})
        )
    )
    link = payload["connection"]
    assert link["station_silent"] is True
    assert link["bytes_rx"] == 0

    # and a healthy link must not raise the flag
    healthy = asyncio.run(
        diagnostics.async_get_config_entry_diagnostics(
            _LinkHass(), Entry({"user_id": 24680, "device_key": KEY})
        )
    )
    assert healthy["connection"]["station_silent"] is False


def test_exchange_records_labels_and_sizes_but_no_payloads():
    """The exchange log must never carry TX bytes: the init frames hold the user id and key."""
    class _Exch(_Coordinator):
        link_stats = {
            "connected": True, "connects": 2, "reconnects": 1, "keepalives": 5,
            "disconnects": 1, "notifications": 6, "bytes_rx": 120, "sequences_parsed": 1,
            "sequences_empty": 0, "values_applied": 20, "opcodes": {"cmd1": 6},
            "last_error": "", "last_notification_ago_s": 0.5, "link_up_since": None,
            "link_uptime_s": 12.0, "last_disconnect_after_s": 30.0,
            "recent_rx": [{"i": 0, "len": 20, "hex": "01" * 20}],
            "exchange": [
                {"t": 0.1, "dir": "tx", "label": "init#1", "len": 20},
                {"t": 0.3, "dir": "rx", "label": "cmd1", "len": 20},
                {"t": 10.2, "dir": "tx", "label": "keepalive", "len": 3},
            ],
            "exchange_origin": "connect #2",
        }

    class _ExchHass:
        data = {"oupes_mega_ble": {"abc123": _Exch()}}

    payload = asyncio.run(
        diagnostics.async_get_config_entry_diagnostics(
            _ExchHass(), Entry({"user_id": 24680, "device_key": KEY})
        )
    )
    ex = payload["connection"]["exchange"]
    assert [e["label"] for e in ex] == ["init#1", "cmd1", "keepalive"]
    assert all(set(e) == {"t", "dir", "label", "len"} for e in ex), "no payload keys allowed"
    text = repr(payload)
    assert UID not in text and KEY not in text

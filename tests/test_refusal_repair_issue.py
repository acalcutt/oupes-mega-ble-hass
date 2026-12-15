"""The refusal must reach the user as a repair issue, not as 62 unavailable entities.

No Home Assistant test harness here (the dev box has no `homeassistant` package), so the
issue registry is stubbed and the coordinator is built with `object.__new__`. What is
verified is the call we make: the right domain, entry-scoped issue id, translation key
with the station name, non-fixable, ERROR severity - and that a successful poll deletes it.
"""
import pathlib
import sys

# Standalone-safe: CI runs every test file directly (`python tests/test_x.py`), where there is no
# pytest and therefore no conftest. Import it explicitly so the HA stubs and the repo root are
# installed in both modes - otherwise these tests pass under pytest and fail in the runner step.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import conftest  # noqa: E402,F401

from custom_components.oupes_mega_ble import coordinator as C


def _bare_coordinator(entry_id="abc123", name="OUPES Guardian"):
    coord = object.__new__(C.OUPESMegaCoordinator)
    coord.hass = "hass-sentinel"
    coord.entry_id = entry_id
    coord.device_name = name
    coord.address = "C0:5D:89:3E:B3:72"
    coord.refusal_seen = False
    coord._refusal_issue = f"station_refuses_key_{entry_id}" if entry_id else None
    coord._refusal_issue_active = False
    return coord


def test_refusal_raises_a_non_fixable_error_issue(monkeypatch):
    captured = {}
    monkeypatch.setattr(C.ir, "async_create_issue",
                        lambda hass, domain, issue_id, **kw: captured.update(
                            hass=hass, domain=domain, issue_id=issue_id, **kw))

    coord = _bare_coordinator()
    coord._raise_refusal_issue()

    assert captured["hass"] == "hass-sentinel"
    assert captured["domain"] == C.DOMAIN
    assert captured["issue_id"] == "station_refuses_key_abc123"
    assert captured["translation_key"] == "station_refuses_key"
    assert captured["translation_placeholders"] == {"name": "OUPES Guardian"}
    assert captured["is_fixable"] is False
    assert captured["severity"] == C.ir.IssueSeverity.ERROR
    assert captured["data"] == {"entry_id": "abc123"}


def test_successful_poll_deletes_the_issue(monkeypatch):
    deleted = {}
    monkeypatch.setattr(C.ir, "async_delete_issue",
                        lambda hass, domain, issue_id: deleted.update(
                            domain=domain, issue_id=issue_id))
    coord = _bare_coordinator()
    coord._refusal_issue_active = True   # it was showing; only then is there something to delete
    coord._clear_refusal_issue()
    assert deleted == {"domain": C.DOMAIN, "issue_id": "station_refuses_key_abc123"}


def test_no_entry_id_means_no_issue():
    coord = _bare_coordinator(entry_id="")
    coord._raise_refusal_issue()   # must not raise or register anything


def test_note_refusal_sets_the_flag_only_for_the_refusal_frame():
    coord = _bare_coordinator()
    coord.note_refusal(bytes.fromhex("03 80 01 01 01") + bytes(15))
    assert coord.refusal_seen is True

    coord = _bare_coordinator()
    coord.note_refusal(bytes.fromhex("03 80 01 01 00") + bytes(15))
    assert coord.refusal_seen is False


def test_ownership_starts_unknown_and_flips_on_the_stations_answer():
    coord = _bare_coordinator()
    coord.station_ownership = "unknown"

    coord.note_refusal(bytes.fromhex("03 80 01 01 01") + bytes(15))
    assert coord.station_ownership == "vendor_app_or_other"

    # an accepted answer is what a successful poll parses, so that is what flips it back
    coord.station_ownership = "home_assistant"
    coord.note_refusal(bytes.fromhex("03 80 01 01 00") + bytes(15))
    assert coord.station_ownership == "home_assistant"


def test_the_issue_is_raised_once_and_cleared_on_recovery(monkeypatch):
    """Continuous mode asks every keepalive tick, so the raise has to be idempotent and the
    clear has to drop the flag - otherwise the issue either floods the registry or never goes
    away (issue #48: 36 refusal frames, continuous mode, no issue at all in the file)."""
    created, deleted = [], []
    monkeypatch.setattr(C.ir, "async_create_issue",
                        lambda hass, domain, issue_id, **kw: created.append(issue_id))
    monkeypatch.setattr(C.ir, "async_delete_issue",
                        lambda hass, domain, issue_id: deleted.append(issue_id))

    coord = _bare_coordinator()
    coord._raise_refusal_issue()
    coord._raise_refusal_issue()
    coord._raise_refusal_issue()
    assert created == ["station_refuses_key_abc123"], "one issue, not one per tick"

    coord._clear_refusal_issue()
    assert deleted == ["station_refuses_key_abc123"]
    coord._clear_refusal_issue()
    assert len(deleted) == 1, "clearing twice must not churn the registry"

    # and it can be raised again after recovery
    coord._raise_refusal_issue()
    assert len(created) == 2

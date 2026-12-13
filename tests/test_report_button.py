"""The report button composes a GitHub issue and posts nothing.

Two invariants, both easy to break by accident:
  * the text handed to GitHub must never contain the station's BLE credentials (user id, device key,
    openId) - it is public the moment the user clicks;
  * the integration must not phone home on its own - the press only creates a local persistent
    notification carrying the URL.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(
    0, str(pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble")
)

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
SRC = (ROOT / "button.py").read_text(encoding="utf-8")


def test_no_credential_field_is_ever_rendered():
    for forbidden in ('CONF_USER_ID', 'CONF_DEVICE_KEY', 'CONF_OPEN_ID'):
        assert forbidden not in SRC, forbidden
    # the body is plain text built from data/options that are not those three
    assert "CONF_PRODUCT_ID" in SRC and "CONF_ADDRESS" in SRC


def test_the_station_address_is_shortened():
    assert "_mac_hint(" in SRC
    assert 'return "xx:xx:xx:xx:" + ":".join(parts[-2:])' in SRC


def test_pressing_only_notifies_locally():
    assert "persistent_notification" in SRC
    body = SRC[SRC.index("async def async_press"):]
    for forbidden in ("requests.", "aiohttp", "urlopen", "ClientSession", "httpx"):
        assert forbidden not in body, forbidden
    # the only URL is the GitHub new-issue form the user has to click themselves
    assert "issues/new" in SRC


def test_button_platform_is_registered():
    init = (ROOT / "__init__.py").read_text(encoding="utf-8")
    assert "Platform.BUTTON" in init


def test_diagnostics_lists_the_silent_entities():
    diag = (ROOT / "diagnostics.py").read_text(encoding="utf-8")
    assert "entities_not_reporting" in diag
    assert "async_entries_for_config_entry" in diag


def test_the_body_asks_for_a_vendor_app_screen_and_the_diagnostics_file():
    """New device families get mapped from the vendor app's own screen; the ask must be in
    the template so nobody has to request it mid-thread, and it must say it is read-only."""
    assert "vendor app's device page" in SRC
    assert "read-only" in SRC
    assert "### What to attach" in SRC, "the asks must be near the top, not below the dumps"
    assert "Download diagnostics" in SRC, "the menu fallback must be offered next to the file path"


def test_the_body_carries_the_physical_checks():
    """Issue #48 arrived without them: a station that is silent because the phone holds the
    Bluetooth link, it is asleep, or it belongs to another account looks exactly like a
    decoder bug (owner, 2026-12-13). The report must ask before we ask in the thread."""
    assert "### Quick checks" in SRC
    assert "one Bluetooth client at a time" in SRC
    assert "Press the IoT button once" in SRC
    assert "on the account you signed in" in SRC


def test_state_snapshot_never_renders_attributes():
    """The snapshot is ids/states only: attributes can carry anything a platform stored,
    and the issue body is public the moment the user clicks."""
    assert "_state_snapshot(" in SRC
    snap = SRC[SRC.index("def _state_snapshot"):SRC.index("async def async_setup_entry")]
    assert "state.attributes" not in snap
    assert "state.state" in snap


def test_pressing_the_button_also_raises_a_repair_issue():
    """The report path must be findable without hunting through a 30-row controls list:
    pressing the button pops a banner on the integration page (Settings -> Repairs).
    Guarded here so the banner cannot be dropped by accident."""
    assert "ir.async_create_issue(" in SRC
    assert 'f"report_problem_{self._entry.entry_id}"' in SRC
    assert 'translation_key="report_problem"' in SRC
    strings = (ROOT / "strings.json")
    import json

    data = json.loads(strings.read_text(encoding="utf-8"))
    assert "report_problem" in data["issues"], "strings.json must carry the issue translation"
    en = json.loads((ROOT / "translations" / "en.json").read_text(encoding="utf-8"))
    assert "report_problem" in en["issues"], "en.json must carry the issue translation"


def test_repeat_reports_are_pointed_at_existing_issues():
    """A user who already created an issue must be steered to comment on it, not to
    mint a duplicate (owner, 2026-12-05). Every report path carries the search."""
    assert "_search_url" in SRC
    assert "### Before you submit" in SRC, "body must lead with the duplicate check"
    assert "Already reported this station?" in SRC
    from custom_components.oupes_mega_ble import button as B

    url = B._search_url("aa:bb:cc:dd:11:22")
    assert url.startswith("https://github.com/acalcutt/oupes-mega-ble-hass/issues?q=")
    assert "is%3Aissue" in url and "11%3A22" in url


def test_report_url_is_bounded():
    """GitHub rejects "new issue" URLs over ~8 KB with "Your request URL is too long"
    (measured 2026-12-05 on a 73-entity station). The snapshot must be trimmed to a
    budget, and the trim loop must measure the body it actually ships - the omission
    note counts too, or it pushes the URL back over the limit."""
    assert "URL_BUDGET" in SRC
    assert "def _fits(" in SRC, "the trim loop must measure the final body, omission note included"
    assert "while kept and not _fits(kept):" in SRC


def test_report_url_also_reachable_as_plain_text():
    """A markdown link is the only path through the notification toast; if the frontend
    eats it (owner reported clicking doing nothing, 2026-12-05), the raw URL must still
    be copy-pasteable from the notification and from the repair issue."""
    assert "copy-paste if the above does not open: {url}" in SRC
    # The notification tells the user nothing about the physical checks on its own; the
    # issue body carries them, so the notification has to point at them (2026-12-13).
    assert "quick checks worth doing first" in SRC
    # The notification message is plain Python string concatenation: a fragment that
    # mentions {url} without the f-prefix ships the literal placeholder (this is the
    # bug that made "clicking does nothing" true for every user, 2026-12-05).
    assert 'f"Nothing has been sent anywhere' in SRC
    assert 'f"Plain link, copy-paste if the above does not open: {url}"' in SRC
    import json

    en = json.loads((ROOT / "translations" / "en.json").read_text(encoding="utf-8"))
    assert "Plain link, copy-paste" in en["issues"]["report_problem"]["description"]


def test_an_uncatalogued_model_says_so_in_the_body():
    """A product id we have never seen is normal, not a fault - and the report has to say
    that, or the thread starts by asking which model it is (owner, 2026-12-10)."""
    assert 'if series == "unknown":' in SRC
    assert "### This model is not in our records yet" in SRC
    assert "not in the integration's " in SRC  # "model catalog" split across the literal
    assert "safe default, not a fault" in SRC


def test_the_button_writes_a_redacted_diagnostics_file():
    """One press, one file: the same redacted payload the UI menu produces, so a report
    costs a single step. It must reuse the diagnostics module rather than re-deriving the
    payload - the redaction rules live there."""
    assert "from .diagnostics import async_get_config_entry_diagnostics" in SRC
    assert "oupes_diagnostics_" in SRC
    assert "json.dumps(payload" in SRC
    # never leave the user guessing where it went, and never fail the report over it
    assert "diag_path" in SRC and "diag_error" in SRC
    assert "could not write one here" in SRC


def test_the_file_write_cannot_break_a_report():
    """A read-only config dir must still produce the GitHub link and the notification."""
    press = SRC[SRC.index("async def async_press"):]
    block = press[press.index("diag_path: Path | None = None"):]
    assert "try:" in block and "except Exception as exc" in block

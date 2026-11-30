"""The repair that asks people to verify the code they saved.

Two failure modes it exists for: an entry installed before the setup step existed
(nobody was ever asked), and a person who wrote the number down wrong - an email
address in the field, or a typo in a five-digit number they will only need months
later. A repair that clears itself on any input would be theatre, so the mismatch
branch is the part worth pinning.

The flow class needs Home Assistant's RepairsFlow; the suite stubs HA, so the
decision logic is checked in source and the strings are checked as data.
"""

import json
import pathlib

_ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
_REPAIRS = (_ROOT / "repairs.py").read_text(encoding="utf-8")
_INIT = (_ROOT / "__init__.py").read_text(encoding="utf-8")
_STRINGS = json.loads((_ROOT / "strings.json").read_text(encoding="utf-8"))


def test_issue_is_raised_from_setup_and_cleared_when_saved():
    assert "_async_sync_code_repair(hass, entry, user_id)" in _INIT
    helper = _INIT[_INIT.index("def _async_sync_code_repair"):]
    assert "async_create_issue" in helper
    assert "async_delete_issue" in helper
    # only WP stations carry a user id; everything else must stay silent
    assert "if user_id and not entry.options.get(CONF_CODE_SAVED)" in helper
    assert "is_fixable=True" in helper


def test_the_form_shows_the_code_but_the_issue_data_never_does():
    """Issue data lands in .storage/repairs and can surface in diagnostics.

    The *data* must stay free of the number; the fix flow's description shows it on purpose, because
    a repair that asks for a code the user was never given is a dead end (it is fixable, so it
    cannot be dismissed either).
    """
    desc = _STRINGS["issues"]["save_pairing_code"]["fix_flow"]["step"]["init"]["description"]
    assert "{code}" in desc
    assert "{user_id}" not in desc
    assert '"code": code' in _REPAIRS
    # the issue itself is created with entry_id only
    init_src = open("custom_components/oupes_mega_ble/__init__.py", encoding="utf-8").read()
    at = init_src.index("translation_key=\"save_pairing_code\"")
    assert "data={\"entry_id\": entry.entry_id}" in init_src[at:at + 300]


def test_mismatch_keeps_the_issue_open():
    at = _REPAIRS.index("typed = str(user_input.get")
    body = _REPAIRS[at:_REPAIRS.index("return self.async_show_form", at)]
    assert 'errors["code"] = "code_mismatch"' in body
    # the success path is inside the else, never before the comparison
    assert body.index("code_mismatch") < body.index("CONF_CODE_SAVED: True")


def test_match_sets_the_flag_and_clears_the_issue():
    at = _REPAIRS.index("CONF_CODE_SAVED: True")
    tail = _REPAIRS[at:at + 400]
    assert "async_update_entry" in _REPAIRS[max(0, at - 400):at]
    assert "async_delete_issue" in tail
    assert "code_mismatch" not in tail


def test_fix_flow_is_registered_for_this_issue_only():
    at = _REPAIRS.index("async def async_create_fix_flow")
    body = _REPAIRS[at:]
    assert 'issue_id.startswith("save_code_")' in body
    assert "raise ValueError" in body


def test_translations_cover_the_fix_flow():
    issue = _STRINGS["issues"]["save_pairing_code"]
    assert "fix_flow" in issue
    step = issue["fix_flow"]["step"]["init"]
    assert "code" in step["data"]
    # hassfest: repair-flow error strings belong on fix_flow, not on the step
    assert "error" not in step
    assert "code_mismatch" in issue["fix_flow"]["error"]

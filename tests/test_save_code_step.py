"""The pairing-code step: shown once, on WP stations only, and it cannot be skipped.

Why this test exists: the five-digit code is the whole recovery credential for a
WP station (the device key is md5(code)[:10], and a factory-reset station accepts
nothing the vendor app did not write). Setup asking people to write it down is the
cheap insurance; a flow that quietly never reaches the step, or that lets someone
click past it, is the same as not having it.

The suite runs without Home Assistant (tests/conftest.py stubs it), so this checks
the flow's shape in source - the same approach as test_account_number_field.py -
and the translation keys it depends on.
"""

import json
import pathlib

_ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
_FLOW = (_ROOT / "config_flow.py").read_text(encoding="utf-8")
_STRINGS = json.loads((_ROOT / "strings.json").read_text(encoding="utf-8"))


def test_step_exists():
    assert "async def async_step_save_code" in _FLOW


def test_entry_is_only_created_through_the_helper():
    """One creation point, so the step cannot be bypassed by a later edit."""
    assert "_create_entry()" in _FLOW
    # the entry data dict must live in the helper, not inline in connection_settings
    body = _FLOW[_FLOW.index("def _create_entry"):]
    body = body[:body.index("async def async_step_save_code")]
    assert "async_create_entry" in body
    assert "CONF_DEVICE_KEY: self._pairing_key" not in body  # it is stashed, not rebuilt


def test_step_is_gated_on_a_user_id():
    """Mega (TT) stations have no user id and must never see this dialog."""
    at = _FLOW.index("self._pending_options = options")
    tail = _FLOW[at:at + 400]
    assert "if self._identity_user_id" in tail
    assert "async_step_save_code()" in tail
    assert "_create_entry()" in tail


def test_unticked_box_returns_a_validation_error():
    at = _FLOW.index("async def async_step_save_code")
    body = _FLOW[at:_FLOW.index("# -- Reconfigure", at)]
    assert "must_confirm" in body
    # the number is shown, never asked for: a typed copy proves nothing
    assert '"code": code' in body
    assert "CONF_CODE_SAVED" in body


def test_translations_cover_the_step():
    step = _STRINGS["config"]["step"]["save_code"]
    assert "{code}" in step["description"]
    assert "{name}" in step["description"]
    assert "code_saved" in step["data"]
    assert "must_confirm" in _STRINGS["config"]["error"]


def test_flag_is_a_real_const():
    const = (_ROOT / "const.py").read_text(encoding="utf-8")
    assert 'CONF_CODE_SAVED = "code_saved"' in const
    assert "CONF_CODE_SAVED" in _FLOW


def test_the_dialog_says_what_the_code_cannot_do():
    """The fatal case: a reset or an app removal wipes the pairing the code restores.

    Without this line the dialog reads like a backup that always works, and the one
    action that destroys it - resetting the station - is exactly what people do when
    pairing misbehaves.
    """
    desc = _STRINGS["config"]["step"]["save_code"]["description"]
    assert "factory-reset" in desc
    assert "remove it from the Cleanergy app" in desc
    assert "cannot re-pair" in desc


def test_the_repair_repeats_the_warning():
    # hassfest: the text lives on the fix_flow step (an issue cannot carry both
    # `description` and `fix_flow`)
    desc = _STRINGS["issues"]["save_pairing_code"]["fix_flow"]["step"]["init"]["description"]
    assert "factory-reset" in desc
    assert "cannot re-pair" in desc

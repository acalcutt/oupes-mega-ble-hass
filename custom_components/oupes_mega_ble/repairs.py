"""Repairs flow for the OUPES Mega integration.

One issue only: the five-digit pairing code. On a WP station the device key is
md5(code)[:10] and the station refuses any pair the vendor app did not write, so
that number is what re-adds the station after a rebuild - and what a factory
reset turns into a trip to the vendor's app. Setup asks for it once; this flow is
for entries that predate that step, and for anyone who wants to check they wrote
it down correctly.
"""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import data_entry_flow
from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .const import CONF_CODE_SAVED, CONF_USER_ID, DOMAIN


class SavePairingCodeRepairFlow(RepairsFlow):
    """Ask for the digits the person saved, and check them without echoing them."""

    def __init__(self, entry_id: str) -> None:
        self._entry_id = entry_id

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> data_entry_flow.FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            entry = self.hass.config_entries.async_get_entry(self._entry_id)
            if entry is None:
                return self.async_abort(reason="entry_gone")
            try:
                expected = int(entry.options.get(CONF_USER_ID) or 0)
            except (TypeError, ValueError):
                expected = 0
            if not expected:
                return self.async_abort(reason="no_user_id")
            typed = str(user_input.get("code", "")).strip()
            if not typed.isdigit() or int(typed) != expected:
                # A mismatch is the whole point of the check: they wrote it down
                # wrong, or copied their email address into the field.
                errors["code"] = "code_mismatch"
            else:
                self.hass.config_entries.async_update_entry(
                    entry, options={**entry.options, CONF_CODE_SAVED: True}
                )
                ir.async_delete_issue(self.hass, DOMAIN, f"save_code_{self._entry_id}")
                return self.async_create_entry(title="", data={})

        # Show the code in the form. Asking someone to type a number they were never given is
        # how this repair became a dead end: it is fixable, so it cannot be dismissed either.
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        code = ""
        if entry is not None:
            code = str(entry.options.get(CONF_USER_ID) or "")
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({vol.Required("code"): str}),
            errors=errors,
            description_placeholders={
                "entry": self._entry_id,
                "code": code or "unknown",
            },
        )


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, str] | None,
) -> RepairsFlow:
    """Build the flow for a save-code issue. Any other issue is not ours."""
    data = data or {}
    entry_id = data.get("entry_id")
    if not issue_id.startswith("save_code_") or not entry_id:
        raise ValueError(f"unknown OUPES repair issue: {issue_id}")
    return SavePairingCodeRepairFlow(entry_id)

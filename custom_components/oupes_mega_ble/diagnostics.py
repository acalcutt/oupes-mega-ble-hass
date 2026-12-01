"""Diagnostics support for the OUPES Mega integration.

The two values that must never leave this function are the pairing pair: the
numeric user id (the device key is md5 of it) and the key itself, plus the openId
that travels in the same AUTH frame. All three are the station's credentials in
the BLE sense - anyone holding the id and key can claim an unbound station in
range - and diagnostics files are what people attach to GitHub issues.

`identity_source` stays visible on purpose: "derived" versus "cloud" is the single
most useful clue when a station is missing from a vendor account.
"""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_ADDRESS,
    CONF_DEVICE_KEY,
    CONF_DEVICE_ID,
    CONF_IDENTITY_SOURCE,
    CONF_NAME,
    CONF_OPEN_ID,
    CONF_PRODUCT_ID,
    CONF_USER_ID,
)

REDACTED = "**redacted**"
_SECRET_KEYS = (CONF_USER_ID, CONF_OPEN_ID, CONF_DEVICE_KEY)


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict:
    """Return diagnostics for a config entry, with the pairing pair removed."""
    options = {k: (REDACTED if k in _SECRET_KEYS else v) for k, v in entry.options.items()}
    data = {k: (REDACTED if k in _SECRET_KEYS else v) for k, v in entry.data.items()}

    # Invert md5(user id)[:10] check, so a report can still show whether the
    # stored key really derives from the stored id without revealing either.
    raw_uid = str(entry.options.get(CONF_USER_ID) or "").strip()
    raw_key = str(entry.options.get(CONF_DEVICE_KEY) or entry.data.get(CONF_DEVICE_KEY) or "").strip()
    pair_derives = False
    if raw_uid.isdigit() and raw_key:
        import hashlib

        pair_derives = hashlib.md5(raw_uid.encode()).hexdigest()[:10] == raw_key

    # Which entities are silent right now. Half of all reports are "X is unknown", and the
    # answer is usually visible from this list without a second round trip. Ids only - no values,
    # nothing that identifies the owner.
    registry = er.async_get(hass)
    silent = sorted(
        f"{entity.entity_id}={(hass.states.get(entity.entity_id).state if hass.states.get(entity.entity_id) else 'missing')}"
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
        if hass.states.get(entity.entity_id) is None
        or hass.states.get(entity.entity_id).state in ("unknown", "unavailable")
    )

    return {
        "entry": {
            "title": entry.title,
            "domain": entry.domain,
            "version": entry.version,
            "state": str(entry.state),
            "data": {
                CONF_ADDRESS: data.get(CONF_ADDRESS),
                CONF_NAME: data.get(CONF_NAME),
                CONF_PRODUCT_ID: data.get(CONF_PRODUCT_ID),
                CONF_DEVICE_ID: data.get(CONF_DEVICE_ID),
            },
        },
        "options": {
            k: v
            for k, v in options.items()
            if k in (CONF_IDENTITY_SOURCE, "continuous_connection", "poll_interval",
                     "live_push_interval", "stale_timeout", "runtime_max")
        },
        "entities_not_reporting": {
            "count": len(silent),
            "entities": silent[:40],
        },
        "pairing": {
            "identity_source": entry.options.get(CONF_IDENTITY_SOURCE),
            "user_id": REDACTED if raw_uid else "",
            # A support thread needs to tell "he has no user id" from "he cannot find it";
            # one trailing digit does that without putting the credential in a public issue.
            "user_id_hint": ("..." + raw_uid[-1]) if raw_uid.isdigit() else "",
            "device_key": REDACTED if raw_key else "",
            "open_id": REDACTED if str(entry.options.get(CONF_OPEN_ID) or "").strip() else "",
            "code_saved": bool(entry.options.get("code_saved")),
            "key_derives_from_user_id": pair_derives,
        },
    }

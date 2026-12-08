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
    DOMAIN,
    CONF_ADDRESS,
    CONF_CLAIM_ON_CONNECT,
    CONF_DEVICE_KEY,
    CONF_DEVICE_ID,
    CONF_FORCE_IDENTITY,
    CONF_IDENTITY_SOURCE,
    CONF_NAME,
    CONF_OPEN_ID,
    CONF_POKE_KEEPALIVE,
    CONF_QUERY_TELEMETRY,
    CONF_TOKEN_AUTH,
    CONF_PRODUCT_ID,
    CONF_TRANSPORT,
    CONF_USER_ID,
    TRANSPORT_BLE,
)

REDACTED = "**redacted**"


def _summary(
    entry, data: dict, stats: dict, lan: dict, silent: int, live: dict
) -> dict:
    """One readable verdict, derived from the sections below rather than duplicating them.

    Deliberately opinionated: the point is that a maintainer (or the reporter) can tell a healthy
    file from a broken one in one glance, without knowing which counters matter.
    """
    version = ""
    try:
        from homeassistant.loader import async_get_integration  # noqa: F401  (API shape only)

        version = str(entry.version or "")
    except Exception:  # noqa: BLE001 - version is nice-to-have, never fatal
        version = str(entry.version or "")

    attrs = live.get("attrs") or {}
    applied = int(stats.get("values_applied") or 0)
    notifications = int(stats.get("notifications") or 0)
    lan_on = bool(lan.get("enabled"))
    lan_up = bool(lan.get("connected"))

    if applied > 0:
        verdict = "values are landing"
    elif notifications > 0:
        verdict = "the station is answering but nothing parsed"
    elif int(stats.get("connects") or 0) > 0:
        verdict = "connected, station silent"
    else:
        verdict = "no connection recorded yet"

    if lan_on and not lan_up:
        verdict += "; LAN session is not reaching the station"

    return {
        "verdict": verdict,
        "version": version,
        "transport": data.get(CONF_TRANSPORT) or TRANSPORT_BLE,
        "connected": bool(stats.get("connected")),
        "values_applied": applied,
        "notifications": notifications,
        "attributes_now": len(attrs),
        "lan_session": {
            "enabled": lan_on,
            "connected": lan_up,
            "connects": lan.get("connects"),
            "disconnects": lan.get("disconnects"),
            "messages": lan.get("messages"),
            "attributes": lan.get("attributes"),
            "last_close": lan.get("last_close") or "",
        },
        "entities_not_reporting": silent,
    }


def _mask_hardware(value: object) -> str:
    """Keep the vendor part of a hardware id, mask the rest.

    The station address (and the device_id derived from it) is not a credential - claiming needs
    the user id/key pair, which is redacted separately - but it is a stable identifier that names
    the owner's radios in a public issue. Maintainers do not need the full value: product id, BLE
    name and the attribute map are what identify a case. So keep the OUI and mask the tail.
    """
    text = str(value or "").strip()
    if not text:
        return ""
    if ":" in text:  # MAC / Bluetooth address: C0:5D:89:xx:xx:xx
        parts = text.split(":")
        if len(parts) >= 6:
            return ":".join(parts[:3] + ["xx"] * (len(parts) - 3))
        return text[:4] + "xx" * max(0, len(parts) - 1)
    if len(text) > 6:  # bare hex device id: 933ea0********
        return text[:6] + "*" * (len(text) - 6)
    return text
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
    coordinator = None
    data_bag = getattr(hass, "data", None)
    if isinstance(data_bag, dict):
        coordinator = (data_bag.get(DOMAIN) or {}).get(entry.entry_id)
    live = getattr(coordinator, "data", None) or {}
    attrs = live.get("attrs") or {}
    ext = live.get("ext_batteries") or {}
    # seen_attrs mixes dpids (ints) and per-pack keys (strings) - sorting the mixture raises
    # "not supported between instances of 'str' and 'int'", measured on the live box 2026-12-04.
    since = getattr(coordinator, "seen_attrs", set()) or set()
    seen_dpids = sorted(k for k in since if isinstance(k, int))
    seen_other = sorted(k for k in since if isinstance(k, str))
    polls_seen = getattr(coordinator, "polls_seen", 0)

    # Link telemetry: the questions a maintainer otherwise has to ask for. "Connected but silent",
    # "arriving and not parseable" and "dropping the link" all look identical from the entity list.
    stats = dict(getattr(coordinator, "link_stats", None) or {})
    last_rx = getattr(coordinator, "_last_notification", None)
    # reconnects is derived, not counted by hand: every re-establishment after the first one is a
    # reconnect, whether it followed an error or a clean disconnect. Counting it only in the
    # exception path made "connects 40, reconnects 0" read as healthy after 39 drops (2026-12-04).
    # A station that connects and sends nothing is the failure mode that looks healthy
    # everywhere else: entities Unknown, no error, link up. Name it.
    if stats:
        stats["station_silent"] = bool(
            int(stats.get("connects") or 0) > 0 and int(stats.get("notifications") or 0) == 0
        )
    if stats.get("connects") is not None:
        stats["reconnects"] = max(0, int(stats.get("connects") or 0) - 1)
    up_since = getattr(coordinator, "link_stats", {}).get("link_up_since") if coordinator else None
    if up_since is not None:
        import time as _time

        stats["link_uptime_s"] = round(_time.monotonic() - up_since, 1)
    if last_rx is not None:
        import time as _time

        stats["last_notification_ago_s"] = round(_time.monotonic() - last_rx, 1)

    registry = er.async_get(hass)
    silent = sorted(
        f"{entity.entity_id}={(hass.states.get(entity.entity_id).state if hass.states.get(entity.entity_id) else 'missing')}"
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id)
        if hass.states.get(entity.entity_id) is None
        or hass.states.get(entity.entity_id).state in ("unknown", "unavailable")
    )

    lan = dict(getattr(coordinator, "lan_session_stats", {}) or {})
    summary = _summary(entry, data, stats, lan, len(silent), live)

    return {
        # Plain-language verdict first (2026-12-06): a report decides between "the station answers
        # us" and "only the vendor app gets those values", and that judgement used to require
        # reading four sections in the right order. Everything below is unchanged.
        "summary": summary,
        "entry": {
            "title": entry.title,
            "domain": entry.domain,
            "version": entry.version,
            "state": str(entry.state),
            "data": {
                CONF_ADDRESS: _mask_hardware(data.get(CONF_ADDRESS)),
                CONF_NAME: data.get(CONF_NAME),
                CONF_PRODUCT_ID: data.get(CONF_PRODUCT_ID),
                CONF_DEVICE_ID: _mask_hardware(data.get(CONF_DEVICE_ID)),
                # Which channel this entry reads (2026-12-05): the two transports fail in
                # unrelated ways, so a report that omits this cannot be triaged.
                CONF_TRANSPORT: data.get(CONF_TRANSPORT) or TRANSPORT_BLE,
            },
        },
        "options": {
            k: v
            for k, v in options.items()
            if k in (CONF_IDENTITY_SOURCE, "continuous_connection", "poll_interval",
                     "live_push_interval", "stale_timeout", "runtime_max",
                     CONF_CLAIM_ON_CONNECT, CONF_FORCE_IDENTITY, CONF_POKE_KEEPALIVE,
                     CONF_TOKEN_AUTH, CONF_QUERY_TELEMETRY)
        },
        "entities_not_reporting": {
            "count": len(silent),
            "entities": silent[:40],
        },
        # The attribute map itself. Without it a report can only say "X is unknown", and every
        # diagnosis costs another round trip: the maintainer needs to know which dpids this
        # firmware actually sends and what they carry. Measured 2026-12-04 on a Mega 1 / Mega 2
        # report where three symptoms (wrong charge mode, missing input/output watts, missing
        # external batteries) all reduced to "which registers arrived".
        #
        # dpids and numbers only - no identity, no key, nothing that names the owner.
        "attributes": {
            # sorted(attrs.items()) is unsafe: the map mixes int dpids and str keys.
            "last_poll": (
                {str(k): v for k, v in sorted(attrs.items(), key=lambda kv: str(kv[0]))}
                if attrs else {}
            ),
            "seen_in_this_session": {"dpids": seen_dpids, "other_keys": seen_other},
            "polls_seen": polls_seen,
            # Same mixed-type hazard as above: sort by str() at both levels.
            "external_battery_slots": {
                str(slot): sorted(v, key=str)
                for slot, v in sorted((ext or {}).items(), key=lambda kv: str(kv[0]))
            },
        },
        "connection": {**stats,
                       "dpids_from_bluetooth": sorted(
                           getattr(coordinator, "_ble_attrs_seen", set()) or [])},
        # Read-only LAN session keeper state (issue #18): whether it is on, whether it holds a
        # session, and what it has read. No payloads, nothing that identifies the owner.
        "lan_session": {
            **{k: v for k, v in lan.items() if k != "dpids"},
            "dpids": sorted(lan.get("dpids") or []),
            # Battery Charge as this channel reads it, when it says anything. The two channels
            # disagree (100 % combined vs 32 % internal pack) and only a report can say which the
            # station means; numbers only.
            "dpid3": lan.get("dpid3"),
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

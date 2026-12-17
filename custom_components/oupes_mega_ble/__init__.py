"""OUPES Mega Power Station - Home Assistant custom integration."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_time_interval

try:  # HA >= 2024.4 exposes the stop signal as a bus event
    from homeassistant.core import BUS_EVENT_HOME_ASSISTANT_STOP as _STOP_EVENT
except ImportError:  # older cores only have the legacy constant
    from homeassistant.const import EVENT_HOMEASSISTANT_STOP as _STOP_EVENT

from .const import (
    CURRENT_TO_LEGACY_OBJECT_ID,
    entity_uid,
    migrate_uid,
    series_from_product_id,
    unsupported_on_series,
    ATTR78_RUNTIME_MAX,
    CONF_ADDRESS,
    CONF_CODE_SAVED,
    CONF_CONTINUOUS,
    CONF_DEBUG_ATTRS,
    CONF_DEBUG_RAW,
    CONF_DEVICE_ID,
    CONF_DEVICE_KEY,
    CONF_LIVE_PUSH_INTERVAL,
    CONF_NAME,
    CONF_OPEN_ID,
    CONF_POLL_INTERVAL,
    CONF_PRODUCT_ID,
    CONF_RUNTIME_MAX,
    CONF_STALE_TIMEOUT,
    CONF_TCP_HOST,
    CONF_TCP_PORT,
    CONF_TRANSPORT,
    CONF_USER_ID,
    DEFAULT_TCP_PORT,
    DOMAIN,
    LIVE_PUSH_MIN_INTERVAL,
    STALE_TIMEOUT,
    TRANSPORT_BLE,
    TRANSPORT_TCP,
    UPDATE_INTERVAL,
)
from .coordinator import OUPESMegaCoordinator
from .retire import async_retire_silent_entities

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.NUMBER,
    Platform.TIME,
    Platform.BUTTON,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up OUPES Mega from a config entry."""
    address: str = entry.data[CONF_ADDRESS]
    name: str = entry.data.get(CONF_NAME, "OUPES Mega")
    # Transport: BLE (default, original) or the station's own TCP server (2026-12-05).
    transport: str = str(entry.data.get(CONF_TRANSPORT) or TRANSPORT_BLE)
    tcp_host: str = str(entry.data.get(CONF_TCP_HOST) or "")
    tcp_port: int = int(entry.data.get(CONF_TCP_PORT) or DEFAULT_TCP_PORT)
    device_id: str = str(entry.data.get(CONF_DEVICE_ID) or "")
    is_tcp = transport == TRANSPORT_TCP

    continuous: bool = entry.options.get(CONF_CONTINUOUS, True)
    debug_attrs: bool = entry.options.get(CONF_DEBUG_ATTRS, False)
    debug_raw: bool = entry.options.get(CONF_DEBUG_RAW, False)
    poll_interval: int = entry.options.get(
        CONF_POLL_INTERVAL, int(UPDATE_INTERVAL.total_seconds())
    )
    try:
        live_push_interval: float = float(entry.options.get(
            CONF_LIVE_PUSH_INTERVAL, LIVE_PUSH_MIN_INTERVAL
        ))
    except (TypeError, ValueError):
        live_push_interval = LIVE_PUSH_MIN_INTERVAL
    stale_timeout: int = entry.options.get(
        CONF_STALE_TIMEOUT, int(STALE_TIMEOUT.total_seconds() // 60)
    )
    runtime_max: int = entry.options.get(CONF_RUNTIME_MAX, ATTR78_RUNTIME_MAX)

    # Guardian / D5 V2 ("WP") stations bind their AUTH frame to the owner's cloud
    # identity; every other model leaves both unset.
    open_id: str = str(entry.options.get(CONF_OPEN_ID, "") or "").strip()
    try:
        user_id: int = int(entry.options.get(CONF_USER_ID, 0) or 0)
    except (TypeError, ValueError):
        user_id = 0

    device_key: str = (
        entry.options.get(CONF_DEVICE_KEY)
        or entry.data.get(CONF_DEVICE_KEY)
        or ""
    )
    if not device_key:
        raise ConfigEntryNotReady(
            f"No device_key configured for {name} ({address}). "
            "Open the integration options and enter your Cleanergy cloud "
            "email/password to auto-fetch the correct key, or enter it manually."
        )
    # Deferred: config_flow pulls voluptuous; importing it at module level
    # would tax every integration import (and the bare test environment)
    # just to reuse one lookup helper.
    from .config_flow import _extract_product_id_for_address

    product_id = entry.data.get(CONF_PRODUCT_ID, "") or ""
    if not product_id and not is_tcp:
        # Only a BLE address can be looked up in the advertisement cache; a TCP
        # entry's address is a synthetic key, and asking the scanner about it is
        # just noise.
        product_id = _extract_product_id_for_address(hass, address)
    if product_id and not entry.data.get(CONF_PRODUCT_ID):
        # Self-heal: persist the learned id so future reloads never depend
        # on the scan cache being warm (owner-hit 2026-10-20: entry paired
        # before ids were saved; all series-gated entities silently absent
        # after a device repair + entry reload).
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_PRODUCT_ID: product_id}
        )
    # One-time registry migration: legacy unique_ids keyed by the config entry id become
    # address-based, so a future re-add no longer renames every entity.
    _async_migrate_unique_ids(hass, entry)
    _async_restore_legacy_object_ids(hass, entry)
    _async_migrate_renamed_keys(hass, entry)

    coordinator = OUPESMegaCoordinator(
        hass, address, name,
        device_key=device_key,
        # Legacy entries paired before product_id was persisted carry ''
        # here. Without a fallback the series resolves to unknown, and every
        # series-gated entity (stored energy, ETAs, battery status) is
        # silently refused at setup - owner-hit on 2026-10-20 after a
        # device repair + reload. The live advertisement is the same source
        # the config flow itself uses; consult it before giving up.
        product_id=product_id,
        open_id=open_id,
        user_id=user_id,
        continuous=continuous,
        poll_interval_seconds=poll_interval,
        live_push_interval_seconds=live_push_interval,
        stale_timeout_minutes=stale_timeout,
        debug_attrs=debug_attrs,
        debug_raw=debug_raw,
        runtime_max_minutes=runtime_max,
        entry_id=entry.entry_id,
        entry=entry,
        transport=transport,
        tcp_host=tcp_host,
        tcp_port=tcp_port,
        device_id=device_id,
    )

    # Read-only cloud mirror (firmware status, scheduled tasks). No-op unless the owner
    # opted in to storing the account login; failures are logged at debug and never
    # affect the BLE path, which is the one the house depends on.
    async def _cloud_refresh(_now=None) -> None:
        await coordinator.async_refresh_cloud()
        coordinator.async_update_listeners()

    hass.async_create_task(_cloud_refresh())
    entry.async_on_unload(
        async_track_time_interval(hass, _cloud_refresh, timedelta(minutes=30))
    )

    # Perform the first refresh, but HARD-CAPPED. The coordinator retries
    # BLE internally ("reconnecting in 30s"), so on a wedged proxy the first
    # refresh never returns - which previously froze HA bootstrap ("Waiting
    # for integrations to complete setup") and left the whole UI unloading,
    # including the automations meant to alert on it. If we can't get one
    # good poll inside the cap, defer via ConfigEntryNotReady: HA retries the
    # entry in the background while boot completes and the rest of the
    # instance stays usable. 2026-10-18 "frozen dashboard" incident.
    _FIRST_REFRESH_TIMEOUT = 90  # seconds
    try:
        await asyncio.wait_for(
            coordinator.async_config_entry_first_refresh(),
            timeout=_FIRST_REFRESH_TIMEOUT,
        )
    except asyncio.CancelledError:
        # Normal during reload/shutdown - let it propagate so HA can finish.
        # Converting this to ConfigEntryNotReady was observed holding the
        # reload task past HA's final-write stage at shutdown.
        raise
    except asyncio.TimeoutError as exc:
        # Release any half-open GATT link before deferring, so the retry
        # (and every other BLE client) isn't starved by a lingering session.
        try:
            await asyncio.wait_for(coordinator.async_shutdown(), timeout=10)
        except Exception:  # noqa: BLE001 - best-effort cleanup only
            _LOGGER.debug("OUPES: shutdown cleanup after first-refresh timeout failed", exc_info=True)
        raise ConfigEntryNotReady(
            f"OUPES Mega {address}: first BLE poll did not complete within "
            f"{_FIRST_REFRESH_TIMEOUT}s (proxy likely wedged or device out of "
            "range); deferring setup so Home Assistant boot is not blocked."
        ) from exc
    except Exception as exc:
        raise ConfigEntryNotReady(
            f"Could not connect to OUPES Mega {address}: {exc}"
        ) from exc

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    # Optional LAN session keeper (issue #18, 2026-12-06): a Mega only streams readable BLE
    # telemetry while something holds a network session, so this holds one from HA. Started after
    # the first refresh so a broken host cannot delay setup.
    coordinator.start_lan_session()

    _async_hide_retired_entities(hass, entry, coordinator.product_id)

    # The five-digit pairing code is the only thing that re-adds a WP station
    # later (the key is md5(code)[:10]) and the only thing a factory reset
    # cannot take away. Ask for it once at setup; nag through Repairs until the
    # person confirms they have it. Entries older than this flag get the card on
    # their next start, and it clears the moment they verify the digits.
    _async_sync_code_repair(hass, entry, user_id)

    # Release the BLE link at the *first* moment HA begins shutting down.
    # Waiting for async_unload_entry is too late when the supervisor's stop
    # grace expires before unload reaches us (docker restart = ~10 s fuse):
    # the proxy keeps a zombie GATT link and refuses every later connection
    # (HCI "Conn Exists") until it is power-cycled. async_shutdown is
    # idempotent, so the normal unload path below stays harmless.
    @callback
    def _release_ble(_event) -> None:
        # A @callback since 2026-12-07, so HA runs it on the loop at once; before, as a plain
        # function, it ran on an executor thread, where hass.async_create_task() is rejected by
        # HA 2026's thread guard - that silently skipped the disconnect and left the proxy
        # holding the station (2026-10-17). call_soon_threadsafe stays: legal from any thread.
        def _spawn() -> None:
            try:
                hass.async_create_task(coordinator.async_shutdown())
            except Exception:  # noqa: BLE001 - loop closing; nothing to do
                _LOGGER.debug("early BLE release skipped (loop closing)")

        try:
            hass.loop.call_soon_threadsafe(_spawn)
        except RuntimeError:  # loop already closed - the link dies with us
            _LOGGER.debug("early BLE release: loop gone")

    entry.async_on_unload(
        hass.bus.async_listen_once(_STOP_EVENT, _release_ble)
    )

    if continuous:
        coordinator.start_continuous_connection()

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Retire entities for fields this firmware never sends (see retire.py). Runs on every coordinator
    # update; it is a no-op until enough polls have happened and after that only touches rows whose
    # attribute has still never appeared.
    def _retire_check() -> None:
        try:
            async_retire_silent_entities(hass, entry, coordinator)
        except Exception:  # noqa: BLE001 - never let bookkeeping break data flow
            _LOGGER.debug("oupes_mega_ble: retire pass failed", exc_info=True)

    entry.async_on_unload(coordinator.async_add_listener(_retire_check))
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    entry.async_on_unload(coordinator.stop_continuous_connection)

    return True


def _async_hide_retired_entities(
    hass: HomeAssistant, entry: ConfigEntry, product_id: str | None
) -> None:
    """Hide registry rows this series no longer provides - never delete them.

    A newer release may stop creating an entity (UPS 1200/1800, 1.4.37: eleven fields that model's
    payload never carries). The rows created by older versions survive a reload and sit there as
    `Unavailable` for ever, because nothing in Home Assistant retires them. This walks only *our*
    entries for *this* config entry and disables the ones the current series does not provide.

    Disabled, not deleted: the entity and its history stay, it just disappears from the UI, and a
    firmware that starts reporting the field later would find its history still attached.
    """
    series = series_from_product_id(product_id)
    # Any series with an absent-field list is covered: the UPS (since 1.4.37) and the DC 800
    # charger (issue #50, 2026-12-16 - a charger that had been filed as "other" kept its
    # station switches after the series change, as Unavailable rows nobody could remove).
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        key = entity.unique_id.split("_", 1)[-1]
        if not unsupported_on_series(series, key) or entity.disabled_by is not None:
            continue
        registry.async_update_entity(
            entity.entity_id, disabled_by=er.RegistryEntryDisabler.INTEGRATION
        )
        _LOGGER.info(
            "OUPES: hid %s - the %s series does not report %s", entity.entity_id, series, key
        )


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Handle config entry options update (reload)."""
    await hass.config_entries.async_reload(entry.entry_id)


def _async_migrate_unique_ids(hass: HomeAssistant, entry: ConfigEntry) -> int:
    """Move legacy entry-id-based unique_ids onto the station's address.

    Before 2026-12-04 every entity used ``f"{entry.entry_id}_{key}"``, so deleting and re-adding the
    integration produced brand-new entities and renamed all of them (measured: 112 broken references
    in the house config). ``entity_uid()`` now keys on the MAC, which survives a re-add - but the
    registry rows of an existing install still hold the old form, so they are rewritten here once.

    Runs before the platforms are set up, so the entities that come up afterwards find their
    existing registry entries instead of creating duplicates.
    """
    address = str(entry.data.get(CONF_ADDRESS, "") or "")
    if not address:
        return 0
    registry = er.async_get(hass)
    changed = 0
    for item in er.async_entries_for_config_entry(registry, entry.entry_id):
        new_uid = migrate_uid(item.unique_id, entry.entry_id, address)
        if not new_uid:
            continue
        try:
            registry.async_update_entity(item.entity_id, new_unique_id=new_uid)
            changed += 1
        except Exception as exc:  # noqa: BLE001 - a clash must not break setup
            _LOGGER.warning(
                "OUPES: could not migrate unique_id for %s (%s); leaving it as it was",
                item.entity_id,
                type(exc).__name__,
            )
    if changed:
        _LOGGER.info("OUPES: migrated %d entity unique_ids to the address-based form", changed)
    return changed


def _async_migrate_renamed_keys(hass: HomeAssistant, entry: ConfigEntry) -> int:
    """Move registry rows whose key was renamed between releases onto the new unique_id.

    beta.8 shipped the DC 800's dpid 202 as ``reverse_charge_active``; beta.9 renamed it to
    ``start_work_active`` ("Start Work", issue #50). Without this the old row stays in the
    registry as a permanently Unavailable entity beside the new one. Renaming the row keeps
    the entity id and its history attached to the entity the user actually sees.
    """
    renamed = {"reverse_charge_active": "start_work_active"}
    registry = er.async_get(hass)
    changed = 0
    for item in er.async_entries_for_config_entry(registry, entry.entry_id):
        for old, new in renamed.items():
            if not item.unique_id.endswith("_" + old):
                continue
            new_uid = item.unique_id[: -len(old)] + new
            try:
                registry.async_update_entity(item.entity_id, new_unique_id=new_uid)
                changed += 1
            except Exception as exc:  # noqa: BLE001 - a clash must not break setup
                _LOGGER.warning(
                    "OUPES: could not rename %s to %s (%s); leaving it as it was",
                    item.entity_id, new_uid, type(exc).__name__,
                )
            break
    if changed:
        _LOGGER.info("OUPES: moved %d renamed entity rows to their new unique_id", changed)
    return changed


def _async_restore_legacy_object_ids(hass: HomeAssistant, entry: ConfigEntry) -> int:
    """Put entity ids back to the suffixes users' configs already reference.

    Entity ids are slugs of the display name, so a rename in a release moves them; a re-add recreates
    them from today's names. ``CURRENT_TO_LEGACY_OBJECT_ID`` maps today's suffix to the one that
    existed before, and this rewrites the registry accordingly - only when the legacy id is free and
    the entity actually has the current one, so an install already on the legacy ids is untouched.
    """
    registry = er.async_get(hass)
    changed = 0
    for item in er.async_entries_for_config_entry(registry, entry.entry_id):
        domain, _, object_id = item.entity_id.partition(".")
        # the object id is "<area>_<device>_<name>"; only the trailing name suffix is mapped
        for current, legacy in CURRENT_TO_LEGACY_OBJECT_ID.items():
            if current == legacy:
                continue
            if not object_id.endswith(f"_{current}"):
                continue
            # Already on the legacy id? Then the legacy suffix itself ends with the current one
            # (e.g. "estimated_runtime_left" ends with "runtime_left") and renaming again would
            # produce "estimated_estimated_runtime_left" - measured 2026-12-04 during the test.
            if object_id.endswith(f"_{legacy}"):
                continue
            candidate = f"{domain}.{object_id[: -len(current)]}{legacy}"
            if candidate == item.entity_id or registry.async_get(candidate) is not None:
                continue
            try:
                registry.async_update_entity(item.entity_id, new_entity_id=candidate)
                changed += 1
            except Exception as exc:  # noqa: BLE001 - never break setup over a rename
                _LOGGER.warning(
                    "OUPES: could not restore legacy id for %s (%s)",
                    item.entity_id, type(exc).__name__,
                )
            break
    if changed:
        _LOGGER.info("OUPES: restored %d entity ids to the legacy suffix users' configs use", changed)
    return changed


def _async_sync_code_repair(
    hass: HomeAssistant, entry: ConfigEntry, user_id: int
) -> None:
    """Raise or clear the "save your pairing code" repair.

    Only WP stations have a user id, so Mega (TT) entries never see this. The
    issue text deliberately does not contain the number: issue data is stored in
    .storage/repairs and can surface in diagnostics, and the Configure screen
    already shows it to whoever is entitled to see it.
    """
    issue_id = f"save_code_{entry.entry_id}"
    if user_id and not entry.options.get(CONF_CODE_SAVED):
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key="save_pairing_code",
            translation_placeholders={"name": entry.title},
            data={"entry_id": entry.entry_id},
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, issue_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if coordinator is not None:
        # Stops the continuous task and, critically, closes the GATT link so
        # the BLE proxy's connection slot is released. Skipping this is what
        # wedged the ESP32 proxies after repeated restarts.
        await coordinator.async_shutdown()
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Offer the deleted station in Discovered again, without waiting for a restart."""
    # a LAN entry's unique_id is "tcp:<device id>"; older entries have no transport key and are BLE
    if entry.unique_id and entry.data.get(CONF_TRANSPORT, TRANSPORT_BLE) == TRANSPORT_BLE:
        bluetooth.async_rediscover_address(hass, entry.unique_id)

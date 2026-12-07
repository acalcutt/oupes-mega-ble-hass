"""Retire entities for fields a station never sends (2026-12-02).

Why: entity descriptions are a static table, so a new model shows `unknown`/`unavailable` for every
field its firmware omits - the UPS 1200 report (issue #7) is exactly that, and the *next* new model
would repeat it. Rather than hard-coding each model's quirks, watch which attributes ever arrive and
retire the entities whose attribute never appears.

Safety rules, deliberately conservative:
  * only entities created **enabled** are candidates - if someone enabled a row by hand, the
    integration does not touch it again
  * only attribute-backed descriptions (`attr` set) are candidates; settings, numbers, times,
    switches and buttons are never retired, because a setting that reports nothing is still usable
  * the attribute must have **never** appeared in AUTO_RETIRE_AFTER_POLLS successful polls
  * retiring means `disabled_by: integration`: hidden, history kept, reversible from the UI
  * every retirement is logged by name
"""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from datetime import datetime

from .const import (
    AUTO_RETIRE_AFTER_POLLS,
    AUTO_RETIRE_MAX_STALE_MINUTES,
    AUTO_RETIRE_MIN_MINUTES,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


# Fields whose absence is normal on some firmware and which must never be retired: the station omits
# them when there is nothing to report (no AC connected, no sun, full battery) rather than zeroing.
NEVER_RETIRE_KEYS: frozenset[str] = frozenset({
    "grid_input_power",
    "solar_input_power",
    "total_input_power",
    "remaining_runtime",
    "runtime_estimate",
})


def _attr_backed_keys() -> dict[str, int]:
    """Map entity key -> attribute number for every attribute-backed description."""
    from .binary_sensor import BINARY_SENSOR_DESCRIPTIONS
    from .sensor import SENSOR_DESCRIPTIONS, _slot_descriptions

    mapping: dict[str, int] = {}
    for desc in (*SENSOR_DESCRIPTIONS, *BINARY_SENSOR_DESCRIPTIONS):
        attr = getattr(desc, "attr", None)
        if attr is not None:
            mapping[desc.key] = attr
    # Expansion packs report the same attribute numbers per slot; a slot entity is only created when
    # the slot exists, so it never needs retiring for absence.
    for slot in range(1, 9):
        for desc in _slot_descriptions(slot):
            mapping.pop(desc.key, None)
    return mapping


def async_retire_silent_entities(
    hass: HomeAssistant, entry: ConfigEntry, coordinator
) -> int:
    """Disable our own entities whose attribute has never been seen. Returns how many."""
    if coordinator.polls_seen < AUTO_RETIRE_AFTER_POLLS:
        return 0
    started = getattr(coordinator, "started_at", None)
    if started is None or (datetime.now() - started).total_seconds() < AUTO_RETIRE_MIN_MINUTES * 60:
        return 0
    last = getattr(coordinator, "last_successful_poll", None)
    if last is None or (datetime.now() - last).total_seconds() > AUTO_RETIRE_MAX_STALE_MINUTES * 60:
        # The station is not reporting right now; do not judge it on a partial view.
        return 0

    registry = er.async_get(hass)
    keys = _attr_backed_keys()
    seen = coordinator.seen_attrs
    retired = 0

    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.disabled_by is not None:
            continue
        key = entity.unique_id.split("_", 1)[-1]
        if key in NEVER_RETIRE_KEYS:
            continue
        attr = keys.get(key)
        if attr is None or attr in seen:
            continue
        registry.async_update_entity(
            entity.entity_id, disabled_by=er.RegistryEntryDisabler.INTEGRATION
        )
        retired += 1
        _LOGGER.info(
            "oupes_mega_ble: retired %s - attribute %d never appeared in %d polls",
            entity.entity_id, attr, coordinator.polls_seen,
        )

    if retired:
        _LOGGER.info(
            "oupes_mega_ble: %d entities retired for %s after %d polls (fields this firmware "
            "does not send). Re-enable any of them from the entity settings if you disagree.",
            retired, entry.title, coordinator.polls_seen,
        )
    return retired

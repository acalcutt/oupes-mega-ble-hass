"""Time entities for OUPES power stations.

One time entity would be useless on its own, so this platform exists for a single
pair: the Night Mode window, which the station stores as one register.

Register 65 packs both ends of the window into 32 bits, decoded from the app on
2026-11-27:

    65 = (end_minutes << 16) | start_minutes      minutes from midnight

The app showed 23:10 - 00:30 (+1 day) and the register read (30 << 16) | 1390 =
1,967,470. End wraps past midnight with no flag; the app renders that as "(+1)".

Writing either entity re-packs the pair and sends Cmd3 for DPID 65, so a write to
one end needs the other end's current value - both are read back from the same
register.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time

from homeassistant.components.time import TimeEntity, TimeEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import entity_uid, DOMAIN, series_from_product_id, SERIES_SETTINGS
from .coordinator import OUPESMegaCoordinator
from .protocol import build_setting_command, pack_night_window, unpack_night_window
from .sensor import _device_info

DPID_NIGHT_WINDOW = 65


@dataclass(frozen=True, kw_only=True)
class OUPESNightWindowDescription(TimeEntityDescription):
    """Which half of the packed window this entity reads and writes."""

    is_start: bool = True


NIGHT_WINDOW_DESCRIPTIONS: tuple[OUPESNightWindowDescription, ...] = (
    OUPESNightWindowDescription(
        key="night_window_start",
        name="Night Mode Window Start",
        icon="mdi:weather-night",
        is_start=True,
    ),
    OUPESNightWindowDescription(
        key="night_window_end",
        name="Night Mode Window End",
        icon="mdi:weather-night",
        is_start=False,
    ),
)


def _minutes(value: time) -> int:
    return value.hour * 60 + value.minute


def _as_time(minutes: int) -> time:
    minutes %= 24 * 60
    return time(hour=minutes // 60, minute=minutes % 60)


class OUPESNightWindowTime(CoordinatorEntity[OUPESMegaCoordinator], TimeEntity):
    """One end of the station's Night Mode window."""

    entity_description: OUPESNightWindowDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: OUPESMegaCoordinator,
        description: OUPESNightWindowDescription,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = entity_uid(entry, description.key)
        self._attr_device_info = _device_info(coordinator)
        self._pending: time | None = None

    @property
    def available(self) -> bool:
        last = self.coordinator.last_successful_poll
        if last is None:
            return False
        return datetime.now() - last <= self.coordinator.stale_timeout

    def _window(self) -> tuple[int, int] | None:
        """(start, end) in minutes, from the coordinator's view of DPID 65."""
        if self._pending is not None and self.coordinator.data is not None:
            raw = self.coordinator.data["attrs"].get(DPID_NIGHT_WINDOW)
            if raw is not None:
                start, end = unpack_night_window(raw)
                if self.entity_description.is_start:
                    return _minutes(self._pending), end
                return start, _minutes(self._pending)
        if self.coordinator.data is None:
            return None
        raw = self.coordinator.data["attrs"].get(DPID_NIGHT_WINDOW)
        if raw is None:
            return None
        return unpack_night_window(raw)

    @property
    def native_value(self) -> time | None:
        if self._pending is not None:
            return self._pending
        window = self._window()
        if window is None:
            return None
        return _as_time(window[0] if self.entity_description.is_start else window[1])

    async def async_set_value(self, value: time) -> None:
        window = self._window()
        if window is None:
            # nothing read back yet - cannot preserve the other end
            return
        start, end = window
        if self.entity_description.is_start:
            start = _minutes(value)
        else:
            end = _minutes(value)
        self._pending = value
        self.async_write_ha_state()
        self.coordinator.queue_command(
            build_setting_command(DPID_NIGHT_WINDOW, pack_night_window(start, end))
        )
        self.hass.async_create_task(self.coordinator.async_request_refresh())


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Night Mode window entities."""
    coordinator: OUPESMegaCoordinator = hass.data[DOMAIN][entry.entry_id]
    series = series_from_product_id(coordinator.product_id)
    supported = SERIES_SETTINGS.get(series, SERIES_SETTINGS["unknown"])
    if DPID_NIGHT_WINDOW not in supported:
        return
    async_add_entities(
        OUPESNightWindowTime(coordinator, desc, entry)
        for desc in NIGHT_WINDOW_DESCRIPTIONS
    )

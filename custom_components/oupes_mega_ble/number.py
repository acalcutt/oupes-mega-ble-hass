"""Number entities for writable device settings on the OUPES power station.

These expose standby timeouts and ECO thresholds as HA number entities,
allowing the user to read the current value and write a new one via the
Cmd3 BLE protocol.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfElectricPotential, UnitOfPower, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    entity_uid,
    DOMAIN,
    series_from_product_id,
    SERIES_SETTINGS,
    CHARGER_WRITABLE_DPIDS,
)
from .coordinator import OUPESMegaCoordinator
from .protocol import build_setting_command, sane_percent_limit
from .sensor import _device_info


@dataclass(frozen=True, kw_only=True)
class OUPESNumberDescription(NumberEntityDescription):
    """Extends NumberEntityDescription with the BLE DPID to write.

    ``note`` is surfaced as an entity attribute, because Home Assistant has no
    per-entity help field and some settings have a hardware precondition the UI
    would otherwise never mention (e.g. AC Charging Power needs the unit's rear
    switch in Adjust).
    """

    dpid: int = 0
    note: str | None = None


# -- Setting entity descriptions ----------------------------------------------
# Only descriptions whose DPID is in the device's series feature set will be
# created. native_min/max/step are set here; the Cmd3 command sends the raw
# integer value.

NUMBER_DESCRIPTIONS: tuple[OUPESNumberDescription, ...] = (
    # -- Screen/display timeout -------------------------------------------
    OUPESNumberDescription(
        key="screen_timeout",
        dpid=41,
        name="Screen Timeout",
        icon="mdi:monitor-off",
        device_class=NumberDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        mode=NumberMode.BOX,
        native_min_value=0,
        native_max_value=3600,
        native_step=30,
    ),
    # -- Standby timeouts (seconds) ----------------------------------------
    OUPESNumberDescription(
        key="machine_standby",
        dpid=45,
        name="Machine Standby Timeout",
        icon="mdi:timer-off-outline",
        device_class=NumberDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        mode=NumberMode.BOX,
        native_min_value=0,
        native_max_value=43200,
        native_step=600,
    ),
    OUPESNumberDescription(
        key="wifi_standby",
        dpid=46,
        name="WiFi Standby Timeout",
        icon="mdi:wifi-off",
        device_class=NumberDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        mode=NumberMode.BOX,
        native_min_value=0,
        native_max_value=86400,
        native_step=3600,
    ),
    OUPESNumberDescription(
        key="usb_car_standby",
        dpid=47,
        name="USB/Car Port Standby Timeout",
        icon="mdi:usb",
        device_class=NumberDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        mode=NumberMode.BOX,
        native_min_value=0,
        native_max_value=21600,
        native_step=600,
    ),
    OUPESNumberDescription(
        key="xt90_standby",
        dpid=48,
        name="XT90 Standby Timeout",
        icon="mdi:power-plug-outline",
        device_class=NumberDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        mode=NumberMode.BOX,
        native_min_value=0,
        native_max_value=21600,
        native_step=600,
    ),
    OUPESNumberDescription(
        key="ac_standby",
        dpid=49,
        name="AC Output Standby Timeout",
        icon="mdi:power-socket",
        device_class=NumberDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        mode=NumberMode.BOX,
        native_min_value=0,
        native_max_value=21600,
        native_step=600,
    ),
    # -- ECO thresholds (watts) --------------------------------------------
    OUPESNumberDescription(
        key="ac_eco_threshold",
        dpid=111,
        name="AC ECO Threshold",
        icon="mdi:leaf",
        device_class=NumberDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        mode=NumberMode.BOX,
        native_min_value=0,
        native_max_value=100,
        native_step=5,
    ),
    OUPESNumberDescription(
        key="dc_eco_threshold",
        dpid=113,
        name="DC ECO Threshold",
        icon="mdi:leaf",
        device_class=NumberDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        mode=NumberMode.BOX,
        native_min_value=0,
        native_max_value=100,
        native_step=5,
    ),
    # -- Energy Backup reserve (%) ------------------------------------------
    OUPESNumberDescription(
        key="energy_backup_reserve",
        dpid=60,
        name="Battery Limit - Backup Reserve",
        icon="mdi:battery-lock-open",
        native_unit_of_measurement="%",
        mode=NumberMode.BOX,
        native_min_value=15,
        native_max_value=100,
        native_step=5,
    ),
    # -- Energy Management limits (%) ---------------------------------------
    OUPESNumberDescription(
        key="lower_discharge_limit",
        dpid=66,
        name="Battery Limit - Discharge (Lower)",
        icon="mdi:battery-arrow-down-outline",
        native_unit_of_measurement="%",
        mode=NumberMode.BOX,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
    ),
    OUPESNumberDescription(
        key="upper_charge_limit",
        dpid=67,
        name="Battery Limit - Charge (Upper)",
        icon="mdi:battery-arrow-up-outline",
        native_unit_of_measurement="%",
        mode=NumberMode.BOX,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
    ),
    # -- AC charging power (W) ----------------------------------------------
    # Register 106, 113 mirrors it. 2026-11-28: app showed 900 W and 106 read 900, so it is
    # watts 1:1 (yesterday's "1800 in app / 900 in register" reading was taken while the
    # station was still on Fast charge, i.e. two different screens). Only writable when the
    # rear physical switch is in Adjust mode; the station ignores or rejects otherwise, which
    # is a hardware interlock, not something this entity can bypass.
    OUPESNumberDescription(
        key="ac_charge_power",
        dpid=106,
        name="AC Charging Power",
        icon="mdi:lightning-bolt-outline",
        native_unit_of_measurement="W",
        mode=NumberMode.BOX,
        # The register holds watts, and the app's slider covers 200-1800 W on a 120 V feed.
        # On 240 V the same input accepts twice the power (3600 W at the top of the scale),
        # so the entity allows up to 3600 and lets the station enforce what the feed can do -
        # a hard 1800 here would silently make the setting unusable for 240 V owners.
        native_min_value=200,
        native_max_value=3600,
        native_step=100,
        note=(
            "Writable only with the unit's rear physical switch in the Adjust position. On "
            "Maximum / Fast the station ignores the write and the value reverts on the next "
            "telemetry frame. The app's own slider is 200-1800 W on a 120 V feed and up to "
            "3600 W on 240 V."
        ),
    ),
    # -- ECO auto-off delays (seconds) --------------------------------------
    OUPESNumberDescription(
        key="ac_eco_time",
        dpid=114,
        name="AC ECO Auto-Off Delay",
        icon="mdi:timer-leaf-outline",
        native_unit_of_measurement="s",
        mode=NumberMode.BOX,
        native_min_value=0,
        native_max_value=3600,
        native_step=30,
    ),
    OUPESNumberDescription(
        key="dc_eco_time",
        dpid=115,
        name="DC ECO Auto-Off Delay",
        icon="mdi:timer-leaf-outline",
        native_unit_of_measurement="s",
        mode=NumberMode.BOX,
        native_min_value=0,
        native_max_value=3600,
        native_step=30,
    ),
    # -- DC 800 alternator charger (issue #50, 2026-12-16) -------------------
    # Only created on the charger series (CHARGER_WRITABLE_DPIDS). The app writes these three
    # straight into their dpids, so the same Cmd3 write the power stations use is the first
    # thing to try - unconfirmed on this hardware until the reporter tests it.
    OUPESNumberDescription(
        key="charger_max_output_power",
        dpid=208,
        name="Maximum Output Power",
        icon="mdi:flash",
        device_class=NumberDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        mode=NumberMode.BOX,
        native_min_value=0,
        native_max_value=1000,
        native_step=10,
    ),
    OUPESNumberDescription(
        key="charger_starting_voltage",
        dpid=209,
        name="Starting Voltage",
        icon="mdi:flash-outline",
        device_class=NumberDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        mode=NumberMode.BOX,
        native_min_value=0,
        native_max_value=60,
        native_step=1,
    ),
    OUPESNumberDescription(
        key="charger_standby_timeout",
        dpid=218,
        name="Standby Timeout",
        icon="mdi:timer-outline",
        device_class=NumberDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        mode=NumberMode.BOX,
        native_min_value=0,
        native_max_value=1440,
        native_step=1,
        note="The app has one standby timeout per mode; this register reflects whichever mode is running.",
    ),
)


class OUPESMegaNumber(CoordinatorEntity[OUPESMegaCoordinator], NumberEntity):
    """A writable number setting on the OUPES power station.

    Reads the current value from coordinator telemetry (when available) and
    writes new values via the Cmd3 BLE protocol.
    """

    entity_description: OUPESNumberDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: OUPESMegaCoordinator,
        description: OUPESNumberDescription,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = entity_uid(entry, description.key)
        self._attr_device_info = _device_info(coordinator)
        self._optimistic_value: float | None = None
        if description.note:
            self._attr_extra_state_attributes = {"note": description.note}

    @property
    def available(self) -> bool:
        last = self.coordinator.last_successful_poll
        if last is None:
            return False
        return datetime.now() - last <= self.coordinator.stale_timeout

    @property
    def native_value(self) -> float | None:
        if self._optimistic_value is not None:
            return self._optimistic_value
        if self.coordinator.data is None:
            return None
        dpid = self.entity_description.dpid
        raw = self.coordinator.data["attrs"].get(dpid)
        if self.entity_description.native_unit_of_measurement == "%":
            # A byte-swapped limit (167772160 for 10) used to reach the automation that compares
            # SoC against it, where it always read "charge now, any tariff" - see
            # sane_percent_limit's docstring.
            return sane_percent_limit(raw)
        return raw

    async def async_set_native_value(self, value: float) -> None:
        """Send a Cmd3 BLE write to change this setting."""
        int_value = int(value)
        self._optimistic_value = float(int_value)
        self.async_write_ha_state()

        self.coordinator.queue_command(
            build_setting_command(self.entity_description.dpid, int_value)
        )
        self.hass.async_create_task(self.coordinator.async_request_refresh())

    def _handle_coordinator_update(self) -> None:
        """Clear the optimistic value once the coordinator has fresh data."""
        self._optimistic_value = None
        super()._handle_coordinator_update()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up OUPES Mega number entities filtered by device model."""
    coordinator: OUPESMegaCoordinator = hass.data[DOMAIN][entry.entry_id]
    series = series_from_product_id(coordinator.product_id)
    supported_dpids = SERIES_SETTINGS.get(series, SERIES_SETTINGS["unknown"])
    if series == "charger":
        # The charger answers none of the station settings, so its row is empty; its own
        # writable dpids are listed separately (issue #50).
        supported_dpids = CHARGER_WRITABLE_DPIDS

    async_add_entities(
        OUPESMegaNumber(coordinator, desc, entry)
        for desc in NUMBER_DESCRIPTIONS
        if desc.dpid in supported_dpids
    )

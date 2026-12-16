"""Sensor entities for the OUPES Mega integration."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Callable

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import charge_power_idle_margin, entity_uid, CONF_USER_ID, CONF_PRODUCT_ID, DOMAIN
from .coordinator import OUPESMegaCoordinator
from .protocol import (
    ATTR_MAP,
    average_pack_soc,
    battery_status as compute_battery_status,
    missing_energy_wh,
    runtime_estimate_minutes,
    pack_voltage_v,
    pack_voltage_text,
    reported_time_to_full,
    stored_energy_wh,
    time_to_full_minutes,
    net_input_charge_rate_w,
    ttf_rate_hysteresis,
    soc_slope_w,
    absorption_chord_w,
    meter_priority_w,
    cold_start_rate_w,
    wh_per_battery_unit,
    total_load_w,
    awake_idle_draw_w,
    inverter_overhead_w,
    OUTPUT_AC_BIT,
)
from .const import series_from_product_id, unsupported_on_series


def _device_info(coordinator: OUPESMegaCoordinator) -> DeviceInfo:
    """Build a DeviceInfo dict with dynamic model name from product_id."""
    return DeviceInfo(
        identifiers={(DOMAIN, coordinator.address)},
        name=coordinator.device_name,
        manufacturer="OUPES",
        model=coordinator.model_name,
        connections={("bluetooth", coordinator.address)},
    )


# -- Entity description -------------------------------------------------------

@dataclass(frozen=True, kw_only=True)
class OUPESSensorDescription(SensorEntityDescription):
    """Extends SensorEntityDescription with OUPES-specific fields."""

    # BLE attribute number for this sensor
    attr: int = 0
    # None -> main device; 1 or 2 -> external battery slot
    slot: int | None = None
    # Optional transform from raw integer to the value exposed to HA
    value_fn: Callable[[int], float | str] | None = None
    # Override the dict key used to look up the value in coordinator.data.
    # When set, this is used instead of `attr` for the data lookup.
    data_key: str | int | None = None
    # Re-declared so a description can ship disabled-by-default (real HA
    # honours it via EntityDescription; our import-stub test harness needs
    # the field to exist). True = normal. False = registered disabled,
    # still reachable under "show disabled entities".
    entity_registry_visible: bool = True


# -- Duration words ------------------------------------------------------------

# -- DC 800 alternator charger (issue #50) -----------------------------------

def charger_mode_text(value: int | None) -> str | None:
    """dpid 201 on a DC 800: 1 Charge, 2 Reverse Charge, 4 Maintenance (reporter-measured).

    The reporter marked this one "probably" - the three states were walked through in the
    vendor app and these are the values that changed - so an unfamiliar number is shown as
    such rather than coerced to the nearest mode.
    """
    if value is None:
        return None
    return {1: "Charge", 2: "Reverse Charge", 4: "Maintenance"}.get(
        int(value), f"Unknown ({value})"
    )


def _hm_text(minutes: float | None) -> str | None:
    """Minutes -> '19h 11m' / '42m' text. Device-page durations in HA
    2026.10 render raw ('69,138.00 s', '1,158m' - owner screenshots
    2026-10-20), so every duration this integration shows is a WORDS
    sensor. None passes through (refusal keeps its own words upstream)."""
    if minutes is None:
        return None
    total = int(round(float(minutes)))
    h, m = divmod(total, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m"


# -- Main device sensors ------------------------------------------------------

SENSOR_DESCRIPTIONS: tuple[OUPESSensorDescription, ...] = (
    OUPESSensorDescription(
        key="battery_pct",
        attr=3,
        name="Battery Charge",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    OUPESSensorDescription(
        # Average over main + every external pack reporting this update.
        # attr=3 keeps the entity available on the plain main-device path;
        # the value branch below ignores it and calls protocol.average_pack_soc.
        key="battery_reserve",
        attr=3,
        name="Combined Battery Reserve",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
    ),
    OUPESSensorDescription(
        # Sum of (SoC x nameplate Wh) over main + reporting packs. Same
        # inclusion rules as battery_reserve (see protocol.stored_energy_wh),
        # so percent and watt-hours can never disagree about what counted.
        # WP-family only: nameplate capacity is known only for the guardian
        # series (4608 Wh main AND per G5 pack - owner-reported; no register
        # tells us), and this gate is what stops a Mega ever seeing it.
        key="stored_energy_wh",
        attr=3,
        name="Battery Energy Stored",
        device_class=SensorDeviceClass.ENERGY,
        # state_class=TOTAL: this is a stock LEVEL (goes up AND down), which
        # is exactly what TOTAL means in 2026 core - non-monotonic summable.
        # HISTORY: shipped once with MEASUREMENT (ENERGY+measurement was later
        # rejected by core), then demoted to None in v1.4.13 - which orphaned
        # the statistics already recorded and tripped the core repair floor
        # ("entity no longer has a state class"). TOTAL is the landing spot:
        # LTS resumes, energy-dashboard storage semantics, no lie about
        # monotonicity. Do not set it back to None while history exists.
        state_class=SensorStateClass.TOTAL,
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
    ),
    OUPESSensorDescription(
        # Energy stored / measured load, the honest replacement for the
        # firmware's remaining_runtime, which goes to nonsense values near
        # full charge. protocol.runtime_estimate_minutes owns the refusals
        # (idle load, >1-week answers report unknown instead of garbage).
        # "Load" is EVERY output register - AC + 12V + USB-C + USB-A - not
        # just AC (see protocol.total_load_w).
        # TEXT since 2026-10-20: the seconds-unit duration trick rendered
        # '69,138.00 s' on the owner's HA 2026.10 device page (screenshot,
        # not theory). Words like the time-to-full sibling: '19h 11m'.
        key="runtime_estimate",
        attr=4,
        name="Runtime Left",
        icon="mdi:timer-sand",
    ),
    OUPESSensorDescription(
        # Mirror sensor: minutes of charging left at the CURRENT net charge
        # input. Net = Total Input Power (dpid 21, AC+DC combined - the
        # "either or both" answer) minus what the outputs are eating right
        # now, because passthrough power never reaches the battery. Refuses
        # when full, idle, discharging, or beyond a week.
        key="time_to_full",
        attr=21,
        name="Time To Full (Estimated)",
        icon="mdi:timer-plus",
    ),
    OUPESSensorDescription(
        # The station's OWN minutes-to-full (attr 83), decoded since v1.4.24.
        # Text, like every other duration here, and it says "Not charging"
        # instead of Unknown when there is nothing to count down - attr 83 is 0
        # whenever the station is idle or discharging, so Unknown would be a
        # refusal with no information in it. Kept beside "Time To Full Charge"
        # (modelled) so the two can be compared: same question, different
        # method, and the disagreement is the useful signal.
        key="reported_time_to_full",
        attr=83,
        name="Time To Full (Reported)",
        icon="mdi:timer-sand-complete",
    ),
    OUPESSensorDescription(
        # Plain-text companion of the two time sensors: when they rightly
        # refuse, this says why (Idle / Full / Discharging / Charging).
        # Deliberately a text sensor - minutes must stay numeric for graphs
        # and numeric_state automations.
        key="battery_status",
        attr=3,
        name="Battery Status",
        icon="mdi:battery-heart-variant",
    ),
    OUPESSensorDescription(
        key="total_output_power",
        attr=4,
        name="Total Output Power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
    ),
    OUPESSensorDescription(
        key="ac_output_power",
        attr=5,
        name="AC Output Power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
    ),
    OUPESSensorDescription(
        # The battery's-eye view of the AC outlets: the register PLUS the
        # inverter's own appetite, via the measured loss curve (protocol.
        # inverter_overhead_w). Not a constant: inverters bleed idle watts
        # at the floor (~53% eff at filter loads), hit ~90% mid-band, and
        # roll off toward 85% at full tilt. AC output switched off => the
        # raw register: an ECO-sleeping inverter has no overhead to add.
        key="ac_power_inclusive",
        attr=5,
        name="AC Output + Inverter",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        icon="mdi:flash",
    ),
    OUPESSensorDescription(
        # The subtraction on its own: what the inverter burns making the AC
        # outlets work, i.e. AC Output + Inverter minus AC Output Power. Same
        # measured loss curve (protocol.inverter_overhead_w), same ECO gate.
        # MODELLED, NOT METERED - there is no wattmeter on the logic supply.
        # Guardian-only on purpose: the curve is guardian-measured (owner's
        # 6000 W unit, 9 battery-only discharge nights) and an absolute watt
        # curve is not portable to a smaller unit. AC Output + Inverter has
        # shipped to every series since v1.4.16; this one waits for a
        # per-series curve rather than propagate a Guardian number.
        key="ac_inverter_self_use",
        attr=5,
        name="Inverter Self-Use",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        icon="mdi:lightning-bolt",
    ),
    OUPESSensorDescription(
        key="dc_12v_output",
        attr=6,
        name="DC 12V Output",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
    ),
    OUPESSensorDescription(
        key="usb_c_output",
        attr=7,
        name="USB-C Output",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
    ),
    OUPESSensorDescription(
        key="usb_a_output",
        attr=8,
        name="USB-A Output",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
    ),
    OUPESSensorDescription(
        key="total_input_power",
        attr=21,
        name="Total Input Power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
    ),
    OUPESSensorDescription(
        key="grid_input_power",
        attr=22,
        name="Grid Input Power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
    ),
    OUPESSensorDescription(
        key="solar_input_power",
        attr=23,
        name="Solar Input Power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
    ),
    # --- Per-input power for the two DC / PV inputs ---------------------------------
    # The Guardian 6000 V2 reports both inputs inside the single dpid-23 field as
    # two uint16 halves (see WP_SPLIT_U16_DPIDS in protocol.py).  The parser puts
    # the aggregate back under dpid 23 (so "Solar Input Power" above stays right)
    # and publishes the individual inputs under pseudo-dpids 2301/2302, which are
    # only ever read back here via data_key and never sent to the device.
    OUPESSensorDescription(
        key="dc_input_1_power",
        attr=23,
        data_key=2301,
        name="DC Input 1 Power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
    ),
    OUPESSensorDescription(
        key="dc_input_2_power",
        attr=23,
        data_key=2302,
        name="DC Input 2 Power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
    ),
    # DC input voltages, dpid 115: one packed u16 pair at 0.1 V each (see
    # WP_ALWAYS_SPLIT_U16_DPIDS in protocol.py for the wire evidence and the
    # owner-run unplug test that pins low half = top XT60 port = DC Input 1).
    OUPESSensorDescription(
        key="dc_input_1_voltage",
        attr=115,
        data_key=11501,
        name="DC Input 1 Voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda v: round(v / 10, 1),
        entity_registry_enabled_default=True,
    ),
    OUPESSensorDescription(
        key="dc_input_2_voltage",
        attr=115,
        data_key=11502,
        name="DC Input 2 Voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda v: round(v / 10, 1),
        entity_registry_enabled_default=True,
    ),
    OUPESSensorDescription(
        key="remaining_runtime",
        attr=30,
        data_key="last_runtime_min",
        name="Remaining Runtime",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        icon="mdi:timer-outline",
        # Demoted, NOT disabled: firmware value goes to nonsense near full
        # charge and the derived Estimated Runtime Left is the one to read,
        # but this keeps collecting history in the device's collapsed
        # Diagnostic section for anyone who wants to compare.
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    OUPESSensorDescription(
        key="main_unit_temp",
        attr=32,
        name="Main Unit Temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.FAHRENHEIT,
        value_fn=lambda v: round(v / 10, 1),
    ),
    OUPESSensorDescription(
        key="expansion_battery_count",
        attr=51,
        name="Expansion Battery Count",
        icon="mdi:battery-plus",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    # DC 800 alternator charger (issue #50, 2026-12-15). Its own dpid block 201-218, mapped by
    # the reporter switching one setting at a time and comparing frames. Created only on the
    # charger series (_CHARGER_ONLY_SENSOR_KEYS); no power station sends these dpids.
    OUPESSensorDescription(
        key="charger_mode",
        attr=201,
        name="Charger Mode",
        icon="mdi:swap-horizontal",
        value_fn=charger_mode_text,
    ),
    OUPESSensorDescription(
        key="reverse_charge_active",
        attr=202,
        name="Reverse Charge",
        icon="mdi:swap-vertical",
        value_fn=lambda v: "On" if v else "Off",
    ),
    OUPESSensorDescription(
        key="external_battery_voltage",
        attr=203,
        name="External Battery Voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda v: round(v / 10, 1),
    ),
    OUPESSensorDescription(
        key="reverse_charge_power",
        attr=204,
        name="Reverse Charge Power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
    ),
    OUPESSensorDescription(
        key="max_output_power",
        attr=208,
        name="Maximum Output Power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
    ),
    OUPESSensorDescription(
        key="starting_voltage",
        attr=209,
        name="Starting Voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
    ),
    OUPESSensorDescription(
        key="external_battery_current",
        attr=211,
        name="External Battery Current",
        device_class=SensorDeviceClass.CURRENT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        value_fn=lambda v: round(v / 10, 1),
    ),
    OUPESSensorDescription(
        key="connected_station_voltage",
        attr=214,
        name="Connected Station Voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda v: round(v / 10, 1),
    ),
    OUPESSensorDescription(
        key="standby_timeout",
        attr=218,
        name="Standby Timeout",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        icon="mdi:timer-outline",
    ),
)

# Charger-only sensors: created only when the catalog series is "charger" (see `_wanted`).
_CHARGER_ONLY_SENSOR_KEYS = frozenset(
    {
        "charger_mode",
        "reverse_charge_active",
        "external_battery_voltage",
        "reverse_charge_power",
        "max_output_power",
        "starting_voltage",
        "external_battery_current",
        "connected_station_voltage",
        "standby_timeout",
    }
)

# -- Per-series display names for attr-6 (car port power) --------------------
# Mirrors the naming used by the car port output switch - same port, same label.
_CAR_PORT_POWER_NAMES: dict[str, str] = {
    "mega_1":   "Car Port Power",
    "mega":     "Car & 12V Power",
    "guardian": "Car & 12V Power",
}


# -- Per-product display names ------------------------------------------------
# Keyed by product id, NOT by series, because these names make a claim about plastic on
# the case.  Renaming the whole `guardian` series would tell the owner of some other
# WP-model station that their inputs are XT60 when nobody has looked at their unit.
# Adding an entry here requires someone who has seen that station, and the attribution has
# to sit within a few lines of the shipped string - tests/test_connector_claims_are_
# attributed.py enforces that, which is the whole reason it is written this way.
#
# Only the name changes.  unique_id is built from `key`, so existing installs keep their
# entity_id (and therefore their dashboards) and pick up the new friendly name in place.
#
# These two names are bare (no "Power" suffix) because the watt unit and device_class
# already say what the number is.  The base descriptions in SENSOR_DESCRIPTIONS deliberately
# KEEP their "Power" suffix: those names are what a fresh install on some other WP-model
# station slugs into an entity_id, and docs elsewhere quote `dc_input_1_power`. Renaming
# them would move entity_ids on stations nobody has inspected, for a cosmetic reason.
_PRODUCT_SENSOR_NAMES: dict[str, dict[str, str]] = {
    "95haDY": {  # Guardian 6000 V2 / D5 V2 - connector is owner-reported, not wire-verified
        # attr 23 on this machine is the two XT60 inputs combined; "Solar"
        # is the firmware's word for the MPPT input, but the total is
        # honestly "all DC input", which is what this name now says.
        "solar_input_power": "DC Total Input Power",
        "dc_input_1_power": "DC XT60 Power 1",
        "dc_input_2_power": "DC XT60 Power 2",
        # owner-reported sockets (a human looked; the wire never names a connector)
        "dc_input_1_voltage": "DC XT60 Voltage 1",
        "dc_input_2_voltage": "DC XT60 Voltage 2",
    },
}


# -- Battery module sensors (created dynamically per slot) --------------------
# Attr 101 carries the slot index; attrs 78/79/80/53/54 carry the per-slot
# values. Entities are added the first time each slot number actually carries
# data, so only batteries that exist on this unit ever get entities in HA.
# Additional slots appear automatically if more batteries are connected later.
#
# "Carries data" matters, not "exists as a key": the coordinator pre-seeds slot 1
# as an empty dict to match the current_slot default, so a keys-based check would
# create the whole External Battery group on units with no expansion pack at all -
# phantom Unavailable rows (owner, 2026-12-05, on a Mega 1 River report). A slot
# whose dict is empty has never reported, so it creates nothing.


def _slots_with_data(ext_batteries: dict | None) -> set[int]:
    """Slot numbers whose dict has actually carried telemetry this update.

    Empty dicts are not enough: the coordinator pre-seeds slot 1 as ``{}``, and
    treating that key as a present battery is what put phantom Unavailable rows
    on stations with no expansion pack (owner, 2026-12-05).
    """
    return {slot for slot, data in (ext_batteries or {}).items() if data}


def _slot_descriptions(slot: int) -> list[OUPESSensorDescription]:
    """Return the sensor descriptions for one ext-battery slot.

    Six per slot since v1.4.24: voltage joins the five the live entity registry
    confirmed on a three-pack unit (18 slot entities + 29 station entities = 47),
    which is also why the total entity count moves when a pack is added or removed.
    """
    display_name = f"External Battery {slot}"
    return [
        OUPESSensorDescription(
            key=f"ext_battery_{slot}_pct",
            attr=79,
            slot=slot,
            name=f"{display_name} Charge",
            device_class=SensorDeviceClass.BATTERY,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=PERCENTAGE,
            # Raw value is direct battery % (0-100).
            # Confirmed: raw 15 = 15% after a few hours of charging.
        ),
        OUPESSensorDescription(
            key=f"ext_battery_{slot}_voltage",
            attr=78,
            slot=slot,
            name=f"{display_name} Voltage",
            device_class=SensorDeviceClass.VOLTAGE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfElectricPotential.VOLT,
            suggested_display_precision=2,
            # Attr 78 is multiplexed (see protocol.pack_voltage_v): the runtime
            # sentinel and the unidentified 8,000-30,000 band both yield None,
            # so this entity is UNKNOWN unless the pack happens to be reporting
            # millivolts. DISABLED BY DEFAULT (2026-11-27) because the field is
            # not a usable instrument: in a four-day capture the pack sat at
            # 100 % for 183,095 frames and reported millivolts in only 3,812 of
            # them, in the same packet type as the runtime - there is no query
            # to send that provokes it. Absence therefore means nothing (not
            # "not full"), so the honest reading is a diagnostic you switch on
            # for a full charge, not a gauge. Per-pack balance sensors cover
            # the everyday question.
            entity_registry_enabled_default=False,
            value_fn=pack_voltage_v,
        ),
        OUPESSensorDescription(
            key=f"ext_battery_{slot}_voltage_text",
            attr=78,
            slot=slot,
            name=f"{display_name} Voltage",
            icon="mdi:sine-wave",
            # Companion to the numeric sensor below, which ships disabled. This one is
            # always visible and explains itself: a voltage when the pack is reporting
            # millivolts, otherwise "only reported at 100 %".
            value_fn=pack_voltage_text,
        ),
        OUPESSensorDescription(
            key=f"ext_battery_{slot}_runtime",
            attr=78,
            data_key="last_runtime_min",
            slot=slot,
            name=f"{display_name} Runtime",
            icon="mdi:timer-outline",
            # TEXT since 2026-10-20 (owner screenshot: '1,158m' on the
            # device page): renders '19h 11m' itself. Only stores real
            # runtime values; the 99h sentinel (5940 min) that the firmware
            # emits when charging/idle is filtered out in the coordinator,
            # so this sensor goes Unknown when not discharging.
            value_fn=lambda v: _hm_text(v),
        ),
        OUPESSensorDescription(
            key=f"ext_battery_{slot}_temp",
            attr=80,
            slot=slot,
            name=f"{display_name} Temperature",
            device_class=SensorDeviceClass.TEMPERATURE,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfTemperature.FAHRENHEIT,
            value_fn=lambda v: round(v / 10, 1),
        ),
        OUPESSensorDescription(
            key=f"ext_battery_{slot}_output_power",
            attr=54,
            slot=slot,
            name=f"{display_name} Output Power",
            device_class=SensorDeviceClass.POWER,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfPower.WATT,
            # Confirmed: attr 54 = B2 "OUTPUT W" in the app - total power
            # leaving the B2 (chain cable discharge to Mega + USB ports).
        ),
        OUPESSensorDescription(
            key=f"ext_battery_{slot}_input_power",
            attr=53,
            slot=slot,
            name=f"{display_name} Input Power",
            device_class=SensorDeviceClass.POWER,
            state_class=SensorStateClass.MEASUREMENT,
            native_unit_of_measurement=UnitOfPower.WATT,
            # Confirmed: attr 53 = B2 "INPUT W" in the app - power entering
            # the B2 via its secondary MPPT/DC port (solar panel or DC source).
        ),
    ]


class OUPESCloudFirmwareSensor(SensorEntity):
    """The station's firmware version as the OUPES account sees it - read-only.

    Populated only when `remember_cloud_login` is on. The value comes from
    `/api/app/device/list`, which carries `firmware_version` per bound device; nothing is
    sent to the station to produce it, and nothing is installed.
    """

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_has_entity_name = True
    _attr_icon = "mdi:chip"
    _attr_should_poll = False

    def __init__(self, coordinator: OUPESMegaCoordinator, entry: ConfigEntry) -> None:
        self.coordinator = coordinator
        self._attr_unique_id = entity_uid(entry, "cloud_firmware_version")
        self._attr_name = "Firmware Version (cloud)"
        self._attr_device_info = _device_info(coordinator)

    @property
    def native_value(self) -> str | None:
        return self.coordinator.cloud_firmware_version

    @property
    def extra_state_attributes(self) -> dict:
        last = self.coordinator.cloud_last_sync
        return {
            "targets": self.coordinator.cloud_firmware_targets,
            "last_cloud_sync": last.isoformat() if last else None,
        }


class OUPESScheduledTasksSensor(SensorEntity):
    """How many scheduled tasks the OUPES account holds for this station - read-only.

    These are cloud objects (`/api/app/timing/*`), not station registers: they are the
    reason a station can be told to charge in a window at all, and Home Assistant cannot
    see them over BLE. An empty list is a real answer - removing the device from the app
    deletes its schedule.
    """

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_has_entity_name = True
    _attr_icon = "mdi:calendar-clock"
    _attr_should_poll = False
    _attr_native_unit_of_measurement = "tasks"

    def __init__(self, coordinator: OUPESMegaCoordinator, entry: ConfigEntry) -> None:
        self.coordinator = coordinator
        self._attr_unique_id = entity_uid(entry, "scheduled_tasks")
        self._attr_name = "Scheduled Tasks (cloud)"
        self._attr_device_info = _device_info(coordinator)

    @property
    def native_value(self) -> int | None:
        if not self.coordinator.cloud_tasks_seen:
            return None
        return len(self.coordinator.cloud_tasks)

    @property
    def extra_state_attributes(self) -> dict:
        return self.coordinator.cloud_tasks_summary


class OUPESStationOwnershipSensor(SensorEntity):
    """Which side the station is currently paired to - read-only, derived from its answers.

    Measured 2026-12-03: a station that accepts our AUTH answers with telemetry, and one
    holding somebody else's pair answers `03 80 01 01 01` and drops the link. That is the
    whole input. Nothing is written to the station to produce this value.

    Why it exists: handing the station back to the vendor app for a firmware update and
    reclaiming it for Home Assistant means the station is, at times, owned by something
    else. Every symptom of that used to look identical to a broken integration; this
    sensor says which of the two it is.
    """

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_has_entity_name = True
    _attr_icon = "mdi:account-key"
    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["home_assistant", "vendor_app_or_other", "unknown"]

    def __init__(self, coordinator: OUPESMegaCoordinator, entry: ConfigEntry) -> None:
        self.coordinator = coordinator
        self._attr_unique_id = entity_uid(entry, "station_ownership")
        self._attr_name = "Station Ownership"
        self._attr_device_info = _device_info(coordinator)

    @property
    def native_value(self) -> str:
        """The coordinator's live reading; 'unknown' until the station has answered."""
        return getattr(self.coordinator, "station_ownership", "unknown")

    @property
    def available(self) -> bool:
        """Always available: it reports a relationship, not a measurement."""
        return True


# -- Entity class -------------------------------------------------------------

class OUPESPairingCodeSensor(SensorEntity):
    """The station's five-digit pairing code, for the people who want it on screen.

    DISABLED BY DEFAULT (2026-11-29). On a WP station the device key is
    md5(code)[:10] and the station accepts no pair the vendor app did not write,
    so this number is the whole recovery credential - setup asks for it once and
    a repair verifies it. Shipping it as an enabled entity would put it in every
    user's recorder database and every dashboard screenshot for no benefit, so it
    follows the same pattern as the per-pack voltage sensor: switch it on when you
    want it, otherwise it stays out of the way.
    """

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_entity_registry_enabled_default = False
    _attr_has_entity_name = True
    _attr_icon = "mdi:key-variant"
    _attr_should_poll = False

    def __init__(self, coordinator: OUPESMegaCoordinator, entry: ConfigEntry) -> None:
        self.coordinator = coordinator
        self._attr_unique_id = entity_uid(entry, "pairing_code")
        self._attr_name = "Pairing Code"
        self._attr_device_info = _device_info(coordinator)
        code = str(entry.options.get(CONF_USER_ID) or "").strip()
        self._attr_native_value = code or None

    @property
    def available(self) -> bool:
        """Independent of the BLE link: the code is a stored value, not a reading."""
        return bool(self._attr_native_value)


class OUPESMegaSensor(CoordinatorEntity[OUPESMegaCoordinator], SensorEntity):
    """A single numeric sensor reading from an OUPES Mega device."""

    entity_description: OUPESSensorDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: OUPESMegaCoordinator,
        description: OUPESSensorDescription,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        # SensorEntity does NOT mirror description.native_unit_of_measurement
        # into _attr_native_unit_of_measurement (unlike device_class/name -
        # the unit property only reads the _attr). Without this line every
        # sensor reports with no unit at all; owner-verified in 2026.10.
        self._attr_native_unit_of_measurement = description.native_unit_of_measurement
        self._attr_unique_id = entity_uid(entry, description.key)
        self._attr_device_info = _device_info(coordinator)
        # Mega 2 Pro only: dpid 21 is the AC charge power there, not a total. The key and
        # unique_id stay put, so the entity id and history survive the rename.
        self._charge_margin = charge_power_idle_margin(entry.data.get(CONF_PRODUCT_ID))
        if self._charge_margin is not None and description.key == "total_input_power":
            self._attr_name = "AC Charging Power"
        # Last plausible pooled SoC, held across a poll whose SoC field decoded
        # to something impossible (see protocol.SOC_PLAUSIBLE_MAX). Only used
        # by battery_reserve.
        self._soc_hold: int | None = None

    @property
    def available(self) -> bool:
        """Stay available for STALE_TIMEOUT after the last successful poll.

        This prevents flickering during transient BLE failures while still
        correctly marking entities unavailable if the device is off long-term.
        Ext battery slots go unavailable only if that slot has never had data.
        Voltage entities go unavailable if the firmware has never emitted a
        voltage reading for that slot (e.g. slot 1 on current Mega 1 firmware).
        """
        last = self.coordinator.last_successful_poll
        if last is None:
            return False  # never had a successful poll yet
        if datetime.now() - last > self.coordinator.stale_timeout:
            return False  # data is too old to be trustworthy
        desc = self.entity_description
        if desc.slot is not None:
            slot_data = self.coordinator.data["ext_batteries"].get(desc.slot)
            if not slot_data:
                return False  # slot never seen
            return True
        if split_key_never_reported(desc, self.coordinator.data["attrs"]):
            return False
        return True

    def _charge_power_or_zero(self) -> int | None:
        """0 when the station cannot be charging, else None (publish what it sent).

        On a Mega 2 Pro dpid 21 keeps repeating its last charge figure after charging
        stops - measured 2026-12-10: 914 W for twenty minutes with the plug out, and 331
        for a whole idle stretch. The physics is in the other two fields: grid draw minus
        AC load is ~30 W when idle and equals the charge power when charging (914 + 54 =
        968, 317 + 60 = 377). So when that difference is below the model's margin, the
        station cannot be charging and 0 is the honest number.

        This never invents a charge figure: anything at or above the margin is published
        from the station's own dpid 21, untouched. Missing grid or load data also falls
        back to the station value, because absence is not evidence of idleness.
        """
        attrs = self.coordinator.data["attrs"]
        grid = attrs.get(22)
        load = attrs.get(5)
        if load is None:
            load = attrs.get(4)
        if not isinstance(grid, (int, float)) or not isinstance(load, (int, float)):
            return None
        imported = -grid            # grid reads negative while drawing from the wall
        if imported - load < self._charge_margin:
            return 0
        return None

    @property
    def extra_state_attributes(self) -> dict[str, object] | None:
        """Provenance and guard counters on the two entities that need them.

        Deliberately on the entity, not in the name: a number that is modelled
        must say so where someone clicks it, and a line that is being held
        flat by a guard must be tellable from a line that is genuinely flat.
        """
        if self.entity_description.key == "ac_inverter_self_use":
            return {
                "source": "modelled from the measured inverter loss curve, "
                          "not metered (protocol.inverter_overhead_w)",
            }
        if self.entity_description.key == "battery_reserve":
            return {
                "soc_rejected_total": getattr(
                    self.coordinator, "soc_rejected_total", 0
                ),
                "guard": "SoC outside 0-100% is dropped; last good value held",
            }
        return None

    @property
    def native_value(self) -> float | str | None:
        if self.coordinator.data is None:
            return None
        desc = self.entity_description
        if desc.key == "total_input_power" and self._charge_margin is not None:
            clamped = self._charge_power_or_zero()
            if clamped is not None:
                return clamped
        if desc.key == "battery_reserve":
            soc = average_pack_soc(
                self.coordinator.data["attrs"],
                self.coordinator.effective_ext_batteries(),
            )
            if soc is None:
                # Every SoC candidate in this update was impossible (the guard
                # in protocol.pack_soc_samples ate them all). Hold the last
                # good reading rather than publish a fabrication; the counter
                # below is what says it happened.
                return self._soc_hold
            self._soc_hold = soc
            return soc
        if desc.key == "stored_energy_wh":
            return stored_energy_wh(
                self.coordinator.product_series,
                self.coordinator.data["attrs"],
                self.coordinator.effective_ext_batteries(),
                self.coordinator.product_id,
            )
        if desc.key == "ac_power_inclusive":
            ac = self.coordinator.data["attrs"].get(5)
            if ac is None:
                return None
            ac = float(ac)
            # Bitmask attr 1 gates the overhead: switched off (or ECO-
            # asleep with no load) the inverter is not burning idle.
            enabled = bool(int(self.coordinator.data["attrs"].get(1, 0) or 0) & OUTPUT_AC_BIT)
            return round(ac + inverter_overhead_w(ac)) if enabled else round(ac)
        if desc.key == "ac_inverter_self_use":
            ac = self.coordinator.data["attrs"].get(5)
            if ac is None:
                return None
            # Same gate as AC Output + Inverter: with the outlets switched off
            # (or an ECO-asleep inverter) nothing is being burned, so the
            # honest answer is 0 W and not the idle constant.
            enabled = bool(int(self.coordinator.data["attrs"].get(1, 0) or 0) & OUTPUT_AC_BIT)
            return round(inverter_overhead_w(float(ac))) if enabled else 0
        if desc.key == "runtime_estimate":
            energy = stored_energy_wh(
                    self.coordinator.product_series,
                    self.coordinator.data["attrs"],
                    self.coordinator.data.get("ext_batteries"),
                    self.coordinator.product_id,
                )
            load = total_load_w(self.coordinator.data["attrs"])
            # TOTAL load, not net drain: the number answers "if the input
            # stopped right now, how long does the house run?" — which is
            # meaningful while charging too, and the owner wants a time
            # always, not a refusal. Owner decision 2026-10-19.
            # v1.4.15 "efficiency & truth": output registers do NOT include
            # the station's own awake-idle draw (measured 57 W on Guardian
            # V2, 2026-10-20 no-load day; invisible to every watt sensor).
            # Dividing by output alone flatters runtime by ~40% and at light
            # load pushes the answer past the 1-week honesty ceiling, so the
            # entity silently refuses where a correct number exists.
            if load is not None:
                load += awake_idle_draw_w(self.coordinator.product_series)
            minutes = runtime_estimate_minutes(energy, load)
            return _hm_text(minutes)
        if desc.key == "time_to_full":
            deficit = missing_energy_wh(
                self.coordinator.product_series,
                self.coordinator.data["attrs"],
                self.coordinator.data.get("ext_batteries"),
                self.coordinator.product_id,
            )
            # v1.4.23 OWNER-MATH PRIMARY (owner directive 2026-11-01: "it
            # should be simple - base it off usage and total input, we
            # don't need an hour of data to calculate this").  The
            # station's own inlet registers already answer the question:
            # everything flowing in (dpid 21 - solar, grid, whatever) minus
            # what the outputs take (dpid 4: AC + DC on the Mega 1, AC only on the Guardian) IS the charge
            # rate; one measured constant (protocol.CHARGE_PATH_EFFICIENCY,
            # fitted from the stored-Wh tank slope against net input on two
            # live Guardian sessions) turns it into pack-side watts.  No
            # history, no windows: correct on the first update of a charge
            # session, tracks cloud edges and load steps live.  The whole
            # meter/chord machinery below now runs ONLY as fallback for
            # series without a measured efficiency or when the inlet
            # registers themselves are silent.
            net_input_w = (
                (self.coordinator.data["attrs"].get(21) or 0)
                - (self.coordinator.data["attrs"].get(4) or 0)
            )
            charge_w = net_input_charge_rate_w(
                net_input_w, self.coordinator.product_series,
            )
            if charge_w is None:
                # True charge power = internal pack meter PLUS every
                # external pack's input meter.  On a stacked Guardian the
                # internal meter sits at 0 while 1.7 kW pours into the
                # external packs (owner-verified 2026-10-19) - reading only
                # attr 24 said 'not charging' mid-charge.  Sum every path
                # power can arrive by.
                main_in = self.coordinator.data["attrs"].get(24)
                exts = self.coordinator.data.get("ext_batteries") or {}
                ext_known = [ed for ed in exts.values() if isinstance(ed, dict)]
                ext_in = 0.0
                ext_reported = 0
                for ed in ext_known:
                    # Raw slot dicts are keyed by firmware attr numbers: 53
                    # is the pack's INPUT W (string keys like "input_power"
                    # live only in sensor descriptions, never here).
                    w = ed.get(53)
                    if isinstance(w, (int, float)) and not isinstance(w, bool):
                        ext_in += float(w)
                        ext_reported += 1
                any_ext = ext_reported > 0
                # v1.4.19: a PARTIAL pack set is not a charge rate.  The
                # station answers packs in turn, so a poll cycle in which
                # only one of three externals replied summed ~800 W while
                # the rack measurably took 2.9 kW - every such sample
                # printed an ETA 3-4x too long (field case 2026-10-23:
                # 10h42m shown against a 2h42m truth).  Only a COMPLETE set
                # may drive the meter fallback; otherwise the tank-slope
                # path alone decides, and we say 'measuring' if it cannot.
                meters_complete = (
                    main_in is not None
                    and ext_reported == len(ext_known)
                )
                charge_w = (
                    (float(main_in or 0.0) + ext_in) if meters_complete
                    else None
                )
                # Guardian quirk (field case 2026-10-21): the main unit's
                # internal pack input register (dpid 24) reports 0 W while
                # solar charging and its SoC climbs.  The pack's own SoC
                # slope is the honest pack-side stand-in, added exactly
                # once whatever the rack size.
                if charge_w is not None and (
                    ext_in > 0 or net_input_w > 0
                ) and (
                    self.coordinator.data["attrs"].get(24) or 0
                ) <= 0:
                    slope = soc_slope_w(
                        getattr(self.coordinator, "soc_samples", ()),
                        wh_per_battery_unit(self.coordinator.product_series,
                                            self.coordinator.product_id),
                    )
                    if slope:
                        charge_w += slope
                # v1.4.21: freeze the meter-only rate before the tank slope
                # takes over, so the clamped-register guard can weigh
                # physical watts against the inferred slope
                # (meter_priority_w).
                meters_w = charge_w
                # Field case 2026-10-22 night charge: the summed
                # instantaneous meters read 1.86 kW while the stored-Wh
                # tank demonstrably filled at 2.90 kW - the tank's own
                # slope stays primary over the meters.  Field case
                # 2026-10-24: pairwise slopes of the quantized staircase
                # were themselves the artifact; absorption_chord_w
                # integrates 46 Wh steps over a 7-30 min window instead.
                absorption = absorption_chord_w(
                    getattr(self.coordinator, "energy_samples", ())
                )
                if (
                    absorption is not None
                    and absorption > 0.0
                    and (ext_in > 0 or net_input_w > 0)
                ):
                    # v1.4.21: chord stays primary EXCEPT when complete
                    # pack-side meters out-run it by >2x + 400 W - the
                    # signature of clamped SoC/Wh registers.  An incomplete
                    # meter set never overrides (2026-10-22 case).
                    charge_w = meter_priority_w(
                        absorption,
                        meters_w if meters_complete else None,
                    )
                # v1.4.21 cold-start hole: no chord window yet AND an
                # incomplete meter set, yet the AC net input plainly shows
                # kilowatts flowing in - a provisional rate beats
                # `Measuring` for those first minutes.
                if (charge_w is None or charge_w <= 0.0) and absorption is None:
                    charge_w = cold_start_rate_w(net_input_w)
            # An ETA that leaps around is as useless as a wrong one: hold the
            # previous rate through single-sample artifacts and adopt a change
            # only once it repeats (see protocol.ttf_rate_hysteresis).
            charge_w, self._ttf_streak = ttf_rate_hysteresis(
                getattr(self, "_ttf_rate_w", None), charge_w,
                getattr(self, "_ttf_streak", 0),
            )
            self._ttf_rate_w = charge_w
            minutes = time_to_full_minutes(deficit, charge_w)
            if minutes is None:
                # Refusal is not silence: answer with WHY (owner rule
                # 2026-10-20: device-page 'unknown' is not acceptable UX).
                status = compute_battery_status(
                    self.coordinator.product_series,
                    self.coordinator.data["attrs"],
                    self.coordinator.data.get("ext_batteries"),
                    self.coordinator.product_id,
                )
                if status == "Full" or (deficit is not None and deficit <= 0.0):
                    return "Full"
                if status == "Charging":
                    # 'Nearly full' at 57% is a lie.  The honest rate source
                    # (tank slope) needs ~5 min of history after a reload or a
                    # reconnect; while it warms up, say exactly that rather
                    # than inventing an almost-full battery.
                    if deficit is None or deficit > 400.0:
                        return "Measuring"
                    return "Nearly full"
                return "Not charging"
            total = int(round(minutes))
            h, m = divmod(total, 60)
            return f"{h}h {m:02d}m" if h else f"{m}m"
        if desc.key == "reported_time_to_full":
            return reported_time_to_full(
                self.coordinator.data["attrs"].get(83),
                compute_battery_status(
                    self.coordinator.product_series,
                    self.coordinator.data["attrs"],
                    self.coordinator.data.get("ext_batteries"),
                    self.coordinator.product_id,
                ),
            )
        if desc.key == "battery_status":
            return compute_battery_status(
                self.coordinator.product_series,
                self.coordinator.data["attrs"],
                self.coordinator.data.get("ext_batteries"),
                self.coordinator.product_id,
            )
        if desc.slot is not None:
            lookup = desc.data_key if desc.data_key is not None else desc.attr
            raw = self.coordinator.data["ext_batteries"].get(desc.slot, {}).get(
                lookup
            )
        else:
            lookup = desc.data_key if desc.data_key is not None else desc.attr
            raw = self.coordinator.data["attrs"].get(lookup)

        if raw is None:
            if desc.key == "expansion_battery_count":
                return _derive_ext_count(self.coordinator.data.get("ext_batteries"))
            return None
        if desc.key == "expansion_battery_count":
            # dpid 51 exists but sometimes arrives as endianness garbage
            # (field: 167772160 == 0x0A<<24).  Trust firmware only when the
            # answer is possible; otherwise count reporting slots.
            from .protocol import sane_expansion_count
            sane = sane_expansion_count(raw)
            if sane is not None:
                return sane
            derived = _derive_ext_count(self.coordinator.data.get("ext_batteries"))
            return derived if derived is not None else None
        return desc.value_fn(raw) if desc.value_fn is not None else raw


# -- Expansion pack count -----------------------------------------------------

def _derive_ext_count(ext_batteries: dict | None) -> int | None:
    """Number of expansion packs that reported telemetry in the current update.

    The firmware exposes a pack count on dpid 51, but only answers it when that dpid
    is queried explicitly, and the coordinator queries just the settings dpids of the
    detected series -- so on this model the value never arrives and the entity would
    stay unknown.  The per-pack telemetry (dpids 53/54/78-80, slot-tagged by dpid 101)
    does arrive, so count the slots that carry data instead.

    This tracks hardware changes on its own: a third pack shows up as slot 2 on the
    next poll and the count becomes 3, and a pack that is switched off stops filling
    its slot dict (the coordinator rebuilds ``ext_batteries`` from scratch every
    update) so the count falls back.  Slot 1 is pre-seeded as an empty dict by the
    coordinator, which is why empty slots are not counted; an empty result is reported
    as unknown rather than a misleading zero.
    """
    if not ext_batteries:
        return None
    count = 0
    for slot, slot_data in ext_batteries.items():
        try:
            slot_no = int(slot)
        except (TypeError, ValueError):
            continue
        if slot_no >= 0 and slot_data:
            count += 1
    return count or None


# -- Platform setup -----------------------------------------------------------

# Sensors that only make sense on the "WP" firmware family (Guardian / D5 V2),
# where attr 23 packs the power of both DC inputs.  On every other model attr 23
# is a single wattage, so these two entities would sit unavailable forever.
# The two voltage sensors join the ban for the same reason and a sharper one:
# their data keys (11501/11502) are produced ONLY by the WP sequence reader's
# split of a packed dpid 115, so on a Mega the lookup can never hit - the
# entities would not merely sit idle, they would render `unknown` forever.
# On the ORIGINAL Guardian 6000 (oB6OKs, one Anderson input) dpid 115 is
# uncaptured: if it does not report 115 the pair is invisible (missing dpid);
# whether it reports one input's voltage or a packed pair is an open field
# question - see the V1 field-test checklist.
# Sensors whose attribute has only ever been seen on the Guardian / D5 V2 ("WP")
# firmware family, but which are not about the WP-only packed registers - so they
# get their own gate rather than joining the set above.
#
# reported_time_to_full (attr 83): observed counting down on the owner's Guardian
# 6000 V2 across four days of capture. Nothing in the Mega captures carries an
# attr 83 at all, so publishing the entity there would create a permanently
# Unknown sensor - the exact failure _WP_ONLY_SENSOR_KEYS exists to prevent.
_GUARDIAN_ONLY_SENSOR_KEYS = frozenset(
    {
        "reported_time_to_full",
    }
)


_WP_ONLY_SENSOR_KEYS = frozenset(
    {
        "dc_input_1_power",
        "dc_input_2_power",
        "dc_input_1_voltage",
        "dc_input_2_voltage",
        # nameplate Wh is only known for the guardian series (see protocol
        # .WH_PER_BATTERY_UNIT); a Mega would compute from a capacity we
        # never verified, so the trio must not exist there at all
        "stored_energy_wh",
        "runtime_estimate",
        "time_to_full",
        "battery_status",
        # the loss curve behind Inverter Self-Use was measured on a guardian
        # (owner's Guardian 6000 V2 + 9 battery-only nights). Absolute watts
        # do not scale to a 2.5 kWh unit, so a Mega gets no number at all
        # until there is a curve per series.
        "ac_inverter_self_use",
    }
)


def split_key_never_reported(desc, attrs: dict) -> bool:
    """True for a derived (split pseudo) data key the station never reported.

    dpid 23/115 splits produce synthetic keys (2301/2302, 11501/11502) that only
    exist when THIS product's firmware actually packs the pair. A Guardian 6000
    V1 with one Anderson input, or any firmware that never sends the packed
    dpid, would otherwise carry a permanent `unknown` entity - a sensor for a
    connector the machine does not have. Missing beats lying.
    """
    if desc.slot is not None or desc.data_key is None or desc.attr is None:
        return False
    if desc.data_key == desc.attr:
        return False
    return desc.data_key not in attrs


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up OUPES Mega sensor entities."""
    coordinator: OUPESMegaCoordinator = hass.data[DOMAIN][entry.entry_id]
    series = series_from_product_id(coordinator.product_id)

    def _resolve(desc: OUPESSensorDescription) -> OUPESSensorDescription:
        if desc.key == "dc_12v_output" and series in _CAR_PORT_POWER_NAMES:
            return replace(desc, name=_CAR_PORT_POWER_NAMES[series])
        rename = _PRODUCT_SENSOR_NAMES.get(coordinator.product_id, {})
        if desc.key in rename:
            return replace(desc, name=rename[desc.key])
        return desc

    # Add main device sensors immediately.
    wp_family = series == "guardian"
    if wp_family and str(entry.options.get(CONF_USER_ID) or "").strip():
        async_add_entities([OUPESPairingCodeSensor(coordinator, entry)])
    async_add_entities([
        OUPESStationOwnershipSensor(coordinator, entry),
        OUPESCloudFirmwareSensor(coordinator, entry),
        OUPESScheduledTasksSensor(coordinator, entry),
    ])
    # An attribute-backed sensor is created the first time its attribute actually carries a value,
    # not at setup. A model whose firmware omits a field therefore never shows it at all, instead of
    # showing `unknown` for ever (or, worse, showing it and hiding it an hour later).
    def _wanted(desc) -> bool:
        if not wp_family and desc.key in _WP_ONLY_SENSOR_KEYS:
            return False
        if not wp_family and desc.key in _GUARDIAN_ONLY_SENSOR_KEYS:
            return False
        # A field the series never sends is not created at all (UPS_UNSUPPORTED_KEYS).
        if series != "charger" and desc.key in _CHARGER_ONLY_SENSOR_KEYS:
            return False
        return not unsupported_on_series(series, desc.key)

    immediate = []
    deferred: dict[int, list] = {}
    for desc in SENSOR_DESCRIPTIONS:
        if not _wanted(desc):
            continue
        attr = getattr(desc, "attr", None)
        if attr is None:
            immediate.append(OUPESMegaSensor(coordinator, _resolve(desc), entry))
        else:
            deferred.setdefault(attr, []).append(desc)
    async_add_entities(immediate)

    pending: dict[int, list] = dict(deferred)

    def _add_seen_attrs() -> None:
        data = coordinator.data or {}
        attrs = data.get("attrs") or {}
        ready = [a for a in pending if attrs.get(a) is not None]
        if not ready:
            return
        batch = []
        for attr in ready:
            for desc in pending.pop(attr):
                batch.append(OUPESMegaSensor(coordinator, _resolve(desc), entry))
        if batch:
            async_add_entities(batch)

    _add_seen_attrs()
    entry.async_on_unload(coordinator.async_add_listener(_add_seen_attrs))

    # Ext-battery entities are created on-demand the first time each slot
    # number appears in coordinator data.  This way only batteries that are
    # actually connected to THIS unit are ever registered in HA.
    seen_slots: set[int] = set()

    def _add_new_slots() -> None:
        if not coordinator.data:
            return
        if series == "ups":
            # UPS 1200/1800 have no expansion port at all: per-slot entities would be six dead
            # `unavailable` rows (issue #7 follow-up, 2026-12-02).
            return
        new_slots = _slots_with_data(coordinator.data["ext_batteries"]) - seen_slots
        if not new_slots:
            return
        new_entities = [
            OUPESMegaSensor(coordinator, desc, entry)
            for slot in sorted(new_slots)
            for desc in _slot_descriptions(slot)
        ]
        seen_slots.update(new_slots)
        async_add_entities(new_entities)

    # Run once immediately (first refresh already completed by this point)
    # then re-run on every subsequent coordinator update.
    _add_new_slots()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_slots))

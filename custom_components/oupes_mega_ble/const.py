"""Constants for the OUPES Mega BLE integration."""
from __future__ import annotations

from datetime import timedelta

DOMAIN = "oupes_mega_ble"

# Config entry data keys
CONF_ADDRESS = "address"
CONF_NAME = "name"
CONF_DEVICE_ID = "device_id"
CONF_PRODUCT_ID = "product_id"

# How often to reconnect and pull a fresh telemetry snapshot
UPDATE_INTERVAL = timedelta(seconds=30)

# How long to keep showing the last known values after a failed poll before
# marking entities as unavailable. Covers transient BLE connection failures
# without hiding genuine device-off situations.
STALE_TIMEOUT = timedelta(minutes=15)

# How many seconds to hold the BLE connection collecting notifications per poll
SCAN_DURATION = 15.0

# Default minimum seconds between live pushes to Home Assistant in continuous
# mode. A burst of notifications is coalesced into one state-machine event per
# window; the last notification of a burst is never dropped (trailing-edge
# throttle). User-tunable per entry via CONF_LIVE_PUSH_INTERVAL (Configure);
# measured on a live station: 1 s and 2 s cost the same CPU to two decimals,
# and the station's own stream paces updates at ~2-3 s regardless.
LIVE_PUSH_MIN_INTERVAL = 1.0

# Max cold-probe retries per coordinator update cycle
MAX_ATTEMPTS = 5

# Config entry data key - the 10-character hex init token.
# Found at bytes 4-13 of BLE init packet 6 (from a btsnoop/PCAPdroid capture).
# On Guardian / D5 V2 stations this is md5(userId)[:10]: one key per account, shared by
# every station that account paired, not one key per device.
CONF_DEVICE_KEY = "device_key"

# Transport (owner, 2026-12-05). A station answers on two different channels and they fail
# independently: BLE (what this integration has always used, with the key dance and the
# tagged/untagged behaviour) and the station's own TCP server on port 5555, which speaks
# newline-delimited JSON keyed by the SAME attribute ids this integration already maps.
# The TCP channel was proven by a second integration working on the Mega family while BLE
# produced untagged frames that parse to nothing (issue #16, 2026-12-05). Entries default to
# BLE so nothing existing changes.
CONF_TRANSPORT = "transport"
TRANSPORT_BLE = "ble"
TRANSPORT_TCP = "tcp"
CONF_TCP_HOST = "tcp_host"
CONF_TCP_PORT = "tcp_port"
DEFAULT_TCP_PORT = 5555

# Config entry options - the cloud identity of the station's owner.  Only the
# firmware family that advertises the BLE name "WP" (Guardian / D5 V2 power
# stations, e.g. the Guardian 6000 V2) needs these: their AUTH frame embeds the
# owner's cloud openId and numeric userId, and the station refuses every other
# identity (it answers 03 80 01 01 01 and drops the link after ~4 s).  Legacy
# "TT" stations leave both empty and are unaffected.
# openId is read from the cloud device record, userId from the cloud login response.
CONF_OPEN_ID = "open_id"
CONF_USER_ID = "user_id"

# Where the stored identity came from: "local" (minted here, no cloud account),
# "cloud" (read from the vendor device record) or "manual" (typed in). A minted
# openId is indistinguishable from a vendor-assigned one by inspection - same
# length, same alphabet - so provenance has to be recorded rather than inferred.
# It is what lets the UI explain why a station is missing from a cloud account.
# The person has been shown the five-digit pairing code and confirmed they saved
# it. The code alone is enough to re-add a WP station (the key is md5(code)[:10]),
# so losing it means going back to the vendor app - and a factory-reset station
# accepts nothing the app did not write. Shown once during setup; a repair covers
# entries that predate this flag.
CONF_CODE_SAVED = "code_saved"

# Experimental gates (owner, 2026-12-05): per-entry switches, default OFF, for
# field-testing what makes a station answer tagged unicast frames instead of the
# untagged broadcast. Each gate is an independent hypothesis and none is on by
# default; diagnostics record which were on so a report says what was tested.
CONF_CLAIM_ON_CONNECT = "claim_on_connect"
CONF_FORCE_IDENTITY = "force_identity"
CONF_POKE_KEEPALIVE = "poke_keepalive"
# 4th gate (2026-12-05, issues #17/#18): send the app's TOKEN-bearing AUTH (opcode 0xA3) at
# connect. The app always has a token, so that is the frame it sends when it opens a station's
# device page - the one behaviour that has ever made a Mega answer with readable frames
# (an app session leaves the station emitting tagged frames for 10-15 s afterwards).
CONF_TOKEN_AUTH = "token_auth"
# 5th gate (2026-12-06, issue #18 Test A): also QUERY the telemetry dpids, not just the settings
# ones. The periodic query list is built from SERIES_SETTINGS, which for a Mega is 41/45/46/47/
# 49/58/63/105 - settings only. Telemetry (3/4/5/21/22/23/30/32) is assumed to be pushed, and on
# this firmware it never is, so we have never asked for it. Test A showed the station does answer a
# query with real values (attrs 1 and 105 applied) once a claim session is open - so ask.
CONF_QUERY_TELEMETRY = "query_telemetry"
# LAN session keeper (2026-12-06, issue #18): a station that has an app session ON THE NETWORK
# streams proper BLE telemetry to everyone; with no network session it answers BLE with an
# unreadable status block. Measured by the reporter: leaving the Cleanergy app open on wifi (phone
# Bluetooth OFF) made Home Assistant's BLE entities come alive - so the missing ingredient is on the
# network, not in a BLE frame. This option holds an equivalent session from HA and merges whatever
# it reads, read-only, while BLE keeps running on the same entry.
CONF_LAN_SESSION = "lan_session"
# The dpids the entity table publishes as readings. Kept here (not derived from ATTR_MAP, which is
# keyed by name strings) so the experiment asks for exactly this list and nothing else.
TELEMETRY_QUERY_DPIDS: tuple[int, ...] = (3, 4, 5, 21, 22, 23, 30, 32)
EXPERIMENTAL_GATES = (
    CONF_CLAIM_ON_CONNECT,
    CONF_FORCE_IDENTITY,
    CONF_POKE_KEEPALIVE,
    CONF_TOKEN_AUTH,
    CONF_QUERY_TELEMETRY,
)

CONF_IDENTITY_SOURCE = "identity_source"
IDENTITY_SOURCE_LOCAL = "local"
IDENTITY_SOURCE_CLOUD = "cloud"
IDENTITY_SOURCE_MANUAL = "manual"
IDENTITY_SOURCE_DERIVED = "derived"
# The binding key was computed as md5(userId)[:10] from an user ID rather
# than read from anywhere: see protocol.derive_device_key and
# docs/GUARDIAN-WP-BLE.md. Recorded so a later reader can tell a derived key from
# one that came off the vendor's servers.

# Config entry options key - whether to hold the BLE connection open permanently
# instead of polling every UPDATE_INTERVAL seconds.
CONF_CONTINUOUS = "continuous_connection"

# Config entry options - user-tuneable polling parameters (non-continuous mode).
CONF_POLL_INTERVAL = "poll_interval"        # seconds between polls (default 30)
# Opt-in: keep the Cleanergy account login in the config entry so the read-only cloud
# features (firmware status, scheduled-task list) can refresh without a prompt. Stored in
# .storage in plaintext, which is why it is off by default and never enabled silently.
CONF_REMEMBER_CLOUD = "remember_cloud_login"
CONF_CLOUD_EMAIL = "cloud_email"
CONF_CLOUD_PASSWORD = "cloud_password"
CONF_LIVE_PUSH_INTERVAL = "live_push_interval"  # live-push throttle, seconds (default 1)
CONF_STALE_TIMEOUT = "stale_timeout"        # minutes before marking unavailable (default 15)

# Debug: log unknown/interesting attr values to a CSV in the HA config dir.
# Also emits HA warnings for attr-78 middle-range mystery values.
CONF_DEBUG_ATTRS = "debug_attr_logging"

# Debug: log every raw BLE notification payload as hex to a separate CSV.
CONF_DEBUG_RAW = "debug_raw_logging"

# Attr-78 / attr-30 runtime cap (used in coordinator)
ATTR78_RUNTIME_MAX = 5940  # Default upper bound for runtime values (minutes) =
                           # 99 * 60 = 99 h. Values above this are clamped to
                           # this value rather than dropped, so sensors always
                           # show the cap instead of Unknown when firmware
                           # reports noise during charging/idle. Overridden
                           # per-device via CONF_RUNTIME_MAX in the options flow.

# Config entry option key - user-settable upper bound (minutes) for runtime attrs
# (attr 30 and attr 78). Values above this are filtered as firmware noise. Default: 6000.
CONF_RUNTIME_MAX = "runtime_max_minutes"


# -- Product model catalog ----------------------------------------------------
# Maps the 6-char ASCII product_id from BLE advertising to (model_name, series).
# Source: AppParams.java in Cleanergy APK v1.4.1.

MODEL_CATALOG: dict[str, tuple[str, str]] = {
    "O44A5o": ("Mega 1", "mega_1"),
    "YRWj81": ("Mega 2", "mega"),
    "EFDayi": ("Mega 3", "mega"),
    "JTEnK3": ("Mega 5", "mega"),
    "Hr9Uhd": ("Exodus 1200", "exodus"),
    "pba1j6": ("Exodus 1500", "exodus"),
    "IDaSL8": ("Exodus 2400", "exodus"),
    "gF7XRS": ("S024 Lite", "exodus"),
    "H99Evi": ("S1 Lite", "exodus"),
    "oB6OKs": ("Guardian 6000", "guardian"),
    "LtQmdj": ("Mega 2 Pro", "guardian"),
    "95haDY": ("D5 V2", "guardian"),
    "xLtGhT": ("S2 V2", "other"),
    "5cY3Mf": ("DC 800", "charger"),
    "zcWgyE": ("LP350", "lp"),
    "fckIgv": ("LP700", "lp"),
    "ZlD25j": ("PB300", "portable"),
    "uAsyax": ("UPS 1200", "ups"),
    "QWlryl": ("UPS 1800", "ups"),
    # Added 2026-12-01 from AppParams.java in Cleanergy 1.7.2 - the full PID table was read out of
    # the APK, and these entries were missing here. Series assignment is deliberately conservative:
    #   * D5 V2 Pro speaks the WP/guardian protocol like the D5 V2.
    #   * The S-series V2 boards follow S2 V2 (xLtGhT), which this catalog already files as "other".
    #   * 3-in-1 / IPS / HUB are not power stations in the Mega sense; "other" gives them the safe
    #     minimal setting set.
    # Names come from the app's own equipment pages. Capacities are NOT guessed - a model without a
    # nameplate entry simply has no stored-energy figure.
    "ZQMTK5": ("UPS 800", "ups"),
    "6DTHtk": ("S1 V2", "other"),
    "xieIXN": ("S3 V2", "other"),
    "mix0yI": ("S2 V2 Lite", "other"),
    "MM6KoE": ("S3 V2 Lite", "other"),
    "Zr1sys": ("D5 V2 Pro", "guardian"),
    "l3UwNs": ("IPS", "other"),
    "n7xO5X": ("3-in-1", "other"),
    "FpDHkX": ("3-in-1 Simple", "other"),
    "TmkCKn": ("HUB", "other"),
}


def model_name_from_product_id(product_id: str | None) -> str:
    """Return human-readable model name, or 'Power Station' if unknown."""
    if product_id and product_id in MODEL_CATALOG:
        return MODEL_CATALOG[product_id][0]
    return "Power Station"


def series_wants_identity(series: str | None) -> bool:
    """Whether this station family authenticates with an account identity.

    Only the WP family (Guardian / D5 V2) puts a user id inside its AUTH frames. A TT station
    (Mega family) gets the legacy sequence, and handing it an identity is not harmless: a Mega
    with a stored user id accepted the connection, answered 0 bytes and dropped it (issue #16,
    2026-12-04, fixed in 2.0.5). Everything that decides "should this entry carry an identity"
    goes through here, so the coordinator, the config flow and the tests cannot drift apart.
    """
    return (series or "").strip().lower() == "guardian"


def series_from_product_id(product_id: str | None) -> str:
    """Return the model series key, or 'unknown' if not in catalog."""
    if product_id and product_id in MODEL_CATALOG:
        return MODEL_CATALOG[product_id][1]
    return "unknown"

# Models whose "Total Input Power" (dpid 21) is really the AC charge power and keeps
# repeating its last value after charging stops. Value = the margin in watts.
#
# Measured on a Mega 2 Pro (`LtQmdj`), issue #41, 2026-12-10. Rear switch in ADJUST:
#   idle, plugged in, 54 W load  -> dpid 21 = 331 for 13 min, grid drew  84 W  (30 W overhead)
#   charging at 300 W, 60 W load -> dpid 21 = 317,            grid drew 377 W
#   charging at 900 W, 54 W load -> dpid 21 = 914,            grid drew 968 W
# So grid draw minus load is ~30 W when idle and equals the charge power when charging.
# The margin sits in that gap: far above the measured overhead, far below the lowest
# charge setting the app offers. It is a suppression rule only - when the arithmetic
# says charging IS happening, the station's own value is published unchanged.
#
# Deliberately keyed by product id, not by series: nothing here has been measured on a
# Guardian 6000, D5 V2 or D5 V2 Pro, and a series-wide rule would apply this Mega 2 Pro
# behaviour to units nobody has watched.
CHARGE_POWER_IDLE_MARGIN: dict[str, int] = {
    "LtQmdj": 60,   # Mega 2 Pro
}


def charge_power_idle_margin(product_id: str | None) -> int | None:
    """Margin in watts for this product id, or None when no rule applies to it."""
    return CHARGE_POWER_IDLE_MARGIN.get((product_id or "").strip())


# -- Per-series feature flags -------------------------------------------------
# Maps series key -> set of setting DPID numbers the series is known to support.
# Source: StandByTimeoutFragment, ECOFragment, S2_V2SettingFragment, etc.
# in the decompiled Cleanergy APK.
#
# DPID numbers are from the *settings* namespace (distinct from telemetry attrs):
#   41 = screen timeout, 45-49 = standby timeouts, 58 = breath light,
#   63 = silent mode, 110-113 = ECO mode (Exodus only).
# "unknown" series gets a conservative safe set.

# Mega series (1/2/3/5): settings exposed by S2_V2SettingFragment.  No ECO mode.
# Anderson port on Mega units is a CHARGING INPUT only, not an XT90 output.
_MEGA_SETTINGS: frozenset[int] = frozenset({
    41,   # screen/display timeout
    45,   # machine standby timeout
    46,   # WiFi standby timeout
    47,   # USB/car standby timeout
    49,   # AC standby timeout
    58,   # breath light
    63,   # silent mode
    105,  # charge mode (fast/slow)
})

# Guardian series: same as Mega but also has a physical XT90 DC output port.
_GUARDIAN_SETTINGS: frozenset[int] = _MEGA_SETTINGS | frozenset({
    48,   # XT90 standby timeout (Guardian has 12V/24V XT90 output; Mega does not)
    # Energy Management (2026-11-27, confirmed by walking the value in the app):
    # 66 = Lower Discharge Limit %, 67 = Upper Charge Limit %. Both read back over
    # Cmd2 - 67 tracked 90 -> 95 -> 82 -> 95 as the slider was moved - and the app's
    # Settings > Energy Management screen shows the same two numbers.
    # 60 = Energy Backup reserve % (proven 2026-11-28 23:31: 5 -> 25 with the app's
    # slider). The toggle above it writes NO register in 60-160, so the on/off lives
    # outside that range or in the cloud; the percentage is queried for observation.
    # 106 = AC charging power (W) - PROBE 2026-11-28: yesterday's map read 900 while the
    # app showed 1800 W. Queried now so the value can be diffed against the app's slider
    # while the rear switch is in Adjust mode. 113 mirrors it.
    106,
    113,
    60,
    64,   # Night Mode on/off (2026-11-27: proven on -> 64 = 1, and 63 goes to 1 too)
    65,   # Night Mode window, DECODED 2026-11-27: (end << 16) | start, both minutes
    #       from midnight. App 23:10-00:30(+1) -> 1,967,470 = (30 << 16) | 1390 exactly.
    #       Earlier 88,212,795 = start 22:19 / end 22:26. Exposed read-only for now.
    66,
    67,
    # 27 = output port memory bitmask (proven 2026-11-27: 3 -> 0 -> 3 with the
    # app's Advanced toggle; bit0/bit1 = AC/DC memory, the app writes both at
    # once). Queried so the value is on the device page; not yet a switch, because
    # the platform writes 0/1 and this register needs 3/0.
    27,
    # ECO (110-115) deliberately NOT enabled here, 2026-11-27: the Cleanergy app's
    # Settings screen on a Guardian 6000 V2 offers Energy Management, Scheduled
    # Tasks, AC Charging Power, Standby Time, Breathing Light, Silent Mode, Night
    # Mode and the Advanced block - no ECO section at all. Enabling 110-115 made six
    # entities appear reading 600 W against a declared 0-100 W range and a 1 s
    # auto-off delay, i.e. the DPIDs are answering with something else on this
    # firmware. Do not re-enable without a capture of the app writing them.
})

# Exodus series: ECO mode visible in DeviceSettingFragment for Hr9Uhd/pba1j6/IDaSL8.
_EXODUS_SETTINGS: frozenset[int] = frozenset({
    41,   # screen/display timeout
    58,   # breath light
    63,   # silent mode
    105,  # charge mode (fast/slow)
    110,  # AC ECO switch
    111,  # AC ECO threshold
    112,  # DC ECO switch
    113,  # DC ECO threshold
})

# Keys the "ups" series (UPS 1200 / UPS 1800) never reports. Its payload carries none of the
# output-status bitfield (attr 1), grid/solar/total input, DC 12V or the expansion count, so the
# entities read `unknown` for ever - akessel56's v1.4.35 report, unchanged since v1.4.23.
# They are not created on that series at all: an entity a model cannot report is noise, and asking
# the user to enable it is worse. No UPS 1800 evidence yet - restrict here if it turns out to
# differ.
# How many successful polls an attribute-backed entity may go without its attribute ever appearing
# before setup retires it (disabled, not deleted). At the 30 s default that is two hours - long
# enough that a station which reports a field rarely still gets counted, short enough that a new
# model looks clean the same morning it is added.
# Two conditions, both required: at least this many successful polls AND at least
# AUTO_RETIRE_MIN_MINUTES of uptime. The count alone is not a clock - with continuous connection the
# bridge pushes about once a second, so 240 "polls" could be four minutes rather than two hours.
AUTO_RETIRE_AFTER_POLLS = 20
AUTO_RETIRE_MIN_MINUTES = 60
# The device must still be reporting: retiring fields from a station that has been unreachable for
# two hours would judge it on a partial view. This is the freshness gate, in minutes.
AUTO_RETIRE_MAX_STALE_MINUTES = 10


UPS_UNSUPPORTED_KEYS: frozenset[str] = frozenset({
    "ac_output",              # binary sensor + switch
    "dc_output",
    "dc12v_output_switch",
    "usb_output",
    "usb_output_switch",
    "dc_12v_output",
    "expansion_battery_count",
    "grid_input_power",
    "solar_input_power",
    "total_input_power",
})


# DC 800 / alternator chargers are not power stations: they have no AC, USB or 12 V output
# to switch and no station settings. Measured on issue #50 (2026-12-14): the unit streams
# dpids 2, 10, 66, 84, 105 and an unmapped block 201-218, and never answers the station
# settings, so the generic series left eleven entities on `unknown` forever. The station
# switches and numbers are already filtered by an empty SERIES_SETTINGS row; this set
# covers the output switches and binary sensors, which are not.
CHARGER_UNSUPPORTED_KEYS: frozenset[str] = frozenset({
    # output switches and binary sensors
    "ac_output_switch",
    "dc12v_output_switch",
    "usb_output_switch",
    "ac_output",
    "dc_output",
    "usb_output",
    # the port power/voltage sensors
    "ac_output_power",
    "total_output_power",
    "dc_12v_output",
    "usb_a_output",
    "usb_c_output",
    # every power-station setting entity. A charger had some of these created while it was
    # still filed under "other" (issue #50, 2026-12-17: the hide pass left Silent Mode, Breath
    # Light, Screen Timeout, Machine Standby and AC Output Standby as Unavailable rows).
    # The charger's real controls (charger_* keys) are deliberately NOT listed here.
    "ac_charge_power",
    "ac_eco_mode",
    "ac_eco_threshold",
    "ac_eco_time",
    "ac_standby",
    "breath_light",
    "dc_eco_mode",
    "dc_eco_threshold",
    "dc_eco_time",
    "energy_backup_reserve",
    "lower_discharge_limit",
    "machine_standby",
    "night_mode",
    "output_port_memory",
    "screen_timeout",
    "silent_mode",
    # the beta.8 name of dpid 202 (renamed to start_work_active in beta.9): an orphan row from
    # that rename can remain when the new unique_id already exists (issue #50, 2026-12-18)
    "reverse_charge_active",
    "upper_charge_limit",
    "usb_car_standby",
    "wifi_standby",
    "xt90_standby",
})


def unsupported_on_series(series: str, key: str) -> bool:
    """True when *key* is known to be absent from that series' payload."""
    if series == "ups":
        return key in UPS_UNSUPPORTED_KEYS
    if series == "charger":
        return key in CHARGER_UNSUPPORTED_KEYS
    return False


# DC 800 / charger series: the dpids the vendor app writes directly, so number / switch entities
# can be offered for them. Kept separate from SERIES_SETTINGS["charger"] (empty on purpose: the
# coordinator queries no station settings for this series): these only say which writable
# entities exist, not what gets queried.
#   202  Start Work on/off (experimental: the app may use a command frame instead of a write)
#   208  Maximum Output Power (W)
#   209  Starting Voltage (V)
#   218  Standby Timeout (min)
CHARGER_WRITABLE_DPIDS: frozenset[int] = frozenset({202, 208, 209, 218})


def series_supports_key(series: str, key: str) -> bool:
    """False when that series must not create *key* at all."""
    return not unsupported_on_series(series, key)


SERIES_SETTINGS: dict[str, frozenset[int]] = {
    # mega_1 uses the same settings as mega but is a separate key so that
    # binary_sensor.py / switch.py can give bit2 a different name:
    #   mega_1 -> "USB Output"  (bit2 is USB-A/C only, no Anderson port)
    #   mega   -> "Anderson & USB Output"  (bit2 controls Anderson+USB together)
    "mega_1":   _MEGA_SETTINGS,
    "mega":     _MEGA_SETTINGS,
    "exodus":   _EXODUS_SETTINGS,
    "guardian": _GUARDIAN_SETTINGS,
    "lp":       frozenset({41, 45, 47, 49, 58, 63}),  # no XT90, no ECO
    "portable": frozenset({41, 45, 47, 49, 58, 63}),
    "ups":      frozenset({41, 45, 49, 58, 63}),
    # A DC 800 / alternator charger answers none of the station settings (its own block is
    # dpids 201-218, still unmapped), and an empty row means neither the setting switches
    # nor the numbers are created for it - see CHARGER_UNSUPPORTED_KEYS for the rest.
    "charger":  frozenset(),
    "other":    frozenset({41, 45, 49, 58, 63}),
    "unknown":  frozenset({41, 45, 49, 58, 63}),  # safe minimal set
}

def entity_uid(entry, key: str) -> str:
    """Stable unique_id for an entity: the station's Bluetooth address, not the config entry id.

    Measured 2026-12-04: every entity used ``f"{entry.entry_id}_{key}"``, so deleting the config
    entry and adding it again produced brand-new entities and renamed all of them, which broke 112
    references in the house config. The device registry row survives a re-add (its identifier is the
    MAC), so the MAC is the durable half of the pair - use it here and a re-add regenerates the same
    unique_ids, which lets Home Assistant restore the same entity ids.

    Callers pass the entry so the address can be read once; nothing else about the entry is used.
    """
    address = str(entry.data.get(CONF_ADDRESS, "") or "").strip().upper()
    return f"{address}_{key}" if address else f"{entry.entry_id}_{key}"


def migrate_uid(unique_id: str, entry_id: str, address: str) -> str | None:
    """Return the new unique_id for a legacy entry-id-based one, or None if nothing to do.

    Pure function so the migration can be tested without Home Assistant. Legacy ids look like
    "<entry_id>_<key>"; the new form is "<MAC>_<key>".
    """
    if not unique_id or not address:
        return None
    prefix = f"{entry_id}_"
    if not unique_id.startswith(prefix):
        return None
    return f"{address.strip().upper()}_{unique_id[len(prefix):]}"

# ---------------------------------------------------------------------------
# Object-id stability (2026-12-04)
#
# Entity ids are slugs of the *display name*, so renaming an entity between releases moves its id -
# and every user's automations, dashboards and history references with it. Measured on this install:
# ten entities moved between 1.4.41 and 2.0.0 (three of them found only on a dashboard as "Entity not
# found"), because their names were improved and the ids followed.
#
# The map below is the repair, and the contract: current object id suffix -> the suffix users
# already have. On setup, an entity whose id matches the key is renamed back to the value, so a
# re-add (which recreates ids from today's names) ends up with the ids the user's config expects.
#
# If a future release renames an entity again, it MUST add an entry here - the guard test fails
# otherwise, which is the only thing that stops this class of breakage recurring.
CURRENT_TO_LEGACY_OBJECT_ID: dict[str, str] = {
    # sensor / number
    "battery_limit_discharge_lower": "lower_discharge_limit",
    "battery_limit_charge_upper": "upper_charge_limit",
    "runtime_left": "estimated_runtime_left",
    "time_to_full_estimated": "estimated_time_to_full",
    "dc_total_input_power": "solar_input_power",
    "car_12v_power": "dc_12v_output",
    "inverter_self_use": "inverter_self_use",
    # switch
    "dc_output": "car_port",
}


def legacy_object_id_suffixes() -> dict[str, str]:
    """The map without the entries that are already identical (kept for the guard test)."""
    return {cur: old for cur, old in CURRENT_TO_LEGACY_OBJECT_ID.items() if cur != old}

"""DataUpdateCoordinator that manages the BLE connection to an OUPES Mega."""
from __future__ import annotations

import asyncio
import csv
import hashlib
import logging
import threading as _threading
import time as _time
import traceback as _traceback
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

from bleak import BleakClient
from bleak.exc import BleakError
from bleak_retry_connector import establish_connection

from homeassistant.components.bluetooth import async_ble_device_from_address
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .cloud_api import (
    async_cloud_login_info,
    async_cloud_refresh_token,
    async_fetch_bound_devices,
    async_fetch_firmware_status,
    async_fetch_timing_list,
)
from .cloud_parse import ota_is_newer, parse_ota_manifest, parse_timing_list, timing_summary
from .const import (
    ATTR78_RUNTIME_MAX,
    CONF_CLAIM_ON_CONNECT,
    CONF_CLOUD_EMAIL,
    CONF_CLOUD_PASSWORD,
    CONF_DEVICE_KEY,
    CONF_FORCE_IDENTITY,
    CONF_LAN_SESSION,
    CONF_POKE_KEEPALIVE,
    CONF_QUERY_TELEMETRY,
    CONF_REMEMBER_CLOUD,
    CONF_TOKEN_AUTH,
    CONF_TCP_HOST,
    CONF_TCP_PORT,
    DEFAULT_TCP_PORT,
    TRANSPORT_BLE,
    TRANSPORT_TCP,
    DOMAIN,
    LIVE_PUSH_MIN_INTERVAL,
    TELEMETRY_QUERY_DPIDS,
    MAX_ATTEMPTS,
    SCAN_DURATION,
    SERIES_SETTINGS,
    model_name_from_product_id,
    series_from_product_id,
    series_wants_identity,
)
from .claim_seq import (
    POKE_KEEPALIVE,
    POKE_KEEPALIVE_FIRST,
    build_app_claim_sequence,
)
from .tcp_transport import (
    OupesTcpAuthError,
    async_poll as async_tcp_poll,
    stream as async_tcp_stream,
)
from .protocol import (
    build_config_net_info_token,
    build_init_sequence,
    build_query_commands,
    ATTR_MAP,
    SETTING_DPIDS,
    EXT_BATTERY_ATTRS,
    EXT_BATTERY_MAP,
    KEEPALIVE_FIRST_DELAY,
    KEEPALIVE_INTERVAL,
    KEEPALIVE_PKT,
    POKE_RESEND_TICKS,
    NOTIFY_CHAR_UUID,
    PACK_SOC_HOLD_S,
    SOC_PLAUSIBLE_MAX,
    SOC_PLAUSIBLE_MIN,
    WRITE_CHAR_UUID,
    merge_held_pack_socs,
    pack_soc_samples,
    parse_ble_packet,
    parse_packet_sequence,
    product_uses_packed_power,
    stored_energy_wh,
    build_output_command,  # noqa: F401 - re-exported for switch.py
)

_LOGGER = logging.getLogger(__name__)

# Type alias for the data dict stored in coordinator.data
# {"attrs": dict[int,int], "ext_batteries": dict[int,dict[int,int]]}
OUPESData = dict


_SAMPLE_MEMORY: dict[str, tuple[deque, deque]] = {}
# v1.4.19: (soc_samples, energy_samples) per device address, kept process-wide.
# A config-entry reload builds a brand-new coordinator whose deques start empty,
# which blinded absorption_ewma_w for ABSORPTION_MIN_SPAN_S (5 min) and handed
# time_to_full to the instantaneous meters - 3-4x too slow (field case
# 2026-10-23).  An hour of (ts, Wh) pairs costs a few KB; sample timestamps are
# time.monotonic(), so a cache from a previous HA process fails the window check
# and is discarded rather than trusted.


def disconnect_reason_name(reason: int | None) -> str:
    """Human name for an HCI disconnect reason, so a diagnostics file answers the question.

    A link can end because the station hung up (0x13) or because the radio stopped hearing it
    (0x08 supervision timeout); the first is the station's decision, the second is range or a
    wedged proxy. Issue #51 (2026-12-14, "it goes to sleep after ten minutes") could not be
    told apart from its diagnostics because the reason was never recorded.
    """
    if reason is None:
        return ""
    return _DISCONNECT_REASONS.get(reason, f"unknown (0x{reason:02x})")


_DISCONNECT_REASONS: dict[int, str] = {
    0x05: "authentication failure",
    0x06: "PIN or key missing",
    0x08: "supervision timeout (radio lost the link)",
    0x13: "remote user terminated (the station hung up)",
    0x16: "local host terminated (we closed it)",
    0x22: "LMP response timeout",
    0x3B: "unacceptable connection parameters",
    0x3E: "connection failed to establish",
}


def is_refusal(pkt: bytes) -> bool:
    """True if *pkt* is the station's refusal frame (`01/03 80 01 01 01`).

    Measured 2026-12-03 on a Guardian 6000 V2: a station holding a pair it did not
    receive from this entry answers the AUTH with this frame and drops the link
    2.0-2.7 s after connecting. Nothing else produces it, and it used to surface as
    nothing but 62 unavailable entities.
    """
    return (
        len(pkt) >= 5
        and pkt[0] in (0x01, 0x03)
        and pkt[1] == 0x80
        and pkt[2] == 0x01
        and pkt[3] == 0x01
        and pkt[4] == 0x01
    )


class OUPESMegaCoordinator(DataUpdateCoordinator):
    """Polls one OUPES Mega device via BLE on a fixed interval.

    Each poll: connect -> 1.8s GATT delay -> subscribe -> init sequence ->
    collect notifications for SCAN_DURATION seconds (with keepalives) ->
    disconnect -> store data.

    Cold-probe drops (device disconnects in <2 s with no data) are retried
    up to MAX_ATTEMPTS times - this matches normal Cleanergy app behaviour.
    """

    # Attrs recognised by the protocol (used to detect unknown attrs in debug mode)
    _KNOWN_ATTRS: frozenset[int] = frozenset(ATTR_MAP) | frozenset(EXT_BATTERY_MAP) | SETTING_DPIDS | {101}

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        name: str,
        *,
        device_key: str = "bd236b1695",
        product_id: str = "",
        open_id: str = "",
        user_id: int = 0,
        continuous: bool = False,
        poll_interval_seconds: int = 30,
        live_push_interval_seconds: float = LIVE_PUSH_MIN_INTERVAL,
        stale_timeout_minutes: int = 15,
        debug_attrs: bool = False,
        debug_raw: bool = False,
        runtime_max_minutes: int = ATTR78_RUNTIME_MAX,
        entry_id: str = "",
        entry=None,
        transport: str = TRANSPORT_BLE,
        tcp_host: str = "",
        tcp_port: int = DEFAULT_TCP_PORT,
        device_id: str = "",
    ) -> None:
        effective_interval = timedelta(seconds=poll_interval_seconds)
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{address}",
            update_interval=effective_interval,
        )
        self.address = address
        # Kept for both transports: the TCP subscription authenticates with device_key,
        # and the BLE init sequence builds from it.
        self.device_key = device_key
        # Transport (owner, 2026-12-05): "ble" is the original path and the default, so a
        # stored entry keeps behaving exactly as before. "tcp" talks to the station's own
        # server instead (see tcp_transport.py) - the same attribute ids, a different wire.
        self.transport = transport or TRANSPORT_BLE
        self.tcp_host = tcp_host
        self.tcp_port = int(tcp_port or DEFAULT_TCP_PORT)
        self.device_id = device_id
        # LAN session keeper: an optional second channel that holds the network session the
        # station needs before it streams proper BLE telemetry (issue #18, 2026-12-06).
        self._lan_task: asyncio.Task | None = None
        self.lan_session_stats: dict = {
            "enabled": False, "connected": False, "messages": 0, "attributes": 0,
            "connects": 0, "disconnects": 0, "last_close": "", "last_error": "", "host": "",
            # Which dpids the LAN channel has answered with (numbers only, never values).
            # Issue #18: over a whole night the expansion pack barely appeared on Bluetooth, and the
            # open question is whether the LAN replies carry it while we publish nothing from that
            # channel (2.0.20). One report with both lists side by side settles it.
            "dpids": set(),
        }
        # Attributes that have appeared at least once, and how many polls have succeeded. Used to
        # retire entities for fields this firmware never sends (see AUTO_RETIRE_AFTER_POLLS).
        self.seen_attrs: set[int] = set()
        self.polls_seen = 0
        self.started_at = datetime.now()
        self.device_name = name
        self.product_id = product_id
        self.open_id = open_id
        self.user_id = user_id
        self.model_name = model_name_from_product_id(product_id)
        self.product_series = series_from_product_id(product_id)
        # Whether this device's packed-power dpids may be split whatever the combined
        # value reads.  Derived from the product id only, so an idle station reading 0 on
        # a packed field publishes 0 W + 0 W instead of two Unknown sensors.  Unknown
        # product ids keep the old magnitude-only behaviour, which can never invent a
        # split it has no evidence for.
        self.packed_certain = product_uses_packed_power(product_id)
        self.last_successful_poll: datetime | None = None
        # Set when the station answers an AUTH with its refusal frame (03 80 01 01 01).
        # Measured 2026-12-03: a station holding a pair it did not get from this entry
        # refuses every single poll, the link drops in 2.0-2.7s, and every entity goes
        # unavailable with nothing in the UI saying why. That silent shape cost a whole
        # evening, so it now raises a repair issue instead.
        self.refusal_seen = False
        # Who the station currently accepts: "home_assistant" once we get telemetry,
        # "vendor_app_or_other" when it answers 03 80 01 01 01, "unknown" before either.
        # Read-only: this is derived from the station's own answers, never written to it.
        self.station_ownership: str = "unknown"
        # Read-only cloud mirror: filled only when the owner opted in to storing the
        # account login. Nothing here is written back to the cloud or the station.
        self.cloud_firmware_version: str | None = None
        self.cloud_update_available: bool | None = None
        self.cloud_firmware_targets: list[dict] = []
        self.cloud_tasks: list[dict] = []
        self.cloud_tasks_seen: bool = False
        self.cloud_last_sync: datetime | None = None
        # One session per account: reuse and refresh this instead of logging in each time,
        # otherwise every refresh logs the owner out of the Cleanergy app.
        self._cloud_token: str | None = None
        self.entry_id = entry_id
        self.entry = entry
        self._refusal_issue = f"station_refuses_key_{entry_id}" if entry_id else None
        # Whether the repair issue is currently on screen. The poll path only raises it once per
        # failed update; the continuous path asks every tick, so it needs to know not to re-create
        # an issue that is already there (and to clear it when the station starts answering).
        self._refusal_issue_active = False
        self.stale_timeout = timedelta(minutes=stale_timeout_minutes)
        self._pending_command: bytes | None = None
        # Set by queue_command() so the continuous keepalive loop wakes at once instead of
        # sleeping out the rest of KEEPALIVE_INTERVAL before sending the write (issue #51,
        # 2026-12-16: a switch toggle was overwritten before the command ever went out).
        self._command_event = asyncio.Event()
        # Only the WP family (Guardian / D5 V2) authenticates with the account-bound
        # config-net-info frames. A TT station (Mega family) gets the legacy sequence, and
        # sending it AUTH frames is not harmless: measured 2026-12-04 from a user report,
        # a Mega with a stored user id accepted the connection, answered 0 bytes, and
        # dropped it (diagnostics: connects 2, keepalives 2, notifications 0, bytes_rx 0).
        # Upstream never stores a user id for a TT install because its flow only asks for
        # one on the WP path; this fork mints an identity for every station, so the
        # filter has to live here as well as being absent in the flow.
        #
        # The sequence is NOT built here any more. Deciding it from the product-id catalog
        # alone meant that any model missing from MODEL_CATALOG was treated as "not WP" and
        # handed the TT sequence - which is how a Guardian with a temporarily unlisted
        # product id was sent eleven TT AUTH frames for eight minutes on 2026-12-10, after
        # which it stopped streaming telemetry (issue #41). The advertised family is now
        # consulted as well, at the moment of connecting, where the station's own name is
        # available: build via init_sequence_for().
        self._device_key = device_key
        self._force_identity = bool(self.entry.options.get(CONF_FORCE_IDENTITY, False))
        # "WP" / "TT" from the advertisement, cached once a device was seen.
        self._advertised_tag: str = ""
        self._auth_path_refused = False
        self._continuous = continuous
        # The BLE client currently held open by the continuous task, so a
        # shutdown can close it explicitly. BLE proxies expose a small fixed
        # number of connection slots; a link left open across an HA restart
        # wedges the proxy for every BLE device in the house (field-measured
        # with a Guardian and a Yale lock both failing to connect after
        # repeated HA reloads).
        self._active_client: BleakClient | None = None
        self._live_push_interval = max(1.0, float(live_push_interval_seconds))
        self._live_data: OUPESData | None = None
        # (monotonic_ts, main-pack SoC %) - feeds protocol.soc_slope_w when
        # the internal-pack input register reports 0 while the pack charges.
        self.soc_samples: deque = deque(maxlen=240)
        # (monotonic_ts, total_stored_wh) - feeds protocol.absorption_ewma_w,
        # the honest time-to-full rate: what the Wh tank actually swallowed.
        self.energy_samples: deque = deque(maxlen=120)
        # slot -> (monotonic_ts, last reported dpid 79 SoC).  Keeps one missed
        # BLE answer from dropping a whole pack out of the aggregate sensors
        # (see protocol.merge_held_pack_socs; field case -8.9 kWh single-sample
        # dropout, 2026-10-24 charge soak).
        self._pack_soc_hold: dict[int, tuple[float, int]] = {}
        # Per-pack telemetry arrives far less often than a poll: measured on issue #18 (2026-12-06),
        # 10 expansion-pack frames in eight minutes, while polls ran every 10 s. Each poll built a
        # fresh ext_batteries dict, so the pack's entities flipped to Unavailable between frames
        # even though the data was fine. Hold the last values for the same window as the stale
        # timeout, which is what "stale" already means for every other sensor.
        self._ext_battery_hold: dict[int, tuple[float, dict[int, int]]] = {}
        # Attributes Bluetooth has ever produced. The LAN channel disagrees with it on Battery
        # Charge - 32 % over TCP while every BLE frame in the same run says 100 % - and setdefault
        # was not enough, because a poll that happens to omit an attribute let the LAN value in and
        # it survived until the next BLE frame. A value Bluetooth has ever reported wins outright.
        self._ble_attrs_seen: set[int] = set()
        # Last value of every attribute, with the time it was last seen. The station drops a BLE
        # connection every 28.2 s - measured across five of issue #18's captures, identically with
        # the vendor app open or closed - so a reconnect is normal operation, not an error. Each
        # new connection used to start from an empty snapshot, which made every sensor blink to
        # Unavailable for most of each cycle. Values are carried across reconnects and expire on the
        # stale timeout, so nothing older than that is ever presented as current.
        self._attr_hold: dict[int, tuple[float, int]] = {}
        # How many SoC values the plausibility guard has refused since HA
        # started (see protocol.SOC_PLAUSIBLE_MAX). Published as an attribute
        # on Combined Battery Reserve: a line held flat by the guard and a
        # genuinely flat battery look identical otherwise.
        self.soc_rejected_total: int = 0
        # Inherit the previous coordinator's history for this address so a
        # reload does not restart the 5-minute blind window (see _SAMPLE_MEMORY).
        _mem = _SAMPLE_MEMORY.get(str(address))
        if _mem is not None:
            self.soc_samples, self.energy_samples = _mem
        _SAMPLE_MEMORY[str(address)] = (self.soc_samples, self.energy_samples)
        self._continuous_task: asyncio.Task | None = None
        # Build Cmd2 query packets that read this device's supported settings.
        # Split into small batches (7 DPIDs each) matching the Cleanergy app.
        series = series_from_product_id(product_id)
        if series == "guardian" and not user_id:
            # A Guardian / D5 V2 answers an AUTH frame that carries no account
            # identity at all, then drops the link about four seconds later - which
            # otherwise reads as a range or pairing problem.
            #
            # The openId is deliberately not part of this test. On the unit this was
            # measured on, the station streams telemetry with that field zero-filled
            # and refuses the frame only when the userId is wrong, so warning about a
            # missing openId sent people to capture a value the station never reads.
            _LOGGER.warning(
                "%s (%s) is a Guardian / D5 V2 ('WP') station: it authenticates "
                "against the account it was paired with in the Cleanergy app. Set the "
                "user ID during setup (or in the integration options), "
                "otherwise the station will answer and then drop the link after a "
                "few seconds",
                name,
                address,
            )
        supported_dpids = sorted(SERIES_SETTINGS.get(series, frozenset()))
        self._settings_query_pkts: list[bytes] = (
            build_query_commands(supported_dpids) if supported_dpids else []
        )
        # Experimental (2026-12-06): the dpids that carry the readings, which this integration
        # has never asked for on any family - it waits for them to be pushed. A station that only
        # answers queries therefore looks permanently silent.
        self._telemetry_query_pkts: list[bytes] = (
            build_query_commands(TELEMETRY_QUERY_DPIDS)
            if self.entry and self.entry.options.get(CONF_QUERY_TELEMETRY)
            else []
        )
        # Link telemetry, so a diagnostics download can answer the questions a maintainer
        # otherwise has to ask for: is the link up, is anything arriving, is what arrives
        # parseable. Measured need 2026-12-04 - a report showed 39 silent entities and the file
        # could not say whether the station was silent, unparseable or disconnected.
        # Plain ints/counters only: no payloads, nothing that identifies the owner.
        self.link_stats: dict = {
            "connected": False,
            "connects": 0,
            "reconnects": 0,
            "keepalives": 0,
            "pokes": 0,
            "disconnects": 0,
            "link_up_since": None,
            "notifications": 0,
            "bytes_rx": 0,
            "sequences_parsed": 0,
            "sequences_empty": 0,
            "values_applied": 0,
            "opcodes": {},
            "last_error": "",
            "last_notification_ago_s": None,
            "link_uptime_s": None,
            "last_disconnect_after_s": None,
            # Why the controller says the link ended, when bleak reports a reason: the
            # difference between "the station hung up" (0x13) and "the radio lost it"
            # (0x08 supervision timeout) decides whether the fix is ours or the station's.
            # Issue #51 (2026-12-14) could not be answered from the file because this was
            # not recorded.
            "last_disconnect_reason": None,
            "last_disconnect_reason_name": "",
            # Last frames the station actually sent, hex, newest last. RX only: the pairing
            # credentials (user id, key, openId) only ever travel host -> station, so a
            # received frame cannot carry them. This exists because a 2026-12-05 report had
            # frames arriving that the parser rejected, and the only way to see the wire
            # format was to make the user enable a CSV log and hunt for a file.
            "recent_rx": [],
            # What we sent and what came back, in order, labels and sizes only. TX payloads are
            # deliberately not recorded: the init frames carry the user id and key. This is what a
            # maintainer needs to see which of our frames a station answers - previously that
            # required asking the user to enable debug logging and send a log file.
            "exchange": [],
            "exchange_origin": None,
        }
        self._link_origin: float | None = None
        self._last_notification: float | None = None
        self._debug_attrs = debug_attrs
        self._debug_raw = debug_raw
        self._runtime_max_minutes = runtime_max_minutes
        self._attr_csv_path: Path | None = None
        self._raw_csv_path: Path | None = None
        # Filesystem work is NOT done here (v1.4.13): opening files in the
        # constructor blocked the event loop during config-entry setup and
        # HA 2026 flags that loudly; headers are written lazily by
        # _csv_append() on the first actual write, off the loop.
        if debug_attrs or debug_raw:
            safe_addr = self.address.replace(":", "")
            config_dir = Path(self.hass.config.config_dir)
            if debug_attrs:
                self._attr_csv_path = config_dir / f"oupes_mega_ble_{safe_addr}_attrs.csv"
                _LOGGER.info("OUPES debug: attr log → %s", self._attr_csv_path)
            if debug_raw:
                self._raw_csv_path = config_dir / f"oupes_mega_ble_{safe_addr}_raw.csv"
                _LOGGER.info("OUPES debug: raw log → %s", self._raw_csv_path)

    _ATTR_CSV_HEADER = [
        "timestamp", "dir", "cmd", "pkt_idx", "last",
        "attr", "attr_hex", "value", "known",
        "slot", "soc", "grid_w", "note",
    ]
    _RAW_CSV_HEADER = ["timestamp", "dir", "cmd", "pkt_idx", "last", "hex"]

    def _csv_append(self, path: "Path | None", rows: list[list]) -> None:
        """Append rows to a debug CSV off the event loop (fire-and-forget).

        Debug logging must never block or fail the BLE pipeline, and must
        never touch the event loop (HA 2026 blocking-call detection).
        Concurrent writes may interleave; acceptable for debug logs.
        """
        if path is None or not rows:
            return
        header = (
            self._ATTR_CSV_HEADER
            if "_attrs" in path.name
            else self._RAW_CSV_HEADER
        )

        def _write() -> None:
            try:
                is_new = not path.exists()
                with path.open("a", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    if is_new:
                        writer.writerow(header)
                    writer.writerows(rows)
            except OSError as exc:
                _LOGGER.debug("OUPES CSV write error: %s", exc)

        try:
            self.hass.async_add_executor_job(_write)
        except Exception:  # noqa: BLE001 - e.g. loop shutting down; drop the row
            pass

    @staticmethod
    def _classify_packet(data: bytearray) -> tuple[str, int, bool]:
        """Return (cmd_label, pkt_index, is_last) for a BLE packet."""
        if len(data) < 3:
            return ("unknown", 0, True)
        pkt_sn = data[1]
        pkt_index = pkt_sn & 0x7F
        is_last = bool(pkt_sn & 0x80)
        if pkt_index == 0:
            echo = data[2]
            if echo == 0x02:
                return ("cmd2_resp", pkt_index, is_last)
            if echo == 0x03:
                return ("cmd3_resp", pkt_index, is_last)
            return ("cmd1", pkt_index, is_last)
        return ("continuation", pkt_index, is_last)

    def _debug_log_tx(self, pkt: bytes, label: str = "") -> None:
        """Log an outgoing (TX) packet to the raw CSV - length only, never the payload.

        Why (2026-12-06, issue #18): the init frames carry the device key in clear, and this log
        is the only place the integration could put a credential into a file. A user reported
        exactly that ("the device key is useless unless you have my network") and was right to
        refuse to attach it. Diagnostics already records TX as label + size for the same reason;
        this brings the raw log in line, so the file can be attached as-is. Nothing is lost for
        analysis: what needs reading is the station's replies, and those are RX.
        """
        if not self._debug_raw or not self._raw_csv_path:
            return
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        cmd = f"{label or 'tx'} (len {len(pkt)}, payload not logged)"
        self._csv_append(self._raw_csv_path, [[ts, "TX", cmd, "", "", ""]])

    def _debug_log_packet(
        self,
        ts: str,
        raw: bytearray,
        parsed: dict[int, int],
        slot: int,
        soc: int,
        grid_w: int,
        *,
        raw_logged: bool = False,
    ) -> None:
        """Write debug rows for one received notification packet."""
        cmd, pkt_index, is_last = self._classify_packet(raw)

        if not raw_logged and self._debug_raw and self._raw_csv_path:
            self._csv_append(self._raw_csv_path, [[
                ts, "RX", cmd, pkt_index,
                "Y" if is_last else "N", raw.hex(),
            ]])

        if self._debug_attrs and self._attr_csv_path:
            rows = []
            for attr, val in parsed.items():
                known = attr in self._KNOWN_ATTRS
                note = ""
                if attr == 78:
                    if val <= self._runtime_max_minutes:
                        note = f"attr78_runtime {val}min"
                    else:
                        note = f"attr78_capped {val}min → {self._runtime_max_minutes}min"
                elif not known:
                    note = "unknown_attr"
                rows.append([
                    ts, "RX", cmd, pkt_index,
                    "Y" if is_last else "N",
                    attr, f"0x{attr:02x}", val,
                    "yes" if known else "NO",
                    slot if attr in EXT_BATTERY_ATTRS else "",
                    soc if soc >= 0 else "",
                    grid_w,
                    note,
                ])
            self._csv_append(self._attr_csv_path, rows)

    # -- Public coordinator interface -----------------------------------------

    def _merge_attr_hold(self, target: dict[int, int]) -> None:
        """Carry attribute values across reconnects, bounded by the stale timeout."""
        now = _time.monotonic()
        ttl = self.stale_timeout.total_seconds()
        for attr, val in target.items():
            if attr == 101:  # pack slot marker, not a reading
                continue
            self._attr_hold[attr] = (now, val)
        for attr, (seen_at, val) in list(self._attr_hold.items()):
            if now - seen_at > ttl:
                del self._attr_hold[attr]
                continue
            target.setdefault(attr, val)

    def _merge_pack_hold(self, target: dict[int, dict[int, int]]) -> None:
        """Carry each expansion pack's last values forward until the stale timeout expires.

        Per-pack telemetry arrives far less often than a poll - measured on issue #18 (2026-12-06):
        ten expansion-pack frames in eight minutes while polling every 10 s. Each poll built a fresh
        dict, so the pack's entities flipped to Unavailable between frames even though the data was
        fine. The window is the stale timeout, which is what "stale" already means everywhere else.
        """
        now = _time.monotonic()
        ttl = self.stale_timeout.total_seconds()
        for slot, values in list(target.items()):
            if values:
                self._ext_battery_hold[slot] = (now, dict(values))
        for slot, (seen_at, values) in list(self._ext_battery_hold.items()):
            if now - seen_at > ttl:
                del self._ext_battery_hold[slot]
                continue
            bucket = target.setdefault(slot, {})
            for attr, val in values.items():
                bucket.setdefault(attr, val)

    async def _async_update_data(self) -> OUPESData:
        """Called by the coordinator on each update interval."""
        # In continuous mode the background task keeps data fresh via
        # async_set_updated_data; just return the cached snapshot quickly.
        if self._continuous and self._live_data is not None:
            return self._live_data

        last_exc: Exception | None = None

        for attempt in range(MAX_ATTEMPTS):
            if attempt > 0:
                wait = 3 if attempt < 2 else 6
                _LOGGER.debug(
                    "Retry attempt %d/%d for %s (waiting %ds)",
                    attempt + 1, MAX_ATTEMPTS, self.address, wait,
                )
                await asyncio.sleep(wait)

            # Get device object from HA's BT scanner cache (required by
            # bleak-retry-connector's establish_connection).
            ble_device = async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
            if ble_device is None:
                _LOGGER.debug(
                    "BLE scanner hasn't seen %s recently — skipping "
                    "attempt %d/%d",
                    self.address, attempt + 1, MAX_ATTEMPTS,
                )
                last_exc = UpdateFailed(
                    f"Device {self.address} not seen by BLE scanner"
                )
                continue

            try:
                dropped_quickly, data = await self._connect_once(ble_device)
            except UpdateFailed as exc:
                last_exc = exc
                _LOGGER.debug(
                    "Connection error on %s (attempt %d): %s",
                    self.address, attempt + 1, exc,
                )
                continue

            if not dropped_quickly:
                if not data["attrs"] and not any(data["ext_batteries"].values()):
                    last_exc = UpdateFailed(
                        "Connected successfully but received no telemetry data"
                    )
                    continue  # retry rather than immediately failing
                self.last_successful_poll = datetime.now()
                self.refusal_seen = False
                self._clear_refusal_issue()
                self._record_soc(data)
                self._record_energy(data)
                self._count_soc_rejections(data)
                self.note_seen_attributes(data)
                return data

            _LOGGER.debug(
                "Cold-probe drop on %s (attempt %d) — will retry",
                self.address, attempt + 1,
            )
            if self.product_series == "guardian" and attempt == MAX_ATTEMPTS - 1:
                # A WP station that answers and then hangs up within a few seconds is
                # the signature of an identity the station does not recognise. Only the
                # user ID and its derived key are checked; the openId is not,
                # so this deliberately does not send people looking for one. Everything
                # about this verdict comes from a single unit - whose vendor version
                # strings disagree, so it is not even identifiable by firmware number;
                # see docs/GUARDIAN-WP-BLE.md section 12 - so it names what to look at
                # rather than declaring what is wrong.
                _LOGGER.warning(
                    "%s: connected %d times and each time the station dropped the link "
                    "immediately. On a Guardian / D5 V2 this is what a rejected account "
                    "identity looks like. The stored user ID is %s and the key is "
                    "derived from it; check they belong to the account the station was "
                    "added with in the Cleanergy app, and that the station has not been "
                    "removed from that app since pairing",
                    self.device_name or self.address, MAX_ATTEMPTS,
                    self.user_id if self.user_id else "not set",
                )

        if self.refusal_seen:
            self._raise_refusal_issue()
        raise last_exc or UpdateFailed(
            f"Device {self.address} failed to provide data after "
            f"{MAX_ATTEMPTS} attempts"
        )

    async def _async_update_tcp(self) -> OUPESData:
        """One poll over the station's own TCP server.

        Deliberately small: no GATT dance, no init sequence, no claim, no keepalives. The
        station is asked for attributes and answers them; everything downstream (entity
        descriptions, derived sensors, diagnostics) is shared with the BLE path because the
        attribute ids are the same.
        """
        last_exc: Exception | None = None
        for attempt in range(MAX_ATTEMPTS):
            if attempt > 0:
                await asyncio.sleep(3 if attempt < 2 else 6)
            try:
                attrs = await async_tcp_poll(
                    self.tcp_host, self.tcp_port, self.device_id, self.device_key
                )
            except OupesTcpAuthError as exc:
                # A rejected subscription is not transient: retrying just repeats it.
                raise UpdateFailed(
                    f"{self.device_name or self.address}: the station rejected the "
                    f"subscription - device_id or device_key does not match ({exc})"
                ) from exc
            except Exception as exc:  # noqa: BLE001 - tcp_transport raises its own types
                last_exc = exc
                _LOGGER.debug(
                    "TCP poll failed on %s:%s (attempt %d/%d): %s",
                    self.tcp_host, self.tcp_port, attempt + 1, MAX_ATTEMPTS, exc,
                )
                continue

            if not attrs:
                last_exc = UpdateFailed("station answered with no attributes")
                continue
            data: OUPESData = {
                "attrs": dict(attrs),
                # No slot marker exists on this wire, so no expansion pack can be
                # attributed to one. Empty rather than guessed: the entity gate only
                # creates External Battery rows once a slot has carried values.
                "ext_batteries": {},
            }
            self.last_successful_poll = datetime.now()
            self.refusal_seen = False
            self._clear_refusal_issue()
            self._record_soc(data)
            self._record_energy(data)
            self._count_soc_rejections(data)
            self.note_seen_attributes(data)
            return data

        raise UpdateFailed(
            f"Could not read {self.device_name or self.address} over TCP "
            f"({self.tcp_host}:{self.tcp_port}): {last_exc}"
        )

    async def async_refresh_cloud(self) -> None:
        """Refresh the read-only cloud mirror: firmware status and scheduled tasks.

        Off unless the owner turned on `remember_cloud_login`. Every call here is a read:
        login, device list, timing list, OTA version check. Nothing is written to the
        account and nothing is installed.

        Why it exists: scheduled tasks are cloud objects, not station registers
        (`/api/app/timing/*`), so this is the only way Home Assistant can see them at all.
        """
        options = self.entry.options if self.entry is not None else {}
        if not options.get(CONF_REMEMBER_CLOUD):
            return
        email = options.get(CONF_CLOUD_EMAIL)
        password = options.get(CONF_CLOUD_PASSWORD)
        if not email or not password:
            return
        try:
            token = None
            if self._cloud_token:
                token = await async_cloud_refresh_token(self.hass, self._cloud_token)
            if not token:
                info = await async_cloud_login_info(self.hass, email, password)
                token = (info or {}).get("token")
            self._cloud_token = token
            if not token:
                _LOGGER.debug("Cloud refresh: login failed for %s", self.address)
                return
            result = await async_fetch_bound_devices(self.hass, token)
            if result is None:
                return
            records, _account = result
            record = {}
            for candidate in records:
                if str(candidate.get("mac_address", "")).upper() == self.address.upper():
                    record = candidate
                    break
            if not record:
                # The station is not bound to this account. That is a legitimate state
                # (HA can own it while the vendor app does not), so leave the sensors
                # saying "unknown" rather than inventing zeros.
                _LOGGER.debug("Cloud refresh: %s not bound to the account", self.address)
                return
            self.cloud_firmware_version = record.get("firmware_version") or None
            device_id = record.get("device_id")
            product_id = record.get("device_product_id") or self.product_id
            sku = record.get("sku")
            tasks_info = await async_fetch_timing_list(self.hass, token, device_id)
            if tasks_info is not None:
                self.cloud_tasks = parse_timing_list(tasks_info)
                self.cloud_tasks_seen = True
            ota_info = await async_fetch_firmware_status(
                self.hass, token, product_id, sku, self.cloud_firmware_version or ""
            )
            if ota_info is not None:
                targets = parse_ota_manifest(ota_info)
                if targets:
                    self.cloud_firmware_targets = targets
                    self.cloud_update_available = ota_is_newer(
                        targets, self.cloud_firmware_version
                    )
            self.cloud_last_sync = datetime.now()
        except Exception as exc:  # noqa: BLE001 - a cloud failure must never touch BLE
            _LOGGER.debug("Cloud refresh failed for %s: %s", self.address, exc)

    @property
    def cloud_tasks_summary(self) -> dict:
        """Counts of the mirrored task list, for the sensor's attributes."""
        return timing_summary(self.cloud_tasks)


    def note_refusal(self, raw: bytes) -> None:
        """Record the station's refusal frame, if that is what this packet is.

        `03 80 01 01 01` / `01 80 01 01 01` is the station saying it does not
        recognise the (user id, key) pair it was sent. Nothing else produces it.
        """
        if is_refusal(raw):
            self.refusal_seen = True
            self.station_ownership = "vendor_app_or_other"

    def _clear_refusal_issue(self) -> None:
        """Drop the repair issue once the station answers again.

        Idempotent in both directions: the continuous path asks every keepalive tick, so a
        clear has to be a no-op when no issue is showing rather than rewriting the registry.
        """
        if not self._refusal_issue_active:
            return
        self._refusal_issue_active = False
        if self._refusal_issue:
            ir.async_delete_issue(self.hass, DOMAIN, self._refusal_issue)

    def _raise_refusal_issue(self) -> None:
        """Make a rejected pairing visible in the UI instead of silently unavailable."""
        if not self._refusal_issue or self._refusal_issue_active:
            return
        self._refusal_issue_active = True
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self._refusal_issue,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key="station_refuses_key",
            translation_placeholders={"name": self.device_name or self.address},
            data={"entry_id": self.entry_id},
        )

    def note_seen_attributes(self, data: OUPESData | None) -> None:
        """Record which attributes have ever carried a value, and count successful polls.

        Feeds the auto-retire pass: an attribute-backed entity whose attribute never appears in
        AUTO_RETIRE_AFTER_POLLS polls is for a field this firmware does not send, and gets retired
        (disabled, not deleted) rather than showing `unknown` for ever. Only attributes that arrive
        with a non-None value count - a placeholder 0 still counts as the field existing.
        """
        if not data:
            return
        self.polls_seen += 1
        attrs = data.get("attrs") or {}
        for key, value in attrs.items():
            if value is not None:
                self.seen_attrs.add(key)
        for slot in (data.get("ext_batteries") or {}).values():
            for key, value in (slot or {}).items():
                if value is not None:
                    self.seen_attrs.add(key)

    def _note_exchange(self, direction: str, label: str, size: int) -> None:
        """Record one TX/RX event with its offset from the start of this connection."""
        st = self.link_stats
        if self._link_origin is None:
            return
        events = st["exchange"]
        if len(events) >= 24:
            del events[0]
        events.append({
            "t": round(_time.monotonic() - self._link_origin, 2),
            "dir": direction,
            "label": label,
            "len": size,
        })

    def queue_command(self, command: bytes) -> None:
        """Schedule a write command to be sent on the active BLE connection.

        Call async_request_refresh() immediately after to ensure the command
        is dispatched without waiting for the normal polling interval.
        """
        self._pending_command = command
        self._command_event.set()

    # -- Continuous connection management -------------------------------------

    def start_continuous_connection(self) -> None:
        """Start the persistent BLE connection background task."""
        if self._continuous_task is None or self._continuous_task.done():
            self._continuous_task = self.hass.async_create_background_task(
                self._run_continuous_connection(),
                name=f"oupes_mega_ble_continuous_{self.address}",
            )
            _LOGGER.debug("Started continuous BLE task for %s", self.address)

    def stop_continuous_connection(self) -> None:
        """Cancel the persistent BLE connection background task (called on unload)."""
        if self._continuous_task and not self._continuous_task.done():
            self._continuous_task.cancel()
            _LOGGER.debug("Cancelled continuous BLE task for %s", self.address)
        self._continuous_task = None

    def _record_soc(self, data: OUPESData) -> None:
        """Keep (monotonic_ts, main-pack SoC) for protocol.soc_slope_w.

        Throttled to ~1 sample/30s: live push runs every 1-2s, and an
        unthrottled deque(maxlen=240) would hold only minutes of history -
        less than soc_slope_w's 10-minute minimum span, so the fallback
        would silently never arm.  240 x 30s = 2h of slope history.
        """
        soc = (data.get("attrs") or {}).get(3)
        if isinstance(soc, int):
            now = _time.monotonic()
            if self.soc_samples and now - self.soc_samples[-1][0] < 30.0:
                return
            self.soc_samples.append((now, soc))

    def init_sequence_for(self, ble_device=None) -> list[bytes] | None:
        """The AUTH frames to send this station, or None when its family cannot be told.

        The sequence is chosen from evidence, strongest first:

        1. the product-id catalog (``guardian`` -> WP identity). Every catalogued Guardian
           therefore behaves exactly as it always has;
        2. the name the station advertises: ``WP*`` -> identity. This outranks a catalog row
           that says something else, because the advertisement is the station's own claim
           about which protocol family it speaks: ``xLtGhT`` is filed as the S2 V2 (series
           ``other``) yet advertises WP and rejects the legacy sequence outright (issue #51,
           2026-12-14 - a Mega 2 V2 owner got an accepted link and no data until the name was
           believed over the catalog);
        3. any other *known* catalog row -> legacy;
        4. ``TT*`` advertised -> legacy, for a station the catalog has never seen;
        5. ``force_identity``, the owner's explicit override, when none of the above applies.

        Only when *none* of those identifies the family is None returned, and the caller
        sends no frames and raises a repair issue. That refusal is deliberately narrow: the
        two sequences really do differ in their AUTH frames, and the wrong one is the only
        thing in this integration that has ever left a station answering nothing
        (2026-12-10, issue #41). A missing sensor is recoverable in a minute; a station sent
        the wrong AUTH sequence is not.

        A station that is catalogued, or whose name says WP or TT, can never reach that
        branch - it always gets its frames.
        """
        tag = self._advertised_family(ble_device)
        if series_wants_identity(self.product_series):
            return build_init_sequence(
                self._device_key, open_id=self.open_id, user_id=self.user_id
            )
        if tag == "WP":
            return build_init_sequence(
                self._device_key, open_id=self.open_id, user_id=self.user_id
            )
        if self.product_series != "unknown":
            return build_init_sequence(self._device_key, open_id="", user_id=0)
        if tag == "TT":
            return build_init_sequence(self._device_key, open_id="", user_id=0)
        if self._force_identity:
            return build_init_sequence(
                self._device_key, open_id=self.open_id, user_id=self.user_id
            )
        return None

    def _advertised_family(self, ble_device) -> str:
        """``"WP"``, ``"TT"`` or ``""`` from the station's advertised name.

        Cached only once a device was actually seen, so an advertisement that is briefly
        missing cannot latch a wrong answer; the next connect asks again.
        """
        if self._advertised_tag:
            return self._advertised_tag
        name = str(getattr(ble_device, "name", "") or "").strip().upper()
        tag = "WP" if name.startswith("WP") else ("TT" if name.startswith("TT") else "")
        if ble_device is not None and tag:
            self._advertised_tag = tag
        return tag

    def _raise_unknown_family_issue(self) -> None:
        """Say why no AUTH frames were sent, once, instead of failing silently.

        Reached only when the product id is not in the catalog and the advertised name
        does not identify the family either. The station is fine - the integration is
        declining to guess which of the two AUTH sequences it wants, because sending the
        wrong one has left a station answering nothing before (issue #41, 2026-12-10).
        """
        if self._auth_path_refused or not self.entry_id:
            return
        self._auth_path_refused = True
        _LOGGER.warning(
            "oupes_mega_ble: %s advertises product id %r, which is not in the model "
            "catalog, and its BLE name does not say WP or TT. No authentication frames "
            "were sent: the two families use different AUTH sequences and guessing has "
            "wedged a station before. Send a diagnostics file so the model can be added.",
            self.address, self.product_id,
        )
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            f"unknown_family_{self.entry_id}",
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="unknown_family",
            translation_placeholders={
                "name": self.device_name,
                "product_id": str(self.product_id or "none advertised"),
            },
        )

    def _count_soc_rejections(self, data: OUPESData) -> None:
        """Count SoC values this update contained that the guard refuses.

        Reads the raw poll set, not effective_ext_batteries(): the hold logic
        there is for aggregates, and calling it here would touch its hold
        timestamps on every poll. Raw mirrors keep showing what the firmware
        sent; only this counter and the aggregates know it was nonsense.
        """
        _vals, dropped = pack_soc_samples(
            data.get("attrs") or {}, data.get("ext_batteries") or {}
        )
        if not dropped:
            return
        self.soc_rejected_total += dropped
        _LOGGER.warning(
            "%s: dropped %d impossible SoC value(s) (only %d-%d%% accepted); "
            "aggregate sensors hold their last good reading",
            self.address, dropped, SOC_PLAUSIBLE_MIN, SOC_PLAUSIBLE_MAX,
        )

    def effective_ext_batteries(
        self, data: OUPESData | None = None
    ) -> dict[int, dict[int, int]]:
        """Poll-set pack slots with dpid 79 held across silent polls.

        Use for AGGREGATES only (average_pack_soc, stored_energy_wh, the
        energy-rate samples): those must not blink by a whole pack when one
        BLE answer is lost.  The per-pack raw entities keep reading
        ``data["ext_batteries"]`` directly, so 'External Battery N Charge'
        still goes Unknown the moment its pack stops answering - the honest
        per-device view and the stable fleet view stay separate.
        """
        data = data if data is not None else (self.data or {})
        merged, self._pack_soc_hold = merge_held_pack_socs(
            (data or {}).get("ext_batteries"),
            self._pack_soc_hold,
            _time.monotonic(),
            PACK_SOC_HOLD_S,
        )
        return merged

    def _record_energy(self, data: OUPESData) -> None:
        """Keep (monotonic_ts, total_stored_wh) for protocol.absorption_ewma_w.

        stored_energy_wh() is the exact number the Battery Energy Stored
        sensor shows - main pack plus every reporting external - so the
        differenced slope is the absorption the owner can audit against the
        sensor graph.  Throttled like _record_soc (live push is 1-2s);
        120 x 30s = 1h of history, double the EWMA window.
        """
        stored = stored_energy_wh(
            self.product_series or "",
            data.get("attrs") or {},
            self.effective_ext_batteries(data),
        )
        if stored is not None:
            now = _time.monotonic()
            if self.energy_samples and now - self.energy_samples[-1][0] < 30.0:
                return
            self.energy_samples.append((now, stored))

    async def _run_continuous_connection(self) -> None:
        """Loop: connect -> run indefinitely -> reconnect after disconnect/error.

        The first retry is deliberately quick. A held link that ends (the station went idle,
        the radio blipped) leaves the station's own idle timer running; waiting 30 s before
        the next attempt is long enough for a WP station to stop advertising, and then every
        later attempt fails against a device that is not there (issue #51, 2026-12-14 - a
        station that "went to sleep after ten minutes and never came back"). So: 2 s, 5 s,
        then 10 s, capped at 30 s while the station stays unreachable. A link that was up at
        all resets the ramp, because the drop is then a fresh event, not a retry storm.
        """
        _RECONNECT_DELAYS = (2, 5, 10, 30)
        attempt = 0
        while True:
            connects_before = self.link_stats["connects"]
            try:
                await self._connect_continuous()
            except asyncio.CancelledError:
                return
            except Exception as exc:  # noqa: BLE001
                self.link_stats["connected"] = False
                self.link_stats["link_up_since"] = None
                self.link_stats["last_error"] = f"{type(exc).__name__}: {exc}"[:200]
                # No connection made at all -> back off. A link that came up and then
                # ended starts the ramp over: the station is reachable, so retry fast.
                if self.link_stats["connects"] == connects_before:
                    attempt = min(attempt + 1, len(_RECONNECT_DELAYS) - 1)
                else:
                    attempt = 0
                _LOGGER.warning(
                    "Continuous BLE error for %s: %s — reconnecting in %ds",
                    self.address, exc, _RECONNECT_DELAYS[attempt],
                )
            else:
                attempt = 0
            await asyncio.sleep(_RECONNECT_DELAYS[attempt])

    async def _send_experimental_gates(self, client, disconnected_event) -> None:
        """Experimental gates, all default OFF (owner, 2026-12-05).

        claim_on_connect replays the app's claim sequence with this entry's key:
        ownership of a station transfers to whoever runs the claim, and an owner is
        answered with tagged unicast frames instead of the untagged broadcast.
        poke_keepalive sends the app's poke/keepalive frames once per connect, to
        test whether the ~28 s link cycle is an idle drop the app avoids.
        """
        if disconnected_event.is_set():
            return
        if self.entry.options.get(CONF_CLAIM_ON_CONNECT):
            key = str(
                self.entry.options.get(CONF_DEVICE_KEY)
                or self.entry.data.get(CONF_DEVICE_KEY)
                or ""
            )
            for i, pkt in enumerate(build_app_claim_sequence(key)):
                if disconnected_event.is_set():
                    return
                self._note_exchange("tx", f"claim#{i + 1}", len(pkt))
                try:
                    await client.write_gatt_char(
                        WRITE_CHAR_UUID, pkt, response=False
                    )
                    await asyncio.sleep(0.01)
                except BleakError as exc:
                    _LOGGER.warning(
                        "Claim packet %d error on %s: %s", i, self.address, exc
                    )
        if self.entry.options.get(CONF_TOKEN_AUTH):
            # The app's token-bearing AUTH (0xA3). The token is derived from the entry id rather
            # than minted fresh each connect, because the app reuses one token for its lifetime
            # (AppParams.configNetToken) - a random per-connect value would be a different
            # experiment. 30 chars of hex, because the frame is assembled from hex text.
            token = hashlib.md5(
                f"oupes-token-auth:{self.entry.entry_id}".encode()
            ).hexdigest()[:30]
            for i, pkt in enumerate(
                build_config_net_info_token(self.device_key, token)
            ):
                if disconnected_event.is_set():
                    return
                self._note_exchange("tx", f"tok_auth#{i + 1}", len(pkt))
                try:
                    await client.write_gatt_char(
                        WRITE_CHAR_UUID, pkt, response=False
                    )
                    await asyncio.sleep(0.01)
                except BleakError as exc:
                    _LOGGER.warning(
                        "Token-AUTH packet %d error on %s: %s", i, self.address, exc
                    )
        if self.entry.options.get(CONF_POKE_KEEPALIVE):
            for name, pkt in (
                ("poke_first", POKE_KEEPALIVE_FIRST),
                ("poke", POKE_KEEPALIVE),
            ):
                if disconnected_event.is_set():
                    return
                self._note_exchange("tx", name, len(pkt))
                try:
                    await client.write_gatt_char(
                        WRITE_CHAR_UUID, pkt, response=False
                    )
                    await asyncio.sleep(0.01)
                except BleakError as exc:
                    _LOGGER.warning("%s error on %s: %s", name, self.address, exc)

    async def _connect_continuous(self) -> None:
        """Hold an open BLE connection, pushing data to HA after each keepalive."""
        # Pre-seed attrs that the firmware only sends sporadically so their
        # entities hold a stable value instead of oscillating to Unknown.
        attrs: dict[int, int] = {105: 1}  # Charge Mode default = Fast (factory default)
        ext_batteries: dict[int, dict[int, int]] = {1: {}}  # pre-seed slot 1 to match current_slot default
        current_slot = 1
        disconnected_event = asyncio.Event()

        def on_disconnect(_client: BleakClient, *args) -> None:
            _LOGGER.debug("Continuous connection: %s disconnected", self.address)
            st = self.link_stats
            st["connected"] = False
            st["disconnects"] += 1
            if st.get("link_up_since") is not None:
                st["last_disconnect_after_s"] = round(_time.monotonic() - st["link_up_since"], 1)
            st["link_up_since"] = None
            # bleak hands the HCI reason over on recent versions; older ones pass only the
            # client, in which case the fields stay empty rather than being invented.
            reason = args[0] if args and isinstance(args[0], int) else None
            st["last_disconnect_reason"] = reason
            st["last_disconnect_reason_name"] = disconnect_reason_name(reason)
            disconnected_event.set()

        c_rolling_soc: list[int] = [-1]
        c_rolling_grid: list[int] = [0]
        c_pkt_buf: list[bytearray] = []

        # Live push state. A received notification reaches Home Assistant within
        # LIVE_PUSH_MIN_INTERVAL seconds of arrival, instead of waiting for the
        # next keepalive tick (up to KEEPALIVE_INTERVAL). The cleanergy app
        # repaints per notification; matching that feel is the whole point of
        # this block, and the throttle is what keeps a burst of packets from
        # becoming a burst of HA state-machine events.
        c_last_push: list[float] = [0.0]
        c_push_pending: list[bool] = [False]
        _push_snapshot_warned = [False]
        c_silent_warned: list[bool] = [False]
        c_unparsed_warned: list[bool] = [False]
        # Counts keepalive ticks only, so the periodic poke burst is independent of how many
        # notifications arrived in between.
        c_poke_ticks: list[int] = [0]

        def _push_snapshot() -> None:
            """Publish the current attrs to HA. Event-loop thread only."""
            # Field-measured (live station, 2026-10-15): this can be reached
            # from a SyncWorker thread - HA's frame check caught it red-handed
            # and warned about state corruption. Any non-loop caller is hopped
            # to the loop instead of pushed, with one WARNING carrying the real
            # caller stack, so the root cause gets named in the log instead of
            # being guessed at from a thread label.
            try:
                on_loop = asyncio.get_running_loop() is self.hass.loop
            except RuntimeError:
                on_loop = False
            if not on_loop:
                # Counted, not warned (2026-12-06, issue #18): harmless by construction (we hop
                # to the loop before touching HA state), so it belongs in the diagnostics
                # counters, not the user's log. The one caller that did this (107 times in one
                # report) was the throttle's async_call_later action: a plain lambda, which HA
                # runs in its executor; it is a @callback since 2026-12-07.
                st_l = self.link_stats
                st_l["live_push_offloop"] = st_l.get("live_push_offloop", 0) + 1
                if not _push_snapshot_warned[0]:
                    _push_snapshot_warned[0] = True
                    _LOGGER.debug(
                        "live push requested off the event loop (thread=%s); hopped. Stack:\n%s",
                        _threading.current_thread().name,
                        "".join(_traceback.format_stack()),
                    )
                self.hass.loop.call_soon_threadsafe(_push_snapshot)
                return
            if disconnected_event.is_set():
                return
            if not (attrs or any(ext_batteries.values())):
                return
            self._merge_attr_hold(attrs)
            self._merge_pack_hold(ext_batteries)
            data: OUPESData = {
                "attrs": dict(attrs),
                "ext_batteries": {s: dict(sd) for s, sd in ext_batteries.items()},
            }
            self._live_data = data
            self._record_soc(data)
            self._record_energy(data)
            self._count_soc_rejections(data)
            self.last_successful_poll = datetime.now()
            self.note_seen_attributes(data)
            c_last_push[0] = _time.monotonic()
            c_push_pending[0] = False
            self.async_set_updated_data(data)

        @callback
        def _scheduled_push(_now) -> None:
            """async_call_later's action. A @callback, so HA runs it on the loop, not its executor."""
            _push_snapshot()

        def _request_live_push() -> None:
            """Trailing-edge throttle: push now, or schedule the rest of the window.

            Scheduling the remainder (rather than dropping the request) is what
            makes this trailing-edge: the last notification of a burst is always
            published, so the value HA holds is never older than the throttle
            window after the traffic stopped. May run off the event loop (BLE
            callback thread), hence the threadsafe scheduling.
            """
            if c_push_pending[0]:
                return
            wait = self._live_push_interval - (_time.monotonic() - c_last_push[0])
            if wait > 0:
                c_push_pending[0] = True
                # async_call_later lives in helpers.event, not on the
                # HomeAssistant object - found out on a live station, which is
                # why this build is field-tested before it is tagged.
                self.hass.loop.call_soon_threadsafe(
                    lambda: async_call_later(self.hass, wait, _scheduled_push)
                )
            else:
                self.hass.loop.call_soon_threadsafe(_push_snapshot)

        def _apply_parsed(parsed: dict[int, int]) -> None:
            """Merge parsed attribute values into running data dicts."""
            nonlocal current_slot
            if 101 in parsed:
                slot = parsed[101]
                # Slot 0 is not a battery. The firmware emits dpid 101 = 0 during
                # init, before any pack answers, and the old code happily created a
                # whole "External Battery 0" entity set from it - permanently
                # unavailable (field report 2026-11-28, Guardian V2 with 3 packs).
                # Real slots are numbered from 1; ignore anything outside 1..8.
                if 1 <= slot <= 8:
                    current_slot = slot
                    if slot not in ext_batteries:
                        ext_batteries[slot] = {}
            if 3 in parsed:
                c_rolling_soc[0] = parsed[3]
            if 22 in parsed:
                c_rolling_grid[0] = parsed[22]
            for attr, val in parsed.items():
                if attr in EXT_BATTERY_ATTRS:
                    # Only store per-pack telemetry for a slot that exists. With
                    # current_slot left at the last valid slot when the firmware
                    # emits dpid 101 = 0, writing here would silently relabel those
                    # frames as pack 1.
                    if current_slot in ext_batteries:
                        ext_batteries[current_slot][attr] = val
                        if attr == 78:
                            ext_batteries[current_slot]["last_runtime_min"] = min(val, self._runtime_max_minutes)
                elif attr != 101:
                    attrs[attr] = val
                    self._ble_attrs_seen.add(attr)
                    if attr == 30:
                        attrs["last_runtime_min"] = min(val, self._runtime_max_minutes)

        def _flush_pkt_buf() -> None:
            """Parse buffered packet sequence and apply results."""
            if not c_pkt_buf:
                return
            parsed = parse_packet_sequence(c_pkt_buf, packed_certain=self.packed_certain)
            if parsed:
                self.link_stats["sequences_parsed"] += 1
                self.link_stats["values_applied"] += len(parsed)
                if self.refusal_seen:
                    # It answered with real data, so the pairing is accepted now. The poll
                    # path clears the same flag on a good update; continuous mode is the
                    # mode issue #48 was running, and it never reached that code.
                    self.refusal_seen = False
            else:
                self.link_stats["sequences_empty"] += 1
            if parsed:
                _apply_parsed(parsed)
                # Data landed: get it to HA now (throttled), not on the next tick.
                _request_live_push()
                if self._debug_attrs:
                    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
                    self._debug_log_packet(
                        ts, c_pkt_buf[0], parsed,
                        current_slot, c_rolling_soc[0], c_rolling_grid[0],
                        raw_logged=True,
                    )
            c_pkt_buf.clear()

        def notification_handler(_sender: int, raw: bytearray) -> None:
            if len(raw) < 2:
                return
            st = self.link_stats
            st["notifications"] += 1
            st["bytes_rx"] += len(raw)
            if len(st["recent_rx"]) >= 6:
                del st["recent_rx"][0]
            st["recent_rx"].append({"i": raw[1] & 0x7F, "len": len(raw), "hex": bytes(raw).hex()})
            self._note_exchange("rx", self._classify_packet(raw)[0], len(raw))
            st["last_notification_ago_s"] = 0
            self._last_notification = _time.monotonic()
            label = self._classify_packet(raw)[0]
            st["opcodes"][label] = st["opcodes"].get(label, 0) + 1
            self.note_refusal(bytes(raw))
            pkt_sn = raw[1]
            pkt_index = pkt_sn & 0x7F
            is_last = bool(pkt_sn & 0x80)

            # Log raw packet immediately (before buffering)
            if self._debug_raw and self._raw_csv_path:
                ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
                cmd, pi, il = self._classify_packet(raw)
                self._csv_append(self._raw_csv_path, [[
                    ts, "RX", cmd, pi,
                    "Y" if il else "N", raw.hex(),
                ]])

            # Multi-packet reassembly: new idx-0 flushes any prior buffer
            if pkt_index == 0:
                _flush_pkt_buf()
            c_pkt_buf.append(bytearray(raw))
            if is_last:
                _flush_pkt_buf()

        ble_device = async_ble_device_from_address(
            self.hass, self.address, connectable=True
        )
        if ble_device is None:
            raise BleakError(
                f"Device {self.address} not seen by BLE scanner"
            )

        client = await establish_connection(
            client_class=BleakClient,
            device=ble_device,
            name=self.address,
            disconnected_callback=on_disconnect,
            max_attempts=2,
        )
        self._active_client = client
        try:
            await asyncio.sleep(1.8)
            if disconnected_event.is_set():
                return

            await client.start_notify(NOTIFY_CHAR_UUID, notification_handler)
            st = self.link_stats
            st["connected"] = True
            st["connects"] += 1
            st["link_up_since"] = _time.monotonic()
            self._link_origin = st["link_up_since"]
            st["exchange"] = []
            st["exchange_origin"] = "connect #%d" % st["connects"]
            await asyncio.sleep(0.2)
            if disconnected_event.is_set():
                return

            init_seq = self.init_sequence_for(ble_device)
            if init_seq is None:
                self._raise_unknown_family_issue()
                await client.disconnect()
                return

            for i, pkt in enumerate(init_seq):
                if disconnected_event.is_set():
                    return
                self._note_exchange("tx", f"init#{i + 1}", len(pkt))
                try:
                    await client.write_gatt_char(
                        WRITE_CHAR_UUID, pkt, response=False
                    )
                    await asyncio.sleep(0.01)
                except BleakError as exc:
                    _LOGGER.warning(
                        "Init packet %d error (continuous) on %s: %s",
                        i, self.address, exc,
                    )

            await self._send_experimental_gates(client, disconnected_event)

            if self._pending_command is not None:
                cmd = self._pending_command
                self._pending_command = None
                try:
                    await client.write_gatt_char(
                        WRITE_CHAR_UUID, cmd, response=False
                    )
                    self._debug_log_tx(cmd, "queued_cmd")
                    await asyncio.sleep(0.1)
                except BleakError as exc:
                    _LOGGER.warning(
                        "Queued command error (continuous) on %s: %s",
                        self.address, exc,
                    )

            # -- Send settings query (Cmd2) to read current setting values --
            for qpkt in self._settings_query_pkts + self._telemetry_query_pkts:
                if disconnected_event.is_set():
                    break
                try:
                    await client.write_gatt_char(
                        WRITE_CHAR_UUID, qpkt, response=False
                    )
                    self._note_exchange("tx", "cmd2_query", len(qpkt))
                    self._debug_log_tx(qpkt, "cmd2_query")
                    await asyncio.sleep(0.15)
                except BleakError as exc:
                    _LOGGER.debug(
                        "Settings query error (continuous) on %s: %s",
                        self.address, exc,
                    )
                    break

            # Keepalive + data-push loop - runs until disconnected or cancelled
            await asyncio.sleep(KEEPALIVE_FIRST_DELAY)
            while not disconnected_event.is_set():
                # A queued write (switch, number, time) goes out at once on a live link,
                # instead of waiting for the next keepalive tick - up to KEEPALIVE_INTERVAL
                # later. Issue #51 (2026-12-16): the optimistic On was overwritten by the
                # station's next telemetry while the write still sat in _pending_command, so
                # every switch press looked like it bounced straight back.
                if self._pending_command is not None:
                    cmd = self._pending_command
                    self._pending_command = None
                    try:
                        await client.write_gatt_char(
                            WRITE_CHAR_UUID, cmd, response=False
                        )
                        self._note_exchange("tx", "queued_cmd", len(cmd))
                    except BleakError as exc:
                        _LOGGER.warning(
                            "Command error (continuous) on %s: %s",
                            self.address, exc,
                        )
                # Heartbeat push. With notification-driven pushes in place this
                # mostly finds the throttle closed and does nothing, which is
                # correct: it remains the safety net that publishes even if the
                # station ever answers a keepalive without notifying.
                self.link_stats["keepalives"] += 1
                # Surface a rejected pairing. The poll path raises this repair issue from its
                # failed-update block; a continuous entry never goes there, so a station that
                # answered every AUTH with `03 80 01 01 01` produced 36 refusal frames and no
                # issue at all in issue #48 (2026-12-14). Both raise and clear live here now:
                # refusal_seen is set on the frame and cleared as soon as a sequence parses.
                if self.refusal_seen:
                    self._raise_refusal_issue()
                elif self._refusal_issue_active:
                    self._clear_refusal_issue()
                # A station that accepts the connection and answers nothing looks identical to a
                # healthy link in every user-facing view: entities stay Unknown, no error is
                # raised. Measured 2026-12-04 (issue #16, Mega/TT): connects 2, keepalives 2,
                # notifications 0, bytes_rx 0, link dropped - and nothing said so. One warning
                # per connection, because a silent link retried every 10 s would otherwise
                # flood the log.
                st_l = self.link_stats
                if (not c_unparsed_warned[0] and st_l["notifications"] >= 20
                        and st_l["sequences_parsed"] == 0):
                    c_unparsed_warned[0] = True
                    _LOGGER.warning(
                        "%s: receiving frames but parsing none - %d notifications, %d bytes, "
                        "0 sequences parsed. The station speaks a format this build does not "
                        "decode; diagnostics carry the last frames received under "
                        "'connection.recent_rx'",
                        self.device_name or self.address, st_l["notifications"], st_l["bytes_rx"],
                    )
                if not c_silent_warned[0] and self.link_stats["keepalives"] >= 3 and not self.link_stats["notifications"]:
                    c_silent_warned[0] = True
                    _LOGGER.warning(
                        "%s: the link is up and answering nothing - %d keepalives sent, 0 "
                        "bytes received. The station accepts the connection and then stays "
                        "silent, which is a refusal rather than a decode problem. Diagnostics "
                        "carry the same counters under 'connection'",
                        self.device_name or self.address,
                        self.link_stats["keepalives"],
                    )
                _push_snapshot()

                self._note_exchange("tx", "keepalive", len(KEEPALIVE_PKT))
                try:
                    await client.write_gatt_char(
                        WRITE_CHAR_UUID, KEEPALIVE_PKT, response=False
                    )
                except BleakError:
                    break

                # The app's own poke frames, re-sent while the link is held. The option used
                # to send them once per connect, which is not what the app does: it pokes
                # repeatedly, and a station that "goes to sleep after ten minutes" is the
                # symptom of a link the firmware does not count as activity (issue #51,
                # 2026-12-14). Every POKE_RESEND_TICKS keepalive ticks = one poke burst.
                if (
                    self.entry.options.get(CONF_POKE_KEEPALIVE)
                    and c_poke_ticks[0] % POKE_RESEND_TICKS == 0
                ):
                    for poke_pkt in (POKE_KEEPALIVE_FIRST, POKE_KEEPALIVE):
                        self._note_exchange("tx", "poke", len(poke_pkt))
                        self.link_stats["pokes"] += 1
                        try:
                            await client.write_gatt_char(
                                WRITE_CHAR_UUID, poke_pkt, response=False
                            )
                            await asyncio.sleep(0.01)
                        except BleakError:
                            break
                c_poke_ticks[0] += 1

                # Wait for the next tick, a queued command, or a disconnect - whichever is
                # first. _command_event is what makes a switch press act within a second
                # instead of up to KEEPALIVE_INTERVAL later (issue #51).
                disc_wait = asyncio.create_task(disconnected_event.wait())
                cmd_wait = asyncio.create_task(self._command_event.wait())
                try:
                    await asyncio.wait(
                        {disc_wait, cmd_wait},
                        timeout=KEEPALIVE_INTERVAL,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                finally:
                    for t in (disc_wait, cmd_wait):
                        t.cancel()
                    await asyncio.gather(disc_wait, cmd_wait, return_exceptions=True)
                self._command_event.clear()

        except BleakError as exc:
            _LOGGER.debug(
                "BLE error in continuous connection for %s: %s", self.address, exc
            )
            raise
        finally:
            if self._active_client is client:
                self._active_client = None
            try:
                # shield(): if this task is being cancelled as part of an HA
                # reload/shutdown, a plain await would be interrupted before
                # the disconnect reaches the ESP32, leaking the proxy's
                # connection slot. shield() lets the disconnect finish in the
                # background even if our caller no longer waits for it.
                await asyncio.shield(asyncio.wait_for(client.disconnect(), 5.0))
            except Exception:  # noqa: BLE001
                pass

    def start_lan_session(self) -> None:
        """Start the optional LAN session keeper (issue #18, 2026-12-06).

        The station only streams readable BLE telemetry while something holds a network session;
        the reporter proved it by leaving the vendor app open on wifi with the phone's Bluetooth
        off. This holds an equivalent subscription from Home Assistant. Read-only: it subscribes,
        asks for attributes and merges what arrives - it never writes to the station.
        """
        if self._lan_task is not None and not self._lan_task.done():
            return
        opts = self.entry.options if self.entry else {}
        host = str(opts.get(CONF_TCP_HOST) or "").strip()
        if not opts.get(CONF_LAN_SESSION) or not host:
            return
        self.lan_session_stats.update(
            enabled=True, host=host, port=int(opts.get(CONF_TCP_PORT) or DEFAULT_TCP_PORT)
        )
        self._lan_task = self.hass.async_create_background_task(
            self._run_lan_session(host, int(opts.get(CONF_TCP_PORT) or DEFAULT_TCP_PORT)),
            name=f"oupes_lan_session_{self.address}",
        )

    def _apply_lan_attrs(self, attrs: dict[int, int | float]) -> None:
        """Publish LAN values only for dpids Bluetooth has never produced (2026-12-08, issue #18)."""
        gap = {a: v for a, v in attrs.items() if a not in self._ble_attrs_seen}
        # A small, fixed sample so a report can compare the two channels where they disagree.
        # Numbers only, and only for attributes either channel is expected to carry.
        if 3 in attrs:
            self.lan_session_stats["dpid3"] = attrs[3]
        if not gap:
            return
        live = dict(self._live_data or {"attrs": {}, "ext_batteries": {}})
        merged = dict(live.get("attrs") or {})
        for attr, value in gap.items():
            if attr == 101:
                continue
            merged[attr] = value
        live["attrs"] = merged
        live["ext_batteries"] = live.get("ext_batteries") or {}
        self._live_data = live
        try:
            self.async_set_updated_data(live)
        except RuntimeError:
            return

    async def _run_lan_session(self, host: str, port: int) -> None:
        """Hold the network session, and fill the gaps Bluetooth leaves (issue #18).

        The station only streams readable Bluetooth telemetry while something holds a network
        session, so this exists to hold one.

        It publishes a value **only** for a dpid Bluetooth has never produced in this session. That
        rule exists because the two channels genuinely disagree on Battery Charge (100 % combined vs
        32 % internal pack), and a second source of truth for an entity that already works is a bug.
        But it turns out the LAN channel carries attributes Bluetooth does not: measured on the
        reporter's 2.1.5-beta1 diagnostics, `lan_session.dpids` contained 53/54/78/79/80 (the whole
        expansion pack), 7/8 (USB-A/USB-C watts) and 30 (runtime), none of which appeared on
        Bluetooth. Those sensors had never worked for him - the data was arriving and being thrown
        away.

        Read-only: it subscribes, asks for attributes, and merges what Bluetooth is missing.
        """
        stats = self.lan_session_stats
        try:
            def _on_event(kind: str, detail: str = "") -> None:
                if kind == "connect":
                    stats["connected"] = True
                    stats["connects"] += 1
                elif kind in ("disconnect", "error"):
                    stats["connected"] = False
                    stats["disconnects"] += 1
                    stats["last_close"] = f"{kind}: {detail}"[:200]

            async for attrs in async_tcp_stream(
                host, port, self.device_id, self.device_key, on_event=_on_event
            ):
                stats["connected"] = True
                stats["messages"] += 1
                stats["attributes"] = len(attrs)
                if not attrs:
                    continue
                stats["dpids"].update(attrs)
                self._apply_lan_attrs(attrs)
        except OupesTcpAuthError as exc:
            stats["last_error"] = f"station rejected the subscription: {exc}"
            _LOGGER.warning(
                "%s: LAN session rejected - device id or device key does not match (%s)",
                self.device_name or self.address, exc,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - keep BLE alive whatever happens here
            stats["last_error"] = str(exc)
            _LOGGER.debug("LAN session stopped: %s", exc, exc_info=True)
        finally:
            stats["connected"] = False

    def stop_lan_session(self) -> None:
        if self._lan_task is not None and not self._lan_task.done():
            self._lan_task.cancel()
        self._lan_task = None
        self.lan_session_stats["connected"] = False

    async def async_shutdown(self) -> None:
        """Stop polling AND release the held BLE connection.

        Idempotent: called early on the HA-stop bus event *and* again from
        async_unload_entry; the second call must not re-disconnect a fresh
        client an in-flight reload may already have opened.

        The base class cancels the update task; it knows nothing about the
        long-lived client the continuous task keeps open. Without this, every
        config-entry reload or HA restart strands one GATT connection on the
        BLE proxy, and two or three of those wedge the proxy for everything.
        """
        self.stop_lan_session()
        if getattr(self, "_shutdown_started", False):
            return
        self._shutdown_started = True
        self.stop_continuous_connection()
        client, self._active_client = self._active_client, None
        if client is not None:
            try:
                await asyncio.shield(asyncio.wait_for(client.disconnect(), 5.0))
            except Exception:  # noqa: BLE001
                pass
        await super().async_shutdown()

    # -- Internal BLE connection logic ----------------------------------------

    async def _connect_once(self, ble_device) -> tuple[bool, OUPESData]:
        """Single BLE connection attempt.

        Returns:
            (dropped_quickly, data)
            dropped_quickly - True if device disconnected in <2 s with no data
                              (caller should retry); False otherwise.
            data            - dict with keys 'attrs' and 'ext_batteries'.
        """
        # Pre-seed attrs that the firmware only sends sporadically so their
        # entities hold a stable value instead of oscillating to Unknown.
        attrs: dict[int, int] = {105: 1}  # Charge Mode default = Fast (factory default)
        ext_batteries: dict[int, dict[int, int]] = {1: {}}  # pre-seed slot 1 to match current_slot default
        current_slot = 1
        got_data = False
        disconnected_event = asyncio.Event()
        connect_ts = _time.monotonic()
        data: OUPESData = {"attrs": attrs, "ext_batteries": ext_batteries}

        def on_disconnect(_client: BleakClient) -> None:
            uptime = _time.monotonic() - connect_ts
            _LOGGER.debug("Device %s disconnected after %.1fs", self.address, uptime)
            disconnected_event.set()

        rolling_soc: list[int] = [-1]
        rolling_grid: list[int] = [0]
        o_pkt_buf: list[bytearray] = []

        def _apply_parsed(parsed: dict[int, int]) -> None:
            """Merge parsed attribute values into running data dicts."""
            nonlocal got_data, current_slot
            got_data = True
            self.station_ownership = "home_assistant"
            if 101 in parsed:
                slot = parsed[101]
                # Slot 0 is not a battery. The firmware emits dpid 101 = 0 during
                # init, before any pack answers, and the old code happily created a
                # whole "External Battery 0" entity set from it - permanently
                # unavailable (field report 2026-11-28, Guardian V2 with 3 packs).
                # Real slots are numbered from 1; ignore anything outside 1..8.
                if 1 <= slot <= 8:
                    current_slot = slot
                    if slot not in ext_batteries:
                        ext_batteries[slot] = {}
            if 3 in parsed:
                rolling_soc[0] = parsed[3]
            if 22 in parsed:
                rolling_grid[0] = parsed[22]
            for attr, val in parsed.items():
                if attr in EXT_BATTERY_ATTRS:
                    # Only store per-pack telemetry for a slot that exists. With
                    # current_slot left at the last valid slot when the firmware
                    # emits dpid 101 = 0, writing here would silently relabel those
                    # frames as pack 1.
                    if current_slot in ext_batteries:
                        ext_batteries[current_slot][attr] = val
                        if attr == 78:
                            ext_batteries[current_slot]["last_runtime_min"] = min(val, self._runtime_max_minutes)
                elif attr != 101:
                    attrs[attr] = val
                    self._ble_attrs_seen.add(attr)
                    if attr == 30:
                        attrs["last_runtime_min"] = min(val, self._runtime_max_minutes)

        def _flush_pkt_buf() -> None:
            """Parse buffered packet sequence and apply results."""
            if not o_pkt_buf:
                return
            parsed = parse_packet_sequence(o_pkt_buf, packed_certain=self.packed_certain)
            if parsed:
                _apply_parsed(parsed)
                if self._debug_attrs:
                    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
                    self._debug_log_packet(
                        ts, o_pkt_buf[0], parsed,
                        current_slot, rolling_soc[0], rolling_grid[0],
                        raw_logged=True,
                    )
            o_pkt_buf.clear()

        def notification_handler(_sender: int, raw: bytearray) -> None:
            if len(raw) < 2:
                return
            st = self.link_stats
            st["notifications"] += 1
            st["bytes_rx"] += len(raw)
            if len(st["recent_rx"]) >= 6:
                del st["recent_rx"][0]
            st["recent_rx"].append({"i": raw[1] & 0x7F, "len": len(raw), "hex": bytes(raw).hex()})
            self._note_exchange("rx", self._classify_packet(raw)[0], len(raw))
            st["last_notification_ago_s"] = 0
            self._last_notification = _time.monotonic()
            label = self._classify_packet(raw)[0]
            st["opcodes"][label] = st["opcodes"].get(label, 0) + 1
            self.note_refusal(bytes(raw))
            pkt_sn = raw[1]
            pkt_index = pkt_sn & 0x7F
            is_last = bool(pkt_sn & 0x80)

            # Log raw packet immediately (before buffering)
            if self._debug_raw and self._raw_csv_path:
                ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
                cmd, pi, il = self._classify_packet(raw)
                self._csv_append(self._raw_csv_path, [[
                    ts, "RX", cmd, pi,
                    "Y" if il else "N", raw.hex(),
                ]])

            # Multi-packet reassembly: new idx-0 flushes any prior buffer
            if pkt_index == 0:
                _flush_pkt_buf()
            o_pkt_buf.append(bytearray(raw))
            if is_last:
                _flush_pkt_buf()

        try:
            client = await establish_connection(
                client_class=BleakClient,
                device=ble_device,
                name=self.address,
                disconnected_callback=on_disconnect,
                max_attempts=2,
            )
        except asyncio.CancelledError:
            raise  # let HA handle task cancellation
        except Exception as exc:  # noqa: BLE001
            _LOGGER.debug("BLE error on %s: %s", self.address, exc)
            raise UpdateFailed(f"BLE connection failed for {self.address}: {exc}") from exc

        try:
            # -- Step 1: wait for GATT discovery (match Android timing) ---
            await asyncio.sleep(1.8)
            if disconnected_event.is_set():
                uptime = _time.monotonic() - connect_ts
                return (uptime < 2.0 and not got_data), data

            # -- Step 2: subscribe to notifications -----------------------
            await client.start_notify(NOTIFY_CHAR_UUID, notification_handler)
            st = self.link_stats
            st["connected"] = True
            st["connects"] += 1
            st["link_up_since"] = _time.monotonic()
            self._link_origin = st["link_up_since"]
            st["exchange"] = []
            st["exchange_origin"] = "connect #%d" % st["connects"]
            await asyncio.sleep(0.2)
            if disconnected_event.is_set():
                return True, data

            # -- Step 3: send 11-packet init sequence (or none) -----------
            init_seq = self.init_sequence_for(ble_device)
            if init_seq is None:
                self._raise_unknown_family_issue()
                return (False, data)
            for i, pkt in enumerate(init_seq):
                if disconnected_event.is_set():
                    uptime = _time.monotonic() - connect_ts
                    return (uptime < 2.0 and not got_data), data
                try:
                    await client.write_gatt_char(
                        WRITE_CHAR_UUID, pkt, response=False
                    )
                    await asyncio.sleep(0.01)
                except BleakError as exc:
                    _LOGGER.warning(
                        "Init packet %d error on %s: %s", i, self.address, exc
                    )

            await self._send_experimental_gates(client, disconnected_event)

            # -- Step 3b: send any queued command -------------------------
            if self._pending_command is not None:
                cmd = self._pending_command
                self._pending_command = None
                try:
                    await client.write_gatt_char(
                        WRITE_CHAR_UUID, cmd, response=False
                    )
                    self._debug_log_tx(cmd, "queued_cmd")
                    await asyncio.sleep(0.1)
                except BleakError as exc:
                    _LOGGER.warning(
                        "Failed to send queued command to %s: %s",
                        self.address, exc,
                    )

            # -- Step 3c: send settings query (Cmd2) ---------------------
            for qpkt in self._settings_query_pkts + self._telemetry_query_pkts:
                if disconnected_event.is_set():
                    break
                try:
                    await client.write_gatt_char(
                        WRITE_CHAR_UUID, qpkt, response=False
                    )
                    self._note_exchange("tx", "cmd2_query", len(qpkt))
                    self._debug_log_tx(qpkt, "cmd2_query")
                    await asyncio.sleep(0.15)
                except BleakError as exc:
                    _LOGGER.debug(
                        "Settings query error on %s: %s", self.address, exc,
                    )
                    break

            # -- Step 4: keepalive loop + collect notifications ------------
            async def keepalive_loop() -> None:
                await asyncio.sleep(KEEPALIVE_FIRST_DELAY)
                while not disconnected_event.is_set():
                    try:
                        await client.write_gatt_char(
                            WRITE_CHAR_UUID, KEEPALIVE_PKT, response=False
                        )
                    except BleakError:
                        break
                    await asyncio.sleep(KEEPALIVE_INTERVAL)

            keepalive_task = asyncio.create_task(keepalive_loop())
            try:
                await asyncio.wait_for(
                    disconnected_event.wait(), timeout=SCAN_DURATION
                )
            except asyncio.TimeoutError:
                pass  # normal - full duration elapsed
            finally:
                keepalive_task.cancel()
                try:
                    await keepalive_task
                except (asyncio.CancelledError, BleakError):
                    pass

            try:
                await client.stop_notify(NOTIFY_CHAR_UUID)
            except BleakError:
                pass

        except BleakError as exc:
            _LOGGER.debug("BLE error on %s: %s", self.address, exc)
            raise UpdateFailed(f"BLE connection failed for {self.address}: {exc}") from exc
        except asyncio.CancelledError:
            _LOGGER.debug("BLE connection to %s was cancelled", self.address)
            raise
        finally:
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001
                pass

        self._merge_attr_hold(attrs)
        self._merge_pack_hold(ext_batteries)
        return False, data

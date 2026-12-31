"""BLE protocol constants and packet parser for the OUPES Mega 1.

All values here were reverse-engineered from an Android HCI snoop capture
(btsnoop_hci.log) of the official Cleanergy app.
"""

import hashlib

# GATT identifiers

SERVICE_UUID     = "00001910-0000-1000-8000-00805f9b34fb"
WRITE_CHAR_UUID  = "00002b11-0000-1000-8000-00805f9b34fb"  # write-without-response
NOTIFY_CHAR_UUID = "00002b10-0000-1000-8000-00805f9b34fb"  # notify

# Keepalive
# Without this the device terminates the session exactly 10 s after last tx.

KEEPALIVE_PKT          = bytes.fromhex("0180030254010000000000000000000000000076")
KEEPALIVE_FIRST_DELAY  = 6.0   # seconds after init sequence completes
KEEPALIVE_INTERVAL     = 10.0  # seconds between subsequent keepalives
# With the poke option on, the app's poke frames are re-sent every this many keepalive
# ticks (6 x 10 s = once a minute), not just once per connect: the app pokes repeatedly, and
# a WP station that does not count a bare keepalive as "activity" goes back to sleep
# (issue #51, 2026-12-14).
POKE_RESEND_TICKS      = 6

# Initialization sequence
# The 11 packets below are sent to WRITE_CHAR_UUID immediately after
# subscribing to notifications.  Packet index 6 embeds the binding key
# ("bd236b1695" in the captured sample) at bytes 4-13.  On Guardian / D5 V2 stations that
# key is md5(userId)[:10], so it identifies the account, not the unit: every station the
# account paired carries the same bytes.

APP_INIT_SEQUENCE = [
    bytes.fromhex("0100019901010101010101010101010101010192"),
    bytes.fromhex("010101010101010101010101010101010101018f"),
    bytes.fromhex("0102000000000000000000000000000000000082"),
    bytes.fromhex("01030000000000000000000000000000000000a8"),
    bytes.fromhex("010400000000000000000000000000000000007e"),
    bytes.fromhex("0105000000000000000000000000000000000054"),
    bytes.fromhex("01060000626432333662313639350000000000d7"),  # "bd236b1695" token
    bytes.fromhex("0107000000000000000000000000000000000000"),
    bytes.fromhex("0108000000000000000000000000000000000081"),
    bytes.fromhex("01890000000000000000000000000000000000c0"),
    bytes.fromhex("0180020101000000000000000000000000000016"),
]

# Attribute maps
# Attr numbers are consistent between BLE and the WiFi/cloud protocol.
# "bool" attrs are exposed as binary sensors; all others as regular sensors.

ATTR_MAP: dict[int, tuple[str, str]] = {
    1:   ("AC Output",               "bool"),
    2:   ("DC Output",               "bool"),
    3:   ("Battery",                 "pct"),
    4:   ("Total Output Power",      "W"),  # Mega 1: AC + DC; Guardian: AC only (see _OUTPUT_POWER_DPIDS)
    5:   ("AC Output Power",         "W"),  # the AC outlets; what the Cleanergy app shows as AC
    6:   ("DC 12V Output",          "W"),   # cigarette lighter / car charger port
    7:   ("USB-C Output",            "W"),   # confirmed USB-C port output wattage
    8:   ("USB-A Output",            "W"),
    9:   ("Unknown",                 "raw"),
    21:  ("Total Input Power",       "W"),
    22:  ("Grid Input Power",        "W"),
    23:  ("Solar Input Power",       "W"),   # confirmed: 0 with no solar, tracks app SOLAR reading exactly
    30:  ("Remaining Runtime",       "min"),   # very inaccurate with no load or variable load (e.g. 5940 = 99h when outputs off/low)
    32:  ("Main Unit Temperature",    "F/10"),  # /10 = temperature in deg F - confirmed always deg F regardless of app unit setting
                                                   # (btsnoop across F->C->F app switch showed smooth cooling trend, never
                                                   # dropped to ~357 range; firmware always sends in deg F)
    51:  ("Unknown (attr 51)",       "raw"),  # constant=2 in all sessions; attr 51=2 in both confirmed-Slow (br8) AND confirmed-Fast (br9) charging modes -> NOT the charging mode indicator
    53:  ("Unknown (attr 53)",       "raw"),
    54:  ("Unknown (attr 54)",       "raw"),
    84:  ("AC Output Control",       "bool"),
    105: ("Charge Mode",               "bool"),  # 1 = Fast Charge (factory default), 0 = Slow Charge
    # DC 800 alternator charger block (issue #50, 2026-12-15). One field at a time was switched in
    # the vendor app and the frames compared, so the meaning of each dpid below is measured, not
    # guessed; fields the reporter could not pin down (205-207, 210, 212, 213, 215-217) stay
    # unmapped on purpose.
    201: ("Charger Mode",              "raw"),   # 1 Charge, 2 Reverse Charge, 4 Maintenance
    202: ("Start Work",                "bool"),  # 1 while any mode is active, 0 when not (issue #50, 2026-12-16: the reporter corrected the earlier "reverse charge only" reading)
    203: ("External Battery Voltage",  "V/10"),  # 13.2 V -> 132
    204: ("Reverse Charge Power",      "W"),
    208: ("Maximum Output Power",      "W"),     # the app's Max Output Power setting
    209: ("Starting Voltage",          "V"),      # the app's Starting Voltage setting (whole volts)
    211: ("External Battery Current",  "A/10"),  # 28.6 A -> 286, only while reverse charging
    214: ("Connected Station Voltage", "V/10"),  # the receiving station's battery, 52.9 V -> 529
    218: ("Standby Timeout",           "min"),    # 60 or 1440 seen
                                                    #   APK: DeviceSettingFragment clickFastCharge/clickSlowCharge -> Cmd3 DPID 105
                                                    #   S2_V2DetailFragment queries {105} via Cmd2 at initData()
                                                    #   Pre-conditions (APK): ledSw0==0 AND acInput==0 before toggling
}

# Attrs that arrive grouped by slot; attr 101 carries the slot index (1 or 2).
# On the OUPES Mega 1, up to 2 external battery packs connect via a single
# expansion port.  Attr 51 reflects the count of connected packs;
# attrs 78+101 are in one packet type; attrs 79+80 in a separate packet type
# (never share a packet with 78/101):
#   78 + 101: per-pack MULTIPLEXED data - see attr 78 note below
#   79 + 80:  external battery SoC (direct %) + battery temperature in 0.1 deg F
EXT_BATTERY_ATTRS: set[int] = {53, 54, 78, 79, 80}
EXT_BATTERY_MAP: dict[int, tuple[str, str]] = {
    78: ("Remaining Runtime / Voltage", "min/mV"),
                                                  # MULTIPLEXED by value range:
                                                  #   0-5940      = per-pack remaining runtime in minutes
                                                  #                 (5940 = charging/idle sentinel ~ 99 h)
                                                  #   44000-58500 = battery pack voltage in millivolts <- CONFIRMED
                                                  #                 e.g. 53025 = 53.025 V (51.2 V nominal LiFePO4,
                                                  #                 range 44 V empty -> 58.4 V full charge)
                                                  #                 correlation: higher mV = higher SoC [ok]
                                                  #   8000-30000  = unknown; values spaced ~1690 apart,
                                                  #                 possibly time-to-full estimate in some unit
    79: ("External Battery SoC",        "%"),     # direct battery % (0-100); raw value = % confirmed
    80: ("Temperature",                 "F/10"),  # external battery temperature x0.1 deg F (e.g. 878 -> 87.8 deg F) - confirmed vs app display
}

# Attr 78 is MULTIPLEXED by value range (see the 78 note in EXT_BATTERY_MAP):
#   0 - 5,940      per-pack remaining runtime in minutes (5,940 = the 99 h
#                  charging/idle sentinel)
#   44,000-58,500  pack voltage in MILLIVOLTS (53,025 = 53.025 V)
#   8,000-30,000   unidentified; values ~1,690 apart, possibly time-to-full
# Only the millivolt band may become a voltage reading. A runtime sentinel or
# an unidentified value is None here, never a guess: publishing a sentinel as
# 59.4 V would put a number nobody can act on in front of the owner, which is
# the failure mode this module refuses everywhere else.
PACK_MV_MIN = 40_000
PACK_MV_MAX = 60_000


def pack_voltage_text(raw: object) -> str | None:
    """Attr 78 for display: "53.02 V" when the pack is reporting millivolts, otherwise
    "only reported at 100 %".

    The numeric sensor is honest but useless on a device page: the firmware emits a pack
    voltage only while that pack sits at 100 % SoC (3,812 of 357,757 attr-78 frames in the
    four-day capture), so it reads Unknown almost always. Saying why is more useful than
    showing nothing - but only once the pack has reported at all; None means no data.
    """
    if raw is None:
        return None
    volts = pack_voltage_v(raw)
    if volts is None:
        return "only reported at 100 %"
    return f"{volts:.2f} V"


def pack_voltage_v(raw: object) -> float | None:
    """Pack voltage in volts from a multiplexed attr-78 reading, or None.

    Returns None for the runtime band, the unidentified band and anything
    that is not a plain int (bool included - True would otherwise read
    0.001 V through plain arithmetic).
    """
    if isinstance(raw, bool) or not isinstance(raw, int):
        return None
    if not PACK_MV_MIN <= raw <= PACK_MV_MAX:
        return None
    return round(raw / 1000.0, 2)


# Convenience set of attrs that should become binary sensors
BOOL_ATTRS = {attr for attr, (_, unit) in ATTR_MAP.items() if unit == "bool"}

# Output bitmask bits (attr 1)
# Bit positions in the attr-1 bitmask sent by the device and written to control
# each output independently.  Confirmed by correlating HCI write commands with
# matching attr-1 notification values in the btsnoop captures.
OUTPUT_AC_BIT    = 0x01   # bit 0 - AC inverter output
OUTPUT_DC12V_BIT = 0x02   # bit 1 - DC 12 V cigarette-lighter output
OUTPUT_USB_BIT   = 0x04   # bit 2 - USB-A / USB-C combined output

# Product ids whose attr-1 output bitmask uses a different USB bit from the Mega default (0x04).
# Measured on xLtGhT (S2 V2 / Mega 2 V2, issue #51, 2026-12-23): the station's own local cloud
# path uses 1 = AC, 2 = car port, 8 = USB (oupes_local 0.8.3, github.com/ryanbytes/ha-oupes-mega2).
# Writing 0x04 on that model toggles nothing, which is why the USB switch never turned the port
# on. Everything else observed so far keeps 0x04.
USB_OUTPUT_BIT_BY_PRODUCT: dict[str, int] = {"xLtGhT": 0x08}


def _crc8(data: bytes) -> int:
    """CRC-8 (SMBUS) over `data` using polynomial 0x07, init 0x00."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


def build_config_net_packets(
    ssid: str,
    psk: str,
    device_key: str,
    open_id: str,
    bssid: str = "",
) -> list[bytes]:
    """Build BLE config-net CMD1 packets using the Cleanergy wire format."""
    ssid_bytes = ssid.encode("utf-8")
    psk_bytes = psk.encode("utf-8")
    key_bytes = device_key.encode("ascii")
    open_id_bytes = open_id.encode("ascii")
    if len(ssid_bytes) > 32 or len(psk_bytes) > 64:
        raise ValueError("Wi-Fi SSID or password exceeds the config-net limit")
    if len(key_bytes) != 10 or len(open_id_bytes) > 33:
        raise ValueError("Invalid device key or openId length")

    normalized_bssid = bssid.replace(":", "").replace("-", "").strip()
    try:
        bssid_bytes = bytes.fromhex(normalized_bssid)
    except ValueError:
        bssid_bytes = b""
    if len(bssid_bytes) != 6:
        bssid_bytes = bytes(6)

    ssid_field = ssid_bytes.ljust(32, b"\x00") if ssid_bytes else b"\x02" * 32
    command = (
        b"\x01\x99"
        + ssid_field
        + psk_bytes.ljust(64, b"\x00")
        + bssid_bytes
        + key_bytes
        + open_id_bytes.ljust(33, b"\x00")
        + bytes(8)
    )

    packets = []
    for offset in range(0, len(command), 17):
        packet_index = offset // 17
        chunk = command[offset : offset + 17].ljust(17, b"\x00")
        if offset + 17 >= len(command):
            packet_index |= 0x80
        body = b"\x01" + bytes((packet_index,)) + chunk
        packets.append(body + bytes((_crc8(body),)))
    return packets


def build_output_command(bitmask: int) -> bytes:
    """Build a 20-byte BLE write command that sets the output-enable bitmask.

    Args:
        bitmask: new value for attr 1 (OR the OUTPUT_*_BIT constants you want ON).

    Returns:
        20-byte packet ready to be written to WRITE_CHAR_UUID.
    """
    pkt = bytearray(20)
    pkt[0] = 0x01
    pkt[1] = 0x80
    pkt[2] = 0x03
    pkt[3] = 0x02
    pkt[4] = 0x01       # attr number
    pkt[5] = bitmask & 0xFF
    pkt[19] = _crc8(bytes(pkt[:19]))
    return bytes(pkt)


def _int_byte_size(value: int) -> int:
    """Return the minimum number of bytes needed to represent *value* (1, 2, or 4)."""
    if value < 0:
        value = value & 0xFFFFFFFF  # treat as unsigned 32-bit
    if value <= 0xFF:
        return 1
    if value <= 0xFFFF:
        return 2
    return 4


def unpack_night_window(raw: object) -> tuple[int, int] | None:
    """(start, end) minutes-of-day from the Night Mode window register (dpid 65).

    Decoded from the app on 2026-11-27: 65 = (end << 16) | start, both minutes from
    midnight. The app's 23:10 - 00:30 (+1 day) read back as (30 << 16) | 1390 =
    1,967,470, i.e. an exact match, and an earlier value of 88,212,795 was
    start 22:19 / end 22:26. There is no flag for the end wrapping past midnight.
    """
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        return None
    return raw & 0xFFFF, (raw >> 16) & 0xFFFF


def pack_night_window(start_min: int, end_min: int) -> int:
    """Inverse of unpack_night_window. Minutes are wrapped into one day."""
    return ((end_min % 1440) << 16) | (start_min % 1440)


def build_setting_command(dpid: int, value: int) -> bytes:
    """Build a 20-byte BLE Cmd3 packet that writes a single device setting.

    This is the Cmd3 protocol used by the Cleanergy app to set standby
    timeouts, ECO mode, silent mode, etc.

    Packet layout: ``01 80 03 <total_len> <dpid> <value_le-...> 00-... <crc8>``

    Args:
        dpid:  The device property ID (e.g. 45 for machine standby).
        value: Integer value to write (in the unit expected by the device,
               e.g. seconds for standby timeouts).

    Returns:
        20-byte packet ready to be written to WRITE_CHAR_UUID.
    """
    val_size = _int_byte_size(value)
    val_bytes = (value & (0xFFFFFFFF if val_size == 4 else (1 << (val_size * 8)) - 1)).to_bytes(val_size, "little")
    # total_len = 1 (dpid byte) + val_size
    total_len = 1 + val_size

    pkt = bytearray(20)
    pkt[0] = 0x01
    pkt[1] = 0x80
    pkt[2] = 0x03       # Cmd3
    pkt[3] = total_len
    pkt[4] = dpid & 0xFF
    pkt[5: 5 + val_size] = val_bytes
    pkt[19] = _crc8(bytes(pkt[:19]))
    return bytes(pkt)


def build_query_command(dpids: list[int]) -> bytes:
    """Build a 20-byte BLE Cmd2 packet that queries current setting values.

    The device responds with TLV notification packets containing the current
    values of the requested DPIDs, using the same format as telemetry.

    Packet layout: ``01 80 02 <count> <dpid1> <dpid2> ... 00-... <crc8>``

    Args:
        dpids: List of DPID numbers to query (max 15 per packet).

    Returns:
        20-byte packet ready to be written to WRITE_CHAR_UUID.
    """
    count = min(len(dpids), 15)  # bytes 4-18 = max 15 DPIDs
    pkt = bytearray(20)
    pkt[0] = 0x01
    pkt[1] = 0x80
    pkt[2] = 0x02       # Cmd2 = query/read
    pkt[3] = count
    for i in range(count):
        pkt[4 + i] = dpids[i] & 0xFF
    pkt[19] = _crc8(bytes(pkt[:19]))
    return bytes(pkt)


def build_query_commands(dpids: list[int], batch_size: int = 7) -> list[bytes]:
    """Build one or more Cmd2 query packets, split into small batches.

    The official Cleanergy app sends settings queries in groups of 5-8 DPIDs.
    Splitting large DPID lists into small batches avoids potential firmware
    limitations on single-packet query size.

    Args:
        dpids:      Sorted list of DPID numbers to query.
        batch_size: Max DPIDs per packet (default 7, matching app behaviour).

    Returns:
        List of 20-byte packets.
    """
    packets: list[bytes] = []
    for start in range(0, len(dpids), batch_size):
        batch = dpids[start : start + batch_size]
        packets.append(build_query_command(batch))
    return packets


# --------------------------------------------------------------------------
# AUTH / config-net-info sequence  --  RECONSTRUCTED FROM THE CLEANERGY APK
# (SingleBleDevice.getBleToDeviceSendConfigNetInfoCmd1, "WP" branch).
#
# Payload (170 bytes) = 01 LEN ssid[32] passwd[64] bssid[6] key[10]
#                       openId[33] cmd[4] cmd[4] rsvd[10] userId[5]
# LEN = 0xA8 (168 = bytes following the length byte) for devices whose BLE
# name is "WP" (Guardian / power-station family).  Empty SSID is filled with
# 0x01 bytes (NOT 0x02 -- with 0x02 the station rejects the frame), every
#                       other field is zero right-padded.
# Framing: 20-byte frames of [prefix, idx, 17 payload bytes, CRC8-SMBUS],
# followed by the 0x89 region frame.
#
# openId and userId MUST belong to the cloud account that owns the station --
# the firmware rejects the AUTH otherwise (reply byte 4 = 0x01) and the station
# drops the link after ~4 s.  They are supplied by the caller from the
# integration options (openId comes from the cloud device record, userId from
# the cloud login response); nothing about the account is stored here.
# --------------------------------------------------------------------------
OUPES_CMD_FIELD = 16          # value the app passes as `cmd` for BLE
OUPES_LEN_BYTE = 0xA8         # 168-byte field block (WP / power stations)


def _field(s: str, n: int) -> bytes:
    """ASCII field, zero right-padded (matches adjustWidthBaseStr)."""
    return s.encode("ascii", "ignore").ljust(n, b"\x00")[:n]


# Attributes whose value may legitimately be NEGATIVE.  The TLV values are raw
# little-endian integers; reading one as unsigned turns a small negative into a value near
# 4.29e9, which is what a Mega 2 Pro reported for grid input (issue #2: 4,294,967,196 =
# 2^32 - 100, i.e. -100 W).
#
# What the sign MEANS was settled later, with a meter rather than an assumption (issue #41,
# 2026-12-10): on a Mega 2 Pro in EPS mode, the reading was -84 W while a Kill-A-Watt on the
# same cable measured ~85 W flowing INTO the station, and the vendor app shows that same
# situation as +77 W.  So negative means power drawn from the wall, not exported - the
# opposite of what this note said before, which came from issue #2's guess.  The sign is
# left exactly as the station sends it (negating it would also change every Guardian) and
# the discrepancy with the app is documented in docs/GUARDIAN-WP-BLE.md §14 instead.
#
# Grid input is the only telemetry field observed to go negative: solar and total input are
# sums of sources and have only been seen at or above zero, so they stay unsigned on
# purpose - a value that suddenly reads ~4.29e9 there would mean a different bug worth
# seeing, not one to mask.
SIGNED_ATTRS: frozenset[int] = frozenset({
    22,   # grid input power (W) - negative while exporting
})


def _decode_attr_int(attr: int, val_bytes: bytes) -> int:
    """Little-endian TLV value, sign-extended for the attributes that can go negative."""
    if not val_bytes:
        return 0
    value = int.from_bytes(val_bytes, "little")
    if attr in SIGNED_ATTRS and len(val_bytes) == 4 and value >= 0x80000000:
        value -= 0x100000000
    return value


def derive_device_key(user_id: int) -> str:
    """The binding key the vendor app writes for an account's own user id.

    Lowercase hex ``md5(str(userId))`` truncated to ten characters. Read out of
    the Cleanergy APK, where ``KeyUtils.createDeviceKey()`` is
    ``encodeMD5(NetApi.getUserId()).substring(0, 10)``, and confirmed on a
    Guardian 6000 V2: a frame carrying this key is accepted and one carrying any
    other key is refused.

    Measured on the same station, the ``openId`` travelling in the same frame is
    not checked at all - zero-filled it still streamed telemetry - while a wrong
    userId is refused. So this key plus the userId is the whole credential, and
    both are known from a password login, which is why the cloud path works
    without a WeChat openid.

    Note what this is not: it is a hash of an user ID, not a per-station
    secret. Every station an account pairs receives the same key, and anyone who
    knows the user ID can compute it. See docs/GUARDIAN-WP-BLE.md.
    """
    return hashlib.md5(str(int(user_id)).encode("ascii")).hexdigest()[:10]


OUPES_LEN_BYTE_TOKEN = 0xA3  # the app's opcode when it HAS a claim token


def build_config_net_info_token(
    device_key: str,
    token: str,
    *,
    cmd: int = OUPES_CMD_FIELD,
    prefix: int = 0x01,
    ssid_fill: int = 0x01,
) -> list[bytes]:
    """The app's AUTH frame when it authenticates with a claim token (opcode 0xA3).

    Measured from the app's own frame builder (see g6-power/oupes-apk-re/README.md): the opcode
    is chosen at runtime - 0xA8 when the station advertises ``WP`` and the app has no token,
    0xA3 when a token is present - and with a token the 30 characters go in the 33-byte slot
    that otherwise carries the openId, with **no userId appended** afterwards.

    This is the shape the app uses when it opens a station's device page, which is the one
    behaviour that has ever made a Mega answer with readable frames (issue #17/#18: an app
    session leaves the station emitting tagged frames for 10-15 s). Everything here is the
    recorded layout; nothing is guessed.
    """
    key = device_key.strip()
    if not key:
        return []
    cmd_b = bytes([(cmd >> 24) & 0xFF, (cmd >> 16) & 0xFF, (cmd >> 8) & 0xFF, cmd & 0xFF])
    body = bytearray()
    body += bytes([OUPES_LEN_BYTE_TOKEN])
    body += bytes([ssid_fill]) * 32
    body += bytes(64)                                     # password
    body += bytes(6)                                      # bssid
    body += _field(key, 10)
    body += _field(token.strip(), 33)                     # token where openId would be
    body += cmd_b
    body += cmd_b
    body += b"\x00" * 10
    # no user id: the token form has nothing after those ten zero bytes
    payload = bytes([0x01]) + bytes(body)

    frames = []
    for idx in range((len(payload) + 16) // 17):
        chunk = payload[idx * 17 : idx * 17 + 17].ljust(17, b"\x00")
        p = bytearray([prefix, idx]) + chunk
        p.append(_crc8(bytes(p[:19])))
        frames.append(bytes(p))
    end = bytearray(20)
    end[0], end[1] = prefix, 0x89
    end[19] = _crc8(bytes(end[:19]))
    frames.append(bytes(end))
    return frames


def build_config_net_info(
    device_key: str,
    open_id: str = "",
    user_id: int = 0,
    ssid: str = "",
    psk: str = "",
    bssid: str = "",
    cmd: int = OUPES_CMD_FIELD,
    prefix: int = 0x01,
    ssid_fill: int = 0x01,
) -> list[bytes]:
    """Build the app's config-net-info (AUTH) frame sequence.

    This is the packet the Cleanergy app sends to install / verify the
    10-character device key.  Sending anything shorter (e.g. a key plus a
    filler token) makes the station answer `03 80 01 01 01` and disconnect.
    """
    key = device_key.strip()
    if not key:
        return []
    ssid_f = bytes([ssid_fill]) * 32 if not ssid else _field(ssid, 32)
    cmd_b = bytes([(cmd >> 24) & 0xFF, (cmd >> 16) & 0xFF, (cmd >> 8) & 0xFF, cmd & 0xFF])
    body = bytearray()
    body += bytes([OUPES_LEN_BYTE])
    body += ssid_f
    body += _field(psk, 64)
    body += _field(bssid.replace(":", ""), 6)
    body += _field(key, 10)
    body += _field(open_id, 33)
    body += cmd_b
    body += cmd_b
    body += b"\x00" * 10
    body += user_id.to_bytes(5, "big")
    payload = bytes([0x01]) + bytes(body)

    frames = []
    for idx in range((len(payload) + 16) // 17):
        chunk = payload[idx * 17 : idx * 17 + 17].ljust(17, b"\x00")
        p = bytearray([prefix, idx]) + chunk
        p.append(_crc8(bytes(p[:19])))
        frames.append(bytes(p))
    end = bytearray(20)
    end[0], end[1] = prefix, 0x89
    end[19] = _crc8(bytes(end[:19]))
    frames.append(bytes(end))
    return frames


def _build_init_sequence_legacy(
    device_key: str = "bd236b1695",
    ssid: str = "",
    psk: str = "",
    region: str = "wp-cn",
) -> list[bytes]:
    """Original "TT" AUTH sequence (formerly APP_INIT_SEQUENCE) rebuilt for *device_key*.

    When *ssid*/*psk* are provided, builds the WiFi provisioning variant:
      pkts 0-1 : WiFi SSID (15 + 17 chars max)
      pkt  2   : WiFi password (17 chars max)
      pkts 6-8 : device_key + token
      pkt  0x89: server region code
    """
    import secrets
    kb = device_key.encode("ascii").ljust(10, b"\x00")[:10]

    if ssid:
        ssid_b = ssid.encode("ascii")
        psk_b = psk.encode("ascii")
        token = secrets.token_hex(15).encode("ascii")[:30]

        def _pkt(idx: int) -> bytearray:
            p = bytearray(20)
            p[0] = 0x01
            p[1] = idx
            return p

        def _fin(p: bytearray) -> bytes:
            p[19] = _crc8(bytes(p[:19]))
            return bytes(p)

        pkts = []

        # idx 0: WiFi-mode header + SSID first 15 chars
        p0 = _pkt(0x00)
        p0[2] = 0x01  # WiFi-mode flag
        p0[3] = (0x99 + len(psk_b)) & 0xFF  # PSK length header
        p0[4:4 + min(len(ssid_b), 15)] = ssid_b[:15]
        pkts.append(_fin(p0))

        # idx 1: SSID remaining chars (null-padded)
        p1 = _pkt(0x01)
        rem = ssid_b[15:32]
        p1[2:2 + len(rem)] = rem
        pkts.append(_fin(p1))

        # idx 2: WiFi password (null-padded)
        p2 = _pkt(0x02)
        pw = psk_b[:17]
        p2[2:2 + len(pw)] = pw
        pkts.append(_fin(p2))

        # idx 3-5: zeros
        pkts.append(_fin(_pkt(0x03)))
        pkts.append(_fin(_pkt(0x04)))
        pkts.append(_fin(_pkt(0x05)))

        # idx 6: credential-length header + key + token prefix
        p6 = _pkt(0x06)
        p6[2] = ((len(ssid_b) + len(psk_b)) * 8) & 0xFF  # credential length header
        p6[3] = (len(ssid_b) + len(token)) & 0xFF  # SSID + token length header
        p6[4:14] = kb
        p6[14:19] = token[0:5]
        pkts.append(_fin(p6))

        # idx 7: token middle (17 bytes)
        p7 = _pkt(0x07)
        p7[2:19] = token[5:22]
        pkts.append(_fin(p7))

        # idx 8: token end (8 bytes)
        p8 = _pkt(0x08)
        tok_end = token[22:30]
        p8[2:2 + len(tok_end)] = tok_end
        pkts.append(_fin(p8))

        # idx 0x89: server region (at byte offset 4, matching app layout)
        p89 = _pkt(0x89)
        rb = region.encode("ascii")[:15]
        p89[4:4 + len(rb)] = rb
        pkts.append(_fin(p89))

        # Final: cmd=2 query attr 1 (matches Cleanergy app terminator)
        pkts.append(bytes.fromhex("0180020101000000000000000000000000000016"))
        return pkts

    else:
        # Standard fallback (no wifi config)
        pkt6 = bytearray(20)
        pkt6[0:4] = b"\x01\x06\x00\x00"
        pkt6[4:14] = kb
        pkt6[19] = _crc8(bytes(pkt6[:19]))
        pkts = list(APP_INIT_SEQUENCE)
        pkts[6] = bytes(pkt6)
        return pkts


def build_init_sequence(
    device_key: str = "bd236b1695",
    ssid: str = "",
    psk: str = "",
    region: str = "wp-cn",
    open_id: str = "",
    user_id: int = 0,
) -> list[bytes]:
    """Return the AUTH frame sequence that installs / verifies *device_key*.

    Guardian and D5 V2 stations (the family that advertises the BLE name ``WP``,
    e.g. the Guardian 6000 V2) authenticate with the account-bound
    config-net-info frame, so pass the station owner's *open_id* and *user_id*.
    Without them these stations answer ``03 80 01 01 01`` and drop the link about
    four seconds after connecting.

    Legacy stations (BLE name ``TT``) leave both empty and receive the original
    sequence byte-for-byte unchanged.
    """
    if (open_id or user_id) and not ssid:
        return build_config_net_info(device_key, open_id=open_id, user_id=user_id)
    return _build_init_sequence_legacy(device_key, ssid=ssid, psk=psk, region=region)



# --------------------------------------------------------------------------
# Guardian / "WP" telemetry stream
#
# This firmware family answers queries with ONE TLV stream that is packed
# tightly across packet boundaries (entries straddle the 17-byte payload
# slices), and the notifications are prefixed 0x03 instead of 0x01:
#
#     [0x02][0x05][dpid][value: uint32 little-endian]    7 bytes per entry
#
# Notifications are ordered by pkgSn (byte 1: low 7 bits = index, bit 7 =
# last packet).  IMPORTANT: on the first packet byte 2 is the TLV tag 0x02,
# NOT a Cmd2/Cmd3 echo byte, so it must not be stripped the way settings
# responses are.
#
# MEASURED 2026-10-14, and it surprises everyone who reads this block: a Guardian
# 6000 V2 in continuous mode does NOT use tag 0x02.  Its telemetry arrives as
# [0x0A][0x05][dpid][uint32-le], which parse_ble_packet() decodes and
# parse_wp_stream() rejects outright (it requires 0x02 and returns {} on every such
# sequence).  Two consequences worth knowing:
#   * a record can straddle a packet boundary - a captured sequence split one as
#     `... 0a 05 | 17 00000000 ...`, so a per-packet regex over a capture will miss
#     dpids that the real reassembling parser finds.  Replay captures through the
#     parsers instead of grepping hex.
#   * the packing knowledge in parse_wp_stream() never runs for this traffic, which is
#     why packed dpids are ALSO unpacked by _split_packed_power() on the fallback path.
# --------------------------------------------------------------------------
WP_TLV_TAG = 0x02
# The numeric TLV tag used by the Mega family's telemetry and Cmd2 replies (issue #18, 2026-12-06).
# Same value as WP_TLV_TAG, different meaning: on the WP family 0x02 is a stream header
# ([0x02][len-5][dpid][u32]), here it prefixes [len][attr][value] entries exactly like 0x0A does.
TLV_TAG_NUMERIC = 0x02
# Settings arrive in the same replies as readings. Without them in the accepted set, a single-packet
# settings reply dropped every one (screen and standby timeouts, limits, ECO, charge power): their
# number/switch entities only filled in when a reply happened to span packets, whose reader has no guard.
# Every series' settings (const.SERIES_SETTINGS) plus the ECO times the number entities also write;
# listed here because this module imports only the standard library, and
# tests/test_mega1_original_settings.py keeps the two in step.
SETTING_DPIDS: frozenset[int] = frozenset({
    27, 41, 45, 46, 47, 48, 49, 58, 60, 63, 64, 65, 66, 67, 105, 106, 110, 111, 112, 113, 114, 115,
    # DC 800 alternator charger writable settings (issue #50): Start Work, Max Output Power,
    # Starting Voltage, Standby Timeout.
    202, 208, 209, 218,
})
_SETTING_DPIDS = SETTING_DPIDS
_NUMERIC_TAG_ATTRS = frozenset(ATTR_MAP) | frozenset(EXT_BATTERY_MAP) | _SETTING_DPIDS
WP_TLV_LEN = 0x05
WP_TLV_SIZE = 7

# DPIDs whose 4-byte value slot holds TWO uint16 halves instead of one uint32.
# On the Guardian 6000 V2, dpid 23 (solar / PV input power) is the power of the two
# DC inputs, low half first.  Decoded as a plain uint32 it shows up as ~131,000,000 W.
# Verified against the real station -- the two halves add up to dpid 21 (Total Input
# Power) exactly in every sample taken: 0x07d107cf -> 1999+2001 = 4000 W, 0x07d007ce
# -> 1998+2000 = 3998 W, 0x07d20287 -> 647+2002 = 2649 W (each matched dpid 21).
# PV voltage is reported elsewhere (reads ~140 V), so these are watts, not 0.1 V.
#
# The aggregate stays under dpid 23 so the existing "Solar Input Power" entity is
# correct on its own; the two readings are also published under pseudo-dpids that are
# NEVER sent to the device (queries are built from ATTR_MAP, which does not contain
# them) and are read back by sensor.py through data_key.  Splitting it this way means
# an integration update that overwrites sensor.py only loses the two extra entities
# and leaves the aggregate reading intact.
WP_SPLIT_U16_DPIDS: set[int] = {23}
WP_SPLIT_U16_PSEUDO_BASE: dict[int, int] = {23: 2301}
# Dpids whose record is ALWAYS a packed u16 pair, whatever the reading - so
# they are split even when the combined value is too small to prove it.
#
# 115 (0x73): DC input 1 & 2 voltages on the Guardian 6000 V2, 0.1 V each.
# Wire capture 2026-10-15 (station idle, night): `0a 05 73 80059605 ...` ->
# u32 93717888 -> LE u16 pair 1408 / 1430 -> 140.8 V and 143.0 V, matching the
# two ~140 V DC-input readings the Cleanergy app showed at the same moment.
# Half-to-socket mapping VERIFIED by unplug test 2026-10-15 23:32: the owner
# of the tested unit pulled the TOP XT60 input and the low half decayed
# 140.8 -> 20 V over ~2 min (residual
# drain) while the high half held 143.0 V with its string still connected.
# So low = physical DC Input 1 = top XT60 port; high = Input 2. The dpid-23
# power halves remain unverified separately, but both fields use the same
# LE-low-first order, which makes matching input order across the two
# fields - and with the app's Input 1/2 labels - the consistent reading.
WP_ALWAYS_SPLIT_U16_DPIDS: dict[int, int] = {115: 11501}
# Above this, a dpid-23 reading cannot be plain watts: no supported unit takes more
# than ~6 kW of input, so a value >= 65536 W must be two packed uint16 readings.  This
# also keeps the split from ever firing on the models where dpid 23 genuinely is a
# single solar-watts field (that reading never exceeds 65535 W).
WP_SPLIT_U16_ABSURD = 0x10000

# Product ids whose dpid 23 has been seen packed on the wire, so the two halves can be
# published even when the combined value is too small to prove packing by itself.  The
# magnitude test above is deliberately family-blind and cannot tell "0 W on both inputs"
# apart from a plain 0 W solar field, so it needs a fact about the device to be complete.
#
# Evidence per entry, because a wrong entry here writes a wrong number on someone's energy
# dashboard:
#   95haDY (Guardian 6000 V2 / D5 V2) - packing is confirmed by cross-check, not by
#     guessing: every daytime sample's two halves add up to dpid 21 (Total Input Power)
#     exactly, e.g. 0x07d107cf -> 1999 + 2001 = 4000 W, and 573 + 581 = 1154 W.  An idle
#     capture on 2026-10-14 then showed the record for this dpid as `0a 05 17 00000000`,
#     so when nothing is produced the packed field reads 0, which decomposes to 0 W + 0 W
#     and nothing else.  (Which half is which physical socket is still unverified - see
#     docs/GUARDIAN-WP-BLE.md.)
# Add a product id here only with a capture showing two independent halves in one field.
PACKED_U16_POWER_PRODUCT_IDS: set[str] = {"95haDY"}


def product_uses_packed_power(product_id: str) -> bool:
    """True when this product id is known to pack two u16 readings into one dpid."""
    return bool(product_id) and product_id in PACKED_U16_POWER_PRODUCT_IDS


def _split_packed_power(parsed: dict, *, packed_certain: bool = False) -> dict:
    """Post-process ANY parsed dict, splitting packed-uint16 dpids.

    Applied to the output of every parser in this module, because the same field is
    reachable through more than one code path: the packed WP stream, the compact
    Cmd2/Cmd3 TLV reader and the standard 0x0A-tagged telemetry reader all decode
    dpid 23 as one little-endian uint32.  Only the WP parser knows about the packing,
    so values that arrive via a fallback path would otherwise surface as ~80,000,000 W.

    `packed_certain` means "this device's dpid 23 is a packed pair, whatever the value".
    It is derived from the product id, never from the reading, and it is what lets an idle
    station publish 0 W on both inputs instead of leaving them Unknown: once the field is
    known to be packed, 0 has exactly one decomposition (0 and 0), which is also the only
    split consistent with the aggregate this integration already publishes, since that
    aggregate is lo + hi.
    """
    try:
        for dpid in set(WP_SPLIT_U16_DPIDS) | set(WP_ALWAYS_SPLIT_U16_DPIDS):
            val = parsed.get(dpid)
            base = WP_SPLIT_U16_PSEUDO_BASE.get(dpid) or WP_ALWAYS_SPLIT_U16_DPIDS[dpid]
            if base in parsed or base + 1 in parsed:
                continue  # already split (also makes this idempotent)
            always = dpid in WP_ALWAYS_SPLIT_U16_DPIDS
            if isinstance(val, int) and (always or packed_certain or val >= WP_SPLIT_U16_ABSURD):
                lo = val & 0xFFFF
                hi = val >> 16
                if not always:
                    parsed[dpid] = lo + hi  # power halves aggregate; volts don't
                parsed[base] = lo
                parsed[base + 1] = hi
    except Exception:  # never let a decode nicety break a poll cycle
        pass
    return parsed



def _wp_looks_like(packets) -> bool:
    try:
        f = packets[0]
    except Exception:
        return False
    return len(f) > 4 and f[2] == WP_TLV_TAG and f[3] == WP_TLV_LEN


def _wp_payload(packets) -> bytes:
    """Concatenate the 17-byte payload slices of a notification sequence."""
    buf = bytearray()
    for pkt in packets:
        if len(pkt) > 3:
            buf.extend(pkt[2 : len(pkt) - 1])
    return bytes(buf)


def parse_wp_stream(payload: bytes) -> dict[int, int]:
    """Decode a [0x02][0x05][dpid][uint32-le] stream into {dpid: value}."""
    results: dict[int, int] = {}
    i = 0
    while i + WP_TLV_SIZE <= len(payload):
        if payload[i] == WP_TLV_TAG and payload[i + 1] == WP_TLV_LEN:
            dpid = payload[i + 2]
            val = int.from_bytes(payload[i + 3 : i + 7], "little")
            if dpid in WP_SPLIT_U16_DPIDS:
                lo = val & 0xFFFF
                hi = val >> 16
                results[dpid] = lo + hi
                base = WP_SPLIT_U16_PSEUDO_BASE[dpid]
                results[base] = lo
                results[base + 1] = hi
            else:
                results[dpid] = val
            i += WP_TLV_SIZE
        else:
            break
    # Trust the decode only when the stream was consumed cleanly (the last
    # packet of a notification is zero-padded), so legacy "TT" traffic falls
    # through to the parsers below unchanged.
    tail = payload[i:]
    truncated = (
        0 < len(tail) < WP_TLV_SIZE
        and tail[0] == WP_TLV_TAG
        and (len(tail) < 2 or tail[1] == WP_TLV_LEN)
    )
    if results and (all(b == 0 for b in tail) or truncated):
        return results
    return {}


# Packet parser

def _parse_numeric_tag_stream(data: bytearray) -> dict[int, int] | None:
    """Read a packet whose payload is nothing but [0x02][len][attr][value] entries, or None.

    The issue #17/#18 Mega 1s send their telemetry this way from byte 2, and byte 2 is then the
    first entry's tag, not a Cmd2 echo: "01 80 02 | 02 05 72 | 02 02 15 25 .." is AC Output Power
    (attr 5) = 114 W followed by attr 21 = 37. Read as an echo, the same bytes became a phantom
    attr 0x72 that swallowed attr 21, and the 89-97 "phantoms" were this AC wattage one byte off.

    Only accepted when every byte belongs to a well-formed entry, up to a 0x00 terminator or an entry
    that continues in the next packet. Anything else (compact settings replies, mixed packets) is
    left to the general reader. An entry for a dpid nothing maps is skipped whole: the strict
    structure is what shows it's aligned.
    """
    end = len(data) - 1  # checksum
    is_last = bool(data[1] & 0x80)
    results: dict[int, int] = {}
    i = 2
    while i < end:
        if data[i] == 0x00:
            break  # terminator / padding
        if data[i] != TLV_TAG_NUMERIC:
            return None
        if i + 1 >= end:
            return None if is_last else results  # a tag whose length is in the next packet
        length = data[i + 1]
        if not 2 <= length <= 8:
            return None
        if i + 2 + length > end:
            return None if is_last else results  # continues in the next packet
        attr = data[i + 2]
        if attr in _NUMERIC_TAG_ATTRS:
            results[attr] = _decode_attr_int(attr, data[i + 3: i + 2 + length])
        i += 2 + length
    return results or None


def parse_ble_packet(data: bytearray) -> dict[int, int]:
    """Parse a BLE notification packet into {attr: raw_value}.

    Byte 1 of each 20-byte notification is ``pkgSn``: a packet-sequence number
    where the low 7 bits are the packet index and bit 7 is the "last" flag.

    Two TLV formats appear on the wire:

    * **Standard (Cmd1 telemetry):** ``[0x0A][length][attr][value-...]``
      Each entry is prefixed by a 0x0A tag byte.

    * **Compact (Cmd2/Cmd3 settings responses):** ``[length][attr][value-...]``
      No 0x0A tag.  After the cmd-echo byte (0x02 or 0x03 at data[2]),
      entries are packed back-to-back with a 0x00 length terminator.
      Confirmed by ``BleCmdResultBuildParser.getCmd2_3_10Result`` in the APK.

    Index-0 packets (pkgSn 0x00 or 0x80) carry the cmd-echo byte at
    data[2].  Continuation packets (index > 0) continue the TLV stream.
    """
    results: dict[int, int] = {}
    if len(data) < 3:
        return results

    if len(data) > 5 and data[2] == WP_TLV_TAG and data[3] == WP_TLV_LEN:
        wp = parse_wp_stream(bytes(data[2 : len(data) - 1]))
        if wp:
            return wp

    if data[2] == TLV_TAG_NUMERIC:
        tagged = _parse_numeric_tag_stream(data)
        if tagged is not None:
            return tagged

    pkt_type = data[1]
    pkt_index = pkt_type & 0x7F

    # Index-0 packets carry a cmd-echo byte at data[2] for Cmd2/Cmd3
    # responses.  Telemetry (Cmd1) packets start with 0x0A instead.
    is_settings_response = pkt_index == 0 and data[2] in (0x02, 0x03)

    if is_settings_response:
        i = 3  # skip cmd-echo; compact TLV follows
    else:
        i = 2

    # True while reading a settings reply entry by entry from its start, i.e. every byte so far
    # has belonged to an entry; any one-byte step to recover from a bad read clears it.
    aligned = is_settings_response

    while i < len(data) - 1:  # last byte is checksum
        if data[i] in (0x0A, TLV_TAG_NUMERIC) and i + 2 < len(data):
            # Standard form: [tag][length][attr][val-...]
            #
            # The tag is 0x0A on the families this was first decoded from, and 0x02 on the Mega 1
            # in issue #18 (measured 2026-12-06): its telemetry and Cmd2 replies both arrive as
            # [0x02][len][attr][value]. Those frames carried attrs 6, 7 and 8 - car port and both
            # USB outputs - which is why those three sensors never reported while everything else
            # did. Only the length/attr sanity check decides which tag this is; the layout is
            # otherwise identical.
            length = data[i + 1]
            numeric = data[i] == TLV_TAG_NUMERIC
            # A 0x02-tagged entry always carries a value byte, so its length is at least 2. The
            # original Mega 1's settings replies (8C:D0:B2 captures, 2026-04) are compact, and a
            # compact [len=2][attr][value] starts with the same 0x02: read as a tag, "02 01 04" was
            # attr 4 with no value instead of AC Output (attr 1) = 4, and "02 54 01" (AC Output
            # Control) was stepped over as a tag of length 84. An 0x02 that can't be a tagged entry
            # is tried as a compact length below instead.
            plausible = (2 if numeric else 1) <= length <= 8
            if plausible and i + 2 + length <= len(data) - 1:
                attr = data[i + 2]
                if numeric and attr not in _NUMERIC_TAG_ATTRS:
                    # 0x02 is also an ordinary value byte on this firmware, so a misaligned read
                    # can look like an entry. Only accept it for dpids this integration maps;
                    # measured on three of the issue #18 captures, this keeps the real attrs
                    # (6/7/8/32/51/105) and drops the phantom 89-97 reads.
                    i += 1
                    aligned = False
                    continue
                val_bytes = data[i + 3: i + 2 + length]
                results[attr] = _decode_attr_int(attr, val_bytes)
                i += 2 + length
                continue
            if not numeric or plausible:
                # A plausible 0x02 entry that runs past the end of the packet continues in the
                # next one (issue #17's "02 02 02 | .." at a packet end): not a compact entry.
                i += 1
                aligned = False
                continue
        if (is_settings_response or pkt_index > 0) and 1 <= data[i] <= 8 and i + 1 + data[i] <= len(data) - 1:
            # Compact form: [length][attr][val-...]  - no 0x0A tag.
            # Used in Cmd2/Cmd3 settings responses (confirmed by APK) and
            # continuation packets where the firmware omits the tag byte.
            length = data[i]
            attr = data[i + 1]
            if attr not in _NUMERIC_TAG_ATTRS:
                if aligned:
                    # A whole, well-formed entry for a setting this integration doesn't map (the
                    # original Mega 1 sends attr 40 = 1800 this way): skip it entirely. Stepping one
                    # byte read its value "08 07 00 .." as an entry and published USB-C Output = 0.
                    i += 1 + length
                    continue
                # Off alignment the same guard as the tagged branch: a misaligned read must not
                # invent dpids (the reporter's capture produced phantom attrs 89-97 before).
                i += 1
                continue
            val_bytes = data[i + 2: i + 1 + length]
            results[attr] = _decode_attr_int(attr, val_bytes)
            i += 1 + length
        elif is_settings_response and data[i] == 0x00:
            break  # Cmd2/3 length-zero terminator
        else:
            i += 1
            aligned = False

    return results


def _walk_numeric_tag_sequence(packets: list[bytearray]) -> dict[int, int] | None:
    """Read a Mega-1 ``[0x02][len][attr][value]`` stream across packets, or None.

    Why this exists (issue #18, 2026-12-09). The Mega 1 answers a Cmd2 read with an
    index-0 packet plus a continuation, and byte 2 of the index-0 packet is the first
    entry's tag ``0x02`` - the same value a Cmd2/Cmd3 echo would have. The generic
    reassembly below strips byte 2 as an echo and then reads the stream with the
    compact ``[len][attr][value]`` reader, so every entry after that is one byte off.
    On the reporter's captures that turned the next entry's *attr number* into attr 3's
    value: ``02 03 20 80 03`` (attr 32 = 896) read as ``[len=2][attr=3][value=0x20]``,
    i.e. Battery Charge = 32 %, then 21 % / 30 % / 80 % from the same shift. The device
    was at 50-54 % and the LAN channel agreed; only this path was wrong.

    Frame layout is the usual 20 bytes: byte 0 header, byte 1 pkgSn, bytes 2-18 payload,
    byte 19 CRC-8 (verified over every capture). Two firmware habits are measured, not
    guessed - and they pull in opposite directions, so both are handled explicitly:

    * **The tag is repeated.** A packet that runs out of room after a complete entry ends
      with a lone ``0x02`` and the next packet restarts the entry from its own tag. Gluing
      the carried tag on here read the next packet's tag as a value and produced the
      phantom ``attr 3 = 32`` on the first captures.
    * **The tag is not repeated.** The same firmware also ends a packet with the tag and
      puts the *length* in the next packet: ``... 02 02 1e ff | 02`` then
      ``03 20 87 03 ...`` is attr 32 = 903. Dropping that tag instead made the walk refuse
      the packet and fall back to the compact reader, which is how a whole night of
      ``Battery Charge`` sat at 32 % on 2026-12-09 while the station counted down 22 -> 19.

    Which one it is cannot be read off the tag alone, so the next packet decides: it starts
    with ``0x02`` (repeated tag, drop the carried fragment) or with anything else (continue
    the entry).

    Returns None unless every non-padding byte belonged to an entry, a known prefix or
    that trailing tag: the strictness is what keeps the original Mega 1's compact
    settings replies (``02 01 04`` = AC Output 4) on the existing reader instead of
    being mistaken for a tagged stream.
    """
    results: dict[int, int] = {}
    aligned = True
    carry = b""
    for pkt in packets:
        if len(pkt) < 3:
            continue
        chunk = bytes(pkt[2:len(pkt) - 1])
        if carry:
            if chunk[:1] == b"\x02":
                # The firmware repeats the tag at the start of the next packet when the
                # entry did not fit, so the carried fragment is a duplicate - drop it.
                carry = b""
            else:
                # ...or it writes only the tag here and the length in the next packet
                # (measured 2026-12-10: `... 02 02 1e ff | 02` then `03 20 87 03 ...`,
                # which is attr 32 = 903). Gluing that tag on is what fixes the 32 %.
                chunk = carry + chunk
                carry = b""
        if chunk[:3] == b"\x02\x36\x00":
            # External-battery continuation: a 3-byte lead-in before the entries.
            chunk = chunk[3:]
        i, n = 0, len(chunk)
        while i < n:
            byte = chunk[i]
            if byte == 0x00:
                if any(chunk[i:]):
                    i += 1  # padding in the middle: step over it, do not realign
                    continue
                break
            if byte != TLV_TAG_NUMERIC or i + 1 >= n:
                if byte == TLV_TAG_NUMERIC and i + 1 >= n:
                    carry = b"\x02"  # tag with its length still to come
                    break
                aligned = False
                break
            length = chunk[i + 1]
            if not 2 <= length <= 8:
                aligned = False
                break
            if i + 2 + length > n:
                carry = chunk[i:]  # entry continues in the next packet
                break
            attr = chunk[i + 2]
            if attr in _NUMERIC_TAG_ATTRS:
                results[attr] = _decode_attr_int(attr, chunk[i + 3: i + 2 + length])
            i += 2 + length
        if not aligned:
            return None
    return results


def parse_packet_sequence(packets: list[bytearray]) -> dict[int, int]:
    """Reassemble a multi-packet BLE sequence and parse TLVs.

    Each 20-byte BLE notification has:
            byte 0  - fixed header (0x01)
            byte 1  - pkgSn (low 7 bits = index, bit 7 = last flag)
            bytes 2-18 - payload (TLV data)
            byte 19 - checksum

    When a TLV spans the boundary between two packets, parsing each one
    independently truncates it.  This function concatenates the payloads
    of all packets in a sequence, then parses the combined TLV stream.

    For index-0 packets that are Cmd2/Cmd3 settings responses (echo byte
    0x02 or 0x03 at data[2]), the echo byte is stripped before TLV parsing.
    """
    if not packets:
        return {}

    # Guardian/WP packed TLV stream (see note above)
    if _wp_looks_like(packets):
        wp = parse_wp_stream(_wp_payload(packets))
        if wp:
            return wp

    # Single-packet fast path: delegate to per-packet parser
    first = packets[0]
    if len(packets) == 1:
        return parse_ble_packet(first)

    # Mega 1 tagged telemetry (issue #18): byte 2 is the first entry's tag, not an echo.
    # Tried before the generic path because that path strips byte 2 as an echo and then
    # misreads every entry by one byte. Falls through when the strict walk does not fit.
    if len(first) >= 3 and first[2] == TLV_TAG_NUMERIC:
        tagged = _walk_numeric_tag_sequence(packets)
        if tagged is not None:
            return tagged

    # Determine if this is a settings response from the first packet
    is_settings = len(first) >= 3 and (first[1] & 0x7F) == 0 and first[2] in (0x02, 0x03)

    # Extract payload from each packet (strip header, pkgSn, checksum)
    payload = bytearray()
    for idx, pkt in enumerate(packets):
        if len(pkt) < 3:
            continue
        start = 3 if (idx == 0 and is_settings) else 2
        end = len(pkt) - 1  # exclude checksum
        if start < end:
            payload.extend(pkt[start:end])

    # Parse the combined TLV stream
    results: dict[int, int] = {}
    j = 0
    while j < len(payload):
        if payload[j] == 0x0A and j + 2 < len(payload):
            length = payload[j + 1]
            if length >= 1 and j + 2 + length <= len(payload):
                attr = payload[j + 2]
                val_bytes = payload[j + 3 : j + 2 + length]
                results[attr] = _decode_attr_int(attr, val_bytes)
            j += 2 + length
        elif is_settings and 1 <= payload[j] <= 8 and j + 1 + payload[j] <= len(payload):
            length = payload[j]
            attr = payload[j + 1]
            val_bytes = payload[j + 2 : j + 1 + length]
            results[attr] = _decode_attr_int(attr, val_bytes)
            j += 1 + length
        elif is_settings and payload[j] == 0x00:
            break
        else:
            j += 1

    return results


# --------------------------------------------------------------------------
# Public entry points -- apply _split_packed_power() to whatever a parser returns
#
# coordinator.py imports parse_ble_packet / parse_packet_sequence by name, so
# wrapping them here (instead of editing every return path inside them) guarantees
# a packed uint16 field is split no matter which reader decoded the packet, and no
# matter whether a WP-shaped sequence was recognised by parse_wp_stream() or fell
# through to the compact / 0x0A-tagged readers.
# --------------------------------------------------------------------------
_parse_ble_packet_impl = parse_ble_packet
_parse_packet_sequence_impl = parse_packet_sequence


def parse_ble_packet(
    data: bytearray, *, packed_certain: bool = False
) -> dict[int, int]:
    """Parse one notification packet, then unpack any packed uint16 dpids."""
    return _split_packed_power(_parse_ble_packet_impl(data), packed_certain=packed_certain)


def parse_packet_sequence(
    packets: list[bytearray], *, packed_certain: bool = False
) -> dict[int, int]:
    """Parse a whole notification sequence, then unpack any packed uint16 dpids."""
    return _split_packed_power(
        _parse_packet_sequence_impl(packets), packed_certain=packed_certain
    )


# -- State-of-charge plausibility guard ---------------------------------------
# Field case (owner's Guardian 6000 V2, 2026-10-29 through 2026-11-08): once
# every one or two days a single BLE frame decodes to an IMPOSSIBLE SoC. Raw
# recorder history caught 226,575,051 %, 159,418,385 %, 88,162,978 % and four
# separate 134,300,3xx % samples - a 4-byte field read misaligned or
# truncated, one poisoned sample per affected hour, normal value on the next
# poll. Nothing drives those numbers, but they auto-scaled every tap-through
# graph of Combined Battery Reserve into an unreadable mess.
#
# Rejected, NOT clamped. stored_energy_wh used to clamp with max(0, min(100,
# soc)), which laundered a corrupt frame into a full 4,608 Wh pack: the Wh
# tank jumped, then fell back, and every runtime/ETA built on the difference
# lied. A value that cannot be true carries no information, so it is dropped
# exactly like a slot that did not answer, and the aggregate says nothing
# rather than something false. Raw per-pack entities still show what the
# firmware sent (their own contract); only aggregates are guarded.
SOC_PLAUSIBLE_MIN = 0
SOC_PLAUSIBLE_MAX = 100


def soc_is_plausible(value: object) -> bool:
    """True when a decoded state-of-charge could describe a real battery."""
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and SOC_PLAUSIBLE_MIN <= value <= SOC_PLAUSIBLE_MAX
    )


def pack_soc_samples(
    attrs: dict[int, int],
    ext_batteries: dict[int, dict[int, int]] | None,
) -> tuple[list[int], int]:
    """(plausible SoC values, count of implausible ones dropped).

    Same inclusion rules average_pack_soc has always had - main dpid 3 plus
    each reporting slot's dpid 79, silent/empty slots skipped, a real 0 %
    counts - with the plausibility guard applied to every candidate. The
    second element is how many candidates the guard ate, which is what the
    coordinator counts and the sensor publishes.
    """
    vals: list[int] = []
    dropped = 0
    candidates: list[object] = []
    main = (attrs or {}).get(3)
    candidates.append(main)
    for slot_data in (ext_batteries or {}).values():
        candidates.append(slot_data.get(79) if slot_data else None)
    for cand in candidates:
        if cand is None:
            continue                     # absent: absence, not corruption
        if soc_is_plausible(cand):
            vals.append(cand)
        else:
            dropped += 1
    return vals, dropped


def average_pack_soc(
    attrs: dict[int, int],
    ext_batteries: dict[int, dict[int, int]] | None,
) -> int | None:
    """Average SoC over the main unit plus every external pack reporting now.

    Lives here (not in sensor.py) because this file is the only module with no
    Home Assistant imports, which is what lets the scale tests in
    tests/test_battery_average.py exercise 0-through-8-packs arithmetic on a
    bare interpreter.

    Rules:
      - main SoC = dpid 3; included whenever present
      - each external slot contributes dpid 79; slots that are present but
        silent, or dicts pre-seeded empty by the coordinator, are skipped
      - a reported 0 SoC counts (empty battery is real data, not absence)
      - returns None only when literally nothing reported -> entity unknown
      - unrounded sum/len then round(): with percents this is exact enough,
        and a flat integer keeps the gauge tidy

    The coordinator rebuilds ext_batteries from scratch every update, so a
    pack switched off vanishes from the average on the next poll without any
    extra staleness logic here.

    Since v1.4.23 an impossible SoC (see SOC_PLAUSIBLE_MAX) is dropped before
    the average and can therefore no longer move it. When every candidate was
    impossible this returns None, and the sensor holds its last good value
    instead of publishing a fabrication.
    """
    vals, _dropped = pack_soc_samples(attrs, ext_batteries)
    if not vals:
        return None
    return round(sum(vals) / len(vals))


# -- Stored-energy / runtime math ---------------------------------------------

# Nameplate capacity of ONE battery unit (station main body AND each G5
# expansion pack are the same 4608 Wh on the Guardian / D5 V2 family; owner-
# reported, and equal-capacity is how OUPES sells the stack).  Keyed by
# series so a Mega never gets Guardian arithmetic; series absent from this
# map means "capacity not known to us" and the derived sensors stay unknown
# rather than inventing a number.
WH_PER_BATTERY_UNIT: dict[str, int] = {
    "guardian": 4608,
}

# Nameplate per battery unit for a product whose capacity differs from its firmware family.
# The Mega 2 Pro reports product id LtQmdj, which the catalog files under the `WP`/guardian
# family (correct for its protocol behaviour, which really is WP), but it holds 2048 Wh per
# unit, not the Guardian's 4608 - so its stored-energy and runtime sensors read roughly twice
# what the pack can do (issue #2: 4147 Wh on a 2048 Wh station).
WH_PER_BATTERY_UNIT_BY_PRODUCT: dict[str, int] = {
    "LtQmdj": 2048,   # Mega 2 Pro, owner-reported 2026-11-30, main unit only, no packs
    "uAsyax": 369,    # UPS 1200: vendor spec 368.64 Wh (non-expandable LiFePO4), 1200 W output
}


def wh_per_battery_unit(series: str, product_id: str | None) -> int | None:
    """Nameplate Wh of one battery unit: the product's own value when we have one, else the
    series default. None means "capacity not known to us" - the derived sensors stay unknown
    rather than inventing a number."""
    if product_id and product_id in WH_PER_BATTERY_UNIT_BY_PRODUCT:
        return WH_PER_BATTERY_UNIT_BY_PRODUCT[product_id]
    return WH_PER_BATTERY_UNIT.get(series)

# Energy the station itself burns while awake with the AC output energised,
# per product series (W).  NOT visible in any output register: the AC/pack
# watt sensors mirror each other and both exclude the inverter stage's own
# appetite.  Measured on a Guardian V2 + 3 expansion packs, 2026-10-20,
# 8 h no-AC-load day: BMS stored-energy delta (968 Wh) minus metered AC
# output (514 Wh) over 8 h = ~57 W; corroborated independently by SoC drift
# (-5% x 18,432 Wh nameplate = 920 Wh, same answer).  Unknown series get
# 0.0: an unmeasured number must not silently enter anyone's runtime math.
AWAKE_IDLE_DRAW_W: dict[str, float] = {
    "guardian": 57.0,
}


def awake_idle_draw_w(series: str) -> float:
    """Measured awake-idle draw for a product series; 0.0 when unmeasured."""
    return AWAKE_IDLE_DRAW_W.get(series, 0.0)


# Below this measured load an hours-remaining figure is fantasy (standby
# draw, sensor noise, or the AC inverter idling with nothing plugged in).
_MIN_MEANINGFUL_LOAD_W = 5.0
# Above this the estimate is technically true and completely useless; the
# firmware's own `remaining_runtime` going to "a crazy number" at light load
# is exactly what this sensor exists to replace, so it refuses instead.
_MAX_MEANINGFUL_RUNTIME_MIN = 7 * 24 * 60  # one week


PACK_SOC_HOLD_S: float = 600.0


def merge_held_pack_socs(
    ext_batteries: dict[int, dict[int, int]] | None,
    held: dict[int, tuple[float, int]] | None,
    now_s: float,
    hold_s: float = PACK_SOC_HOLD_S,
) -> tuple[dict[int, dict[int, int]], dict[int, tuple[float, int]]]:
    """Hold each pack slot's last reported SoC (dpid 79) across silent polls.

    Field case 2026-10-24 overnight charge: one missed BLE answer drops an
    entire expansion pack from the poll set, and because average_pack_soc and
    stored_energy_wh *skip silent slots*, the Combined Battery Reserve and
    Battery Energy Stored sensors - and the time-to-full rate derived from
    them - lose a whole pack's energy for one sample.  The soak log caught
    -8893 Wh / +8847 Wh round-trips caused by exactly this.

    Rule: a slot that reported dpid 79 updates the hold; a slot silent this
    poll keeps counting at its held SoC for ``hold_s`` seconds (BLE blip);
    after that it is dropped (the pack is really gone - a genuine disconnect
    must still step the total, silently and forever is worse).  A reported 0
    is real data and overwrites the hold.  Slots that never reported at all
    are never injected (cold start keeps reporting Unknown until first byte).

    Returns (merged_ext_batteries, new_held).  Pure: the caller owns the
    clock (``now_s``) and the returned hold, which keeps this testable and
    safe to call from anywhere.
    """
    merged: dict[int, dict[int, int]] = {
        slot: dict(sd or {}) for slot, sd in (ext_batteries or {}).items()
    }
    new_held: dict[int, tuple[float, int]] = {}
    for slot, sd in merged.items():
        soc = sd.get(79)
        if isinstance(soc, int):
            new_held[slot] = (now_s, soc)
    for slot, (ts, soc) in (held or {}).items():
        if slot in new_held:
            continue
        if now_s - ts <= hold_s:
            new_held[slot] = (ts, soc)
            merged.setdefault(slot, {})[79] = soc
    return merged, new_held


def stored_energy_wh(
    series: str,
    attrs: dict[int, int],
    ext_batteries: dict[int, dict[int, int]] | None,
    product_id: str | None = None,
) -> float | None:
    """Sum of (SoC x nameplate Wh) over the main unit + every reporting pack.

    Mirrors average_pack_soc's inclusion rules exactly: main SoC is dpid 3,
    each slot contributes its dpid 79, silent/empty slots are skipped, a
    reported 0% counts as real data, and None means nothing reported at all.
    Because the same rules feed Combined Battery Reserve, the two sensors can
    never disagree about which batteries were counted.

    A real 0% contributes 0 Wh and is still "seen"; an impossible SoC (226 million
    percent and friends) contributes nothing at all.
    """
    wh_unit = wh_per_battery_unit(series, product_id)
    if wh_unit is None:
        return None
    # v1.4.23: was `max(0, min(100, soc))`, which turned one corrupt frame
    # into a whole 4,608 Wh pack counted as full. Impossible SoC is now
    # dropped exactly as average_pack_soc drops it, so percent and watt-hours
    # still agree about what counted - they just both refuse the lie.
    vals, _dropped = pack_soc_samples(attrs, ext_batteries)
    if not vals:
        return None
    return round(wh_unit * sum(vals) / 100, 1)


def reported_time_to_full(raw: object, status: str | None) -> str | None:
    """Words for the firmware's own minutes-to-full charge (attr 83).

    Field evidence, owner capture 2026-10-16 to 2026-10-20 (357,730 frames):
    attr 83 counts down one unit per minute during a charge (114 -> 0 across a
    66 %-to-100 % run), and reads 0 whenever the station is not charging. So a
    0 is not "no data" - it is "nothing to count down", and saying so is more
    useful than publishing Unknown beside a station that is plainly idle.

    The label follows Battery Status rather than guessing from the number, so
    it can never contradict the sensor next to it:
      Full           -> "Full"
      Idle/Discharge -> "Not charging"
      Charging       -> "1h 54m" / "38m"
    status None (nothing reported) -> None: no label beats a wrong one.
    """
    if status is None or raw is None:
        return None
    if status == "Full":
        return "Full"
    if status != "Charging":
        return "Not charging"
    if not isinstance(raw, int) or isinstance(raw, bool):
        return None
    total = max(0, raw)
    hours, minutes = divmod(total, 60)
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"


def runtime_estimate_minutes(energy_wh: float | None, net_drain_w: object) -> float | None:
    """Hours-and-minutes left from the measured NET battery drain, or None
    when meaningless.

    net_drain_w must already be OUTPUT minus INPUT (dpid 21 - dpid 4/6/7/8):
    solar watts feeding the house never leave the battery, and dividing by
    the gross load would understate the time left exactly when the PV is
    producing.  The subtraction encodes state for free - net <= 0 means the
    battery is not being drained at all (station charging or idle) and the
    question itself is void, mirroring time_to_full_minutes.
    Refusals: idle drain under _MIN_MEANINGFUL_LOAD_W and answers above
    _MAX_MEANINGFUL_RUNTIME_MIN report unknown - a linear extrapolation
    assumes constant net drain, say so in the docs, never in the number.
    """
    if energy_wh is None or not isinstance(net_drain_w, (int, float)) or isinstance(net_drain_w, bool) or net_drain_w != net_drain_w:
        return None  # None / NaN / bool drains refused
    if net_drain_w < _MIN_MEANINGFUL_LOAD_W:
        return None
    minutes = energy_wh / net_drain_w * 60
    if minutes > _MAX_MEANINGFUL_RUNTIME_MIN:
        return None
    return round(minutes, 1)


def missing_energy_wh(
    series: str,
    attrs: dict[int, int],
    ext_batteries: dict[int, dict[int, int]] | None,
    product_id: str | None = None,
) -> float | None:
    """Headroom to full: (100 - SoC) x nameplate Wh over the same units that
    stored_energy_wh counts (single inclusion rule for the whole family of
    derived sensors).  0.0 means every reporting unit sits at 100%; None
    means nothing reported / capacity unknown."""
    wh_unit = wh_per_battery_unit(series, product_id)
    if wh_unit is None:
        return None
    total = 0.0
    seen = False
    main = attrs.get(3)
    if isinstance(main, int):
        total += wh_unit * (100 - max(0, min(100, main))) / 100
        seen = True
    for _slot, slot_data in (ext_batteries or {}).items():
        soc = (slot_data or {}).get(79)
        if isinstance(soc, int):
            total += wh_unit * (100 - max(0, min(100, soc))) / 100
            seen = True
    return round(total, 1) if seen else None


def time_to_full_minutes(missing_wh: float | None, net_charge_w: object) -> float | None:
    """Minutes of charging left at the currently measured NET charge power.

    net_charge_w must already be INPUT minus OUTPUT (dpid 21 - dpid 4):
    input power that the loads are consuming right now never reaches the
    battery, and dividing the deficit by raw input would flatter the answer
    exactly when the house is drawing hard.  The subtrahend also encodes
    state for free: net < 0 means the station is DISCHARGING despite some
    input, net ~ 0 means "accepting nothing" - both refuse below.
    Refusals mirror runtime_estimate_minutes (idle input, >1-week horizon)
    plus one new one: missing_wh == 0 reports unknown, because "0 minutes
    to full" on a station that stops accepting charge at 100% is the mirror
    image of the firmware's full-charge nonsense we just removed.
    Linear: assumes the present net charge power persists; charge
    efficiency and standby draw are not modelled, so real wall time runs a
    little longer.
    """
    if missing_wh is None or missing_wh <= 0.0:
        return None
    if (
        not isinstance(net_charge_w, (int, float))
        or isinstance(net_charge_w, bool)
        or net_charge_w != net_charge_w
    ):
        return None
    if net_charge_w < _MIN_MEANINGFUL_LOAD_W:
        return None
    minutes = missing_wh / net_charge_w * 60
    if minutes > _MAX_MEANINGFUL_RUNTIME_MIN:
        return None
    return round(minutes, 1)


# Every output-power register the station reports: AC (dpid 5), 12V, USB-C, USB-A. Runtime math that
# ignores the DC ones overestimates the time left whenever anyone charges a phone or runs the 12 V socket.
#
# AC comes from dpid 5, the AC outlets on every family (it is what the Cleanergy app shows as AC).
# dpid 4 is not the same on every family: on the Guardian it is AC only - with DC/USB loads burning
# 100-200 W it never moved (170,383 packs; 8 packs with live DC load prove the DC registers are ADDITIVE)
# - but on the Mega 1 it is AC plus DC, measured on two units: 2026-04 btsnoop captures (d4 - d5 tracks
# the DC watts; USB-C 2 W alone gives d4 = 2) and issue #18 (d4 122 = AC 116 + USB-A 5). Summing dpid 4
# with 6/7/8 counted a Mega 1's DC load twice, so dpid 4 is only the fallback when dpid 5 is missing.
_OUTPUT_POWER_DPIDS: tuple[int, ...] = (5, 6, 7, 8)  # AC, 12V, USB-C, USB-A


def total_load_w(attrs: dict[int, int]) -> float | None:
    """Sum of all reported output powers (W). Missing dpids count as 0;
    None only when the station reported no output register at all."""
    present = {k: attrs[k] for k in (4, *_OUTPUT_POWER_DPIDS) if isinstance(attrs.get(k), (int, float))}
    if 5 not in present and 4 in present:
        present[5] = present[4]  # no AC register: dpid 4 is the next best (AC on the Guardian)
    vals = [present[k] for k in _OUTPUT_POWER_DPIDS if k in present]
    return float(sum(vals)) if vals else None


def battery_status(
    series: str,
    attrs: dict[int, int],
    ext_batteries: dict[int, dict[int, int]] | None,
    product_id: str | None = None,
) -> str | None:
    """One word for what the battery is doing: Charging / Discharging /
    Full / Idle, or None when nothing reported (entity -> unavailable).

    Same inputs as the time sensors - deficit, net input (dpid 21 minus
    every output register) - so the status can never contradict an
    "unknown" next to it: it answers WHY there is no minute estimate.
    Full outranks Charging because a station at 100% has stopped accepting
    charge whatever the input gauge still shows.  Uses the same
    _MIN_MEANINGFUL_LOAD_W hysteresis floor as both time sensors, so
    "Idle" means exactly "the load/input is below the refusal threshold".
    """
    if wh_per_battery_unit(series, product_id) is None:
        return None
    missing = missing_energy_wh(series, attrs, ext_batteries, product_id)
    if missing is None:
        return None
    load = total_load_w(attrs)
    gross_in = attrs.get(21)
    if gross_in is None and load is None:
        return None
    net = (gross_in or 0) - (load or 0)
    if missing <= 0.0:
        return "Full"
    if net >= _MIN_MEANINGFUL_LOAD_W:
        return "Charging"
    if net <= -_MIN_MEANINGFUL_LOAD_W:
        return "Discharging"
    return "Idle"


# --------------------------------------------------------------------------
# Inverter loss curve (v1.4.16 "efficiency & truth" batch)
# --------------------------------------------------------------------------
# Overhead ABOVE the AC output register, as a function of AC output watts:
# what the battery pays that no register shows. Anchors, in provenance
# order (owner-measured 2026-10-20 on Guardian V2 unless noted):
#   0 W     ->  57 W  awake-idle, BMS stored-energy odometer over an 8 h
#                    no-load day (968 Wh drained - 514 Wh metered); the
#                    same constant AWAKE_IDLE_DRAW_W carries for runtime.
#   65 W    ->  57 W  same day: overhead stayed flat at idle floor.
#   500 W   -> 120 W  owner observation (~81% eff).
#   2100 W  -> 225 W  owner observation, sweet spot (~90% eff).
#   4000 W  -> 450 W  owner observation (~90% eff).
#   6000 W  -> 1059 W owner-specified 85% efficiency pin (losses roll off
#                    past the sweet spot; a linear extension would lie).
# Piecewise linear between anchors; clamped outside the range - an
# unmeasured region never invents slope.
_AC_OVERHEAD_X: tuple[float, ...] = (0.0, 65.0, 500.0, 2100.0, 4000.0, 6000.0)
_AC_OVERHEAD_Y: tuple[float, ...] = (57.0, 57.0, 120.0, 225.0, 450.0, 1059.0)


def inverter_overhead_w(ac_output_w: float) -> float:
    """The inverter's own appetite at a given AC output, in watts.

    Returns the overhead to ADD to the AC register to get what the battery
    actually delivers. Clamped below 0 and above the last anchor.
    """
    x, y = _AC_OVERHEAD_X, _AC_OVERHEAD_Y
    if ac_output_w <= x[0]:
        return y[0]
    if ac_output_w >= x[-1]:
        return y[-1]
    for i in range(1, len(x)):
        if ac_output_w <= x[i]:
            t = (ac_output_w - x[i - 1]) / (x[i] - x[i - 1])
            return y[i - 1] + (y[i] - y[i - 1]) * t
    return y[-1]  # pragma: no cover - loop always returns above


# --- SoC-slope fallback for a silent internal-pack input register ----------
# Field case (Guardian 6000 V2 + 3 external packs, 2026-10-21): while solar
# charging, every external pack reports its input watts (dpid 53) but the
# MAIN unit's battery-input register (dpid 24) reports 0 even as its SoC
# climbs 71->73%.  Time-to-full divides by measured charge watts, so a
# register that lies zero makes the ETA overstate the wait for whatever the
# main pack is quietly absorbing.  SoC is honest even when watts lie: a
# pack gaining X% of its nameplate per hour is accepting X*wh_unit/h watts
# into itself (pack-side, same side the external meters report - the
# charger losses are upstream of both).
SOC_SLOPE_MIN_SPAN_S = 600     # 1% = 46 Wh; <10 min of samples is quantisation noise
SOC_SLOPE_MAX_SPAN_S = 2700    # older than 45 min describes a charge rate that is gone
SOC_SLOPE_MAX_W      = 2500.0  # above this it is a BMS re-estimate step, not a charge rate

ABSORPTION_MIN_SPAN_S = 300      # 5 min of stored-Wh history is already 100s of Wh of signal
ABSORPTION_MAX_SPAN_S = 1800     # EWMA window: only the last 30 min describe the present rate
ABSORPTION_MAX_W      = 8000.0   # a Guardian rack takes at most ~5 kW; above is a counter glitch
ABSORPTION_EWMA_ALPHA = 0.35     # ~3 recent samples dominate: tracks the CV taper within minutes
ABSORPTION_DROP_TOL_WH = 250.0   # 4 packs x a 1% SoC step; a bigger 30s fall never emptied
ABSORPTION_CHORD_MIN_SPAN_S = 420  # chord needs 7 min of window: 9 steps of 46 Wh = enough signal
                                 # the rack, it means a pack stopped ANSWERING the poll
ABSORPTION_OUTLIER_W   = 1500.0  # slack above the median slope tolerated before a sample is
                                 # treated as a BMS re-estimate step


def absorption_ewma_w(samples) -> float | None:
    """Smooth charge absorption (W) from total stored-Wh samples.

    samples: iterable of (monotonic_seconds, total_stored_wh) oldest-first,
    where total_stored_wh comes from stored_energy_wh() - i.e. main pack +
    every external pack, one number the station itself reports.  Differencing
    it measures what the RACK actually absorbed, immune to the register
    quirks that make the instantaneous meters lie (main-pack input dpid 24
    stuck at 0 under solar; external input meters under-counting, field case
    2026-10-22: meters summed 1.86 kW while the Wh tank filled at 2.90 kW,
    overstating time-to-full by ~40% through a whole charge).

    Pairwise slopes over the last ABSORPTION_MAX_SPAN_S are EWMA-smoothed
    toward the newest, so the constant-current -> constant-voltage taper is
    tracked within minutes instead of flattering the ETA for half an hour.
    Returns the smoothed rate (may be <= 0 - caller's reject rules handle
    it), or None when history is too short, too stale, or implausible.

    v1.4.19 (field case 2026-10-23, 4 h solar charge): stored_energy_wh() sums
    only the packs that ANSWERED, and it is derived from integer-percent SoC, so
    the series is a staircase with holes - a dropped pack reply reads as hundreds
    of Wh vanishing, and two SoC resyncs in one 30 s pair read as >10 kW.  Both
    artifacts used to poison the estimate in the same way: a big negative slope
    dragged the EWMA down, and a big positive one tripped the 8 kW guard, which
    RETURNED None and handed time_to_full to the instantaneous meters (main-pack
    register pinned at 0-67 W, often only one of three external packs reporting,
    ~800 W total).  The ETA then flapped 25%% of updates - median 4h29m against a
    measured 2h42m truth, worst sample 56h12m.  Artifacts are now removed where
    they are created, and an over-cap EWMA is clamped rather than refused.
    """
    pts = [(ts, wh) for ts, wh in samples
           if isinstance(wh, (int, float)) and not isinstance(wh, bool)]
    if len(pts) < 3:
        return None
    newest_ts = pts[-1][0]
    pts = [p for p in pts if 0 <= newest_ts - p[0] <= ABSORPTION_MAX_SPAN_S]
    if len(pts) < 3 or newest_ts - pts[0][0] < ABSORPTION_MIN_SPAN_S:
        return None
    raw = []
    for (t0, w0), (t1, w1) in zip(pts, pts[1:]):
        dt = t1 - t0
        if dt <= 0:
            continue
        dwh = w1 - w0
        if dwh < -ABSORPTION_DROP_TOL_WH:
            # No battery loses this in half a minute; a pack just stopped
            # answering, so the next sum covered fewer packs.  Skipping the PAIR
            # (not the point) keeps the honest level on both sides of the hole.
            continue
        raw.append(dwh / (dt / 3600.0))
    if len(raw) < 2:
        return None
    ordered = sorted(raw)
    median = (ordered[len(ordered) // 2] if len(ordered) % 2
              else (ordered[len(ordered) // 2 - 1] + ordered[len(ordered) // 2]) / 2.0)
    if median > ABSORPTION_MAX_W:
        # Most of the window is beyond physics, so the COUNTER is lying (or a pack
        # was hot-swapped in).  Nothing here is trustworthy: refuse, and let the
        # caller's meter path - now gated on a complete pack set - answer.
        return None
    # Only individual samples may exceed physics (an SoC resync step).  Clip them
    # and drop the ones far above the typical slope instead of throwing the whole
    # window away, which used to be the way this function handed the ETA to the
    # meters and produced a 56 h time-to-full on a rack charging at 2.9 kW.
    slopes = [min(s, ABSORPTION_MAX_W) for s in raw]
    if median > 0:
        keep = [s for s in slopes
                if s <= max(2.0 * median, median + ABSORPTION_OUTLIER_W)]
        if len(keep) >= 2:
            slopes = keep
    ewma = slopes[0]
    for s in slopes[1:]:
        ewma = ABSORPTION_EWMA_ALPHA * s + (1.0 - ABSORPTION_EWMA_ALPHA) * ewma
    if ewma > ABSORPTION_MAX_W:
        # Clamping keeps a plausible, slightly optimistic answer; refusing used
        # to fall through to meters that were 3-4x too slow (see above).
        return ABSORPTION_MAX_W
    return round(ewma, 1)


def ttf_rate_hysteresis(prev_w, new_w, streak: int,
                        ratio: float = 2.5, needed: int = 3):
    """Ride out single-sample spikes in the charge rate used for time-to-full.

    Returns (rate_to_use, streak).  A candidate that agrees with the held rate
    within `ratio` is adopted immediately.  A candidate that disagrees is a
    single-sample artifact the first times it appears (the Wh staircase, a pack
    that skipped a poll) and a real change the third time (CV taper, load step,
    a pack plugged or unplugged), so it must survive `needed` consecutive
    disagreements before it is believed.

    Field case 2026-10-23: the ETA leapt >=2 hours on 25% of updates while the
    rack charged at a constant 2.9 kW.  An ETA that flaps is as useless as a
    wrong one, and this is the cheapest place to stop it without dulling the
    EWMA's ability to track the CV taper.
    """
    if new_w is None or new_w <= 0.0:
        return None, 0
    if prev_w is None or prev_w <= 0.0:
        return new_w, 0
    if prev_w / ratio <= new_w <= prev_w * ratio:
        return new_w, 0
    streak += 1
    if streak >= needed:
        return new_w, 0
    return prev_w, streak


def absorption_chord_w(samples) -> float | None:
    """Chord (endpoint) absorption rate W over the recent stored-Wh window.

    Same samples as absorption_ewma_w - (monotonic_s, total_stored_wh) - but
    the RATE IS (newest_wh - oldest_wh) / span, not an average of 30 s pair
    slopes.  The difference is everything on a real rack, because
    total_stored_wh is built from integer-percent SoC: the series is a
    staircase whose steps land every few minutes (46 Wh = one pack one %).
    Pairwise slopes of a staircase are mostly EXACTLY ZERO between steps and
    huge on a step; an EWMA/median of those slopes is dominated by the zeros,
    decays toward 0 between steps, and the ETA doubles per poll until the
    next step lands.  Owner's overnight soak 2026-10-24 caught all of it live
    (468 state changes, `2h -> 4h -> 8h -> 34h -> 99h` ladders snapping back
    to `2h 50m`, exactly at 30 s poll cadence).

    The chord over a multi-minute window integrates the steps instead of
    differentiating them: one 46 Wh step every ~2.7 min = a steady 1.7 kW,
    whatever the quantization phase.  Quantization jitter (+/-1% register
    bounce) cancels inside the window; pack-set dropouts cannot reach this
    number anymore because _record_energy samples the HELD aggregates (see
    merge_held_pack_socs) - the remaining defense is to refuse chords whose
    endpoints disagree by an implausible drop.

    Returns None when history is too short (<7 min span) or the window ended
    in a level reset; the caller falls back to the complete-set meters and
    prints 'measuring' if neither path can answer.

    v1.4.22 regime-V clamp: the window is 30 min wide and knows nothing
    about the regime it spans.  Field case 2026-10-31 21:29 CDT: the rack
    discharged for 70 min (house on battery, tank FALLING ~1.5 kW), then
    transferred to charging at 4 kW.  For the first half hour of the charge
    the chord's oldest endpoint sat on the downhill leg, so a tank genuinely
    climbing at 2.9 kW computed dWh of a few hundred over the V and printed
    `86h -> 21h 29m -> 19h -> 17h` while the cold-start meters said the true
    `5h 54m` (owner screenshot 21:45).  A chord may only measure a rise, so
    when the window holds a real fall (> ABSORPTION_DROP_TOL_WH - quantised
    +/-1% jitter and pack-blip noise stay under that), the oldest endpoint
    clamps forward to the trough: the slope of the RISE, never the net
    across the V.  A pure-downhill window still returns None (the trough IS
    the newest point), keeping the meters/'Measuring' fallbacks unchanged.
    """
    pts = [(ts, wh) for ts, wh in samples
           if isinstance(wh, (int, float)) and not isinstance(wh, bool)]
    if len(pts) < 2:
        return None
    newest_ts = pts[-1][0]
    pts = [p for p in pts if 0 <= newest_ts - p[0] <= ABSORPTION_MAX_SPAN_S]
    if len(pts) < 2:
        return None
    oldest = pts[0]
    trough_i = min(range(len(pts)), key=lambda i: pts[i][1])
    if trough_i < len(pts) - 1 and pts[0][1] - pts[trough_i][1] > ABSORPTION_DROP_TOL_WH:
        oldest = pts[trough_i]
    span = pts[-1][0] - oldest[0]
    if span < ABSORPTION_CHORD_MIN_SPAN_S:
        return None
    dwh = pts[-1][1] - oldest[1]
    if dwh < -ABSORPTION_DROP_TOL_WH:
        # The tank never loses this much in 30 min; the counter jumped (pack
        # set genuinely changed, or samples were inherited across a reload
        # with different packs reporting).  Refuse rather than print a
        # negative-driven ETA.
        return None
    rate = dwh / (span / 3600.0)
    if rate > ABSORPTION_MAX_W:
        return None
    if rate <= 0.0:
        return None
    return round(rate, 1)


def soc_slope_w(samples, wh_unit: int | None) -> float | None:
    """Charge watts into a pack inferred from its own SoC climbing.

    samples: iterable of (monotonic_seconds, soc_percent) oldest-first.
    Measures the span from the oldest sample no older than
    SOC_SLOPE_MAX_SPAN_S to the newest; refuses (None) unless the span is
    at least SOC_SLOPE_MIN_SPAN_S, SoC rose, and the implied power is
    physically plausible (<= SOC_SLOPE_MAX_W).  A BMS recalibration jump
    (2% in one poll) is exactly the lie this cap catches - refusing here
    costs an over-long ETA, believing it would cost a time machine.
    """
    if not wh_unit or wh_unit <= 0:
        return None
    pts = [(ts, soc) for ts, soc in samples if isinstance(soc, (int, float))
           and not isinstance(soc, bool)]
    if len(pts) < 2:
        return None
    newest_ts, newest_soc = pts[-1]
    oldest = None
    for ts, soc in pts:
        if 0 <= newest_ts - ts <= SOC_SLOPE_MAX_SPAN_S:
            oldest = (ts, soc)
            break
    if oldest is None:
        return None
    span = newest_ts - oldest[0]
    if span < SOC_SLOPE_MIN_SPAN_S:
        return None
    dsoc = newest_soc - oldest[1]
    if dsoc <= 0:
        return None
    watts = (dsoc / 100.0) * wh_unit / (span / 3600.0)
    if watts > SOC_SLOPE_MAX_W:
        return None
    return round(watts, 1)


METER_TRUST_RATIO = 2.0
METER_TRUST_MARGIN_W = 400.0


def meter_priority_w(slope_w, meters_w,
                     ratio: float = METER_TRUST_RATIO,
                     margin: float = METER_TRUST_MARGIN_W) -> float | None:
    """Reconcile an inferred tank-slope rate with measured pack-side watts.

    v1.4.21.  The stored-Wh chord is the primary ETA rate (v1.4.20), but the
    BMS clamps its SoC/Wh registers at the deep bottom while real current
    flows: owner report 2026-10-25 showed `9h` ETA with 4.0 kW demonstrably
    entering a sub-5% rack.  The same staircase-blindness bites the first
    minutes after a charge starts (field trace 2026-10-25 05:08: `97h 40m`
    while 3 kW+ filled the packs) because the window contains one quantized
    step at most.

    Rule: a COMPLETE set of pack-side watt meters is physical; a slope
    inferred from clamped registers is not.  When the meters exceed the
    slope by `ratio`x plus `margin` W, the meters win.  Incomplete meter
    sets (some pack silent this poll) never override - that partial-set
    under-reading is exactly the 2026-10-22 case the chord was built to
    survive, so in that world the slope stays king.
    """
    if meters_w is None or meters_w <= 0.0:
        return slope_w if (slope_w is not None and slope_w > 0.0) else None
    if slope_w is None or slope_w <= 0.0:
        return meters_w
    return meters_w if meters_w >= ratio * slope_w + margin else slope_w


# Charge-path efficiency: battery-side Wh absorbed per watt of net DC-side
# input (dpid 21 - dpid 4).  Fitted from the owner's stored-Wh tank slope
# against (input - load) on two Guardian V2 sessions, 2026-11-01: 0.85
# (05:00 UTC transfer charge, tank +2633 W on 3100 W net) and 0.93 (21:30
# evening charge, +2968 W on ~3200 W net).  One constant centred between;
# +/-10% is the honest error bar, and it still beats every windowed
# estimator it now outranks - those were 3-16x wrong during regime changes
# (field cases 2026-10-31 night and 2026-11-01 morning), this is never more
# than a step behind the input registers themselves.
CHARGE_PATH_EFFICIENCY: dict[str, float] = {
    "guardian": 0.89,
}


def net_input_charge_rate_w(net_input_w, series) -> float | None:
    """v1.4.23 primary time-to-full rate: net inlet W -> pack-side W.

    Owner directive 2026-11-01: 'it should be simple - base it off usage
    and total input, we don't need an hour of data to calculate this.'
    Right: dpid 21 already measures everything entering the station and
    dpid 4 everything leaving it; the difference IS the charge rate, and
    one measured constant turns it into pack-side watts.  No history, no
    windows: correct on the first update of a charge session, and it
    tracks cloud edges and load steps live.  Series without a measured
    efficiency get None and keep the meter/chord machinery as fallback.
    """
    eff = CHARGE_PATH_EFFICIENCY.get(series)
    if eff is None:
        return None
    if not isinstance(net_input_w, (int, float)) or isinstance(net_input_w, bool):
        return None
    if net_input_w <= 0.0:
        return None
    return round(float(net_input_w) * eff, 1)


def cold_start_rate_w(net_input_w):
    """v1.4.21: provisional ETA rate for a cold sample window.

    Owner review 2026-10-25: `estimated_runtime_left` arms instantly
    because its divisor is one always-present register (main AC output),
    while time-to-full answered `Measuring` for minutes on a full HA
    restart although dpid 21 (total AC input) minus dpid 4 (output) was
    plainly showing kilowatts flowing in.  Both live where the stored-Wh
    chord has no window yet AND the pack-side meter set is incomplete
    (a silent pack under-read is exactly what the chord exists to
    survive, so it must not divide by that).

    The main unit's AC net input sees everything the home draws and
    everything flowing through the inverter, but NOT external packs
    charging from their own DC inputs, so it is provisional-grade: use
    it to fill the cold-start hole, never over a trusted chord or a
    complete meter set.  Clamped to the same rack ceiling as the chord.
    """
    if net_input_w is None or net_input_w <= 0.0:
        return None
    if net_input_w > ABSORPTION_MAX_W:
        return None
    return round(float(net_input_w), 1)


def sane_percent_limit(raw) -> int | None:
    """Recover a 0-100 % limit that the firmware sent byte-swapped, or reject it.

    Field evidence 2026-11-30: dpid 66 ("Battery Limit - Discharge (Lower)") arrived as
    167772160 on a G6 V2 - that is 0x0A000000, i.e. 10 shifted 24 bits left, the same
    byte-order fault seen on dpid 51. The Home Assistant policy compares the pack's SoC against
    this entity to decide "charge no matter the tariff"; with 167772160 in place that comparison
    is always true and the station charged straight through the 17:58-21:02 peak.
    """
    if isinstance(raw, bool) or not isinstance(raw, int):
        return None
    if 0 <= raw <= 100:
        return raw
    # 0x0A000000-style: the value in the top byte, everything below it zero.
    if raw > 0 and raw & 0xFFFFFF == 0 and (raw >> 24) <= 100:
        return raw >> 24
    return None


def sane_expansion_count(raw) -> int | None:
    """Gate for dpid 51 (expansion pack count).

    Field evidence 2026-10-22: a Guardian V2 pushed dpid 51 as 167772160
    (0x0A000000 - byte-order/field-layout garbage) straight onto the
    dashboard.  The real firmware answer can only ever be a small
    non-negative integer; anything else is the unit misspeaking, and the
    sensor should fall back to counting reporting slots instead of
    publishing an odometer of nonsense.
    """
    if isinstance(raw, bool) or not isinstance(raw, int):
        return None
    if 0 <= raw <= 8:
        return raw
    return None

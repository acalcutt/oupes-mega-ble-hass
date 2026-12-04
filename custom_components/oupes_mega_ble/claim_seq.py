"""The Cleanergy app's claim sequence, copied from the 2026-12-02 sniffer capture.

Evidence: `ha-ops/oupes-claim-capture-2026-12-02/claim-logged-in.pcap` (nRF52840 sniffer following
C0:5D:89:3E:B3:72). The app sends **two** packets, half a second apart, and the station answers the
first with `03 80 01 01 00` (accepted).

Packet 1 — prefix `0x03`, nine chunks + `0x89` terminator, payload 153 bytes:

    01 <cmd> | ssid 32 x 0x02 | pwd 64 zeros | bssid 6 zeros | key 10
    | token (30 chars) padded into the 33-byte openId slot | 6 zero bytes

Packet 2 — prefix `0x01`, ten chunks + `0x89` terminator, payload 170 bytes (the normal AUTH):

    01 <cmd> | ssid 32 x 0x01 | pwd 64 | bssid 6 | key 10 | openId 33 zeros
    | cmd 4 | cmd 4 | 10 zeros | user id 5

Two details our own builder got wrong: the SSID filler differs between the packets (`0x02` in the
claim, `0x01` in the AUTH), and the token travels in the openId slot of the claim packet, not after
the key.
"""
from __future__ import annotations

import struct
import time

try:  # package import (Home Assistant loads this as part of the integration)
    from .protocol import OUPES_CMD_FIELD, _crc8, build_config_net_info
except ImportError:  # the test suite imports the module directly, without the package
    from protocol import OUPES_CMD_FIELD, _crc8, build_config_net_info


def _chunk(payload: bytes, prefix: int) -> list[bytes]:
    """Chunk a payload the way the app does: plain indexes, then an empty 0x89 terminator."""
    frames: list[bytes] = []
    for idx in range((len(payload) + 16) // 17):
        chunk = payload[idx * 17 : idx * 17 + 17].ljust(17, bytes(1))
        frame = bytearray([prefix, idx]) + chunk
        frame.append(_crc8(bytes(frame[:19])))
        frames.append(bytes(frame))
    end = bytearray(20)
    end[0], end[1] = prefix, 0x89
    # The app's terminator is not all zeros: it carries 0x5972 in bytes 17-18, identical in
    # both terminators of the capture. Ours used zeros and still worked on an already-paired
    # station, so this is fidelity rather than a known cause - pinned so it cannot drift.
    end[17], end[18] = 0x59, 0x72
    end[19] = _crc8(bytes(end[:19]))
    frames.append(bytes(end))
    return frames


# The capture shows 0xA8 in BOTH packets, even though the app was logged in and the token travelled
# in the openId slot. 0xA3 (the "token present" opcode from the 1.7.2 decompile) does not appear.
CLAIM_OPCODE = 0xA8


def build_claim_payload(
    device_key: str, token: str, cmd: int = OUPES_CMD_FIELD,
    ssid: str = "", psk: str = "",
) -> bytes:
    """The 153-byte payload of the app's claim packet.

    With *ssid* / *psk* empty this reproduces the capture exactly (0x02 filler in the SSID slot,
    zeroed password). Passing real credentials fills those two slots, which is what the vendor app
    does on the families that provision WiFi over BLE.

    MEASURED 2026-12-03 on a Guardian 6000 V2 (WP, 95haDY): a claim carrying a real SSID and
    password is REFUSED - the station answers ``03 80 01 01 01`` mid-sequence, drops the link and
    never joins the network. So on this family WiFi is the vendor app's job, and config_flow
    refuses those two fields on the Guardian series for exactly that reason. The parameters stay
    here because the legacy TT family does provision WiFi over BLE; they are never populated by
    the Guardian path.
    """
    body = bytearray()
    body += bytes([0x01, CLAIM_OPCODE])
    if ssid:
        body += ssid.encode("ascii")[:32].ljust(32, bytes(1))
    else:
        body += bytes([0x02]) * 32      # SSID slot: 0x02 filler in the capture
    if psk:
        body += psk.encode("ascii")[:64].ljust(64, bytes(1))
    else:
        body += bytes(64)               # password
    body += bytes(6)                    # bssid
    body += device_key.strip().encode("ascii")[:10].ljust(10, bytes(1))
    body += token.encode("ascii")[:33].ljust(33, bytes(1))
    body += bytes(6)
    return bytes(body)


def build_claim_sequence(
    device_key: str, user_id: int = 0, token: str = "", cmd: int = OUPES_CMD_FIELD
) -> list[bytes]:
    """Claim packet first, then the plain AUTH - exactly the order the app uses."""
    claim = _chunk(build_claim_payload(device_key, token, cmd), prefix=0x03)
    auth = build_config_net_info(device_key, user_id=user_id, cmd=cmd, prefix=0x01, ssid_fill=0x01)
    return claim + auth


# ---------------------------------------------------------------------------
# The complete app sequence, as captured (2026-12-02, claim-logged-in.pcap)
#
# Everything below is byte-for-byte what the app sent, in order. The earlier
# builder got the payloads right but the *sequence* wrong, which is why a claim
# that looked like it was sent was in fact never accepted:
#
#   31.724  TX  03 80 00 04 <ts LE> ...      hello, prefix 0x03
#   32.024  TX  03 00 01 a8 ...              claim, 9 chunks
#   32.054  TX  03 89                        terminator
#   32.115  RX  03 80 01 01 00               <-- CLAIM ACCEPTED
#   32.534  TX  01 80 00 04 <ts+1 LE> ...    hello, prefix 0x01
#   32.535  TX  01 00 01 a8 ...              AUTH, 9 chunks (153 bytes, not 170)
#   32.569  TX  01 89
#   32.570  TX  01 80 02 01 01               poke
#   32.571  TX  01 80 03 02 54 01            poke (the one the app finishes with)
#   32.572  RX  03 80 01 01 00               <-- AUTH ACCEPTED
#   32.594  TX  01 80 02 01 03
#   33.1+   TX  01 80 02 01 78   (repeating)
# ---------------------------------------------------------------------------

# The app's AUTH during a claim is 153 bytes: header, SSID filler, pwd, bssid, key, and 39
# zero bytes. The 170-byte form our own builder used (openId slot + cmd + cmd + zeros + user
# id) is what a *normal* connection uses - it is accepted on an established pairing, but the
# station does not accept it as the second half of a claim.
AUTH_SHORT_TAIL = 39

POKE_START = bytes.fromhex("0180020101000000000000000000000000000016")
POKE_FINISH = bytes.fromhex("0180030254010000000000000000000000000076")
POKE_AFTER = bytes.fromhex("018002010300000000000000000000000000007b")
# First keepalive, sent ~20 ms after the third poke; the 0x78 variant repeats after it.
POKE_KEEPALIVE_FIRST = bytes.fromhex("018002016300000000000000000000000000003a")
POKE_KEEPALIVE = bytes.fromhex("0180020178000000000000000000000000000030")


def ts_packet(prefix: int, ts: int | None = None) -> bytes:
    """The app's hello: ``<prefix> 80 00 04`` + uint32 little-endian timestamp + crc8."""
    stamp = int(time.time() if ts is None else ts)
    p = bytearray(20)
    p[0] = prefix
    p[1] = 0x80
    p[2] = 0x00
    p[3] = 0x04
    p[4:8] = struct.pack("<I", stamp)
    p[19] = _crc8(bytes(p[:19]))
    return bytes(p)


def build_claim_auth(device_key: str, ssid_fill: int = 0x01) -> bytes:
    """The 153-byte AUTH the app sends inside a claim (9 chunks worth)."""
    key = device_key.strip().encode("ascii")[:10].ljust(10, bytes(1))
    body = bytearray()
    body += bytes([0x01, CLAIM_OPCODE])
    body += bytes([ssid_fill]) * 32
    body += bytes(64)                     # password
    body += bytes(6)                      # bssid
    body += key
    body += bytes(AUTH_SHORT_TAIL)
    return bytes(body)


def build_app_claim_sequence(
    device_key: str, user_id: int = 0, token: str = "", now: int | None = None,
    ssid: str = "", psk: str = "",
) -> list[bytes]:
    """The whole app claim, in order, as captured. *user_id* is unused here on purpose.

    The claim packets carry no user id: the station learns the account from the token in
    the openId slot. It is kept in the signature only so callers do not have to special-case
    this function against build_claim_sequence().
    """
    stamp = int(time.time() if now is None else now)
    frames: list[bytes] = []
    frames.append(ts_packet(0x03, stamp))
    frames.extend(_chunk(build_claim_payload(device_key, token, ssid=ssid, psk=psk), prefix=0x03))
    frames.append(ts_packet(0x01, stamp + 1))
    frames.extend(_chunk(build_claim_auth(device_key), prefix=0x01))
    frames.extend([POKE_START, POKE_FINISH, POKE_AFTER, POKE_KEEPALIVE_FIRST])
    return frames


def build_app_claim_plan(
    device_key: str, user_id: int = 0, token: str = "", now: int | None = None,
    ssid: str = "", psk: str = "",
) -> list[tuple[int, bytes]]:
    """The same frames as build_app_claim_sequence(), with the app's own pacing.

    Each entry is (delay_after_this_frame_ms, frame), measured from the capture:
    hello -> 300 ms -> claim chunks 1 ms apart -> 480 ms -> hello -> 1 ms -> AUTH
    chunks -> 1 ms -> the three pokes. Anything faster or slower than this has not
    been measured against the station, so it is not guessed at.
    """
    stamp = int(time.time() if now is None else now)
    plan: list[tuple[int, bytes]] = []
    plan.append((300, ts_packet(0x03, stamp)))
    claim = _chunk(build_claim_payload(device_key, token, ssid=ssid, psk=psk), prefix=0x03)
    for frame in claim:
        plan.append((1, frame))
    plan.append((480, ts_packet(0x01, stamp + 1)))
    for frame in _chunk(build_claim_auth(device_key), prefix=0x01):
        plan.append((1, frame))
    plan.append((1, POKE_START))
    plan.append((1, POKE_FINISH))
    plan.append((1, POKE_AFTER))
    plan.append((20, POKE_KEEPALIVE_FIRST))
    return plan

# ---------------------------------------------------------------------------
# The app's WiFi-provisioning frame (opcode 0xA3), reconstructed 2026-12-04
#
# Captured while the app added a station successfully (app-newaccount.pcap). Three chunked runs
# with prefix 0x01, 17 payload bytes per chunk plus CRC, terminated by 0x89:
#
#   a8 153 B   AUTH: ssid 0x01 filler, key at 104
#   a3 119 B   WiFi: ^^^^^^^^^^^ SSID at offset 2, PSK at offset 34, then two ascii-hex fields
#   a3 153 B   WiFi + identity: same offsets, then a binary blob and a longer hex run
#
# What our own earlier attempt got wrong: it put SSID/PSK inside the 0xA8 AUTH frame at different
# offsets, and the station answered 03 80 01 01 01 mid-sequence. Wrong frame, not a wrong password.
#
# The two trailing fields are NOT identified (one behaves like a device key, one like a token), so
# they are parameters here, never invented. Nothing in this module sends credentials into an A8.
# ---------------------------------------------------------------------------

WIFI_OPCODE = 0xA3
WIFI_SSID_OFFSET = 2
WIFI_PSK_OFFSET = 34


def build_wifi_payload(
    ssid: str,
    psk: str,
    tail_a: bytes = b"",
    tail_b: bytes = b"",
    padding: int = 0,
) -> bytes:
    """The app's A3 WiFi payload: opcode, SSID at 2, PSK at 34, then caller-supplied tails.

    *tail_a* / *tail_b* are the two unidentified fields from the capture, passed through verbatim.
    *padding* pads the payload with zero bytes at the end so it can be chunked to a specific length
    (the capture shows both a 119-byte and a 153-byte variant of this frame).
    """
    if len(ssid.encode("ascii")) > 32 or len(psk.encode("ascii")) > 64:
        raise ValueError("ssid must fit 32 bytes and psk 64 bytes (measured limits)")
    body = bytearray()
    body += bytes([0x01, WIFI_OPCODE])
    body += ssid.encode("ascii").ljust(32, bytes(1))
    body += psk.encode("ascii").ljust(64, bytes(1))
    body += bytes(tail_a)
    body += bytes(tail_b)
    if padding:
        body += bytes(padding)
    return bytes(body)


def build_wifi_frames(
    ssid: str, psk: str, tail_a: bytes = b"", tail_b: bytes = b"", padding: int = 0
) -> list[bytes]:
    """The A3 WiFi frame as 0x01-prefixed chunks plus the 0x89 terminator, as the app sends it."""
    return _chunk(build_wifi_payload(ssid, psk, tail_a, tail_b, padding), prefix=0x01)

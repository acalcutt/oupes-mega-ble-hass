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
    end[19] = _crc8(bytes(end[:19]))
    frames.append(bytes(end))
    return frames


# The capture shows 0xA8 in BOTH packets, even though the app was logged in and the token travelled
# in the openId slot. 0xA3 (the "token present" opcode from the 1.7.2 decompile) does not appear.
CLAIM_OPCODE = 0xA8


def build_claim_payload(device_key: str, token: str, cmd: int = OUPES_CMD_FIELD) -> bytes:
    """The 153-byte payload of the app's claim packet."""
    body = bytearray()
    body += bytes([0x01, CLAIM_OPCODE])
    body += bytes([0x02]) * 32          # SSID slot: 0x02 filler in the claim packet
    body += bytes(64)                    # password
    body += bytes(6)                     # bssid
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

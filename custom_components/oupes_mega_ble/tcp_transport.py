"""Local-network (TCP) transport for OUPES stations.

Why this exists (owner, 2026-12-05): a station answers on two independent channels. BLE is
what this integration was built on, and on the Mega family it can sit in a state where it
answers with an untagged status block that parses to nothing (issue #16). The station also
runs its own TCP server - port 5555 by default - which speaks newline-delimited JSON keyed by
the SAME attribute ids the BLE protocol uses (1, 3, 4, 5, 21, 22, 23, 30, 32, 51, 105 ...).
A second integration (ryanbytes/ha-oupes-mega2) works on that channel where BLE does not, so
this module gives this integration the same path for stations that offer it.

Wire format, measured from that integration's working implementation:

  -> cmd=subscribe&topic=device_<device_id>&from=control&device_id=<id>&device_key=<key>\\r\\n
  <- {"res": 0, "msg": {"data": {"1": 0, "3": 87, ...}}}\\n        (subscription + pushes)
  -> {"msg": {"attr": [1, 3, 4, 30, 32, 51, 105]}, "pv": 0, "cmd": 2, "sn": "<ms>"}\\r\\n
  <- {"res": 0, "msg": {"data": {...}}}\\n                          (query replies)

Nothing here guesses at semantics: the values land in the same attribute ids the rest of the
integration already understands, so the existing entity descriptions light up unchanged.

Credentials: device_id and device_key come from the vendor cloud record, exactly as they do on
the BLE path. They are sent inside the subscription line, so this module must never log the
line or an exception that echoes it.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import time

_LOGGER = logging.getLogger(__name__)

BUFFER_LIMIT = 65536
# Attributes the entity set needs to consider a poll successful. Attr 1 carries the output
# switch bitmap and attr 3 the battery percentage; without those two, nothing meaningful can
# be published, so their absence is a failed poll rather than a partial success.
REQUIRED_ATTRS = frozenset({1, 3})
# Query groups, ordered so a single reply burst can satisfy REQUIRED_ATTRS early. Kept small
# on purpose: the station pushes whatever it feels like and only answers what is asked.
QUERY_GROUPS: tuple[tuple[int, ...], ...] = (
    (1, 3, 4, 105),
    (5, 21, 22, 23),
    (30, 32, 51, 2, 6, 7, 8, 84),
)


class OupesTcpError(Exception):
    """The station could not be read over TCP."""


class OupesTcpAuthError(OupesTcpError):
    """The station rejected the subscription (wrong device_id / device_key)."""


def parse_lines(raw: bytes, *, subscription: bool = False) -> dict[int, int | float]:
    """Decode complete JSON lines into ``{attr_id: value}``.

    Lines that are not JSON, not objects, or whose ``res`` is non-zero are skipped - a
    station interleaves unrelated chatter and a partial line at a chunk boundary is normal.
    On the subscription read a non-zero ``res`` is fatal: it is the station saying the key
    is wrong.
    """
    data: dict[int, int | float] = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if not isinstance(message, dict):
            continue
        result = message.get("res")
        if result not in (None, 0):
            if subscription:
                raise OupesTcpAuthError("station rejected the subscription")
            continue
        msg = message.get("msg")
        attrs = msg.get("data") if isinstance(msg, dict) else None
        if not isinstance(attrs, dict):
            continue
        for raw_key, raw_value in attrs.items():
            try:
                key = int(raw_key)
            except (TypeError, ValueError):
                continue
            if isinstance(raw_value, bool):
                data[key] = int(raw_value)
            elif isinstance(raw_value, (int, float)):
                if isinstance(raw_value, float):
                    if not math.isfinite(raw_value):
                        continue
                    if raw_value.is_integer():
                        raw_value = int(raw_value)
                data[key] = raw_value
    return data


def _missing(data: dict[int, int | float]) -> set[int]:
    return set(REQUIRED_ATTRS) - set(data)


async def async_poll(
    host: str,
    port: int,
    device_id: str,
    device_key: str,
    *,
    timeout: float = 6.0,
) -> dict[int, int | float]:
    """One subscribe + query round trip, returned as ``{attr_id: value}``.

    Opens, asks, reads and closes. There is no long-lived socket: the station's own server
    drops idle clients, and a fresh subscription per poll keeps failure handling to a single
    code path (connect, or raise).
    """
    if not host or not device_id or not device_key:
        raise OupesTcpError("host, device_id and device_key are all required")

    deadline = time.monotonic() + timeout
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, int(port)), timeout=timeout
        )
    except (OSError, asyncio.TimeoutError) as exc:
        raise OupesTcpError(f"cannot open {host}:{port}: {exc}") from exc

    data: dict[int, int | float] = {}
    buffer = b""
    try:
        subscribe = (
            f"cmd=subscribe&topic=device_{device_id}"
            f"&from=control&device_id={device_id}"
            f"&device_key={device_key}\r\n"
        )
        writer.write(subscribe.encode())
        await writer.drain()

        # The subscription acknowledgement is optional: some firmware answers, some just
        # starts pushing. Read once with a short cap and treat "nothing yet" as fine.
        try:
            chunk = await asyncio.wait_for(reader.read(4096), timeout=1.5)
        except asyncio.TimeoutError:
            chunk = b""
        except OSError as exc:
            raise OupesTcpError(f"subscription failed: {exc}") from exc
        if chunk:
            buffer += chunk
            end = buffer.rfind(b"\n") + 1
            if end:
                data.update(parse_lines(buffer[:end], subscription=True))
                buffer = buffer[end:]

        for group in QUERY_GROUPS:
            if not _missing(data) and group is not QUERY_GROUPS[0]:
                break
            sn = str(int(time.time() * 1000))
            request = json.dumps(
                {"msg": {"attr": list(group)}, "pv": 0, "cmd": 2, "sn": sn}
            ) + "\r\n"
            writer.write(request.encode())
            await writer.drain()
            await asyncio.sleep(0.05)

        while time.monotonic() < deadline:
            if not _missing(data) and not buffer:
                # One extra read so a push that arrived with the last reply is not lost.
                try:
                    chunk = await asyncio.wait_for(reader.read(4096), timeout=0.2)
                except asyncio.TimeoutError:
                    break
            else:
                try:
                    chunk = await asyncio.wait_for(
                        reader.read(4096),
                        timeout=max(0.2, min(1.0, deadline - time.monotonic())),
                    )
                except asyncio.TimeoutError:
                    if not _missing(data):
                        break
                    continue
            if not chunk:
                # A closed socket is only fatal while something essential is still missing;
                # once the poll has what it needs, EOF is just the station hanging up.
                if _missing(data):
                    raise OupesTcpError("station closed the connection")
                break
            buffer += chunk
            if len(buffer) > BUFFER_LIMIT:
                raise OupesTcpError("response exceeds the buffer limit")
            end = buffer.rfind(b"\n") + 1
            if end:
                data.update(parse_lines(buffer[:end]))
                buffer = buffer[end:]

        if _missing(data):
            raise OupesTcpError(
                f"station answered without {sorted(_missing(data))} "
                f"(got {len(data)} attributes)"
            )
        return data
    except OupesTcpAuthError:
        raise
    except (OSError, asyncio.TimeoutError) as exc:
        raise OupesTcpError(str(exc)) from exc
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except (OSError, asyncio.TimeoutError, AttributeError):
            pass


async def async_probe(
    host: str, port: int, device_id: str, device_key: str, *, timeout: float = 6.0
) -> dict[int, int | float]:
    """Config-flow probe: one poll, errors already phrased for a form."""
    return await async_poll(host, port, device_id, device_key, timeout=timeout)


async def stream(
    host: str,
    port: int,
    device_id: str,
    device_key: str,
    *,
    reconnect_delay: float = 5.0,
):
    """Yield attribute dicts from a persistent subscription, reconnecting forever.

    This is the "session keeper" (2026-12-06, issue #18): the station streams proper telemetry
    while something holds a network session, and stops ~15 s after that session ends. Holding this
    subscription from Home Assistant is what keeps the station in that state, so the caller keeps it
    running rather than opening and closing per poll.

    Read-only by construction: it subscribes, asks for attributes, and yields what comes back.
    Nothing is written to the station beyond the subscribe/query frames the app itself sends.
    """
    while True:
        writer = None
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(host, int(port)), timeout=10
            )
            subscribe = (
                f"cmd=subscribe&topic=device_{device_id}"
                f"&from=control&device_id={device_id}"
                f"&device_key={device_key}\r\n"
            )
            writer.write(subscribe.encode())
            await writer.drain()

            buffer = b""
            last_query = 0.0
            while True:
                # Nudge the station for a full attribute set every 20 s, like the app does while
                # its device page is open. Cheap, and it is the difference between a session that
                # only pushes changes and one that answers.
                if time.monotonic() - last_query > 20.0:
                    last_query = time.monotonic()
                    for group in QUERY_GROUPS:
                        sn = str(int(time.time() * 1000))
                        writer.write(json.dumps(
                            {"msg": {"attr": list(group)}, "pv": 0, "cmd": 2, "sn": sn}
                        ).encode() + b"\r\n")
                    await writer.drain()

                try:
                    chunk = await asyncio.wait_for(reader.read(4096), timeout=5.0)
                except asyncio.TimeoutError:
                    continue
                if not chunk:
                    raise OupesTcpError("station closed the connection")
                buffer += chunk
                if len(buffer) > BUFFER_LIMIT:
                    raise OupesTcpError("response exceeds the buffer limit")
                end = buffer.rfind(b"\n") + 1
                if end:
                    data = parse_lines(buffer[:end], subscription=True)
                    buffer = buffer[end:]
                    if data:
                        yield data
        except OupesTcpAuthError:
            # Wrong device id/key: retrying only repeats it, so let the caller see it once.
            raise
        except (OSError, asyncio.TimeoutError, OupesTcpError):
            pass
        finally:
            if writer is not None:
                try:
                    writer.close()
                    await writer.wait_closed()
                except (OSError, asyncio.TimeoutError, AttributeError):
                    pass
        await asyncio.sleep(reconnect_delay)

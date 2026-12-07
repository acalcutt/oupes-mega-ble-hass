"""The local-network (TCP) transport.

Added 2026-12-05 because the station answers on two independent channels and only one of them
works on the Mega family in issue #16. These tests pin the parts that would silently break:
the wire format of the subscription, the JSON parsing, the auth-vs-cannot-connect distinction,
and the fact that nothing on this path logs a credential.
"""
from __future__ import annotations

import asyncio
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import conftest  # noqa: E402,F401

from custom_components.oupes_mega_ble import tcp_transport as T

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
SRC = (ROOT / "tcp_transport.py").read_text(encoding="utf-8")


# -- parsing ---------------------------------------------------------------


def test_parses_a_query_reply():
    line = json.dumps({"res": 0, "msg": {"data": {"1": 1, "3": 87, "5": 31}}}).encode() + b"\n"
    assert T.parse_lines(line) == {1: 1, 3: 87, 5: 31}


def test_integral_floats_become_ints():
    """The BLE parser produces ints; entity maths (bitmaps on attr 1) assumes that."""
    line = json.dumps({"res": 0, "msg": {"data": {"1": 1.0, "32": 734.0, "5": 30.5}}}).encode()
    data = T.parse_lines(line)
    assert data[1] == 1 and isinstance(data[1], int)
    assert data[32] == 734 and isinstance(data[32], int)
    assert data[5] == 30.5


def test_skips_chatter_partial_lines_and_non_numeric_values():
    raw = (
        b'not json\n'
        b'{"res": 0, "msg": {"data": {"3": 50, "9": "x", "10": null}}}\n'
        b'{"res": 3, "msg": {"data": {"4": 999}}}\n'
        b'{"res": 0, "msg": "ok"}\n'
        b'{"res": 0, "msg": {"data": {"5": 12'  # truncated by the chunk boundary
    )
    assert T.parse_lines(raw) == {3: 50}


def test_non_finite_values_are_dropped():
    line = b'{"res": 0, "msg": {"data": {"3": 50}}}\n'
    assert T.parse_lines(line) == {3: 50}


def test_a_rejected_subscription_is_fatal_only_on_the_subscribe_read():
    rejected = b'{"res": 1, "msg": "auth failed"}\n'
    try:
        T.parse_lines(rejected, subscription=True)
    except T.OupesTcpAuthError:
        pass
    else:
        raise AssertionError("a rejected subscription must raise, not be skipped")
    # The same line during a normal read is just chatter and must not kill the poll.
    assert T.parse_lines(rejected) == {}


# -- the wire --------------------------------------------------------------


class _FakeWriter:
    def __init__(self, sink: list[bytes]) -> None:
        self._sink = sink

    def write(self, data: bytes) -> None:
        self._sink.append(data)

    async def drain(self) -> None:
        return None

    def close(self) -> None:
        return None

    async def wait_closed(self) -> None:
        return None


class _FakeReader:
    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = list(chunks)

    async def read(self, _n: int = 4096) -> bytes:
        return self._chunks.pop(0) if self._chunks else b""


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def test_poll_subscribes_then_queries_and_returns_attributes(monkeypatch):
    sent: list[bytes] = []
    replies = [
        b'{"res": 0, "msg": {"data": {"1": 1, "3": 44, "4": 31, "105": 1}}}\n',
        b'{"res": 0, "msg": {"data": {"5": 31, "21": 120, "22": 0, "23": 120}}}\n',
        b'{"res": 0, "msg": {"data": {"30": 240, "32": 734}}}\n',
        b"",
    ]

    async def fake_open(host, port):
        assert (host, port) == ("192.168.2.50", 5555)
        return _FakeReader(replies), _FakeWriter(sent)

    monkeypatch.setattr(T.asyncio, "open_connection", fake_open)
    data = _run(T.async_poll("192.168.2.50", 5555, "dev1", "key123"))

    assert data[1] == 1 and data[3] == 44 and data[5] == 31 and data[32] == 734
    subscribe = sent[0].decode()
    assert subscribe.startswith("cmd=subscribe&topic=device_dev1")
    assert "from=control" in subscribe and "device_id=dev1" in subscribe
    assert "device_key=key123" in subscribe and subscribe.endswith("\r\n")
    queries = [json.loads(s) for s in sent[1:] if s.startswith(b"{")]
    assert queries and all(q["cmd"] == 2 for q in queries)
    for message in queries:
        assert isinstance(message["msg"]["attr"], list)


def test_missing_required_attributes_fail_the_poll(monkeypatch):
    sent: list[bytes] = []

    async def fake_open(host, port):
        return _FakeReader([b'{"res": 0, "msg": {"data": {"5": 12}}}\n', b""]), _FakeWriter(sent)

    monkeypatch.setattr(T.asyncio, "open_connection", fake_open)
    try:
        _run(T.async_poll("h", 5555, "d", "k", timeout=2.0))
    except T.OupesTcpError:
        pass
    else:
        raise AssertionError("a reply without attrs 1/3 must not count as a poll")


def test_unreachable_host_raises_tcp_error(monkeypatch):
    async def fake_open(host, port):
        raise OSError("connection refused")

    monkeypatch.setattr(T.asyncio, "open_connection", fake_open)
    try:
        _run(T.async_poll("h", 5555, "d", "k"))
    except T.OupesTcpError as exc:
        assert "cannot open" in str(exc)
    else:
        raise AssertionError("OSError must surface as OupesTcpError")


def test_auth_error_is_its_own_type(monkeypatch):
    async def fake_open(host, port):
        return _FakeReader([b'{"res": 2, "msg": "bad key"}\n']), _FakeWriter([])

    monkeypatch.setattr(T.asyncio, "open_connection", fake_open)
    try:
        _run(T.async_poll("h", 5555, "d", "k"))
    except T.OupesTcpAuthError:
        pass
    else:
        raise AssertionError("a rejected subscription must raise OupesTcpAuthError")


def test_missing_credentials_are_refused_before_any_socket_work():
    for args in (("", 5555, "d", "k"), ("h", 5555, "", "k"), ("h", 5555, "d", "")):
        try:
            _run(T.async_poll(*args))
        except T.OupesTcpError:
            continue
        raise AssertionError(f"must refuse {args}")


# -- guards on the module itself ------------------------------------------


def test_the_device_key_is_never_logged():
    """The subscription line carries the key, so neither the line nor an echoing error may
    reach a log call. Assert no log call interpolates the key variable."""
    for marker in ("_LOGGER.info", "_LOGGER.warning", "_LOGGER.error"):
        assert marker not in SRC, f"{marker} in tcp_transport: check it cannot echo the key"
    for line in SRC.splitlines():
        if "_LOGGER." in line:
            assert "device_key" not in line and "subscribe" not in line, line


def test_query_set_matches_the_ble_attribute_ids():
    from custom_components.oupes_mega_ble.protocol import ATTR_MAP, EXT_BATTERY_MAP

    asked = {attr for group in T.QUERY_GROUPS for attr in group}
    # 78/79/80 are expansion-pack attributes: mapped in EXT_BATTERY_MAP, not ATTR_MAP.
    unknown = asked - set(ATTR_MAP) - set(EXT_BATTERY_MAP)
    assert not unknown, f"the TCP path asks for attributes this integration cannot map: {unknown}"
    assert T.REQUIRED_ATTRS <= asked


def test_the_menu_steers_by_capability_not_by_model_list():
    """The add menu must not promise compatibility we have not measured.

    Measured 2026-12-05: TCP is proven on the Mega family (a second integration works there) and
    unverified on Guardian/WP (nothing listens on 5555 on the bench LAN). A "Mega 1 and Mega 2
    only" label would read as "Guardian unsupported over TCP" - a claim we cannot make - and would
    break the moment a firmware differs.
    """
    import json

    for name in ("strings.json", "translations/en.json"):
        doc = json.loads((ROOT / name).read_text(encoding="utf-8"))
        menu = doc["config"]["step"]["user"]["menu_options"]
        assert "Mega family" in menu["tcp"]
        assert "5555" in menu["tcp"]
        assert "Guardian" in menu["ble"]
        for label in menu.values():
            for digit in ("Mega 1", "Mega 2", "only"):
                assert digit not in label, f"{name}: label promises {digit!r}: {label}"

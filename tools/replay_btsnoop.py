"""Replay a station's BLE notifications from Android btsnoop captures through the decoder.

Why (2026-12-07): the merge of the fork was checked by replaying the original Mega 1's April captures
(about 20,000 notification sequences) through v1.2.0 and the merged decoder. That found the
settings-reply misread fixed in tests/test_mega1_original_settings.py, which no unit test had covered.
Any change to protocol.py can be checked the same way against real traffic, and a reporter's bug report
zip can be decoded without their station.

Usage:

    py tools/replay_btsnoop.py bugreport.zip                      # decode with this tree, list attrs seen
    py tools/replay_btsnoop.py btsnoop_hci.log --baseline v1.2.0  # compare with a git ref (or a protocol.py)
    py tools/replay_btsnoop.py btsnoop_hci.log --state "2026-04-01 17:06:16"   # values at that moment
    py tools/replay_btsnoop.py btsnoop_hci.log --mac 8C:D0:B2:A7:EC:AF         # pick the station

Input is an Android Bluetooth HCI snoop log, one of this integration's raw BLE CSVs ("Debug: log raw BLE
packets to CSV", e.g. attached to an issue), (Developer options -> Enable Bluetooth HCI snoop log; take a
bug report) or the bug report zip itself (FS/data/log/bt/btsnoop_hci.log[.last] inside). Android writes
local time into the log, so --state takes the phone's local time, as in its screenshot file names.
Without --mac the station is the peer that sent the most notifications. Captures contain the pairing
writes (device key, user ID): keep them out of the repository and out of public issues.

Notifications are grouped as the coordinator groups them: pkgSn index 0 starts a sequence, bit 7 ends it.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import importlib.util
import pathlib
import struct
import subprocess
import sys
import tempfile
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "custom_components" / "oupes_mega_ble" / "protocol.py"
BTSNOOP_EPOCH_US = 0x00DCDDB30F2F8000  # microseconds from year 0 to 1970


def load_protocol(path: pathlib.Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def baseline_protocol(ref: str, tmp: pathlib.Path):
    """A protocol.py path, or protocol.py at a git ref of this repository."""
    if pathlib.Path(ref).is_file():
        return load_protocol(pathlib.Path(ref), "baseline_protocol")
    src = subprocess.run(["git", "-C", str(ROOT), "show", f"{ref}:custom_components/oupes_mega_ble/protocol.py"],
                         capture_output=True, check=True).stdout
    path = tmp / "baseline_protocol.py"
    path.write_bytes(src)
    return load_protocol(path, "baseline_protocol")


def snoop_logs(path: str) -> list[tuple[str, bytes]]:
    """(label, contents) for a btsnoop log, for each btsnoop log inside a bug report zip, or for one of
    this integration's raw BLE CSVs ("Debug: log raw BLE packets to CSV")."""
    if path.lower().endswith(".csv"):
        return [(path, pathlib.Path(path).read_bytes())]
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            return [(f"{pathlib.Path(path).name}:{m}", z.read(m)) for m in z.namelist() if "btsnoop" in m.lower()]
    return [(path, pathlib.Path(path).read_bytes())]


def records(data: bytes):
    if not data.startswith(b"btsnoop\x00"):
        raise ValueError("not a btsnoop log")
    off = 16
    while off + 24 <= len(data):
        _orig, incl, flags, _drops, ts = struct.unpack(">IIIIq", data[off:off + 24])
        yield (datetime.datetime(1970, 1, 1) + datetime.timedelta(microseconds=ts - BTSNOOP_EPOCH_US),
               flags, data[off + 24:off + 24 + incl])
        off += 24 + incl


CSV_PEER = "csv"  # a raw CSV holds one station's frames; it has no address in it


def csv_notifications(data: bytes):
    """Received frames from a raw BLE CSV: timestamp,dir,cmd,pkt_idx,last,hex (hex in the last column)."""
    import csv
    import io
    for row in csv.reader(io.StringIO(data.decode("utf-8", "replace"))):
        if len(row) < 3 or row[1] != "RX" or not row[-1]:
            continue
        try:
            when = datetime.datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S.%f")
            yield when, CSV_PEER, bytearray(bytes.fromhex(row[-1]))
        except ValueError:
            continue


def notifications(data: bytes):
    """(time, peer MAC, ATT notification value) for every device, with L2CAP fragments reassembled."""
    if not data.startswith(b"btsnoop\x00"):
        yield from csv_notifications(data)
        return
    peers: dict[int, str] = {}
    partial: dict[int, list] = {}
    for when, flags, pkt in records(data):
        if not pkt:
            continue
        if pkt[0] == 0x04 and len(pkt) > 14 and pkt[1] == 0x3E and pkt[3] in (0x01, 0x0A):
            peers[struct.unpack_from("<H", pkt, 5)[0]] = ":".join(f"{b:02X}" for b in reversed(pkt[9:15]))
        elif pkt[0] == 0x02 and len(pkt) >= 5:
            hf, acl_len = struct.unpack_from("<HH", pkt, 1)
            handle, boundary = hf & 0x0FFF, (hf >> 12) & 0x3
            body = pkt[5:5 + acl_len]
            if boundary in (0x0, 0x2):
                if len(body) >= 4:
                    l2_len, cid = struct.unpack_from("<HH", body, 0)
                    partial[handle] = [l2_len, cid, bytearray(body[4:]), when, flags]
            elif handle in partial:
                partial[handle][2].extend(body)
            entry = partial.get(handle)
            if entry and len(entry[2]) >= entry[0]:
                l2_len, cid, pdu, start, fl = partial.pop(handle)
                pdu = pdu[:l2_len]
                # ATT channel, received, Handle Value Notification: [0x1B][handle u16][value]
                if cid == 0x0004 and fl & 1 and len(pdu) > 5 and pdu[0] == 0x1B:
                    yield start, peers.get(handle, "?"), bytearray(pdu[3:])


def sequences(data: bytes, mac: str):
    buf: list[bytearray] = []
    start = None
    for when, peer, value in notifications(data):
        if peer != mac or len(value) < 3:
            continue
        index, last = value[1] & 0x7F, bool(value[1] & 0x80)
        if index == 0:
            if buf:
                yield start, buf
            buf, start = [], when
        buf.append(value)
        if last:
            yield start, buf
            buf = []
    if buf:
        yield start, buf


def attr_names(proto) -> dict[int, str]:
    names = {a: n for a, (n, _u) in getattr(proto, "ATTR_MAP", {}).items()}
    names.update({a: n for a, (n, _u) in getattr(proto, "EXT_BATTERY_MAP", {}).items()})
    return names


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("logs", nargs="+", help="btsnoop_hci.log files or Android bug report zips")
    ap.add_argument("--mac", help="the station's address (default: the peer that sent the most notifications)")
    ap.add_argument("--baseline", help="git ref or protocol.py path to compare this tree's decoder with")
    ap.add_argument("--state", help='print the decoded values at this local time, "YYYY-MM-DD HH:MM:SS"')
    ap.add_argument("--packed", action="store_true",
                    help="decode as a product whose dpid 23 is a packed pair (coordinator's packed_certain)")
    args = ap.parse_args()

    current = load_protocol(PROTOCOL, "current_protocol")
    names = attr_names(current)
    with tempfile.TemporaryDirectory() as tmp:
        baseline = baseline_protocol(args.baseline, pathlib.Path(tmp)) if args.baseline else None
        for path in args.logs:
            for label, data in snoop_logs(path):
                try:
                    counts = collections.Counter(peer for _w, peer, _v in notifications(data))
                except ValueError as e:
                    print(f"== {label}: {e}")
                    continue
                mac = args.mac or (counts.most_common(1)[0][0] if counts else None)
                if not mac or not counts.get(mac):
                    print(f"== {label}: no notifications" + (f" from {args.mac}" if args.mac else ""))
                    continue
                report(label, data, mac, current, baseline, names, args)
    return 0


def decode(proto, packets, packed: bool):
    packets = [bytearray(p) for p in packets]
    try:
        return proto.parse_packet_sequence(packets, packed_certain=packed)
    except TypeError:  # versions before packed_certain existed
        return proto.parse_packet_sequence(packets)


def report(label, data, mac, current, baseline, names, args) -> None:
    at = datetime.datetime.strptime(args.state, "%Y-%m-%d %H:%M:%S") if args.state else None
    seen: collections.Counter = collections.Counter()
    differ: collections.Counter = collections.Counter()
    only_base: collections.Counter = collections.Counter()
    only_new: collections.Counter = collections.Counter()
    example: dict = {}
    state: dict[int, tuple[int, datetime.datetime]] = {}
    packs: dict[int, dict[int, int]] = {}
    slot = None
    n = same = 0
    first = last = None
    for when, packets in sequences(data, mac):
        if at and when > at:
            break
        n += 1
        first, last = first or when, when
        new = decode(current, packets, args.packed)
        seen.update(new.keys())
        if 101 in new:
            slot = new[101]
        for k, v in new.items():
            if k in getattr(current, "EXT_BATTERY_MAP", {}) and slot is not None:
                packs.setdefault(slot, {})[k] = v
            elif k != 101:
                state[k] = (v, when)
        if baseline is not None:
            old = decode(baseline, packets, args.packed)
            agree = True
            for k in set(old) | set(new):
                if k in old and k in new and old[k] != new[k]:
                    kind = differ
                elif k in old and k not in new:
                    kind = only_base
                elif k in new and k not in old:
                    kind = only_new
                else:
                    continue
                kind[k] += 1
                agree = False
                example.setdefault((id(kind), k), (when, old.get(k), new.get(k), packets[0].hex()))
            same += agree
    print(f"== {label}: {n} sequences from {mac}, {first} .. {last}")
    if at:
        print(f"   values at {at}:")
        for k in sorted(state):
            v, w = state[k]
            print(f"   dpid {k:3d} {names.get(k, '?'):30s} = {v}   ({w:%H:%M:%S})")
        for s in sorted(packs):
            print(f"   expansion slot {s}: " + ", ".join(f"{names.get(k, k)}={v}" for k, v in sorted(packs[s].items())))
        return
    print("   dpids decoded: " + ", ".join(f"{k}({seen[k]})" for k in sorted(seen)))
    if baseline is None:
        return
    print(f"   identical to baseline: {same}/{n}")
    for title, counter in (("DIFFERENT", differ), ("ONLY BASELINE", only_base), ("ONLY THIS TREE", only_new)):
        for k, c in sorted(counter.items()):
            when, old, new, hexed = example[(id(counter), k)]
            print(f"   {title:14s} dpid {k:3d} {names.get(k, '?'):24s} {c} sequences, e.g. {when:%H:%M:%S} "
                  f"baseline={old} this={new}  first packet {hexed}")


if __name__ == "__main__":
    sys.exit(main())

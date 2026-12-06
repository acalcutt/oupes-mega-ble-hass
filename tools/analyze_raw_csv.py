"""Read one of this integration's raw BLE CSV logs and describe what happened.

Why (owner, 2026-12-06): the diagnostics download keeps only the last six received frames, which
is not enough to see what a station's reply was answering. The CSV written by "Debug: log raw BLE
packets to CSV" has every frame, but reading it by eye across 10 minutes of polling is not practical
- and the interesting Mega 1 behaviour (issue #17/#18) is a handful of frames hidden in thousands.

Usage:

    py tools/analyze_raw_csv.py oupes_mega_ble_C05D893EB372_raw.csv
    py tools/analyze_raw_csv.py <file> --frames        # print every frame, not just summaries
    py tools/analyze_raw_csv.py <file> --unknown       # only frame types this script cannot name

The CSV format is whatever `coordinator._raw_csv` writes: timestamp, direction, cmd, then the packet
hex in the last column (earlier columns may be empty depending on the row).
"""
from __future__ import annotations

import argparse
import collections
import csv
import struct
import sys
from pathlib import Path

# Frame kinds recognised by this integration's parser. Anything else is reported as UNKNOWN,
# because an unknown reply is the whole reason for reading a raw log.
KNOWN_PREFIXES = {
    (0x01, 0x80): "data (cmd1/continuation)",
    (0x03, 0x80): "settings reply (cmd2/cmd3)",
    (0x01, 0x00): "tagged TLV (WP stream)",
    (0x03, 0x00): "tagged TLV (settings)",
}


def load(path: Path) -> list[tuple[str, str, bytes, str]]:
    """Return (timestamp, direction, packet, label) for every row.

    TX rows have carried no payload since 2.0.10 (they held the device key), so they come back
    with empty ``packet`` and their label as the fourth element. They are kept in the sequence on
    purpose: what the integration sent is half of the conversation, and dropping those rows made
    the log unreadable.
    """
    rows: list[tuple[str, str, bytes, str]] = []
    with path.open(newline="", encoding="utf-8", errors="replace") as fh:
        for row in csv.reader(fh):
            if not row:
                continue
            hexcol = ""
            for cell in reversed(row):
                cell = (cell or "").strip()
                if len(cell) >= 8 and len(cell) % 2 == 0 and all(
                    c in "0123456789abcdefABCDEF" for c in cell
                ):
                    hexcol = cell
                    break
            direction = next((c.strip() for c in row if c.strip().upper() in ("TX", "RX")), "?")
            if not hexcol:
                if direction.upper() != "TX":
                    continue
                label = row[2].strip() if len(row) > 2 else ""
                rows.append((row[0].strip(), direction, b"", label))
                continue
            try:
                pkt = bytes.fromhex(hexcol)
            except ValueError:
                continue
            label = row[2].strip() if len(row) > 2 else ""
            rows.append((row[0].strip(), direction, pkt, label))
    return rows


def _length_record(pkt: bytes) -> int | None:
    """The declared body length if this frame is a length-prefixed record, else None.

    Measured from akessel56's Mega 1 replies (issues #17/#18): the body length is the declared
    value either exactly, or one more than what fits (the record then spans several frames).
    Checked BEFORE the prefix table, because 0x03 0x00 is both a settings-TLV prefix and a
    record header, and treating a record as TLV is exactly the mistake that hides its content.
    """
    if len(pkt) < 6 or pkt[1] not in (0x81, 0x00):
        return None
    if pkt[2] != 0x00:
        # A tagged TLV stream starts with its tag (0x0A, 0x02) in this byte; a length record
        # has a zero high byte because its lengths are small.
        return None
    declared = int.from_bytes(pkt[2:4], "big")
    body = len(pkt) - 5  # prefix, kind, len hi, len lo, crc
    if declared >= body:
        return declared
    return None


def describe(pkt: bytes) -> str:
    if len(pkt) < 2:
        return "short"
    declared = _length_record(pkt)
    if declared is not None:
        return f"length-prefixed record (prefix=0x{pkt[0]:02x}, len={declared})"
    kind = KNOWN_PREFIXES.get((pkt[0], pkt[1]))
    if kind:
        return kind
    return f"UNKNOWN (prefix=0x{pkt[0]:02x} 0x{pkt[1]:02x})"


def printable(raw: bytes) -> str:
    return "".join(chr(b) if 32 <= b < 127 else "." for b in raw)


def decode_length_record(pkt: bytes) -> str | None:
    """Render one length-prefixed record body: hex, ASCII, and any LE floats."""
    if _length_record(pkt) is None:
        return None
    body = pkt[4:-1]
    parts = [f"body={body.hex()}", f'ascii="{printable(body)}"']
    floats = []
    for off in range(0, max(0, len(body) - 3)):
        window = body[off : off + 4]
        if all(32 <= b < 127 for b in window):
            continue  # ASCII (a product id, a version string) is not a float
        value = struct.unpack("<f", window)[0]
        if 0.001 < abs(value) < 1e6:
            floats.append(f"@{off}={value:.3f}")
    if floats:
        parts.append("floats[" + ", ".join(floats[:4]) + "]")
    return "  ".join(parts)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("csvfile")
    ap.add_argument("--frames", action="store_true", help="print every frame")
    ap.add_argument("--unknown", action="store_true", help="only frames this script cannot name")
    args = ap.parse_args(argv)

    path = Path(args.csvfile)
    if not path.exists():
        print(f"no such file: {path}", file=sys.stderr)
        return 2

    rows = load(path)
    if not rows:
        print("no packets found - is this the *_raw.csv file?", file=sys.stderr)
        return 1

    tx = sum(1 for _, d, _, _ in rows if d.upper() == "TX")
    rx = len(rows) - tx
    print(f"file: {path.name}")
    print(f"frames: {len(rows)} ({tx} TX, {rx} RX)")

    kinds = collections.Counter(
        describe(pkt).split(" (")[0] if pkt else "TX (no payload logged)"
        for _, _, pkt, _ in rows
    )
    print("\nframe kinds:")
    for kind, count in kinds.most_common():
        print(f"  {count:6d}  {kind}")

    unknowns = [(t, d, p) for t, d, p, _ in rows if p and describe(p).startswith("UNKNOWN")]
    if unknowns:
        print(f"\nunknown frame types: {len(unknowns)}")
        for t, d, p in unknowns[:20]:
            print(f"  {t} {d} {p.hex()}")
            detail = decode_length_record(p)
            if detail:
                print(f"        {detail}")
        if len(unknowns) > 20:
            print(f"  ... {len(unknowns) - 20} more")

    # Sessions: a TX burst after a gap is a new connection in practice.
    print("\nsequence (first 80 frames):")
    shown = 0
    for t, d, p, label in rows:
        if args.unknown and not (p and describe(p).startswith("UNKNOWN")):
            continue
        if not args.frames and shown >= 80:
            print("  ... (use --frames for everything)")
            break
        if p:
            print(f"  {t:>26}  {d:3}  {p.hex():<44} {describe(p)}")
            detail = decode_length_record(p)
            if detail:
                print(f"                                        {detail}")
        else:
            print(f"  {t:>26}  {d:3}  {'':<44} sent: {label}")
        shown += 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

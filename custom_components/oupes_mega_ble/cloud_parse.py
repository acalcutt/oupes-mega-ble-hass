"""Pure parsing for the two read-only cloud payloads, kept free of aiohttp/HA.

Why a separate module: the responses have shapes nobody can guess (one required `page_size`,
another requires `sku`, and the OTA manifest is a JSON *string* inside a JSON object), and
parsing is the part worth pinning with tests. The network calls live in cloud_api.py.

Measured 2026-12-03 against the live API on our own account and station; see
ha-ops/g6-bluetooth-2026-12-03/README.md.
"""
from __future__ import annotations

import json


def parse_timing_list(info: dict | list | None) -> list[dict]:
    """``POST /api/app/timing/list`` -> the list of scheduled tasks.

    The API answers ``{"count": n, "list": [...]}`` and requires ``page`` *and* ``page_size``;
    asking with ``size``/``pageSize``/``limit`` instead is rejected with
    "The page size field is required." An empty list is a real answer: removing the device
    from the app deletes its schedule, which is how we discovered the endpoint.
    """
    if not isinstance(info, dict):
        return []
    tasks = info.get("list")
    if not isinstance(tasks, list):
        return []
    return [t for t in tasks if isinstance(t, dict)]


def timing_summary(tasks: list[dict]) -> dict:
    """Counts for the UI: enabled vs disabled, and how many are ahead of now.

    Field names are not yet pinned (no task has been observed live), so this reads the
    plausible spellings and never invents a value.
    """
    def _enabled(task: dict) -> bool | None:
        # `display` is the switch the app actually toggles: `timing/display` with 1/0, called
        # from UpsScheduledTaskFragment.onTaskSwitch. Measured 2026-12-03 - writing `status`
        # via timing/set is accepted but never changes it, so `status` is a runtime field, not
        # the on/off switch. Try `display` first and fall back.
        for key in ("display", "enable", "enabled", "is_open", "open", "status"):
            if key in task:
                value = task[key]
                if isinstance(value, str) and value.isdigit():
                    value = int(value)
                return bool(value)
        return None

    flags = [_enabled(t) for t in tasks]
    return {
        "count": len(tasks),
        "enabled": sum(1 for f in flags if f is True),
        "disabled": sum(1 for f in flags if f is False),
    }


def parse_ota_manifest(info: dict | None) -> list[dict]:
    """``POST /api/app/ota/new_version`` -> the per-target firmware blobs.

    The response nests a JSON *string* under ``ota_id``, e.g.::

        {"id":114,"product_id":87,"status":1,"sv":"0.0.2",
         "ota_id":"[{\\"id\\":244,\\"sv\\":\\"0.0.3\\",\\"target\\":163,\\"fs\\":39812,
                     \\"url\\":\\"http://static.../...D5_V2_BMS_APP2_V003....bin\\"}, ...]"}

    Each entry names a *target* (a chip or module), its own version, size in bytes and a
    plain HTTP url. That is enough for a read-only "is there an update" sensor; applying one
    is a different problem (JieLi OTA over BLE) and is deliberately not attempted here.
    """
    if not isinstance(info, dict):
        return []
    raw = info.get("ota_id")
    blobs = raw
    if isinstance(raw, str):
        try:
            blobs = json.loads(raw)
        except ValueError:
            return []
    if not isinstance(blobs, list):
        return []
    out = []
    for blob in blobs:
        if not isinstance(blob, dict):
            continue
        out.append({
            "target": blob.get("target"),
            "version": blob.get("sv"),
            "size": blob.get("fs"),
            "url": blob.get("url"),
            "sku": blob.get("sku"),
            "version_num": blob.get("version_num"),
        })
    return out


def ota_is_newer(manifest: list[dict], installed: str | None) -> bool:
    """True when any target in *manifest* reports a version different from *installed*.

    Deliberately "different", not "greater": the manifest carries per-target versions that
    do not share a numbering scheme with the station's own ``firmware_version`` (ours reads
    1.2.0 while the targets are 0.0.3 and 0.5.2), so comparing magnitudes would invent
    meaning. Present-or-not is the honest test.
    """
    if not manifest or not installed:
        return False
    return all(blob.get("version") != installed for blob in manifest)

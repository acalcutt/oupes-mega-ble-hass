"""The read-only cloud payloads, pinned to the shapes the live API actually returned.

Measured 2026-12-03 against api.upspowerstation.top with our own account; the literals below are
redacted only where they would name our station's identifiers.
"""
import pathlib
import sys

# Standalone-safe: CI runs every test file directly (`python tests/test_x.py`), where there is no
# pytest and therefore no conftest. Import it explicitly so the HA stubs and the repo root are
# installed in both modes - otherwise these tests pass under pytest and fail in the runner step.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import conftest  # noqa: E402,F401

import json

from custom_components.oupes_mega_ble.cloud_parse import (
    ota_is_newer,
    parse_ota_manifest,
    parse_timing_list,
    timing_summary,
)

# /api/app/timing/list -> {"count":0,"list":[]}
EMPTY_TIMING = {"count": 0, "list": []}

# /api/app/ota/new_version -> ota_id is a JSON *string*
OTA_INFO = {
    "id": 114,
    "func": "",
    "product_id": 87,
    "status": 1,
    "version_num": 1045,
    "sv": "0.0.2",
    "ota_id": json.dumps([
        {"id": 244, "sv": "0.0.3", "target": 163, "fs": 39812, "version_num": 2,
         "url": "http://static.upspowerstation.top/upload/file/x/D5_V2_BMS_APP2_V003.bin", "sku": 1},
        {"id": 252, "sv": "0.5.2", "target": 255, "fs": 1261248, "version_num": 0,
         "url": "http://static.upspowerstation.top/upload/file/y/wifi.bin", "sku": 1},
    ]),
}


def test_empty_task_list_is_a_real_answer():
    assert parse_timing_list(EMPTY_TIMING) == []
    assert timing_summary([]) == {"count": 0, "enabled": 0, "disabled": 0}


def test_malformed_timing_payloads_never_raise():
    for bad in (None, [], {}, {"list": None}, {"list": "nope"}, {"count": 3}):
        assert parse_timing_list(bad) == []


def test_display_is_the_switch_not_status():
    """timing/display is the app's on/off; writing `status` via timing/set changes nothing."""
    tasks = [{"display": 0, "status": 0}, {"display": 1, "status": 0}]
    summary = timing_summary(tasks)
    assert (summary["enabled"], summary["disabled"]) == (1, 1)


def test_timing_summary_counts_enabled_flags_without_inventing_them():
    tasks = [{"display": 1}, {"display": 0}, {"enable": True}, {"something": "else"}]
    summary = timing_summary(tasks)
    assert summary["count"] == 4
    assert summary["enabled"] == 2
    assert summary["disabled"] == 1          # the fourth task expresses no flag


def test_ota_manifest_is_decoded_from_the_nested_json_string():
    blobs = parse_ota_manifest(OTA_INFO)
    assert len(blobs) == 2
    assert blobs[0]["target"] == 163
    assert blobs[0]["version"] == "0.0.3"
    assert blobs[0]["size"] == 39812
    assert blobs[1]["url"].endswith("wifi.bin")


def test_ota_manifest_accepts_an_already_decoded_list_and_rejects_junk():
    decoded = dict(OTA_INFO, ota_id=json.loads(OTA_INFO["ota_id"]))
    assert len(parse_ota_manifest(decoded)) == 2
    for bad in (None, {}, {"ota_id": "not json"}, {"ota_id": 5}, {"ota_id": "[1,2]"}):
        assert parse_ota_manifest(bad) == []


def test_update_check_compares_presence_not_magnitude():
    blobs = parse_ota_manifest(OTA_INFO)
    # installed 1.2.0 vs targets 0.0.3 / 0.5.2: different numbering schemes, so any
    # mismatch counts and no ordering is inferred
    assert ota_is_newer(blobs, "1.2.0") is True
    assert ota_is_newer(blobs, None) is False
    assert ota_is_newer([], "1.2.0") is False
    assert ota_is_newer([{"version": "1.2.0"}], "1.2.0") is False

"""The diagnostics summary block (2026-12-06).

Issue #18's tests produced files that had to be read in four places to answer one question: did the
station answer us, or does only the vendor app get those values? The summary says it at the top.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import conftest  # noqa: E402,F401

from custom_components.oupes_mega_ble import diagnostics as D

SRC = (pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
       / "diagnostics.py").read_text(encoding="utf-8")


class _Entry:
    version = 1
    options: dict = {}


def _sum(**kw):
    base = dict(data={}, stats={}, lan={}, silent=0, live={})
    base.update(kw)
    return D._summary(_Entry(), base["data"], base["stats"], base["lan"], base["silent"], base["live"])


def test_values_landing():
    out = _sum(stats={"values_applied": 12, "notifications": 40, "connects": 3, "connected": True},
               live={"attrs": {3: 100, 4: 91}}, silent=25)
    assert out["verdict"] == "values are landing"
    assert out["values_applied"] == 12 and out["attributes_now"] == 2


def test_answering_but_unparsed():
    out = _sum(stats={"values_applied": 0, "notifications": 30, "connects": 1})
    assert out["verdict"] == "the station is answering but nothing parsed"


def test_connected_but_silent():
    out = _sum(stats={"values_applied": 0, "notifications": 0, "connects": 2})
    assert out["verdict"] == "connected, station silent"


def test_lan_session_not_reaching_is_named():
    out = _sum(stats={"values_applied": 4, "notifications": 5, "connects": 1},
               lan={"enabled": True, "connected": False})
    assert "LAN session is not reaching the station" in out["verdict"]
    assert out["lan_session"]["enabled"] is True


def test_summary_keys_are_stable():
    out = _sum()
    for key in ("verdict", "version", "transport", "connected", "values_applied", "notifications",
                "attributes_now", "lan_session", "entities_not_reporting"):
        assert key in out, key


def test_summary_is_first_in_the_document():
    """It exists to stop the reader scrolling; that only works if it comes first."""
    assert SRC.index('"summary": summary,') < SRC.index('"connection": {')


def test_dpids_are_listed_per_channel_without_values():
    """Issue #18: the expansion pack barely appears on Bluetooth, and 'do the LAN replies carry it
    while we publish nothing from that channel?' cannot be answered from a report unless each
    channel names the dpids it produced. Numbers only - this file gets attached to public issues."""
    assert '"dpids_from_bluetooth"' in SRC
    assert '"dpids": sorted(lan.get("dpids") or [])' in SRC
    coord = (pathlib.Path(__file__).resolve().parents[1] / "custom_components"
             / "oupes_mega_ble" / "coordinator.py").read_text(encoding="utf-8")
    assert 'stats["dpids"].update(attrs)' in coord

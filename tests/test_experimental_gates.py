"""The experimental gates must stay default-off and independently switchable.

Owner, 2026-12-05: three per-entry switches (claim_on_connect, force_identity,
poke_keepalive) exist to field-test what flips a station from the untagged
broadcast to tagged unicast frames. They are hypotheses, not features: nothing
may turn them on by default, and a report has to be able to say which were on.
"""
from __future__ import annotations

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import conftest  # noqa: E402,F401

from custom_components.oupes_mega_ble import const as C

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
CFG = (ROOT / "config_flow.py").read_text(encoding="utf-8")
COORD = (ROOT / "coordinator.py").read_text(encoding="utf-8")
DIAG = (ROOT / "diagnostics.py").read_text(encoding="utf-8")


def test_the_five_gates_exist_as_options():
    """Five since 2026-12-06: query_telemetry was added after Test A showed the station answers a
    settings query with real values once a claim session is open - and that the periodic query list
    has never asked for the reading dpids, which are assumed to be pushed."""
    assert C.EXPERIMENTAL_GATES == (
        C.CONF_CLAIM_ON_CONNECT,
        C.CONF_FORCE_IDENTITY,
        C.CONF_POKE_KEEPALIVE,
        C.CONF_TOKEN_AUTH,
        C.CONF_QUERY_TELEMETRY,
    )
    assert C.CONF_CLAIM_ON_CONNECT == "claim_on_connect"
    assert C.CONF_FORCE_IDENTITY == "force_identity"
    assert C.CONF_POKE_KEEPALIVE == "poke_keepalive"
    assert C.CONF_TOKEN_AUTH == "token_auth"
    assert C.CONF_QUERY_TELEMETRY == "query_telemetry"


def test_options_flow_defaults_them_off():
    for key in ("CONF_CLAIM_ON_CONNECT", "CONF_FORCE_IDENTITY", "CONF_POKE_KEEPALIVE",
                "CONF_TOKEN_AUTH", "CONF_QUERY_TELEMETRY"):
        assert f"self._entry.options.get({key}, False)" in CFG, key
    assert "opts[gate] = bool(user_input.get(gate, False))" in CFG


def test_coordinator_honours_the_gates():
    assert "CONF_FORCE_IDENTITY" in COORD, "force_identity must reach auth_identity"
    # the coordinator stores the entry as `self.entry`; a `_entry` typo here is a
    # runtime AttributeError on every fetch (hit live 2026-12-05)
    assert "self._entry" not in COORD
    assert "build_app_claim_sequence" in COORD
    # one definition plus one call in each connect path (continuous and poll)
    assert COORD.count("_send_experimental_gates") == 3


def test_diagnostics_records_which_gates_were_on():
    for key in ("CONF_CLAIM_ON_CONNECT", "CONF_FORCE_IDENTITY", "CONF_POKE_KEEPALIVE",
                "CONF_TOKEN_AUTH", "CONF_QUERY_TELEMETRY"):
        assert key in DIAG


def test_labels_exist_for_both_translation_files():
    for name in ("strings.json", "translations/en.json"):
        d = json.loads((ROOT / name).read_text(encoding="utf-8"))
        data = d["options"]["step"]["init"]["data"]
        for key in ("claim_on_connect", "force_identity", "poke_keepalive", "token_auth",
                    "query_telemetry"):
            assert key in data, (name, key)
            assert data[key].startswith("Experimental")

def test_telemetry_query_asks_for_the_reading_dpids():
    """The gap this switch exists to close: every query this integration sends is built from the
    settings list, so the dpids that carry readings were never asked for on any family."""
    from custom_components.oupes_mega_ble.protocol import ATTR_MAP

    assert set(C.TELEMETRY_QUERY_DPIDS) == {3, 4, 5, 21, 22, 23, 30, 32}
    assert set(C.TELEMETRY_QUERY_DPIDS) <= set(ATTR_MAP), "asked for an attribute we cannot map"
    settings = set(C.SERIES_SETTINGS.get("mega_1", frozenset()))
    assert not (settings & set(C.TELEMETRY_QUERY_DPIDS)), (
        "the settings list must stay settings-only, or this stops being a controlled experiment"
    )
    assert "_telemetry_query_pkts" in (ROOT / "coordinator.py").read_text(encoding="utf-8")

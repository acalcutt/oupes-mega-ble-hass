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


def test_the_four_gates_exist_as_options():
    """Four since 2026-12-05 evening: token_auth was added after issues #17/#18 showed an app
    session is the only thing that makes a Mega answer with readable frames."""
    assert C.EXPERIMENTAL_GATES == (
        C.CONF_CLAIM_ON_CONNECT,
        C.CONF_FORCE_IDENTITY,
        C.CONF_POKE_KEEPALIVE,
        C.CONF_TOKEN_AUTH,
    )
    assert C.CONF_CLAIM_ON_CONNECT == "claim_on_connect"
    assert C.CONF_FORCE_IDENTITY == "force_identity"
    assert C.CONF_POKE_KEEPALIVE == "poke_keepalive"
    assert C.CONF_TOKEN_AUTH == "token_auth"


def test_options_flow_defaults_them_off():
    for key in ("CONF_CLAIM_ON_CONNECT", "CONF_FORCE_IDENTITY", "CONF_POKE_KEEPALIVE",
                "CONF_TOKEN_AUTH"):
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
                "CONF_TOKEN_AUTH"):
        assert key in DIAG


def test_labels_exist_for_both_translation_files():
    for name in ("strings.json", "translations/en.json"):
        d = json.loads((ROOT / name).read_text(encoding="utf-8"))
        data = d["options"]["step"]["init"]["data"]
        for key in ("claim_on_connect", "force_identity", "poke_keepalive", "token_auth"):
            assert key in data, (name, key)
            assert data[key].startswith("Experimental")
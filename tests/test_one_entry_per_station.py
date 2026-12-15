"""One config entry per station, and a refusal the user can actually see.

Issue #48 (2026-12-14): the reporter ended up with two entries for one station
(`28:56:2F:...`) - an older one with product id `H99Evi` and a cloud identity, which worked,
and a newer one with no product id and a *derived* identity, which the station answered with
`03 80 01 01 01` on every connect. The entries took turns on a link only one client can hold,
so the working one went blank whenever the other got the radio, and the repair issue that
exists for exactly that refusal was never raised: `_raise_refusal_issue()` is called from the
poll path only, and the reporter runs continuous mode.

These tests pin both halves. config_flow is not imported (it needs voluptuous and Home
Assistant), so the guard is checked in the source, the way the rest of this suite checks flow
behaviour.
"""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
FLOW = (ROOT / "config_flow.py").read_text(encoding="utf-8")
COORD = (ROOT / "coordinator.py").read_text(encoding="utf-8")


def test_a_second_entry_for_one_station_is_refused():
    assert "def _address_configured_elsewhere(" in FLOW
    assert 'if self._address_configured_elsewhere(address):' in FLOW
    assert 'return self.async_abort(reason="station_already_configured")' in FLOW
    # the guard sits in the one function both create paths funnel through
    create = FLOW[FLOW.index("def _create_entry"):]
    create = create[:create.index("async def ", 1)]
    assert "_address_configured_elsewhere" in create


def test_the_address_comparison_is_case_insensitive():
    """_abort_if_unique_id_configured() compares exactly, so a discovery address in lower case
    and the same address typed in capitals slipped past it and produced the duplicate."""
    fn = FLOW[FLOW.index("def _address_configured_elsewhere("):]
    fn = fn[:fn.index("def _create_entry")]
    assert '.strip().upper()' in fn
    assert 'entry.data.get(CONF_ADDRESS)' in fn


def test_the_unique_id_is_normalised_where_an_entry_is_created():
    assert "await self.async_set_unique_id(self._address.strip().lower())" in FLOW


def test_the_abort_message_points_at_reconfigure_not_re_add():
    """Deleting and re-adding renames entities (the identity rules), so the wording has to send
    people to Configure on the existing entry."""
    for name in ("strings.json", "translations/en.json"):
        data = json.loads((ROOT / name).read_text(encoding="utf-8"))
        msg = data["config"]["abort"]["station_already_configured"]
        assert "Configure" in msg, name
        assert "Do not delete and re-add" in msg, name


def test_continuous_mode_raises_and_clears_the_refusal_issue():
    """The poll path raises it on a failed update; continuous mode never reaches that code."""
    loop = COORD[COORD.index("async def _connect_continuous"):]
    loop = loop[:loop.index("def start_lan_session")]
    assert "if self.refusal_seen:" in loop
    assert "self._raise_refusal_issue()" in loop
    assert "elif self._refusal_issue_active:" in loop
    assert "self._clear_refusal_issue()" in loop


def test_a_parsed_sequence_clears_the_refusal_flag():
    """Otherwise one refusal would keep the issue up for the rest of the session."""
    body = COORD[COORD.index("def _flush_pkt_buf"):]
    body = body[:body.index("def notification_handler")]
    assert "self.refusal_seen = False" in body

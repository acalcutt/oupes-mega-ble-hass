"""The AUTH sequence must never be chosen by a guess (issue #41, 2026-12-10).

On that day a Guardian was temporarily removed from the product-id catalog. The coordinator
decided the auth path from the catalog alone, so the station was sent the TT (Mega) AUTH
frames for eight minutes, after which it stopped streaming telemetry and had to be power
cycled. The rule now: decide from the catalog, then from the name the station advertises,
and when neither identifies the family send **nothing** and raise a repair issue.
"""
from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"
SRC = (ROOT / "coordinator.py").read_text(encoding="utf-8")
STRINGS = (ROOT / "strings.json").read_text(encoding="utf-8")


def test_the_sequence_is_no_longer_built_in_the_constructor():
    """It has to be built where the advertisement is known, not at setup."""
    assert "self._init_sequence" not in SRC, "the constructor-built sequence must be gone"
    assert "init_sequence_for(" in SRC


def test_the_advertised_name_is_consulted_for_uncatalogued_models():
    assert 'tag = "WP" if name.startswith("WP") else ("TT" if name.startswith("TT") else "")' in SRC
    assert 'self.product_series != "unknown"' in SRC


def test_a_tt_name_still_gets_the_legacy_sequence():
    """An uncatalogued station that advertises TT is identifiable, so it connects."""
    assert 'if tag == "TT":' in SRC
    block = SRC[SRC.index('if tag == "TT":'):]
    block = block[:block.index("if self._force_identity:")]
    assert 'open_id="", user_id=0' in block


def test_both_connect_paths_ask_for_the_sequence():
    assert SRC.count("init_sequence_for(ble_device)") == 2


def test_nothing_is_sent_when_the_family_is_unknown():
    assert "if init_seq is None:" in SRC
    assert SRC.count("self._raise_unknown_family_issue()") == 2
    # and the reason is stated, not silent
    assert "No authentication frames " in SRC or "No authentication frames" in SRC.replace("\n            ", " ")


def test_a_repair_issue_explains_the_refusal():
    assert 'translation_key="unknown_family"' in SRC
    assert "unknown family" in STRINGS or "unknown_family" in STRINGS
    assert "**The station is fine.**" in STRINGS


def test_the_refusal_is_raised_once_not_per_retry():
    assert "if self._auth_path_refused or not self.entry_id:" in SRC
    assert "self._auth_path_refused = True" in SRC


def test_the_force_identity_override_still_wins():
    """The owner's explicit switch must keep working for a model we cannot place."""
    fn = SRC[SRC.index("def init_sequence_for"):]
    fn = fn[:fn.index("def _advertised_family")]
    assert "self._force_identity" in fn
    # ...but it is consulted after the evidence, never instead of it
    assert fn.index('if tag == "TT":') < fn.index("if self._force_identity:")
    # and it comes after the catalog checks too
    assert fn.index('self.product_series != "unknown"') < fn.index("if self._force_identity:")


def test_an_advertised_wp_outranks_a_non_guardian_catalog_row():
    """Issue #51 (2026-12-14): a Mega 2 V2 owner's unit advertises WP, but its product id
    (``xLtGhT``) is filed as the S2 V2, series ``other``. The catalog row therefore sent the
    legacy AUTH, the station accepted the link and streamed nothing. The advertisement is the
    station's own claim about its family, so when it says WP the identity sequence is sent
    even though the catalog says otherwise."""
    fn = SRC[SRC.index("def init_sequence_for"):]
    fn = fn[:fn.index("def _advertised_family")]
    wp = fn.index('if tag == "WP":')
    legacy = fn.index('if self.product_series != "unknown":')
    assert wp < legacy, "an advertised WP must be decided before the catalog's legacy branch"
    block = fn[wp:legacy]
    assert 'open_id=self.open_id, user_id=self.user_id' in block


def test_a_guardian_catalog_row_needs_no_advertisement():
    """Nothing changes for catalogued Guardians: they were already on the identity path and
    must stay there even when the advertisement is briefly missing."""
    fn = SRC[SRC.index("def init_sequence_for"):]
    fn = fn[:fn.index("def _advertised_family")]
    ident = fn.index("if series_wants_identity(self.product_series):")
    assert ident < fn.index('if tag == "WP":')


"""A TT station must get the legacy init sequence even when a user id is stored.

Measured 2026-12-04 from a user report (issue #16): a Mega 1 (`TT`, product `O44A5o`) whose
entry carried a derived user id accepted the BLE connection, received our AUTH frames, sent
0 bytes, and dropped the link. Diagnostics from 2.0.3 showed it precisely: connects 2,
keepalives 2, notifications 0, bytes_rx 0, no BLE error.

Cause: `build_init_sequence()` switches to the Guardian `config-net-info` frames whenever an
open_id or user_id is present, and this fork mints an identity for every station - upstream
only stores a user id when the user types one on the WP path.

So the gate lives at construction: only the `guardian` series may pass an identity through.
"""

import pathlib
import sys

_HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent))
sys.path.insert(0, str(_HERE))
import conftest  # noqa: E402,F401  (installs the Home Assistant stubs)

from custom_components.oupes_mega_ble import protocol  # noqa: E402

KEY = "bd236b1695"
USER_ID = 22898
OPEN_ID = "oZx8Yk3pQr7sT1uV5wX9yA2b"

LEGACY = protocol.build_init_sequence(KEY)
AUTH = protocol.build_init_sequence(KEY, open_id=OPEN_ID, user_id=USER_ID)


def test_the_two_paths_really_are_different():
    assert LEGACY and AUTH
    assert LEGACY != AUTH, "guard: the test below is meaningless if both branches agree"


def test_tt_family_is_built_without_identity():
    """What the coordinator now does for a Mega: identity dropped before the call."""
    for series in ("mega", "mega_1", "exodus"):
        auth = series == "guardian"
        built = protocol.build_init_sequence(
            KEY, open_id=OPEN_ID if auth else "", user_id=USER_ID if auth else 0
        )
        assert built == LEGACY, f"{series} must get the legacy sequence"


def test_guardian_still_authenticates():
    built = protocol.build_init_sequence(KEY, open_id=OPEN_ID, user_id=USER_ID)
    assert built == AUTH, "the WP family must keep receiving the AUTH frames"


def test_unknown_product_falls_back_to_legacy():
    """An unidentified station is treated as TT: silence is worse than a missing feature."""
    assert protocol.build_init_sequence(KEY, open_id="", user_id=0) == LEGACY


# ---------------------------------------------------------------------------
# One decision point, so the coordinator, the flow and these tests cannot drift.
# ---------------------------------------------------------------------------

from custom_components.oupes_mega_ble.const import (  # noqa: E402
    series_from_product_id,
    series_wants_identity,
)


def test_only_guardian_wants_identity():
    assert series_wants_identity("guardian") is True
    for series in ("mega", "mega_1", "exodus", "", None, "unknown"):
        assert series_wants_identity(series) is False, series


def test_the_helper_agrees_with_the_product_ids_in_the_wild():
    """The two ids from issue #16 are both TT family and must not want an identity."""
    assert series_from_product_id("O44A5o") == "mega_1"      # Mega 1, his first station
    assert series_from_product_id("YRWj81") == "mega"        # Mega, his second
    for pid in ("O44A5o", "YRWj81"):
        assert series_wants_identity(series_from_product_id(pid)) is False
    # and the Guardian family still does
    assert series_wants_identity(series_from_product_id("95haDY")) is True

"""Entity identity must survive a remove-and-re-add (measured defect, 2026-12-04).

Every entity used `unique_id = f"{entry.entry_id}_{key}"`. Deleting the config entry and adding it
again therefore produced brand-new entities, which renamed all 116 of them and broke 112 references
in the house config. The MAC survives a re-add (the device registry is keyed on it), so identity is
now derived from the address, with a migration for existing installs.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import conftest  # noqa: E402,F401

from custom_components.oupes_mega_ble.const import entity_uid, migrate_uid  # noqa: E402

MAC = "C0:5D:89:3E:B3:72"
ENTRY = "01M8XV9K9JJMADWTQD5RCBYDV0"


class _Entry:
    def __init__(self, data):
        self.data = data
        self.entry_id = ENTRY


def test_uid_is_keyed_on_the_address_not_the_entry():
    first = entity_uid(_Entry({"address": MAC}), "battery_charge")
    second = entity_uid(_Entry({"address": MAC}), "battery_charge")
    assert first == second == f"{MAC}_battery_charge"


def test_uid_survives_a_new_entry_id():
    """Same station, different config entry: the unique_id must not change."""
    a = entity_uid(_Entry({"address": MAC}), "total_output_power")
    e = _Entry({"address": MAC})
    e.entry_id = "01SOMETHINGELSE0000000000000"
    b = entity_uid(e, "total_output_power")
    assert a == b


def test_uid_falls_back_to_the_entry_when_the_address_is_missing():
    assert entity_uid(_Entry({}), "x") == f"{ENTRY}_x"


def test_migration_rewrites_only_legacy_ids():
    assert migrate_uid(f"{ENTRY}_battery_charge", ENTRY, MAC) == f"{MAC}_battery_charge"
    # already migrated
    assert migrate_uid(f"{MAC}_battery_charge", ENTRY, MAC) is None
    # different entry's id: not ours to touch
    assert migrate_uid("01OTHER_entry_battery_charge", ENTRY, MAC) is None
    # no address known -> leave alone
    assert migrate_uid(f"{ENTRY}_battery_charge", ENTRY, "") is None


def test_migration_is_case_and_space_tolerant_on_the_address():
    assert migrate_uid(f"{ENTRY}_k", ENTRY, " c0:5d:89:3e:b3:72 ") == f"{MAC}_k"

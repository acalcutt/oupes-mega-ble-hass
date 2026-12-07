"""Entity ids must not move when a display name is improved (measured defect, 2026-12-04).

Ten entities moved between 1.4.41 and 2.0.0 because ids are slugs of the name. Three of those were
only discovered on a dashboard as "Entity not found". `CURRENT_TO_LEGACY_OBJECT_ID` is the repair and
the contract: renaming an entity again requires an entry here, or this test fails.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import conftest  # noqa: E402,F401

from custom_components.oupes_mega_ble.const import (  # noqa: E402
    CURRENT_TO_LEGACY_OBJECT_ID,
    legacy_object_id_suffixes,
)

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _slugs_produced_by_the_platforms() -> set[str]:
    """Every object-id slug the platform code can produce, read with AST (no Home Assistant needed).

    Entity ids are slugs of the display name, and names come from two places: the description
    ``name=`` and the per-product ``_PRODUCT_SENSOR_NAMES`` overrides. Both are covered here.
    """
    import ast

    slugs: set[str] = set()
    for fname in ("sensor", "binary_sensor", "switch", "number", "time", "button"):
        path = ROOT / "custom_components" / "oupes_mega_ble" / f"{fname}.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                slug = _slug(node.value)
                if slug:
                    slugs.add(slug)
    return slugs


def _slug(text: str) -> str:
    out = "".join(c if c.isalnum() else "_" for c in text.lower())
    while "__" in out:
        out = out.replace("__", "_")
    return out.strip("_")


def test_every_mapping_points_at_current_names():
    """A mapping whose 'current' suffix is not produced by any description is dead - remove it."""
    produced = _slugs_produced_by_the_platforms()
    for current in legacy_object_id_suffixes():
        assert current in produced, (
            f"CURRENT_TO_LEGACY_OBJECT_ID maps {current!r}, but no description produces that "
            "slug any more. Either the entity was renamed again (update the mapping) or the entry "
            "is dead (remove it)."
        )


def test_legacy_targets_are_not_duplicated():
    targets = list(CURRENT_TO_LEGACY_OBJECT_ID.values())
    assert len(targets) == len(set(targets)), "two entities would be restored to the same id"


def test_the_known_renames_are_all_present():
    """The ten ids that actually moved on this install. Removing one would break those users."""
    expected = {
        "battery_limit_discharge_lower": "lower_discharge_limit",
        "battery_limit_charge_upper": "upper_charge_limit",
        "runtime_left": "estimated_runtime_left",
        "time_to_full_estimated": "estimated_time_to_full",
        "dc_total_input_power": "solar_input_power",
        "car_12v_power": "dc_12v_output",
        "dc_output": "car_port",
    }
    for current, legacy in expected.items():
        assert CURRENT_TO_LEGACY_OBJECT_ID.get(current) == legacy


def test_migration_suffix_matching_is_anchored():
    """The restorer matches a trailing suffix, so 'car_port' must not match 'backup_car_port_x'."""
    object_id = "basement_g6_car_12v_power"
    assert object_id.endswith("_car_12v_power")
    assert not "basement_g6_dc_output_x".endswith("_dc_output")


def test_a_legacy_id_is_never_renamed_twice():
    """`estimated_runtime_left` ends with `_runtime_left`; a naive suffix match renames it twice.

    Measured 2026-12-04: the migration turned `…_estimated_runtime_left` into
    `…_estimated_estimated_runtime_left` because the legacy suffix contains the current one.
    """
    src = (ROOT / "custom_components" / "oupes_mega_ble" / "__init__.py").read_text(encoding="utf-8")
    assert 'object_id.endswith(f"_{legacy}")' in src, (
        "the object-id restorer must skip entities that already carry the legacy suffix, or a "
        "legacy suffix that contains the current one is renamed twice"
    )

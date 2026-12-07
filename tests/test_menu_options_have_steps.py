"""Every menu option must have a step method of the same name.

HA runs `async_step_<option>` when a menu option is picked; it never calls the menu's own
step back with the choice. 2.0.21-2.1.2 offered "ble" with no async_step_ble, so picking
Bluetooth in the add menu showed an empty "Error" box (2026-12-07) while "tcp" worked.
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"


def _constants() -> dict[str, str]:
    tree = ast.parse((COMPONENT / "const.py").read_text(encoding="utf-8"))
    return {
        target.id: node.value.value
        for node in tree.body
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
        for target in node.targets if isinstance(target, ast.Name)
    }


def _flow_tree() -> ast.Module:
    return ast.parse((COMPONENT / "config_flow.py").read_text(encoding="utf-8"))


def _menus() -> list[tuple[str, list[str]]]:
    """(step_id, options) for each async_show_menu call in config_flow.py."""
    consts = _constants()
    menus = []
    for node in ast.walk(_flow_tree()):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "async_show_menu"):
            continue
        kw = {k.arg: k.value for k in node.keywords}
        step_id = kw["step_id"].value
        options = []
        for elt in kw["menu_options"].elts:
            if isinstance(elt, ast.Constant):
                options.append(elt.value)
            else:
                assert isinstance(elt, ast.Name) and elt.id in consts, ast.dump(elt)
                options.append(consts[elt.id])
        menus.append((step_id, options))
    return menus


def _step_methods() -> set[str]:
    return {
        node.name.removeprefix("async_step_")
        for node in ast.walk(_flow_tree())
        if isinstance(node, ast.AsyncFunctionDef) and node.name.startswith("async_step_")
    }


def test_the_add_menu_is_found():
    assert ("user", ["ble", "tcp"]) in _menus()


def test_every_menu_option_has_a_step_method():
    steps = _step_methods()
    missing = [(step_id, opt) for step_id, options in _menus() for opt in options if opt not in steps]
    assert not missing, f"menu options with no async_step_<option>: {missing}"


def test_every_menu_label_in_strings_has_a_step_method():
    steps = _step_methods()
    strings = json.loads((COMPONENT / "strings.json").read_text(encoding="utf-8"))
    for section in ("config", "options"):
        for step_id, step in strings.get(section, {}).get("step", {}).items():
            for opt in step.get("menu_options", {}):
                assert opt in steps, f"{section}.step.{step_id} offers {opt!r} with no async_step_{opt}"


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"  PASS  {name}")
            except AssertionError as exc:
                failed += 1
                print("  FAIL  " + name + chr(10) + "        " + str(exc))
    print("some tests failed" if failed else "all tests passed")
    sys.exit(1 if failed else 0)

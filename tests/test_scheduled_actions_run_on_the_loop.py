"""What the integration hands to HA's timers and event bus must run on the event loop.

HA runs a plain function given to async_call_later, async_track_time_interval or a bus listener in its
executor (a SyncWorker thread); only an `async def` or a @callback runs on the loop. The live-push
throttle passed a lambda, so every delayed push started on a SyncWorker, hopped back and logged a stack
(2026-12-07; counted 107 times in issue #18's log, where it was blamed on Bleak's thread).
"""
from __future__ import annotations

import ast
import pathlib
import sys

COMPONENT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "oupes_mega_ble"

# scheduler/listener -> index of the action among its positional arguments
SCHEDULERS = {
    "async_call_later": 2,
    "async_track_time_interval": 1,
    "async_track_point_in_time": 1,
    "async_track_point_in_utc_time": 1,
    "async_listen_once": 1,
    "async_listen": 1,
}


def _is_callback(func: ast.AST) -> bool:
    if isinstance(func, ast.AsyncFunctionDef):
        return True
    return isinstance(func, ast.FunctionDef) and any(
        (isinstance(d, ast.Name) and d.id == "callback")
        or (isinstance(d, ast.Attribute) and d.attr == "callback")
        for d in func.decorator_list
    )


def _problems() -> list[str]:
    found = []
    for path in sorted(COMPONENT.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        defs = {n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", None)
            index = SCHEDULERS.get(name)
            if index is None or len(node.args) <= index:
                continue
            action = node.args[index]
            where = f"{path.name}:{node.lineno} {name}"
            if isinstance(action, ast.Lambda):
                found.append(f"{where}: a lambda runs in HA's executor")
            elif isinstance(action, ast.Name) and action.id in defs and not _is_callback(defs[action.id]):
                found.append(f"{where}: {action.id} is neither async nor @callback")
    return found


def test_every_scheduled_action_runs_on_the_loop():
    problems = _problems()
    assert not problems, "\n".join(problems)


def test_the_checker_sees_the_live_push_throttle():
    """The throttle's call must stay visible to the checker, or the test above proves nothing."""
    source = (COMPONENT / "coordinator.py").read_text(encoding="utf-8")
    assert "async_call_later(self.hass, wait, _scheduled_push)" in source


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

"""The hole that let fourteen commits ship under an unchanged version number (2026-12-04).

HACS installs *tags*. Everything developed after `v1.4.41` was pushed to `release` under the same
`1.4.41` in manifest.json, so installing from the marketplace silently rolled the integration back to
the tagged code - and because the rollback used a different unique_id scheme, it created 69
duplicate entities beside the 73 real ones.

The existing guard only checked that every CHANGELOG entry has a tag. This one checks the direction
that actually failed: the *code* must not be ahead of the newest tag while still advertising that
tag's version.

Scope, narrowed 2026-12-04 after the blunt version (any commit at all) forced five releases in one
afternoon, one of them for a docs-only change. The risk this guard defends against is Marketplace
installing older code than the manifest claims, so the comparison is against `custom_components/`,
the only path that lands in an installed copy. Documentation, tests and CI can move after a tag
without a release; code cannot.
"""
from __future__ import annotations

import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(["git", "-C", str(ROOT), *args],
                             capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def _manifest_version() -> str:
    return json.loads((ROOT / "custom_components/oupes_mega_ble/manifest.json").read_text())["version"]


def _code_changes_since(newest_tag: str) -> list[str]:
    """Files under custom_components/ that differ between the tag and HEAD, excluding prose.

    Markdown is excluded because the component's own README lives there; a README edit cannot roll
    anything back, and treating it as code is what produced a docs-only release on 2026-12-04.
    """
    changed = _git("diff", "--name-only", f"{newest_tag}..HEAD", "--", "custom_components")
    return [
        line for line in (changed or "").splitlines()
        if line.strip() and not line.lower().endswith((".md", ".markdown"))
    ]


def test_code_tree_is_not_ahead_of_the_newest_tag_with_a_stale_version():
    newest_tag = _git("describe", "--tags", "--abbrev=0")
    if not newest_tag:
        return  # no tags here (fresh clone without them): nothing to compare against
    changed = _code_changes_since(newest_tag)
    if not changed:
        return  # only docs/tests/CI since the tag: nothing the marketplace installs has moved
    tag_version = newest_tag.lstrip("v")
    assert _manifest_version() != tag_version, (
        f"{len(changed)} file(s) under custom_components/ changed after {newest_tag} but "
        f"manifest.json still says {tag_version}. The marketplace installs tags, so it would ship "
        "the OLD code: bump the version, add a CHANGELOG entry and tag the release in the same "
        f"change. Changed: {', '.join(changed[:5])}"
    )


def test_docs_and_tests_do_not_force_a_release():
    """A documentation change must not require a tag.

    Narrowing this is deliberate: five releases in one afternoon included one for a README edit,
    which teaches people to bump versions reflexively and makes the version number meaningless.
    """
    newest_tag = _git("describe", "--tags", "--abbrev=0")
    if not newest_tag:
        return
    changed = _code_changes_since(newest_tag)
    assert all(
        path.startswith("custom_components/") and not path.lower().endswith((".md", ".markdown"))
        for path in changed
    ), "the guard must only consider code under custom_components/ - got " + repr(changed[:5])


def test_manifest_version_has_a_changelog_entry():
    version = _manifest_version()
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8", errors="replace")
    assert f"## {version}" in changelog, (
        f"manifest says {version} but CHANGELOG.md has no '## {version}' entry"
    )

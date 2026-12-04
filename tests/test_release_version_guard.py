"""The hole that let fourteen commits ship under an unchanged version number (2026-12-04).

HACS installs *tags*. Everything developed after `v1.4.41` was pushed to `release` under the same
`1.4.41` in manifest.json, so installing from the marketplace silently rolled the integration back to
the tagged code - and because the rollback used a different unique_id scheme, it created 69
duplicate entities beside the 73 real ones.

The existing guard only checked that every CHANGELOG entry has a tag. This one checks the direction
that actually failed: the tree must not be ahead of the newest tag while still advertising that
tag's version.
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


def test_tree_is_not_ahead_of_the_newest_tag_with_a_stale_version():
    newest_tag = _git("describe", "--tags", "--abbrev=0")
    if not newest_tag:
        return  # no tags here (fresh clone without them): nothing to compare against
    ahead = _git("rev-list", "--count", f"{newest_tag}..HEAD")
    if ahead is None or int(ahead) == 0:
        return  # tree is exactly the tagged release, which is the healthy state
    tag_version = newest_tag.lstrip("v")
    assert _manifest_version() != tag_version, (
        f"{ahead} commit(s) exist after {newest_tag} but manifest.json still says "
        f"{tag_version}. HACS installs tags, so the marketplace would install the OLD code: bump "
        "the version, add a CHANGELOG entry and tag the release in the same change."
    )


def test_manifest_version_has_a_changelog_entry():
    version = _manifest_version()
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8", errors="replace")
    assert f"## {version}" in changelog, (
        f"manifest says {version} but CHANGELOG.md has no '## {version}' entry"
    )

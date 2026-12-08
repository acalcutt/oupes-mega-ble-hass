"""Guards for the release pipeline itself.

Why: v1.4.6 and v1.4.7 were tagged and pushed correctly, tests green, and
users still sat on v1.4.5 - `git push --follow-tags` creates a tag, but HACS
"custom repository" installs and GitHub's Releases box read the *release
object*, which tags do not create. The fix is a workflow that makes the tag and
the release together: merging a bump PR to main releases the manifest version
(.github/workflows/release.yml), and docs/RELEASING.md is the human checklist.

A fix that can be deleted without a test failing is not a fix. These tests
make the guardrails load-bearing: they assert the workflow exists, runs on
main, has the permission to create releases, is idempotent, and that every
release tag in this repo actually has a CHANGELOG section - the same section
the automation pastes into the release notes.
"""

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
BUMP_WORKFLOW = ROOT / ".github" / "workflows" / "bump-version.yml"
RELEASING = ROOT / "docs" / "RELEASING.md"
CHANGELOG = ROOT / "CHANGELOG.md"


def _manifest_version() -> str:
    path = ROOT / "custom_components" / "oupes_mega_ble" / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8"))["version"]


def test_release_workflow_exists_and_runs_on_main():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert re.search(r"^\s*branches:\s*\[\s*main\s*\]", text, re.M), \
        "release.yml must run on pushes to main (a merged bump PR is what releases)"
    assert "tag: v" in text, "release.yml must create the v<version> tag itself"


def test_bump_workflow_exists():
    text = BUMP_WORKFLOW.read_text(encoding="utf-8")
    assert "bump_version.py" in text and "create-pull-request" in text, \
        "bump-version.yml must bump the version and open the pull request"


def test_release_workflow_can_create_releases():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert re.search(r"^permissions:", text, re.M), \
        "workflow must declare explicit permissions"
    assert re.search(r"^\s*contents:\s*write\s*$", text, re.M), \
        "release creation needs contents:write; 'releases:' is not a valid " \
        "permission scope and fails the run at scheduling with no logs"
    assert "releases:" not in text.split("jobs:")[0], \
        "'releases' is not an accepted permission scope - do not put it back"


def test_release_workflow_is_idempotent():
    """Re-runs and manual releases must not 409 or double-publish."""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "/releases/tags/" in text, \
        "workflow must check for an existing release before creating one"


def _numeric(version: str) -> tuple[int, ...]:
    """Numeric parts of a version, so a pre-release does not crash the comparison.

    A pre-release (``2.1.5-beta1``) is a real release that testers install, and it must not break
    the guard that compares the tree with the tag list (2026-12-07).
    """
    parts = []
    for chunk in version.split("."):
        digits = "".join(c for c in chunk if c.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def test_changelog_and_tags_agree():
    """Every local release tag has a CHANGELOG section, and every section but one has its tag.

    The one is the version manifest.json declares: a bump PR adds its section, and merging it is
    what makes the tag (release.yml), so until then it is the release in waiting. Any other
    section without a tag means a version was skipped or never released.
    """
    try:
        out = subprocess.run(
            ["git", "tag", "--list", "v*"],
            cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        import pytest
        pytest.skip("git tags unavailable (shallow clone / no git)")

    text = CHANGELOG.read_text(encoding="utf-8")
    entries = set(re.findall(r"^## (\d+\.\d+\.\d+) -", text, re.M))
    tags = {t.removeprefix("v") for t in out.split() if re.fullmatch(r"v\d+\.\d+\.\d+", t)}

    # Only compare against tags up to the version this tree declares. Tags are
    # repository-wide, so an OLD commit re-run after later releases would
    # otherwise "fail" for tags that did not exist when it was written - the
    # v1.4.24 run did exactly that once v1.4.25 and v1.4.26 were tagged.
    version = _manifest_version()
    here = _numeric(version)
    def at_or_below(v: str) -> bool:
        return _numeric(v) <= here
    entries = {e for e in entries if at_or_below(e)}
    tags = {t for t in tags if at_or_below(t)}

    missing_entry = sorted(tags - entries)
    assert not missing_entry, (
        f"Tags with no CHANGELOG '## x.y.z' section: {missing_entry}. "
        "The GitHub Release for these would have no notes."
    )
    missing_tag = sorted(entries - tags - {version})
    assert not missing_tag, (
        f"CHANGELOG entries with no matching tag: {missing_tag}. Only the manifest's own version "
        f"({version}) may be waiting for its release; unreleased changes belong under '## master'."
    )


def test_releasing_doc_presents_the_api_verification_step():
    """The bug was invisible from the command line; the doc must keep the
    'verify via the API' step that makes it visible, and the bump-PR route."""
    text = RELEASING.read_text(encoding="utf-8")
    assert "releases/latest" in text, \
        "RELEASING.md must include the post-release API verification command"
    assert "Create bump version PR" in text, \
        "RELEASING.md must describe releasing through the bump PR workflow"

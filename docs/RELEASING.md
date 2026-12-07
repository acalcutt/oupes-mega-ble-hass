# Release checklist

The failure this checklist exists to prevent happened for real: **v1.4.6 and
v1.4.7 were tagged and pushed, tests were green, and users still saw v1.4.5** -
because `git push --follow-tags` publishes the *tag*, while GitHub's Releases
box and Marketplace "custom repository" installs (which default to tracking **Last
release**) read the *release object*. Tags do not create release objects. The
gap was invisible from the command line.

Since 2026-12 nobody pushes tags. A version is released by merging a bump pull
request: [`release.yml`](../.github/workflows/release.yml) runs on every push to
`main` and, when the version in `manifest.json` has no GitHub Release yet, creates
the `vX.Y.Z` tag and the release together, using this version's `CHANGELOG.md`
section as the notes and attaching a zip of the integration.

## 1. Along the way

- [ ] Every change that should reach users gets a line under `## master` in
      `CHANGELOG.md`, in the same commit or PR. Code under `custom_components/`
      that changes with nothing under `## master` fails
      `tests/test_release_version_guard.py`.
- [ ] User-visible field/label changes: update `strings.json` **and** copy it
      byte-identical to `translations/en.json`, plus the README where the
      field is documented (Tuning table). The repo's own guard tests fail
      otherwise.

## 2. Bump

- [ ] `py -m pytest tests/ -q` on `main` - all green (548 collected on 2026-12-07;
      the count grows as tests are added).
- [ ] **Actions → Create bump version PR → Run workflow**, choosing `patch`,
      `minor` or `major`. It raises `version` in `manifest.json`, turns `## master`
      into `## X.Y.Z - YYYY-MM-DD`, starts a new empty `## master`, and opens a pull
      request on the `release-vX.Y.Z` branch.
- [ ] Read the pull request's `CHANGELOG.md` section: it is published verbatim
      as the release notes. Edit it on the branch if needed.

## 3. Release

- [ ] Merge the pull request. **Release** runs on the merge, tags `vX.Y.Z` on the
      merged commit and publishes the GitHub Release.

## 4. Verify the invariant (30 seconds, non-optional)

The release is not done when the merge succeeds; it is done when the *API*
agrees:

```bash
curl -s https://api.github.com/repos/acalcutt/oupes-mega-ble-hass/releases/latest \
  | grep '"tag_name"'            # must print vX.Y.Z
```

If it prints the previous version, the workflow failed (check the Actions tab)
or raced the API; **Actions → Release → Run workflow** on `main` fixes both,
since it skips a release that already exists.

## 5. Field confirmation

- Marketplace (Settings → Marketplace → Installed → Updates): the new version offered
  within ~5 minutes, or after *Custom repositories → reload*.
- Live HA box: version in the integration manifest matches, log quiet for a
  few minutes.

## Notes

- The bump workflow needs **Settings → Actions → General → Allow GitHub
  Actions to create and approve pull requests**.
- The release workflow is idempotent: a release that already exists for the
  version (a re-run, or one made by hand in the web UI) is left alone.
- Fallback if Actions is disabled: bump `manifest.json` and `CHANGELOG.md` by hand,
  then create the release in the GitHub web UI with a new `vX.Y.Z` tag on `main`,
  pasting the `CHANGELOG.md` section.
- `docs/` keeps longer-form protocol notes; this file is the only release
  procedure. If they ever disagree, this file wins.

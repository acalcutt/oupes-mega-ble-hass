# Working notes for this repo (for the agent, and for me)

Orientation for sessions started in this folder. The machine-wide rules in
`C:\Users\Jacob\.pi\agent\AGENTS.md` still apply (vault, time discipline, ask before pushing).
This file only adds what is specific to this repo.

## What this is

A Home Assistant custom integration for OUPES power stations over Bluetooth LE
(`custom_components/oupes_mega_ble/`). Published to HACS from this repo. It talks to the station
directly over BLE — no vendor app, no cloud — using the frame formats reverse-engineered and
recorded in `C:\Users\Jacob\AI Projects\g6-power\` (moved out of `ha-ops` on 2026-12-05).

## Where things are

| Path | What it is |
|---|---|
| `custom_components/oupes_mega_ble/` | the integration: `__init__.py`, coordinators, platforms, `claim_seq.py`, diagnostics |
| `tests/` | 66 files, **489 tests collected** (2026-12-05) |
| `tools/` | helpers used during field work and release |
| `scripts/preflight.py` | pre-push checks |
| `docs/` | long-form protocol and field notes; `RELEASING.md` is the only release procedure |
| `CHANGELOG.md` | unreleased lines under `## master`; the bump PR turns them into `## X.Y.Z - YYYY-MM-DD`, which the release workflow lifts verbatim |

Read first, depending on the job:

- protocol / frame questions: `docs/GUARDIAN-WP-BLE.md`, then `docs/FIELD-TEST-ORIGINAL-GUARDIAN.md`
- Bluetooth reclaim / proxy problems: `docs/HA-CORE-BLUETOOTH-RECLAIM-ISSUE.md`
- anything about cutting a release: `docs/RELEASING.md` (this file does not repeat it)
- what changed and when: `CHANGELOG.md`, newest section first

## Commands

```
py -m pytest tests/ -q          # full suite; 489 tests, expect all green
py -m pytest tests/test_<name>.py -q
py scripts/preflight.py         # pre-push checks
```

## Identity rules — the ones that break users' installs

These came out of the 2026-12-04 rollback incident and are now guarded by tests. Do not undo them.

- `unique_id` is derived from the **device address + description key**, never `entry.entry_id`.
  Entry-id-based unique_ids meant "remove and re-add" produced 69 duplicate entities.
- The **entity id prefix comes from the device name**; the suffix from the entity name.
  Renaming either renames entity ids and breaks automations. `CURRENT_TO_LEGACY_OBJECT_ID` plus
  `_async_restore_legacy_object_ids()` exist so a re-add lands on the ids users already reference.
- Never tell a user to delete and re-add: use the in-place reconfigure path
  (`async_step_reconfigure`).
- Two CI guards exist for the release pipeline: the manifest version must have a CHANGELOG section,
  and code changed since the newest tag must have a line under `## master` (or a bumped version).
  Releases go through the bump PR (Actions → Create bump version PR); `release.yml` makes the tag
  when it's merged - never push tags by hand.

## Release protocol (owner's rule for this machine)

Before **any** tag, push or release: show the commits, the full CHANGELOG entry and the exact tag
command, and wait for a GO that names the tag. Ordinary commits to `main` still need a go, but
are not releases. `docs/RELEASING.md` has the mechanical checklist; the GO is separate.

**Doc-only commits between releases are deliberately left local.** They ride along with the next
release push; do not push them on their own, even if a task says "sync" or "tidy up". Current
example: `8b7ec1d` (this file) and `754af35` (`docs/RELEASING.md`), both held from 2026-12-05 on the
owner's instruction. They live only in this `.git` — the LAN backup skips `.git`, so an unpushed
commit is as fragile as the disk.

## Gotchas found the hard way

- Windows: the CLI is spawned through `cmd.exe` because Node refuses to spawn `.cmd` directly
  (relevant to `pi-bridge`, noted here because it cost a debugging session).
- Only one BLE client per station: HA holding the link makes the vendor app blind, and the app
  holding it makes HA fail with `org.bluez.Error.InProgress`.
- Do not re-add a station in the vendor app while HA owns it — the app writes its own key and HA is
  then refused (`03 80 01 01 01`), which raises the repair issue.
- **A Mega 1 reply is two packets, and byte 2 is the TLV tag, not a Cmd2 echo.** Treating it as an
  echo shifts every entry one byte and hands attr 3 the next entry's attribute number: Battery
  Charge read 32 %/21 %/30 % for a whole capture while the station sent 50-54 % (issue #18). Frame
  layout, the lone trailing tag, the ext-battery lead-in and the compact-reply fallback are all in
  `docs/GUARDIAN-WP-BLE.md` §14 — read it before touching `parse_packet_sequence`.
- Before believing a decoded value is wrong, compare with `lan_session.dpid3` in the diagnostics:
  the same field over the station's own network API. Two channels disagreeing means a decoder bug;
  two channels agreeing means the station really is saying that.

## Scope warning

Everything measured (claim sequence, the 187-byte AUTH, task bitmasks, cloud field map) is from one
**Guardian 6000 V2** (`WP`, `95haDY`, fw 1.2.0). The Mega/TT and the UPS families differ in the
vendor app's own code paths. Gate anything automatic on the product series, as
`product_series` / `unsupported_on_series` already do.

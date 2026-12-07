# Moving between repositories, or re-adding a station

This exists because a repository switch done the obvious way — uninstall, then install from the new
place — silently costs you the configuration entry and, on the next start, the entities that belonged
to it. Entity IDs change, and automations, dashboards and statistics that referred to them stop
working. Measured on 2026-12-07 while moving a Guardian entry from a fork to this repository.

None of this is specific to OUPES stations: it applies to any custom integration whose update source
changes.

## Switching update source without losing anything

Change where updates come from; do not uninstall the integration.

1. **Marketplace → Custom repositories**: remove the *old repository entry*. This only removes the
   update source — the installed integration is untouched.
2. **Add the new repository** (`acalcutt/oupes-mega-ble-hass`, category Integration).
3. **Update** from it, then restart Home Assistant.

If the new repository refuses to install with "the `<domain>` directory belongs to
`<other repo>`", the old repository entry is still registered. Remove it (step 1) and try again.

## If Marketplace will not let you remove the old repository

Marketplace greys out the trash icon on a repository entry while the installed integration came from
it, and says "uninstall first". Uninstalling is the step that costs the config entry and the entity
IDs, so for a repository that has been archived — it will never offer an update again — the better
answer is to leave that entry where it is and update the files by hand:

1. Download the release zip from the new repository and open it; inside is
   `custom_components/oupes_mega_ble/`.
2. In Home Assistant, open `config/custom_components/` (File editor, Samba or the SSH add-on).
3. **Rename** the existing `oupes_mega_ble` folder to `oupes_mega_ble.old` — a safety copy, not a
   deletion.
4. Copy the new `oupes_mega_ble` folder into place.
5. Restart Home Assistant.
6. Once the station is reporting again, delete `oupes_mega_ble.old`.

Nothing re-pairs and no entity ID changes: the config entry, entities and IDs live in `.storage`,
independently of those files. The stale repository entry can stay forever — it points at an archived
repository, so it never offers an update.

Two harmless oddities while you are on this path: Marketplace will keep showing the version it
recorded when the integration was installed from the old repository, and its update button will do
nothing useful. Updates are manual until you migrate properly (above), which is the only path where
the old repository entry has to be removed.

## If you already uninstalled

Marketplace's uninstall deletes `custom_components/<domain>/` **and Home Assistant's config entry
for that integration**. On the following start, the entities that belonged only to that entry are
purged from the entity registry. Re-adding the station then creates new entities — usually under new
IDs.

Recovery is possible only from backups made before the uninstall:

- `.storage/core.config_entries`
- `.storage/core.entity_registry`
- `.storage/core.device_registry`

With Home Assistant stopped, restore those three files, start again, and the entities return with
their original IDs. If the config entry itself cannot be restored, a *new* entry reattaches existing
registry entries by `unique_id` — but only if the registry was restored first.

Take a copy of those three files before any uninstall you are not certain about. They are small, and
they are the only copy of your entity IDs.

## Re-adding a station by hand

Re-adding does not require the vendor app if you still have either:

- the five-digit **pairing code** from when the station was added (the key is `md5(code)[:10]`), or
- the account identity the station is bound to (**user ID**, and the key derived from it).

The key method that needs neither is "Create a new device key", but that requires a factory reset of
the station's IoT settings — and a reset station accepts nothing the vendor app did not write, so the
app is needed afterwards.

Never remove the station from the Cleanergy app and never factory-reset it while troubleshooting:
both make the station forget the pairing it was given.

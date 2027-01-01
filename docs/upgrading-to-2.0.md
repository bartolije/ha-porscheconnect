# Upgrading to 2.0

Version 2.0 moves My Porsche Connect from the
`porscheconnect` domain and folder, shared with the
[original integration](https://github.com/CJNE/ha-porscheconnect), to its own:
`myporscheconnect`. The two can then be installed side by side.

Your car, entities and history stay. Depending on your car, 2.0 also adds
interrupt communication, the AC charging current limit, recall campaigns and the
next service appointment.

## How to update

**Make a backup first** (*Settings → System → Backups*). It is the only way
back: once 2.0 has taken your entry over, installing 1.x again does not bring
the old entry back.

1. Update to 1.4.0 with HACS or the Home Assistant Marketplace, and restart Home
   Assistant. 1.4.0 installs 2.0 next to itself.
2. Restart again when *Settings → Repairs* asks for it. Your car moves to 2.0.
3. Restart once more. When 2.0.0 is available, download **My Porsche Connect**
   again to receive later updates. If 1.4.0 is still offered, don't download it.

Do not delete the entry in *Devices & services*.

You keep the same entity IDs, their history and statistics, the same device
(automations and dashboards keep working), the names you gave and the entities
you disabled, without signing in again.

If you copied the folder by hand, replace `custom_components/porscheconnect`
with the one from 1.4.0, then follow the same steps.

## What happens at the restarts

1. 1.4.0 unpacks 2.0 into a new folder, `custom_components/myporscheconnect`.
   Until the next restart, your current version keeps running.
2. At the next start-up, 1.4.0 sees 2.0 and hands its entry over instead of
   signing in.
3. 2.0 creates its own entry with your stored sign-in, then moves every entity
   and the device to it.
4. It removes the old entry, then the old folder. It only does so when that
   folder is this integration's: the original integration is never touched.

## What changes for you

- **Actions:** `porscheconnect.climatisation_start` and
  `porscheconnect.climatisation_stop` keep working for an entry that was moved.
  Use `myporscheconnect.climatisation_start` and
  `myporscheconnect.climatisation_stop` in new automations.
- **Debug logs:** the logger names become `custom_components.myporscheconnect`
  and `pymyporscheconnect`.
- **Library:** 2.0 uses `pymyporscheconnect` (it was
  `pyporscheconnectapi-bartolije`). Home Assistant installs it by itself.

## Check that it worked

- *Settings → Devices & services*: one **My Porsche Connect** entry, no
  **Porsche Connect** entry left (unless you also run the original
  integration).
- Your car's entities have the IDs they had, with no `_2` at the end.
- *History*: the graphs go on from before the update.

If something looks wrong, open an
[issue](https://github.com/bartolije/ha-porscheconnect/issues) with the
diagnostics (device page → ⋮ → *Download diagnostics*).

## Questions

**HACS says "No manifest.json file found".** HACS still looks for the old folder.
Restart Home Assistant, then update again.

**Can I keep the original integration?** Yes. From 2.0 they have their own
folders and domains, and their own libraries.

**I switch from the original integration, not from 1.x.** Nothing is moved by
itself from the original integration yet
([#59](https://github.com/bartolije/ha-porscheconnect/issues/59)). Delete its
entry first, then add **My Porsche Connect**: the new entities take the names
it freed, and their history with them.

**I skipped 1.3.** Update straight to 1.4.0: it does the same hand-over.

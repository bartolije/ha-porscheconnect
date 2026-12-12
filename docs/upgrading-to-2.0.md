# Upgrading to 2.0

Version 2.0 (planned late January 2027) moves My Porsche Connect from the
`porscheconnect` domain and folder, shared with the
[original integration](https://github.com/CJNE/ha-porscheconnect), to its own:
`myporscheconnect`. The two can then be installed side by side.

2.0 brings no new feature: only this move. Your car, entities and history stay.

## Before 2.0: update to 1.3

1.3 is the version that hands your setup over to 2.0. Update to it now, the
usual way, and restart Home Assistant. Nothing visible changes.

## How the update goes

| You installed with | What to do | What you keep |
| --- | --- | --- |
| HACS, on 1.3 | Download 2.0, restart. Done. | Everything |
| HACS, on an older 1.x | Download 2.0, restart: the old version keeps running. Then add **My Porsche Connect** (*Settings → Devices & services → Add integration*) and sign in. | Everything |
| A copy of the folder | Copy the new `custom_components/myporscheconnect` folder next to the old one, restart. | Everything |
| Home Assistant Marketplace | It refuses an update that changes the domain. Delete the integration's entry, uninstall it, install it again, restart, then add **My Porsche Connect** and sign in. | Entity names and history. Automations that target the device must point at it again. |

*Everything* means: the same entity IDs, their history and statistics, the same
device (automations and dashboards keep working), the names you gave and the
entities you disabled, without signing in again.

**Make a backup first** (*Settings → System → Backups*). It is the only way
back: once 2.0 has taken your entry over, installing 1.x again does not bring
the old entry back.

## What happens at the restart

1. HACS installed 2.0 in a new folder, `custom_components/myporscheconnect`, and
   left the old `custom_components/porscheconnect` folder in place.
2. At start-up, 1.3 sees 2.0 and hands its entry over instead of signing in.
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

**Can I keep the original integration?** Yes. From 2.0 they have their own
folders and domains, and their own libraries.

**I switch from the original integration, not from 1.x.** Nothing is moved by
itself from the original integration yet
([#59](https://github.com/bartolije/ha-porscheconnect/issues/59)). Delete its
entry first, then add **My Porsche Connect**: the new entities take the names
it freed, and their history with them.

**I skipped 1.3.** See the table: after the update, add the integration and sign
in; the old entry moves over the same way.

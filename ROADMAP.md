# Roadmap

What is done, what comes next, and when. Each version has a
[milestone](https://github.com/bartolije/ha-porscheconnect/milestones) that
lists its issues and pull requests.

## 1.3.0: released 12 December 2026

The current version. **Update to it before 2.0**: it prepares the move.

- [x] New sensors: charging power, type and mode, actual tire pressures, theft
  and anti-theft modes, outdoor temperature, oil level, software update status.
- [x] Climatisation keeps the seats selected in the car.
- [x] Hands the entry over to 2.0 once 2.0 is installed (#50).

## 2.0.0: own domain, planned late January 2027

2.0 moves from the `porscheconnect` domain, shared with the
[original integration](https://github.com/CJNE/ha-porscheconnect), to its own:
`myporscheconnect`. The two can then be installed side by side, and this one can
be listed in the default HACS store. 2.0 only does this move, with no new
feature, so that any problem after the update has an obvious cause.

How the update goes:

- **From 1.3 with HACS:** update and restart. Your entry, entities, devices and
  their history move over by themselves, without signing in again.
- **From an older version:** after the update and the restart, add
  **My Porsche Connect** and sign in; the old entry moves over the same way.
- **Manual installation:** copy the new folder next to the old one and restart.
- **Home Assistant Marketplace:** it refuses an update that changes the domain:
  delete the entry, uninstall, install again and add the integration. Entity
  names and history stay.
- Automations calling `porscheconnect.climatisation_start` or
  `porscheconnect.climatisation_stop` keep working; new ones should use
  `myporscheconnect.`.

Progress:

- [x] Integration moved to the new domain, with the take-over of the old entry
  (#51).
- [x] Library published under its own name, `pymyporscheconnect`, so it installs
  next to the original library
  ([library #41](https://github.com/bartolije/pyporscheconnectapi/pull/41)).
- [x] End-to-end test: entity IDs, history, devices and names kept, from 1.3.0
  and from an older version.
- [x] Repository detached from the original project's fork network.
- [ ] Most installations on 1.3 (Home Assistant analytics; target 80 %), checked
  on 4 January 2027.
- [ ] 2.0.0b1 pre-release for testers, mid-January.
- [ ] Library 2.0.0 released.
- [ ] 2.0.0 released, by 25 January 2027.
- [ ] Request to be listed in the default HACS store.

## 2.1.0: departures and direct charging

The first steps towards charging on solar surplus (#47).

- [ ] Departures shown in Home Assistant, read-only (#52).
- [ ] Direct charging available only when the car accepts it (#53).

## 2.2.0: control from Home Assistant

- [ ] Departures changed from Home Assistant, tested on a real car first (#54).
- [ ] Climate zones as preferences set in Home Assistant (#55).

## Later

- Remove the old `porscheconnect.` action names (3.0, once nobody runs 1.x).

Ideas and requests are welcome in the
[issue tracker](https://github.com/bartolije/ha-porscheconnect/issues).

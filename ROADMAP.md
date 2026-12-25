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
be listed in the default HACS store. 2.0 also brings what My Porsche 22.26.51
shows and the integration did not: interrupt communication, the AC charging
current limit, recall campaigns and the next service appointment.

How to update, for each way of installing: [Upgrading to 2.0](docs/upgrading-to-2.0.md).

- [x] Integration moved to the new domain, with the take-over of the old entry
  (#51).
- [x] Library 2.0.0 released under its own name, `pymyporscheconnect`, so it
  installs next to the original library.
- [x] Library 2.1.0 released: user agent of My Porsche 22.26.51, hibernation
  mode, AC charging current limit, after-sales.
- [ ] Interrupt communication, the hibernation mode of My Porsche 22.26.51
  (#68): a switch, tested on a real car before release.
- [ ] AC charging current limit (#69), to one of the values the car accepts.
- [ ] Recall campaigns and next service appointment (#70), from Porsche's
  after-sales service.
- [x] End-to-end test: entity IDs, history, devices and names kept, from 1.3.0
  and from an older version.
- [x] Reliability: unknown rather than closed or OK without data, entities
  added when the car reports them, one failing car keeps the others, renewed
  sign-in kept after a failure, longer waits when Porsche limits requests,
  fewer requests (the list of cars every 6 hours).
- [x] Repositories detached from the original project's fork network.
- [ ] Most installations on 1.3 (Home Assistant analytics; target 80 %), checked
  on 4 January 2027.
- [x] 2.0.0rc1 and rc2 pre-releases for testers, December.
- [x] Library 2.1.1 and 2.0.0rc3: reliability and security audit fixes, 25 December.
- [x] Tested on a real installation, updated from 1.3.0 and followed by the
  Marketplace.
- [ ] 2.0.0 released, by 25 January 2027.
- [ ] Documentation split into pages: entities, actions and examples,
  troubleshooting, how it works (released with 2.0).
- [ ] Request to be listed in the default HACS store, February.

## 2.1.0: departures, direct charging and climate zones, target March 2027

From charging on solar surplus (#47) to control from Home Assistant, in this
order. Changing anything on the car is tested on a real car first.

- [ ] Departures shown in Home Assistant, read-only (#52): next enabled
  departure, then each departure with its charging option, window, repeat,
  climatisation and location.
- [ ] Direct charging available only when the car accepts it (#53), with the
  reason charging is paused, and a second refresh 2 to 3 minutes after start:
  the car can take over 2 minutes to really start charging.
- [ ] Departures changed from Home Assistant (#54).
- [ ] Climate zones as preferences set in Home Assistant (#55).
- [ ] Climatisation temperature range from the car's capabilities (#60), and
  no second start when the temperature changes during climatisation: the car
  ignores it, as in the My Porsche app.
- [ ] Outdoor temperature: last valid value and its time as attributes while
  the car reports none (#47).

## Ideas, not planned yet

Each has its issue: follow it to know when it moves.

- Car picture as its marker on the map (#58): a first version works.
- Take over an entry of the original integration (#59).
- Rear top view picture refused by Porsche (#61): removed if still refused;
  being checked on a Panamera.
- Cayenne: contract end, pressure differences and fuel reserve empty (#62):
  waiting for diagnostics. The contract end is missing on a Panamera too.
- Seat ventilation (#63): waiting for warm-weather tests and data.
- Create and delete departures (#64): after #54 is tested.

## 3.0: mid-2027 at the earliest

- Remove the old `porscheconnect.` action names and the take-over of 1.x
  entries, once nobody runs 1.x.

Ideas and requests are welcome in the
[issue tracker](https://github.com/bartolije/ha-porscheconnect/issues).

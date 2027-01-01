# My Porsche Connect for Home Assistant

[![GitHub Release][releases-shield]][releases]
[![CI][ci-shield]][ci]
[![Home Assistant][ha-shield]][hacs-repo]
[![License][license-shield]](LICENSE)

**Your Porsche, at home in Home Assistant.**

[Porsche Connect](https://connect-store.porsche.com/) is the online service of
Porsche cars: it is what the My Porsche app uses to show and control your car.
This integration brings the same car into Home Assistant.

See your car on your dashboard, next to your lights and your heating. Know at a
glance whether it is locked, how far it can go and where it is parked. Warm the
cabin before you leave, get a message when a door was left open, and let your
home react when the car comes back.

Sign in with your My Porsche account and your car appears. Nothing to wire,
nothing to configure by hand. Available in eight languages.

[![Open this repository in HACS][hacs-repo-badge]][hacs-repo]

> **Coming from 1.x?** Since 2.0 the integration has its own domain,
> `myporscheconnect`, and sits next to the original one. Update to 1.4.0 first:
> it moves your entities and history over. See
> [Upgrading to 2.0](docs/upgrading-to-2.0.md).

## What you can do

- **Check on your car without opening the app.** Range, fuel or battery level,
  mileage, tire pressures, next service: all on your dashboard.
- **Never wonder if you locked it.** See the lock, every door, window and lid,
  and lock or unlock from Home Assistant.
- **Leave in a warm car.** On electric and plug-in hybrid models, start the
  climatisation from an automation: every cold weekday morning, or when your
  alarm goes off.
- **Be told, not surprised.** A notification when a door stays open, when
  charging is finished, or when a service is due.
- **Let the house follow the car.** Open the garage and switch on the lights
  when it arrives home.
- **Charge your way.** Set the charge target, start direct charging, follow the
  charging power and the time it ends.

## Built to be trusted with your car

- **Careful with your car.** A lock, unlock or climatisation command is sent
  once. If Porsche answers slowly, nothing is replayed behind your back.
- **Careful with your data.** Your password, your PIN and the position of your
  car never appear in logs or in the diagnostics you may share.
- **It keeps working.** Porsche changes its login without notice. Automatic
  checks run every day to catch it before you do, and when Porsche wants a
  captcha or a new password, Home Assistant simply asks you.
- **Built to Home Assistant's highest standards.** The integration follows the
  official [quality scale](https://contributors.home-assistant.io/core/quality-scale/)
  rule by rule ([how each rule is met](custom_components/myporscheconnect/quality_scale.yaml)),
  with more than 150 automated tests, and it is checked on a real car. Home Assistant does
  not review custom integrations: this is the maintainer's own assessment, open
  for anyone to check.

## Supported cars

Any Porsche with an active **Porsche Connect** subscription, paired with your
My Porsche account. In practice, cars from model year 2021 on.

| Model              | Type                     | Status, doors, lock, position | Charging and climatisation |
| ------------------ | ------------------------ | ----------------------------- | -------------------------- |
| Taycan             | Electric                 | Yes                           | Yes                        |
| Macan Electric     | Electric                 | Yes                           | Yes                        |
| Cayenne (E3)       | Plug-in hybrid or petrol | Yes                           | Plug-in hybrid only        |
| Panamera (G2 PA)   | Plug-in hybrid or petrol | Yes                           | Plug-in hybrid only        |
| 911 (992)          | Petrol                   | Yes                           | No                         |
| 718 Boxster/Cayman | Petrol                   | Yes                           | No                         |

Not sure about your car? Select it on <https://connect-store.porsche.com/> and
check that the *Porsche Connect* package is offered.

The older *Porsche Car Connect* service is a different system and is not
supported.

## Installation

### Before you start

- Home Assistant 2026.11 or newer, with [HACS](https://hacs.xyz).
- An active **Porsche Connect** subscription for the car.
- The car paired with your My Porsche account, in its PCM, with the pairing code
  the My Porsche app shows.
- A My Porsche account **without two-factor authentication**: it cannot sign in
  from Home Assistant.

### Steps

1. Click the **Open in HACS** button above, or in HACS open **⋮ → Custom
   repositories** and add `https://github.com/bartolije/ha-porscheconnect` as an
   **Integration**.
2. Search for **My Porsche Connect**, click **Download**, then restart Home
   Assistant.
3. Go to **Settings → Devices & services → Add integration**, search
   **My Porsche Connect** and sign in.

The **Porsche Connect** entry of the default HACS store is the original
integration. Since 2.0 the two have their own folders and can be installed side
by side. To switch from it, delete its entry first: the new entities then take
the names it frees, and their history with them.

### Upgrading from 1.x

2.0 moved from the `porscheconnect` folder and domain to `myporscheconnect`. With
HACS, update and restart: your entities, devices and history move over by
themselves. Other cases (older 1.x, folder copy, Marketplace):
[Upgrading to 2.0](docs/upgrading-to-2.0.md).

## Configuration

Everything is set up in the Home Assistant UI.

| Field    | Required      | Notes                                                             |
| -------- | ------------- | ----------------------------------------------------------------- |
| Email    | Yes           | The email of your My Porsche account.                             |
| Password | Yes           | The password of your My Porsche account.                          |
| Captcha code | When prompted | Porsche sometimes shows a picture to copy when you first sign in. |

**Unlocking** needs the 4-digit security PIN you chose in the Porsche app. Enter
it once as the *default code* in the options of the lock entity. Locking does
not need it. With a default code, every user and automation of your Home
Assistant can unlock the car without typing it.

**Changed your password?** Open **Settings → Devices & services → My Porsche
Connect → ⋮ → Reconfigure** and enter the new one. If Porsche ends your session,
Home Assistant asks for your password again by itself. The account of an entry
never changes: to use another account, add it as a new entry.

There are no other settings.

## Documentation

- [Entities](docs/entities.md): everything you get, by platform and by car.
- [Actions and examples](docs/actions-and-examples.md): climatisation actions,
  dashboard card and automations to copy.
- [How it works](docs/how-it-works.md): how and when your car's data is
  updated.
- [Troubleshooting](docs/troubleshooting.md): sign-in, captcha, diagnostics,
  debug logs, known limitations, reporting a problem.
- [Upgrading to 2.0](docs/upgrading-to-2.0.md) and the [roadmap](ROADMAP.md).

## Removal

1. Go to **Settings → Devices & services → My Porsche Connect**.
2. Click **⋮** on the entry, choose **Delete** and confirm. The device and its
   entities disappear. Nothing else is left: the integration stores nothing at
   Porsche, and your My Porsche account is untouched.
3. To uninstall completely: in HACS, open **My Porsche Connect → ⋮ → Remove**,
   then restart Home Assistant.

## Credits and contributing

This integration started as a fork of [CJNE/ha-porscheconnect](https://github.com/CJNE/ha-porscheconnect)
by [Johan Isacsson](https://github.com/CJNE) and its contributors, maintained by
[bartolije](https://github.com/bartolije), with its own version of the library,
[pymyporscheconnect](https://github.com/bartolije/pyporscheconnectapi).
Fixes that also apply to the original project are sent back to it.

What comes next is in the [roadmap](ROADMAP.md). Bug reports and ideas are
welcome in the [issue tracker](https://github.com/bartolije/ha-porscheconnect/issues). To
contribute code, read [CONTRIBUTING.md](CONTRIBUTING.md).

This project is not affiliated with Porsche.

---

[ci]: https://github.com/bartolije/ha-porscheconnect/actions/workflows/tests.yaml
[ci-shield]: https://img.shields.io/github/actions/workflow/status/bartolije/ha-porscheconnect/tests.yaml?branch=main&label=CI&style=for-the-badge
[ha-shield]: https://img.shields.io/badge/Home%20Assistant-2026.11%2B-41BDF5.svg?style=for-the-badge
[hacs-repo]: https://my.home-assistant.io/redirect/hacs_repository/?owner=bartolije&repository=ha-porscheconnect&category=integration
[hacs-repo-badge]: https://my.home-assistant.io/badges/hacs_repository.svg
[license-shield]: https://img.shields.io/github/license/bartolije/ha-porscheconnect.svg?style=for-the-badge
[releases-shield]: https://img.shields.io/github/release/bartolije/ha-porscheconnect.svg?style=for-the-badge
[releases]: https://github.com/bartolije/ha-porscheconnect/releases

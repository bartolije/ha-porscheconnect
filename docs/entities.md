# Entities

[← Back to the README](../README.md)

Every entity My Porsche Connect creates, by platform. Which ones you get depends on your car.


## What you get

Your car appears as one device. Home Assistant only creates what your car
actually reports, so a petrol car has no charging entities.

| For                | Entities                                                                                         |
| ------------------ | ------------------------------------------------------------------------------------------------ |
| Range and energy   | Range, fuel level, battery level, electric range, mileage                                        |
| Charging           | Status, power, maximum power, type, mode, end time, charge target, direct charging               |
| Doors and security | Lock, each door, window and lid, sunroof, convertible top, parking brake and lights              |
| Comfort            | Climatisation with a target temperature, outdoor temperature                                     |
| Position           | The car on your map (not created while privacy mode is on in the car)                            |
| Tires and service  | Tire pressure status, pressure and deviation per tire, service, oil change, dashboard alerts     |
| Trips              | Distance, driving time, trips and consumption of the month                                       |
| Pictures           | Five views of your own car, in its colour                                                        |
| Buttons            | Flash the indicators, honk and flash, ask the car for fresh data                                 |

Some entities are disabled by default to keep the device page readable. Enable
them from the device page if you want them.

<details>
<summary>Every entity, what it shows and on which cars</summary>

**Sensors**

| Entity | What it shows | Available on |
| ------ | ------------- | ------------ |
| Mileage | Total distance driven | Every car |
| Remaining range | Range left on fuel | Petrol and plug-in hybrid |
| Fuel level | Fuel left, in percent | Petrol and plug-in hybrid |
| Fuel reserve ² | Reserve level reported by the car, in percent | Cars that report it |
| State of charge | Battery level, in percent | Electric and plug-in hybrid |
| Remaining range electric | Range left on the battery | Electric and plug-in hybrid |
| Charging status | Charging, completed, not plugged, error… | Electric and plug-in hybrid |
| Charging power | Power the car charges with, in kW (0 once it reports it isn't charging) | Electric and plug-in hybrid |
| Maximum charging power ³ | Highest power available for the current charge, in kW | Electric and plug-in hybrid |
| Charging type ³ | AC, DC or wireless | Electric and plug-in hybrid |
| Charging mode ³ | Direct charging, timer, departure or charging profile | Electric and plug-in hybrid |
| Charging rate ² | Range gained per hour of charging (unknown on cars that don't report it) | Electric and plug-in hybrid |
| Charging ends | Time the charge is expected to end | Electric and plug-in hybrid |
| Charging target | Battery level the charge stops at | Cars with a charging target setting |
| Energy charged in the last session ¹ | Energy of the last charge, in kWh | Cars that report it |
| Battery energy status ¹ | Normal, warning or critical | Cars that report it |
| Battery temperature ¹ | Temperature of the battery | Cars that report it |
| Outdoor temperature ³ | Temperature outside the car (unknown when the car sends an impossible value) | Cars that report it |
| Oil level ³ | Engine oil level, in percent | Cars that report it |
| Distance to service, Time to service | When the next service is due | Cars that report it |
| Distance and time to oil service ² | When the next oil change is due | Cars that report it |
| Distance and time to intermediate service ² | When the intermediate service is due | Cars that report it |
| Tire pressure deviation (per tire) ² | Difference to the recommended pressure, in bar | Cars with tire pressure monitoring |
| Tire pressure (per tire) ³ | Pressure of each tire, in bar | Cars that report it |
| Monthly report distance, driving time, trips ¹ | Totals of the current month | Cars that report it |
| Monthly report fuel and electric consumption ¹ | Average consumption of the month | Cars that report it |
| Porsche Connect contract end | Date the subscription ends | Cars that report it |
| Anti-theft mode | Service, transport or disarmed mode of the Vehicle Tracking System, with its end time | Cars with the Vehicle Tracking System |
| Last update from the car | When the car last sent its data | Cars that report it |
| Software update status ³ | State of the over-the-air update, as the car reports it | Cars that report it |
| Recall campaigns ¹ | Number of open recall campaigns; each campaign (description, remedy, safety risk, publication date) is an attribute | Every car, when Home Assistant has a country set |
| Next service appointment ¹ | Start of the next appointment booked with a Porsche Centre, the centre as an attribute | Every car, when Home Assistant has a country set |

A sensor read from one measurement has a `last_modified` attribute: when the
car measured the value. Without mobile reception the car sends nothing, and
Porsche keeps serving the last values it received. The charging status also
gives why a charge pauses or fails (`pause_reason`, `error_reason`).

Recall campaigns and service appointments come from Porsche's after-sales
service, in the country and language of Home Assistant (Settings > System >
General), and are read every 6 hours.

**Binary sensors**

| Entity | What it shows | Available on |
| ------ | ------------- | ------------ |
| Doors and lids | On when any door, window or lid is open | Every car |
| Door, Window (each one), Frunk, Trunk | Open or closed | Cars that report that part |
| Sunroof, Rear sunroof, Convertible top | Open or closed | Cars that have one |
| Charge flap (left, right) | Open or closed | Cars that have one |
| Active spoiler ², Service flap ² | Open or closed | Cars that have one |
| Parking brake | On when the parking brake is set | Cars that report it |
| Parking light | On when the parking light is on | Cars that report it |
| Tire pressure status | A problem with the pressure of a tire | Cars with tire pressure monitoring |
| Instrument cluster alerts ¹ | A warning on the dashboard (oil level, tire pressure) | Cars that report it |
| Privacy mode | On when the driver enabled privacy in the car | Every car |
| Theft mode | On when the car is reported stolen and followed by the security center, whose phone number is an attribute | Cars with the Vehicle Tracking System |
| Remote access ² | Whether remote commands are allowed | Cars that report it |

**Controls**

| Entity | What it does | Available on |
| ------ | ------------ | ------------ |
| Door lock (`lock`) | Locks and unlocks the car; unlocking needs your PIN | Every car |
| The car itself (`climate`) | Starts and stops the climatisation, with a target temperature; the seats selected in the car and the reason of a climatisation error (`low_hv_battery`…) are attributes | Electric and plug-in hybrid with remote services |
| Remote climatisation ² (`switch`) | Same command as the climate entity, without a temperature | Electric and plug-in hybrid with remote services |
| Direct charging (`switch`) | Charges now, ignoring the timers | Cars with direct charging |
| Target state of charge (`number`) | Sets the level the charge stops at, 25 to 100 % | Cars with a charging target setting and remote services |
| AC charging current limit ¹ (`number`) | Limits the AC charging current, in amperes, to one of the values the car accepts | Cars that report the limit, with remote services |
| Interrupt communication ¹ (`switch`) | "Interrupt communication" of the My Porsche app, for a car left unused for a long time: while on, the car sends no new data | Cars that report it, with remote services |
| Flash indicators (`button`) | Flashes the indicators | Cars with remote services |
| Honk and flash indicators (`button`) | Sounds the horn and flashes | Cars with remote services |
| Get current vehicle information (`button`) | Asks the car for fresh data | Cars with remote services |

**Position and pictures**

| Entity | What it shows | Available on |
| ------ | ------------- | ------------ |
| The car itself (`device_tracker`) | The car on the map, with its heading | Every car, unless privacy mode is on |
| View from the side | A picture of your car | Every car |
| View from the front, the rear, above, diagonally from above ² | Other pictures of your car | Every car |

¹ Built from the data of the My Porsche app and not yet seen on a car. If your
car shows one of them, please compare it with the app and open an issue with the
diagnostics attached (device page → ⋮ → Download diagnostics).

² Disabled by default. Enable it from the device page.

³ Built from the data an owner shared and not yet tested in Home Assistant. If
your car shows one of them, please compare it with the app and open an issue
with the diagnostics attached.

</details>

# How it works

[← Back to the README](../README.md)

How and when the data of your car reaches Home Assistant.


## How data is updated

Home Assistant asks Porsche for the state of your car **every 32 minutes**.
Porsche limits how often it can be asked, so there is no setting to go faster.

- Need it now? Press **Get current vehicle information** on the device page: it
  asks the car itself for fresh data.
- After a command (lock, climatisation, charging), the entities are refreshed
  right away.
- A car added to your account appears at the next update. A car that left it is
  removed after two updates without it, about an hour.
- Pictures are fetched when the integration starts, then once a day until
  Porsche has some for your car.

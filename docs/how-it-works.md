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
- The list of cars of your account is read every 6 hours (at once after an
  error): a car added to it appears within 6 hours, and one that left it is
  removed within 12 hours. Reload the integration to do it now. An account that
  suddenly lists no car at all removes nothing.
- A car Porsche cannot read becomes unavailable; the other cars keep updating.
- When Porsche limits the requests, the next update waits: 6 hours for too many
  sign-ins.
- Pictures are fetched when the integration starts, then once a day until
  Porsche has some for your car.

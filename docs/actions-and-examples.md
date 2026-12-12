# Actions and examples

[← Back to the README](../README.md)

The actions you can call from automations and scripts, then ready-to-use examples.


## Actions

### `myporscheconnect.climatisation_start`

Starts the climatisation, with an optional temperature and seat heating.

| Name          | Required | Default | Notes                                           |
| ------------- | -------- | ------- | ----------------------------------------------- |
| `vehicle`     | yes      |         | The Porsche device.                             |
| `temperature` | no       | 20 °C   | 15 to 30 °C, in steps of 0.5.                   |
| `front_left`  | no       | car's   | Heat the front left seat, if the car has it.    |
| `front_right` | no       | car's   | Heat the front right seat, if the car has it.   |
| `rear_left`   | no       | car's   | Heat the rear left seat, if the car has it.     |
| `rear_right`  | no       | car's   | Heat the rear right seat, if the car has it.    |

```yaml
action: myporscheconnect.climatisation_start
data:
  vehicle: 1a2b3c4d5e6f7890abcdef1234567890   # device id of the Porsche
  temperature: 21
  front_left: true
```

A seat left out keeps the choice saved in the car, which the car also uses
when it climatises on its own (on unlocking, before a departure): the climate
entity and the switch send that choice too, so starting from Home Assistant
never clears it.

Asking for a seat the car does not have, or for a car without remote
climatisation, fails with a clear error instead of doing nothing.

### `myporscheconnect.climatisation_stop`

Stops the climatisation. Its only parameter is `vehicle`.

```yaml
action: myporscheconnect.climatisation_stop
data:
  vehicle: 1a2b3c4d5e6f7890abcdef1234567890
```

## Examples

A dashboard card and four automations: a warm cabin on cold mornings, a warning
when a door stays open, a charging log and a message when the car gets home. Replace `taycan` with the name of your car.

<details>
<summary>Show the examples</summary>

### Lovelace dashboard snippet

```yaml
type: entities
title: Taycan
entities:
  - entity: sensor.taycan_state_of_charge
  - entity: sensor.taycan_remaining_range_electric
  - entity: sensor.taycan_charging_status
  - entity: sensor.taycan_charging_power
  - entity: binary_sensor.taycan_doors_and_lids
  - entity: binary_sensor.taycan_tire_pressure_status
  - entity: lock.taycan_door_lock
  - entity: climate.taycan
  - entity: number.taycan_target_state_of_charge
  - entity: button.taycan_flash_indicators
```

### Pre-heat the cabin at 7 am on cold mornings

```yaml
alias: Porsche pre-heat on cold mornings
triggers:
  - trigger: time
    at: "07:00:00"
conditions:
  - condition: numeric_state
    entity_id: sensor.openweathermap_temperature
    below: 5
actions:
  - action: myporscheconnect.climatisation_start
    data:
      vehicle: 1a2b3c4d5e6f7890abcdef1234567890
      temperature: 22
      front_left: true
      front_right: true
mode: single
```

### Alert if doors are open more than five minutes after parking

```yaml
alias: Porsche door-open alert
triggers:
  - trigger: state
    entity_id: binary_sensor.taycan_doors_and_lids
    to: "on"
    for: "00:05:00"
actions:
  - action: notify.mobile_app_my_phone
    data:
      title: Porsche
      message: A door or lid has been open for five minutes.
mode: single
```

### Log charging sessions to a logbook

```yaml
alias: Log Porsche charging start
triggers:
  - trigger: state
    entity_id: sensor.taycan_charging_status
    to: charging
actions:
  - action: logbook.log
    data:
      name: Taycan
      message: "Charging started at {{ states('sensor.taycan_state_of_charge') }} %"
      entity_id: sensor.taycan_state_of_charge
mode: single
```

### Geofence: ping me when the car gets home

```yaml
alias: Porsche arrived home
triggers:
  - trigger: state
    entity_id: device_tracker.taycan
    to: home
actions:
  - action: notify.mobile_app_my_phone
    data:
      title: Porsche
      message: The Taycan just arrived home.
mode: single
```

</details>

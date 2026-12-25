"""Tests for the measurements read since My Porsche 21.26.44.

Payloads follow the app's data models; CONNECT_CONTRACT is a captured one.
"""

from __future__ import annotations

import pytest
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from types import SimpleNamespace
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.myporscheconnect.const import DOMAIN
from custom_components.myporscheconnect.sensor import _charging_rate, _outdoor_temperature


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _state(hass: HomeAssistant, platform: str, vin: str, key: str) -> str | None:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{vin}-{key}")
    return hass.states.get(entity_id).state if entity_id else None


async def test_new_entities_exist_only_when_the_car_reports_them(
    hass: HomeAssistant, mock_config_entry, mock_vehicle, mock_connection_cls, mock_account_cls
) -> None:
    """A car without the new measurements (NOT_SUPPORTED) gets no new entity."""
    await _setup(hass, mock_config_entry)

    for platform, key in [
        ("sensor", "connect_contract_end"),
        ("sensor", "monthly_distance"),
        ("sensor", "battery_energy_status"),
        ("sensor", "battery_temperature"),
        ("sensor", "charging_session_energy"),
        ("binary_sensor", "instrument_cluster_alerts"),
    ]:
        assert _state(hass, platform, mock_vehicle.vin, key) is None, key


async def test_new_sensor_values(
    hass: HomeAssistant, mock_config_entry, mock_vehicle, mock_connection_cls, mock_account_cls
) -> None:
    """Each new sensor reads its field; fuel-only report has no kWh sensor."""
    mock_vehicle.data |= {
        "CONNECT_CONTRACT": {"isEnabled": True, "until": "2030-06-03T12:32:04Z"},
        "TRIP_STATISTICS_MONTHLY_REPORT": {
            "isBeginningOfMonth": False,
            "distanceKm": 412.5,
            "previousDistanceKm": 380.0,
            "drivingTimeMinutes": 395,
            "previousDrivingTimeMinutes": 350,
            "tripsTaken": 23,
            "previousTripsTaken": 20,
            "avgLiterPerHundredKm": 11.2,
            "avgKwhPerHundredKm": None,
        },
        "BEM_LEVEL": {"status": "WARNING", "supportedStatuses": [], "actions": ["TAKE_TRIP"]},
        "BATTERY_CONDITION": {"batteryTemperatureK": 298.15},
        "CHARGING_SESSION": {"totalChargedEnergykWh": 42.7},
    }
    await _setup(hass, mock_config_entry)
    vin = mock_vehicle.vin

    assert _state(hass, "sensor", vin, "connect_contract_end") == "2030-06-03T12:32:04+00:00"
    assert float(_state(hass, "sensor", vin, "monthly_distance")) == 412.5
    assert float(_state(hass, "sensor", vin, "monthly_driving_time")) == 395
    assert _state(hass, "sensor", vin, "monthly_trips") == "23"
    assert float(_state(hass, "sensor", vin, "monthly_fuel_consumption")) == 11.2
    assert _state(hass, "sensor", vin, "monthly_electric_consumption") is None
    assert _state(hass, "sensor", vin, "battery_energy_status") == "warning"
    assert float(_state(hass, "sensor", vin, "battery_temperature")) == pytest.approx(25)
    assert float(_state(hass, "sensor", vin, "charging_session_energy")) == 42.7


async def test_battery_energy_status_ignores_unknown_values(
    hass: HomeAssistant, mock_config_entry, mock_vehicle, mock_connection_cls, mock_account_cls
) -> None:
    """A status the enum doesn't list yet shows as unknown instead of failing."""
    mock_vehicle.data["BEM_LEVEL"] = {"status": "SOMETHING_NEW"}
    await _setup(hass, mock_config_entry)

    assert _state(hass, "sensor", mock_vehicle.vin, "battery_energy_status") == STATE_UNKNOWN


@pytest.mark.parametrize(
    ("alerts", "expected"),
    [
        ({"infos": ["OIL_LEVEL_LOW"], "warnings": [], "criticals": []}, STATE_OFF),
        ({"infos": [], "warnings": ["TIRE_PRESSURE_WARNING"], "criticals": []}, STATE_ON),
        ({"infos": [], "warnings": [], "criticals": ["OIL_LEVEL_CRITICAL"]}, STATE_ON),
    ],
)
async def test_instrument_cluster_alerts(
    hass: HomeAssistant,
    mock_config_entry,
    mock_vehicle,
    mock_connection_cls,
    mock_account_cls,
    alerts: dict[str, list[str]],
    expected: str,
) -> None:
    """Warnings and criticals turn the problem sensor on; infos alone don't."""
    mock_vehicle.data["INSTRUMENT_CLUSTER_ALERTS"] = alerts
    await _setup(hass, mock_config_entry)

    entity_id = er.async_get(hass).async_get_entity_id(
        "binary_sensor", DOMAIN, f"{mock_vehicle.vin}-instrument_cluster_alerts"
    )
    state = hass.states.get(entity_id)
    assert state.state == expected
    assert state.attributes["warnings"] == [a.lower() for a in alerts["warnings"]]


# Payload reported by a Panamera G3 plug-in hybrid (MY2026) owner.
_PANAMERA_PHEV = {
    "CHARGING_RATE": {"chargingPowerkW": 1.29, "maxChargingPowerkW": 11.0, "chargingPower": 0},
    "CHARGING_SUMMARY": {"status": "CHARGING", "mode": "DIRECT", "type": "AC"},
    "TIRE_PRESSURE_FRONT_LEFT": {"actualPressureBar": 2.5, "differenceBar": 0},
    "TIRE_PRESSURE_FRONT_RIGHT": {"actualPressureBar": 2.5, "differenceBar": 0},
    "TIRE_PRESSURE_REAR_LEFT": {"actualPressureBar": 2.6, "differenceBar": 0},
    "TIRE_PRESSURE_REAR_RIGHT": {"actualPressureBar": 2.6, "differenceBar": 0},
    "OTA_UPDATE_DETAILS": {"updateState": "NOT_AVAILABLE"},
}
_ACTUAL_TIRES = [
    "actual_tire_pressure_front_left",
    "actual_tire_pressure_front_right",
    "actual_tire_pressure_rear_left",
    "actual_tire_pressure_rear_right",
]


async def test_charging_details_tire_pressure_and_update_status(
    hass: HomeAssistant, mock_config_entry, mock_vehicle, mock_connection_cls, mock_account_cls
) -> None:
    """Maximum power, type, mode, actual tire pressures and update status are read."""
    mock_vehicle.data |= _PANAMERA_PHEV
    await _setup(hass, mock_config_entry)
    vin = mock_vehicle.vin

    assert float(_state(hass, "sensor", vin, "charging_power")) == 1.29
    assert float(_state(hass, "sensor", vin, "max_charging_power")) == 11.0
    assert _state(hass, "sensor", vin, "charging_type") == "ac"
    assert _state(hass, "sensor", vin, "charging_mode") == "direct"
    assert [float(_state(hass, "sensor", vin, key)) for key in _ACTUAL_TIRES] == [2.5, 2.5, 2.6, 2.6]
    assert _state(hass, "sensor", vin, "software_update_status") == "not_available"


async def test_no_actual_pressure_or_update_status_when_the_car_lacks_them(
    hass: HomeAssistant, mock_config_entry, mock_vehicle, mock_connection_cls, mock_account_cls
) -> None:
    """A car sending only the tire deviation (like a 718 GT4 RS) gets no actual pressure entity."""
    mock_vehicle.data["TIRE_PRESSURE_FRONT_LEFT"] = {"differenceBar": 0.1}
    await _setup(hass, mock_config_entry)

    for key in [*_ACTUAL_TIRES, "software_update_status"]:
        assert _state(hass, "sensor", mock_vehicle.vin, key) is None, key


async def test_charging_type_and_mode_ignore_unknown_values(
    hass: HomeAssistant, mock_config_entry, mock_vehicle, mock_connection_cls, mock_account_cls
) -> None:
    """A type or mode the enum doesn't list shows as unknown instead of failing."""
    mock_vehicle.data["CHARGING_SUMMARY"] = {"mode": "TCP", "type": "UNKNOWN"}
    await _setup(hass, mock_config_entry)

    assert _state(hass, "sensor", mock_vehicle.vin, "charging_mode") == STATE_UNKNOWN
    assert _state(hass, "sensor", mock_vehicle.vin, "charging_type") == STATE_UNKNOWN


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"CHARGING_RATE": {"chargingPowerkW": 1.29}, "CHARGING_SUMMARY": {"status": "CHARGING"}}, "1.29"),
        # The Panamera G3 PHEV drops chargingPowerkW once the charge ends.
        ({"CHARGING_RATE": {"chargingPower": 0}, "CHARGING_SUMMARY": {"status": "CHARGING_COMPLETED"}}, "0.0"),
        ({"CHARGING_SUMMARY": {"status": "NOT_PLUGGED"}}, "0.0"),
        ({"CHARGING_SUMMARY": {"status": "CHARGING_PAUSED"}}, "0.0"),
        ({"CHARGING_SUMMARY": {"status": "SOMETHING_NEW"}}, STATE_UNKNOWN),
        ({"CHARGING_SUMMARY": {"status": "CHARGING"}}, STATE_UNKNOWN),
        ({"CHARGING_RATE": {"chargingPower": 0}}, STATE_UNKNOWN),
    ],
)
async def test_charging_power_is_zero_only_when_the_car_is_not_charging(
    hass: HomeAssistant,
    mock_config_entry,
    mock_vehicle,
    mock_connection_cls,
    mock_account_cls,
    data: dict,
    expected: str,
) -> None:
    """A missing power reads 0 kW for a non-charging status, unknown otherwise."""
    mock_vehicle.data |= data
    await _setup(hass, mock_config_entry)

    assert _state(hass, "sensor", mock_vehicle.vin, "charging_power") == expected


@pytest.mark.parametrize(
    ("data", "created"),
    [
        # Panamera G3 PHEV: CHARGING_SETTINGS and CHARGING_PROFILES NOT_SUPPORTED.
        ({}, False),
        ({"CHARGING_SETTINGS": {"targetSoc": 80}}, True),
        ({"CHARGING_PROFILES": {"list": []}}, True),
    ],
)
async def test_charging_target_only_when_the_car_has_one(
    hass: HomeAssistant,
    mock_config_entry,
    mock_vehicle,
    mock_connection_cls,
    mock_account_cls,
    data: dict,
    created: bool,
) -> None:
    """The target sensor and control exist only with charging settings or profiles."""
    mock_vehicle.data |= data
    await _setup(hass, mock_config_entry)
    registry = er.async_get(hass)

    for platform, key in [("sensor", "charging_target"), ("number", "target_soc")]:
        entity_id = registry.async_get_entity_id(platform, DOMAIN, f"{mock_vehicle.vin}-{key}")
        assert (entity_id is not None) is created, key


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"CHARGING_RATE": {"chargingRate": 2.5}}, 150),
        ({"CHARGING_RATE": {"chargingRatekmPerMin": 2.5}}, 150),
        # Panamera G3 PHEV: no chargingRate while charging, the library adds 0 km/h.
        (
            {
                "CHARGING_RATE": {"chargingRate-kph": 0, "chargingPowerkW": 1.32},
                "CHARGING_SUMMARY": {"status": "CHARGING"},
            },
            None,
        ),
        ({"CHARGING_RATE": {}, "CHARGING_SUMMARY": {"status": "CHARGING_PAUSED"}}, 0),
        (
            {
                "CHARGING_RATE": {"chargingPowerkW": 1.32},
                "CHARGING_SUMMARY": {"status": "CHARGING_SOC_NOT_REACHABLE"},
            },
            None,
        ),
    ],
)
def test_charging_rate_is_unknown_when_the_car_does_not_send_it(
    data: dict, expected: float | None
) -> None:
    """km/h comes from chargingRate only, not from the library's default 0."""
    assert _charging_rate(SimpleNamespace(data=data)) == expected


@pytest.mark.parametrize(
    ("kelvin", "expected"),
    [(276.15, 3.0), (0.05, None), (400, None), (None, None)],
)
def test_outdoor_temperature_rejects_implausible_values(
    kelvin: float | None, expected: float | None
) -> None:
    """Kelvin to °C; 0.05 K, seen for a whole night on a Panamera G3, is dropped."""
    data = {"HVAC_SUMMARY": {"outdoorTemperature": kelvin}}
    assert _outdoor_temperature(SimpleNamespace(data=data)) == expected


async def test_outdoor_temperature_oil_level_and_charging_attributes(
    hass: HomeAssistant, mock_config_entry, mock_vehicle, mock_connection_cls, mock_account_cls
) -> None:
    """New sensors, and when the car measured a value and why charging stopped."""
    mock_vehicle.data |= {
        "HVAC_SUMMARY": {"lastModified": "2026-12-11T18:11:56Z", "outdoorTemperature": 276.15},
        "OIL_LEVEL_CURRENT": {"lastModified": "2026-12-11T18:10:45Z", "percent": 100},
        "CHARGING_SUMMARY": {
            "lastModified": "2026-12-09T08:00:00Z",
            "status": "CHARGING_ERROR",
            "reason": {"error": "GENERAL_ERROR"},
        },
    }
    await _setup(hass, mock_config_entry)
    vin = mock_vehicle.vin
    registry = er.async_get(hass)

    def _attributes(key: str) -> dict:
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{vin}-{key}")
        return dict(hass.states.get(entity_id).attributes)

    assert float(_state(hass, "sensor", vin, "outdoor_temperature")) == 3.0
    assert _attributes("outdoor_temperature")["last_modified"] == "2026-12-11T18:11:56Z"
    assert _state(hass, "sensor", vin, "oil_level") == "100"
    assert _state(hass, "sensor", vin, "charging_status") == "charging_error"
    assert _attributes("charging_status").items() >= {
        "error_reason": "general_error",
        "last_modified": "2026-12-09T08:00:00Z",
    }.items()

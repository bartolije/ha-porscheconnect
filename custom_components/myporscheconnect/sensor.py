"""Support for the Porsche Connect sensors."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfEnergy,
    UnitOfLength,
    UnitOfPower,
    UnitOfPressure,
    UnitOfSpeed,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util
from pymyporscheconnect.vehicle import PorscheVehicle

from .coordinator import (
    PorscheConnectConfigEntry,
    PorscheConnectDataUpdateCoordinator,
    has_charging_target,
    has_measurement,
)
from .entity import PorscheBaseEntity

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0


@dataclass(frozen=True)
class PorscheSensorEntityDescription(SensorEntityDescription):
    """Class describing Porsche Connect sensor entities."""

    measurement_node: str | None = None
    measurement_leaf: str | None = None
    # Custom extractor for values that don't live at a fixed 2-level path
    # (e.g. per-tire pressure deltas under TIRE_PRESSURE.<tire>.<field>).
    # When present, takes priority over measurement_node / _leaf; the node then
    # only gives the last_modified attribute.
    value_fn: Callable[[PorscheVehicle], float | int | str | datetime | None] | None = (
        None
    )
    attr_fn: Callable[[PorscheVehicle], dict[str, Any] | None] | None = None
    is_available: Callable[[PorscheVehicle], bool] = lambda v: v.has_porsche_connect


def _tire_delta(tire: str) -> Callable[[PorscheVehicle], float | None]:
    """Return a `value_fn` that pulls `TIRE_PRESSURE.<tire>.differenceBar`.

    Used for the four per-tire pressure deviation sensors. The Porsche
    API exposes a per-tire `differenceBar` (positive = over-pressure,
    negative = under-pressure) relative to the OEM target — same source
    the existing `tire_pressure_status` binary sensor reduces to a
    single PROBLEM bool. A captured tire payload looks like:

        {"frontLeftTire": {"differenceBar": 0.05}, ...}
    """

    def _extract(v: PorscheVehicle) -> float | None:
        tp = v.tire_pressures or {}
        leaf = tp.get(tire)
        if not isinstance(leaf, dict):
            return None
        delta = leaf.get("differenceBar")
        return float(delta) if isinstance(delta, (int, float)) else None

    return _extract


def _contract_end(v: PorscheVehicle) -> datetime | None:
    """Return when the Porsche Connect contract ends (CONNECT_CONTRACT.until)."""
    until = (v.data.get("CONNECT_CONTRACT") or {}).get("until")
    return dt_util.parse_datetime(until) if isinstance(until, str) else None


# Statuses for which the car draws no power (the last five from the app's data
# models, My Porsche 21.26.48; charging_paused seen on a Panamera G3 PHEV).
_NOT_CHARGING_STATUSES = [
    "charging_completed",
    "charging_error",
    "charging_stopped",
    "not_charging",
    "not_plugged",
    "off",
    "charging_paused",
    "charging_soc_reached",
    "charging_soc_not_reachable",
    "ready_to_charge",
    "standby",
]
CHARGING_STATUSES = [
    "charging",
    "initialising",
    "instant_charging",
    *_NOT_CHARGING_STATUSES,
]


def _charging_status(v: PorscheVehicle) -> str | None:
    """Return CHARGING_SUMMARY.status, or None for a value the enum doesn't know yet."""
    status = str((v.data.get("CHARGING_SUMMARY") or {}).get("status", "")).lower()
    return status if status in CHARGING_STATUSES else None


def _charging_reason(v: PorscheVehicle) -> dict[str, Any] | None:
    """Return why charging pauses or fails, e.g. {"pause_reason": "vehicle"}."""
    reason = (v.data.get("CHARGING_SUMMARY") or {}).get("reason")
    if not isinstance(reason, dict):
        return None
    return {f"{kind}_reason": str(value).lower() for kind, value in reason.items()}


def _charging_power(v: PorscheVehicle) -> float | None:
    """Return CHARGING_RATE.chargingPowerkW, or 0 for a known non-charging status.

    Some cars (Panamera G3 plug-in hybrid) drop the field when the charge ends.
    """
    power = (v.data.get("CHARGING_RATE") or {}).get("chargingPowerkW")
    if isinstance(power, (int, float)):
        return power
    status = str((v.data.get("CHARGING_SUMMARY") or {}).get("status") or "").lower()
    return 0.0 if status in _NOT_CHARGING_STATUSES else None


def _charging_rate(v: PorscheVehicle) -> float | None:
    """Return CHARGING_RATE.chargingRate (km per minute) in km/h.

    The library fills in 0 km/h when the car leaves the field out, but a Panamera
    G3 plug-in hybrid never sends it, even while charging: unknown, not 0.
    """
    rate = (v.data.get("CHARGING_RATE") or {}).get("chargingRate")
    if isinstance(rate, (int, float)):
        return rate * 60
    # charging_soc_not_reachable can come with power still flowing.
    return 0.0 if _charging_power(v) == 0 else None


# CHARGING_SUMMARY.type and .mode, as listed in the app's data models (My Porsche
# 21.26.48). awc = wireless charging. The app's TCP mode is left out: its meaning
# is unknown, so it reads as unknown like any value not listed here.
CHARGING_TYPES = ["ac", "dc", "awc"]
CHARGING_MODES = [
    "direct",
    "profile",
    "single_timer",
    "cyclic_timer",
    "single_timer_profile",
    "cyclic_timer_profile",
    "single_departure",
    "cyclic_departure",
    "third_party_charging",
]


def _enum_leaf(
    node: str, leaf: str, options: list[str]
) -> Callable[[PorscheVehicle], str | None]:
    """Return a `value_fn` reading node.leaf; None for a value not in options."""

    def _extract(v: PorscheVehicle) -> str | None:
        value = str((v.data.get(node) or {}).get(leaf, "")).lower()
        return value if value in options else None

    return _extract


def _tire_actual(measurement: str) -> Callable[[PorscheVehicle], float | None]:
    """Return a `value_fn` reading the actual pressure of one tire, in bar."""

    def _extract(v: PorscheVehicle) -> float | None:
        pressure = (v.data.get(measurement) or {}).get("actualPressureBar")
        return float(pressure) if isinstance(pressure, (int, float)) else None

    return _extract


BATTERY_ENERGY_STATUSES = ["normal", "warning", "critical"]

# Anti-theft modes of the Porsche Vehicle Tracking System (VTS_MODES), as named
# in the app: garage = "Service Mode", transport = moved with the ignition off
# (ferry, trailer), forced_disarm = "Disarmed Mode", driving without the Driver Card.
VTS_MODES = ["none", "garage", "transport", "forced_disarm"]


def _active_vts_mode(v: PorscheVehicle) -> dict[str, Any] | None:
    """Return the first enabled entry of VTS_MODES.list, if any."""
    modes = (v.data.get("VTS_MODES") or {}).get("list") or []
    return next((m for m in modes if m.get("isEnabled")), None)


def _vts_mode(v: PorscheVehicle) -> str | None:
    """Return the active anti-theft mode, "none", or None for an unknown type."""
    mode = _active_vts_mode(v)
    if mode is None:
        return "none"
    kind = str(mode.get("type", "")).lower()
    return kind if kind in VTS_MODES else None


def _battery_energy_status(v: PorscheVehicle) -> str | None:
    """Return BEM_LEVEL.status, or None for a value the enum doesn't know yet."""
    status = str((v.data.get("BEM_LEVEL") or {}).get("status", "")).lower()
    return status if status in BATTERY_ENERGY_STATUSES else None


def _battery_temperature(v: PorscheVehicle) -> float | None:
    """Return BATTERY_CONDITION.batteryTemperatureK in °C (HA doesn't convert K)."""
    kelvin = (v.data.get("BATTERY_CONDITION") or {}).get("batteryTemperatureK")
    return round(kelvin - 273.15, 1) if isinstance(kelvin, (int, float)) else None


# Outdoor temperatures outside -90 °C to +70 °C, in kelvin, are not real.
_OUTDOOR_MIN_K = 183.15
_OUTDOOR_MAX_K = 343.15


def _outdoor_temperature(v: PorscheVehicle) -> float | None:
    """Return HVAC_SUMMARY.outdoorTemperature in °C, None when implausible.

    A Panamera G3 reported 0.05 K (-273.1 °C) for a whole night.
    """
    kelvin = (v.data.get("HVAC_SUMMARY") or {}).get("outdoorTemperature")
    if (
        not isinstance(kelvin, (int, float))
        or not _OUTDOOR_MIN_K <= kelvin <= _OUTDOOR_MAX_K
    ):
        return None
    return round(kelvin - 273.15, 1)


def _has_leaf(node: str, leaf: str) -> Callable[[PorscheVehicle], bool]:
    """Gate on a field that only some vehicles fill in (e.g. fuel vs kWh)."""
    return lambda v: (v.data.get(node) or {}).get(leaf) is not None


_MONTHLY = "TRIP_STATISTICS_MONTHLY_REPORT"


SENSOR_TYPES: list[PorscheSensorEntityDescription] = [
    PorscheSensorEntityDescription(
        key="charging_target",
        translation_key="charging_target",
        measurement_node="CHARGING_SUMMARY",
        measurement_leaf="minSoC",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        is_available=has_charging_target,
    ),
    PorscheSensorEntityDescription(
        key="charging_status",
        translation_key="charging_status",
        value_fn=_charging_status,
        attr_fn=_charging_reason,
        measurement_node="CHARGING_SUMMARY",
        device_class=SensorDeviceClass.ENUM,
        options=CHARGING_STATUSES,
        is_available=lambda v: v.has_electric_drivetrain,
    ),
    PorscheSensorEntityDescription(
        # The kph charging rate duplicates the more useful kW power reading
        # below — leave it off by default so users opt-in if they actually
        # want both views.
        key="charging_rate",
        translation_key="charging_rate",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_charging_rate,
        measurement_node="CHARGING_RATE",
        device_class=SensorDeviceClass.SPEED,
        native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
        is_available=lambda v: v.has_electric_drivetrain,
        entity_registry_enabled_default=False,
    ),
    PorscheSensorEntityDescription(
        key="charging_finished",
        translation_key="charging_finished",
        measurement_node="CHARGING_SUMMARY",
        measurement_leaf="targetDateTimeWithOffset",
        device_class=SensorDeviceClass.TIMESTAMP,
        is_available=lambda v: v.has_electric_drivetrain,
    ),
    PorscheSensorEntityDescription(
        key="charging_power",
        translation_key="charging_power",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_charging_power,
        measurement_node="CHARGING_RATE",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        is_available=lambda v: v.has_electric_drivetrain,
    ),
    PorscheSensorEntityDescription(
        key="max_charging_power",
        translation_key="max_charging_power",
        state_class=SensorStateClass.MEASUREMENT,
        measurement_node="CHARGING_RATE",
        measurement_leaf="maxChargingPowerkW",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.KILO_WATT,
        is_available=lambda v: v.has_electric_drivetrain,
    ),
    PorscheSensorEntityDescription(
        key="charging_type",
        translation_key="charging_type",
        value_fn=_enum_leaf("CHARGING_SUMMARY", "type", CHARGING_TYPES),
        device_class=SensorDeviceClass.ENUM,
        options=CHARGING_TYPES,
        is_available=lambda v: v.has_electric_drivetrain,
    ),
    PorscheSensorEntityDescription(
        key="charging_mode",
        translation_key="charging_mode",
        value_fn=_enum_leaf("CHARGING_SUMMARY", "mode", CHARGING_MODES),
        device_class=SensorDeviceClass.ENUM,
        options=CHARGING_MODES,
        is_available=lambda v: v.has_electric_drivetrain,
    ),
    PorscheSensorEntityDescription(
        key="remaining_range_electric",
        translation_key="remaining_range_electric",
        measurement_node="E_RANGE",
        measurement_leaf="kilometers",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        is_available=lambda v: v.has_electric_drivetrain,
    ),
    PorscheSensorEntityDescription(
        key="state_of_charge",
        translation_key="state_of_charge",
        measurement_node="BATTERY_LEVEL",
        measurement_leaf="percent",
        # No explicit icon: the battery device class picks the level-aware one.
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        is_available=lambda v: v.has_electric_drivetrain,
    ),
    PorscheSensorEntityDescription(
        # When the car last sent its data: the other values are that old.
        key="last_update",
        translation_key="last_update",
        value_fn=lambda v: v.last_global_update,
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_available=lambda v: "GLOBAL_TIMESTAMP" in v.data,
    ),
    PorscheSensorEntityDescription(
        key="mileage",
        translation_key="mileage",
        measurement_node="MILEAGE",
        measurement_leaf="kilometers",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=0,
    ),
    PorscheSensorEntityDescription(
        key="remaining_range",
        translation_key="remaining_range",
        measurement_node="RANGE",
        measurement_leaf="kilometers",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        is_available=lambda v: v.has_ice_drivetrain,
    ),
    PorscheSensorEntityDescription(
        key="fuel_level",
        translation_key="fuel_level",
        measurement_node="FUEL_LEVEL",
        measurement_leaf="percent",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        is_available=lambda v: v.has_ice_drivetrain,
    ),
    PorscheSensorEntityDescription(
        # The fuel level at which the low-fuel reserve warning trips. Static
        # per vehicle, so diagnostic + disabled by default.
        key="fuel_reserve",
        translation_key="fuel_reserve",
        measurement_node="FUEL_RESERVE",
        measurement_leaf="percent",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        is_available=lambda v: "FUEL_RESERVE" in v.data,
    ),
    # Per-tire pressure deviation (signed bar, +/- vs OEM target).
    # Diagnostic + disabled by default so the default dashboard keeps a
    # single tire_pressure_status flag; enthusiasts can flip them on.
    PorscheSensorEntityDescription(
        key="tire_pressure_front_left",
        translation_key="tire_pressure_front_left",
        value_fn=_tire_delta("frontLeftTire"),
        device_class=SensorDeviceClass.PRESSURE,
        native_unit_of_measurement=UnitOfPressure.BAR,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        is_available=lambda v: v.has_tire_pressure_monitoring,
    ),
    PorscheSensorEntityDescription(
        key="tire_pressure_front_right",
        translation_key="tire_pressure_front_right",
        value_fn=_tire_delta("frontRightTire"),
        device_class=SensorDeviceClass.PRESSURE,
        native_unit_of_measurement=UnitOfPressure.BAR,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        is_available=lambda v: v.has_tire_pressure_monitoring,
    ),
    PorscheSensorEntityDescription(
        key="tire_pressure_rear_left",
        translation_key="tire_pressure_rear_left",
        value_fn=_tire_delta("rearLeftTire"),
        device_class=SensorDeviceClass.PRESSURE,
        native_unit_of_measurement=UnitOfPressure.BAR,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        is_available=lambda v: v.has_tire_pressure_monitoring,
    ),
    PorscheSensorEntityDescription(
        key="tire_pressure_rear_right",
        translation_key="tire_pressure_rear_right",
        value_fn=_tire_delta("rearRightTire"),
        device_class=SensorDeviceClass.PRESSURE,
        native_unit_of_measurement=UnitOfPressure.BAR,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        is_available=lambda v: v.has_tire_pressure_monitoring,
    ),
    # Actual pressure per tire: only some cars fill it in (others send just the
    # deviation), so the entity exists only when the car reports a value.
    *[
        PorscheSensorEntityDescription(
            key=f"actual_tire_pressure_{position}",
            translation_key=f"actual_tire_pressure_{position}",
            value_fn=_tire_actual(f"TIRE_PRESSURE_{position.upper()}"),
            device_class=SensorDeviceClass.PRESSURE,
            native_unit_of_measurement=UnitOfPressure.BAR,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=1,
            is_available=_has_leaf(
                f"TIRE_PRESSURE_{position.upper()}", "actualPressureBar"
            ),
        )
        for position in ("front_left", "front_right", "rear_left", "rear_right")
    ],
    PorscheSensorEntityDescription(
        # shortcut: raw updateState, not a translated enum; make it one once real
        # values beyond NOT_AVAILABLE have been seen.
        key="software_update_status",
        translation_key="software_update_status",
        measurement_node="OTA_UPDATE_DETAILS",
        measurement_leaf="updateState",
        entity_category=EntityCategory.DIAGNOSTIC,
        is_available=has_measurement("OTA_UPDATE_DETAILS"),
    ),
    PorscheSensorEntityDescription(
        key="connect_contract_end",
        translation_key="connect_contract_end",
        value_fn=_contract_end,
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_available=has_measurement("CONNECT_CONTRACT"),
    ),
    PorscheSensorEntityDescription(
        key="vts_mode",
        translation_key="vts_mode",
        value_fn=_vts_mode,
        attr_fn=lambda v: {"ends_at": (_active_vts_mode(v) or {}).get("endsAt")},
        device_class=SensorDeviceClass.ENUM,
        options=VTS_MODES,
        is_available=has_measurement("VTS_MODES"),
    ),
    # The fields below come from the app's data models (My Porsche 21.26.44):
    # vehicles that lack them get NOT_SUPPORTED, so no entity is created.
    PorscheSensorEntityDescription(
        key="monthly_distance",
        translation_key="monthly_distance",
        measurement_node=_MONTHLY,
        measurement_leaf="distanceKm",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        suggested_display_precision=0,
        is_available=has_measurement(_MONTHLY),
    ),
    PorscheSensorEntityDescription(
        key="monthly_driving_time",
        translation_key="monthly_driving_time",
        measurement_node=_MONTHLY,
        measurement_leaf="drivingTimeMinutes",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        is_available=has_measurement(_MONTHLY),
    ),
    PorscheSensorEntityDescription(
        key="monthly_trips",
        translation_key="monthly_trips",
        measurement_node=_MONTHLY,
        measurement_leaf="tripsTaken",
        is_available=has_measurement(_MONTHLY),
    ),
    PorscheSensorEntityDescription(
        key="monthly_fuel_consumption",
        translation_key="monthly_fuel_consumption",
        measurement_node=_MONTHLY,
        measurement_leaf="avgLiterPerHundredKm",
        native_unit_of_measurement="L/100km",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        is_available=_has_leaf(_MONTHLY, "avgLiterPerHundredKm"),
    ),
    PorscheSensorEntityDescription(
        key="monthly_electric_consumption",
        translation_key="monthly_electric_consumption",
        measurement_node=_MONTHLY,
        measurement_leaf="avgKwhPerHundredKm",
        device_class=SensorDeviceClass.ENERGY_DISTANCE,
        native_unit_of_measurement="kWh/100km",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        is_available=_has_leaf(_MONTHLY, "avgKwhPerHundredKm"),
    ),
    PorscheSensorEntityDescription(
        key="battery_energy_status",
        translation_key="battery_energy_status",
        value_fn=_battery_energy_status,
        device_class=SensorDeviceClass.ENUM,
        options=BATTERY_ENERGY_STATUSES,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_available=has_measurement("BEM_LEVEL"),
    ),
    PorscheSensorEntityDescription(
        key="battery_temperature",
        translation_key="battery_temperature",
        value_fn=_battery_temperature,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_available=has_measurement("BATTERY_CONDITION"),
    ),
    PorscheSensorEntityDescription(
        key="outdoor_temperature",
        translation_key="outdoor_temperature",
        value_fn=_outdoor_temperature,
        measurement_node="HVAC_SUMMARY",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        is_available=_has_leaf("HVAC_SUMMARY", "outdoorTemperature"),
    ),
    PorscheSensorEntityDescription(
        key="oil_level",
        translation_key="oil_level",
        measurement_node="OIL_LEVEL_CURRENT",
        measurement_leaf="percent",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        is_available=has_measurement("OIL_LEVEL_CURRENT"),
    ),
    PorscheSensorEntityDescription(
        key="charging_session_energy",
        translation_key="charging_session_energy",
        measurement_node="CHARGING_SESSION",
        measurement_leaf="totalChargedEnergykWh",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        is_available=has_measurement("CHARGING_SESSION"),
    ),
]


# Service-interval sensors. The API reports up to three service types
# (MAIN / OIL / INTERMEDIATE), each as a remaining distance (km) and a
# remaining time (days). They're gated on the measurement being present so
# they never surface "Unknown" on a vehicle that doesn't report a given
# type; the main service is enabled by default, the rest opt-in.
@dataclass(frozen=True)
class _ServiceType:
    """Display config for one service-interval type (distance + time)."""

    api_prefix: str  # API node prefix, e.g. "MAIN" -> MAIN_SERVICE_RANGE/TIME
    key_prefix: str  # HA entity key prefix, e.g. "main_service"
    enabled_by_default: bool


_SERVICE_TYPES: list[_ServiceType] = [
    _ServiceType("MAIN", "main_service", enabled_by_default=True),
    _ServiceType("OIL", "oil_service", enabled_by_default=False),
    _ServiceType("INTERMEDIATE", "intermediate_service", enabled_by_default=False),
]


def _service_descriptions() -> list[PorscheSensorEntityDescription]:
    """Materialise the distance/time service-interval sensor descriptions."""
    descriptions: list[PorscheSensorEntityDescription] = []
    for service in _SERVICE_TYPES:
        key_prefix = service.key_prefix
        enabled = service.enabled_by_default
        range_node = f"{service.api_prefix}_SERVICE_RANGE"
        time_node = f"{service.api_prefix}_SERVICE_TIME"
        descriptions.append(
            PorscheSensorEntityDescription(
                key=f"{key_prefix}_distance",
                translation_key=f"{key_prefix}_distance",
                measurement_node=range_node,
                measurement_leaf="kilometers",
                device_class=SensorDeviceClass.DISTANCE,
                native_unit_of_measurement=UnitOfLength.KILOMETERS,
                state_class=SensorStateClass.MEASUREMENT,
                suggested_display_precision=0,
                entity_category=EntityCategory.DIAGNOSTIC,
                entity_registry_enabled_default=enabled,
                is_available=has_measurement(range_node),
            ),
        )
        descriptions.append(
            PorscheSensorEntityDescription(
                key=f"{key_prefix}_time",
                translation_key=f"{key_prefix}_time",
                measurement_node=time_node,
                measurement_leaf="days",
                device_class=SensorDeviceClass.DURATION,
                native_unit_of_measurement=UnitOfTime.DAYS,
                state_class=SensorStateClass.MEASUREMENT,
                suggested_display_precision=0,
                entity_category=EntityCategory.DIAGNOSTIC,
                entity_registry_enabled_default=enabled,
                is_available=has_measurement(time_node),
            ),
        )
    return descriptions


SENSOR_TYPES.extend(_service_descriptions())


def _upcoming_appointments(
    after_sales: dict[str, list[dict[str, Any]]],
) -> list[tuple[datetime, dict[str, Any]]]:
    """Return the service appointments to come with their start, soonest first."""
    now = dt_util.utcnow()
    return sorted(
        (
            (start, appointment)
            for appointment in after_sales["appointments"]
            if (slot := dt_util.parse_datetime(appointment.get("timeSlot") or ""))
            # Without a time zone, as_utc takes Home Assistant's.
            and (start := dt_util.as_utc(slot)) >= now
        ),
        key=lambda pair: pair[0],
    )


def _next_appointment(after_sales: dict[str, list[dict[str, Any]]]) -> datetime | None:
    """Return the start of the next service appointment."""
    upcoming = _upcoming_appointments(after_sales)
    return upcoming[0][0] if upcoming else None


def _next_appointment_attrs(
    after_sales: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """Return the Porsche Centre of the next appointment."""
    upcoming = _upcoming_appointments(after_sales)
    return {"dealer": upcoming[0][1].get("dealerDisplayName")} if upcoming else {}


@dataclass(frozen=True, kw_only=True)
class PorscheAfterSalesSensorEntityDescription(SensorEntityDescription):
    """Describes a sensor fed by the after-sales API (account level, not the car)."""

    value_fn: Callable[[dict[str, list[dict[str, Any]]]], int | datetime | None]
    attr_fn: Callable[[dict[str, list[dict[str, Any]]]], dict[str, Any]] = lambda _: {}


AFTER_SALES_SENSOR_TYPES: list[PorscheAfterSalesSensorEntityDescription] = [
    PorscheAfterSalesSensorEntityDescription(
        key="recall_campaigns",
        translation_key="recall_campaigns",
        value_fn=lambda after_sales: len(after_sales["recalls"]),
        attr_fn=lambda after_sales: {
            "campaigns": [
                {
                    "description": campaign.get("description"),
                    "remedy": campaign.get("remedy"),
                    "safety_risk": campaign.get("safetyRisk"),
                    "publication_date": campaign.get("publicationDate"),
                }
                for campaign in after_sales["recalls"]
            ]
        },
    ),
    PorscheAfterSalesSensorEntityDescription(
        key="next_service_appointment",
        translation_key="next_service_appointment",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=_next_appointment,
        attr_fn=_next_appointment_attrs,
    ),
]


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: PorscheConnectConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors from config entry."""
    coordinator: PorscheConnectDataUpdateCoordinator = config_entry.runtime_data

    known_vins: dict[str, object] = {}
    known_after_sales: dict[str, object] = {}

    @callback
    def _async_add_entities() -> None:
        new_entities: list[SensorEntity] = []
        for vehicle in coordinator.vehicles:
            # Recalls and appointments arrive once the after-sales API answered,
            # possibly after the car's other sensors.
            if (
                vehicle.vin in coordinator.after_sales
                and known_after_sales.get(vehicle.vin) is not vehicle
            ):
                known_after_sales[vehicle.vin] = vehicle
                new_entities.extend(
                    PorscheAfterSalesSensor(coordinator, vehicle, description)
                    for description in AFTER_SALES_SENSOR_TYPES
                )
            if known_vins.get(vehicle.vin) is vehicle:
                continue
            known_vins[vehicle.vin] = vehicle
            new_entities.extend(
                PorscheSensor(coordinator, vehicle, description)
                for description in SENSOR_TYPES
                if description.is_available(vehicle)
            )
        if new_entities:
            async_add_entities(new_entities)

    _async_add_entities()
    config_entry.async_on_unload(coordinator.async_add_listener(_async_add_entities))


class PorscheSensor(PorscheBaseEntity, SensorEntity):
    """Representation of a Porsche sensor."""

    entity_description: PorscheSensorEntityDescription

    def __init__(
        self,
        coordinator: PorscheConnectDataUpdateCoordinator,
        vehicle: PorscheVehicle,
        description: PorscheSensorEntityDescription,
    ) -> None:
        """Initialize of the sensor."""
        super().__init__(coordinator, vehicle)

        self.entity_description = description
        self._attr_unique_id = f"{self._vin}-{description.key}"

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        if self.entity_description.value_fn is not None:
            state = self.entity_description.value_fn(self.vehicle)
        else:
            state = self.coordinator.get_vehicle_data_leaf(
                self.vehicle,
                self.entity_description.measurement_node,
                self.entity_description.measurement_leaf,
            )

        if type(state) is str:
            state = state.lower()

        _LOGGER.debug(
            "Updating sensor '%s' of %s with state '%s'",
            self.entity_description.key,
            self._vin,
            state,
        )

        self._attr_native_value = state
        attributes: dict[str, Any] = {}
        if node := self.entity_description.measurement_node:
            # When the car measured this value: the API can keep serving an old
            # one while the car has no mobile reception.
            last_modified = (self.vehicle.data.get(node) or {}).get("lastModified")
            if last_modified:
                attributes["last_modified"] = last_modified
        if self.entity_description.attr_fn:
            attributes.update(self.entity_description.attr_fn(self.vehicle) or {})
        self._attr_extra_state_attributes = attributes
        super()._handle_coordinator_update()


class PorscheAfterSalesSensor(PorscheBaseEntity, SensorEntity):
    """A recall or service appointment sensor of one car."""

    entity_description: PorscheAfterSalesSensorEntityDescription

    def __init__(
        self,
        coordinator: PorscheConnectDataUpdateCoordinator,
        vehicle: PorscheVehicle,
        description: PorscheAfterSalesSensorEntityDescription,
    ) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator, vehicle)
        self.entity_description = description
        self._attr_unique_id = f"{self._vin}-{description.key}"

    @callback
    def _handle_coordinator_update(self) -> None:
        """Take the latest recalls and appointments of this car."""
        after_sales = self.coordinator.after_sales.get(self._vin)
        if after_sales is not None:
            self._attr_native_value = self.entity_description.value_fn(after_sales)
            self._attr_extra_state_attributes = self.entity_description.attr_fn(
                after_sales
            )
        super()._handle_coordinator_update()

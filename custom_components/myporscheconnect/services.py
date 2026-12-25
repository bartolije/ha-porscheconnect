"""Porsche Connect services."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import probatio as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.service import async_set_service_schema
from homeassistant.loader import async_get_integration
from homeassistant.util.yaml import load_yaml_dict
from pymyporscheconnect.exceptions import PorscheExceptionError
from pymyporscheconnect.vehicle import PorscheVehicle

from .const import DOMAIN, LEGACY_DOMAIN
from .coordinator import (
    PorscheConnectConfigEntry,
    PorscheConnectDataUpdateCoordinator,
)

LOGGER = logging.getLogger(__name__)

ATTR_VEHICLE = "vehicle"

ATTR_TEMPERATURE = "temperature"
ATTR_FRONT_LEFT = "front_left"
ATTR_FRONT_RIGHT = "front_right"
ATTR_REAR_LEFT = "rear_left"
ATTR_REAR_RIGHT = "rear_right"

# Mapping from service-call attribute (snake_case) to API zone key (camelCase),
# as exposed in `HVAC_SUMMARY.climateZonesEnabled`. The set of keys actually
# present in that payload is per-vehicle: zones the car does not physically have
# are simply missing from the payload (not set to false). See issue #292.
ZONE_ATTR_TO_API_KEY: dict[str, str] = {
    ATTR_FRONT_LEFT: "frontLeft",
    ATTR_FRONT_RIGHT: "frontRight",
    ATTR_REAR_LEFT: "rearLeft",
    ATTR_REAR_RIGHT: "rearRight",
}


def resolve_climate_zone_kwargs(
    vehicle: PorscheVehicle,
    service_data: Mapping[str, Any],
) -> dict[str, bool]:
    """Filter requested seat-heating zones against the vehicle's capabilities.

    Returns the kwargs dict to pass to `climatise_on`: the zones the car has
    selected, changed by the ones requested. The car keeps the zones sent as
    its preference (also used when it climatises on unlocking), so a zone left
    out must keep its value rather than fall back to off. Raises
    `ServiceValidationError` if the caller requested a zone the vehicle does
    not physically have (issue #292).
    """
    current = vehicle.seat_heating or {}
    supported_zones: set[str] = set(current)

    zone_kwargs: dict[str, bool] = {
        attr_name: bool(current[api_key])
        for attr_name, api_key in ZONE_ATTR_TO_API_KEY.items()
        if api_key in current
    }
    for attr_name, api_key in ZONE_ATTR_TO_API_KEY.items():
        requested = service_data.get(attr_name)
        if requested is None:
            continue
        if api_key not in supported_zones:
            # Caller asked to control a zone the car doesn't have. Fail loudly
            # so the user can fix their automation rather than silently
            # dropping the parameter — but only when they asked to enable it.
            if requested:
                raise ServiceValidationError(
                    translation_domain=DOMAIN,
                    translation_key="climate_zone_not_supported",
                    translation_placeholders={
                        "zone": attr_name,
                        "vehicle": vehicle.vin,
                    },
                )
            # `False` on an unsupported zone is harmless — just skip it.
            continue
        zone_kwargs[attr_name] = requested
    return zone_kwargs


SERVICE_VEHICLE_SCHEMA = vol.Schema(
    {
        vol.Required("vehicle"): cv.string,
    }
)

SERVICE_CLIMATISATION_START_SCHEMA = SERVICE_VEHICLE_SCHEMA.extend(
    {
        vol.Optional(ATTR_TEMPERATURE): vol.All(
            vol.Coerce(float), vol.Range(min=15, max=30)
        ),
        vol.Optional(ATTR_FRONT_LEFT): cv.boolean,
        vol.Optional(ATTR_FRONT_RIGHT): cv.boolean,
        vol.Optional(ATTR_REAR_LEFT): cv.boolean,
        vol.Optional(ATTR_REAR_RIGHT): cv.boolean,
    }
)

SERVICE_CLIMATISATION_START = "climatisation_start"
SERVICE_CLIMATISATION_STOP = "climatisation_stop"


def _resolve_vehicle(
    hass: HomeAssistant, service_call_data: Mapping[str, Any]
) -> tuple[PorscheConnectDataUpdateCoordinator, PorscheVehicle]:
    """Resolve a PorscheVehicle from the device id given in service data.

    Services are domain-global, so we have to map the device back to its
    config entry's coordinator at call time instead of capturing a single
    coordinator at registration.
    """
    device_id = service_call_data[ATTR_VEHICLE]
    device_entry, config_entry = dr.async_get_device_and_config_entry_for_domain(
        hass, device_id, domain=DOMAIN
    )

    if device_entry is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_device_id",
            translation_placeholders={"device_id": device_id},
        )

    porsche_vins = {
        identifier[1]
        for identifier in device_entry.identifiers
        if identifier[0] == DOMAIN
    }

    entry: PorscheConnectConfigEntry | None = config_entry
    if entry is not None and entry.state is ConfigEntryState.LOADED:
        for vehicle in entry.runtime_data.vehicles:
            if vehicle.vin in porsche_vins:
                return entry.runtime_data, vehicle

    raise ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="no_config_entry_for_device",
        translation_placeholders={"device_id": device_entry.name or device_id},
    )


@callback
def async_setup_services(hass: HomeAssistant, domain: str = DOMAIN) -> None:
    """Register Porsche Connect services at the domain level.

    Idempotent: re-registering an already-registered service is a no-op so
    that setup-on-second-entry doesn't blow up. `domain` is LEGACY_DOMAIN for
    the pre-2.0 names, kept for the entries taken over from it.
    """

    async def climatisation_start(service_call: ServiceCall) -> None:
        """Start climatisation."""
        temperature: float | None = service_call.data.get(ATTR_TEMPERATURE)
        coordinator, vehicle = _resolve_vehicle(hass, service_call.data)

        if not vehicle.has_remote_climatisation:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="climatisation_not_supported",
                translation_placeholders={"vehicle": vehicle.vin},
            )

        # The Porsche API only includes zones the car physically supports
        # in `HVAC_SUMMARY.climateZonesEnabled`. A missing key means
        # "not available", not "false" — so derive the supported set from
        # the actual payload instead of hardcoding all four zones (#292).
        zone_kwargs = resolve_climate_zone_kwargs(vehicle, service_call.data)

        LOGGER.debug(
            "Starting climatisation on %s: temperature=%s",
            vehicle.vin,
            temperature,
        )
        try:
            async with coordinator.async_command():
                await vehicle.remote_services.climatise_on(
                    target_temperature=293.15
                    if temperature is None
                    else temperature + 273.15,
                    **zone_kwargs,
                )
        except PorscheExceptionError as ex:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="remote_service_failed",
                translation_placeholders={
                    "service": SERVICE_CLIMATISATION_START,
                    "vin": vehicle.vin,
                    "error": str(ex),
                },
            ) from ex

    async def climatisation_stop(service_call: ServiceCall) -> None:
        """Stop climatisation. Mirror of climatisation_start.

        The Porsche app only offers a single "Stop climatisation" button —
        no zones, no temperature. So this service takes only the vehicle
        device id.
        """
        coordinator, vehicle = _resolve_vehicle(hass, service_call.data)

        if not vehicle.has_remote_climatisation:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="climatisation_not_supported",
                translation_placeholders={"vehicle": vehicle.vin},
            )

        LOGGER.debug("Stopping climatisation on %s", vehicle.vin)
        try:
            async with coordinator.async_command():
                await vehicle.remote_services.climatise_off()
        except PorscheExceptionError as ex:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="remote_service_failed",
                translation_placeholders={
                    "service": SERVICE_CLIMATISATION_STOP,
                    "vin": vehicle.vin,
                    "error": str(ex),
                },
            ) from ex

    hass.services.async_register(
        domain,
        SERVICE_CLIMATISATION_START,
        climatisation_start,
        schema=SERVICE_CLIMATISATION_START_SCHEMA,
    )

    hass.services.async_register(
        domain,
        SERVICE_CLIMATISATION_STOP,
        climatisation_stop,
        schema=SERVICE_VEHICLE_SCHEMA,
    )


async def async_setup_legacy_services(hass: HomeAssistant) -> None:
    """Keep the pre-2.0 `porscheconnect.*` action names working.

    No `porscheconnect` integration is left to describe them: without the
    description, HA logs "Failed to load services.yaml" at each start.
    """
    if hass.services.has_service(LEGACY_DOMAIN, SERVICE_CLIMATISATION_START):
        return  # registered already, or by the upstream integration: leave it
    async_setup_services(hass, LEGACY_DOMAIN)
    integration = await async_get_integration(hass, DOMAIN)
    described = await hass.async_add_executor_job(
        load_yaml_dict, str(integration.file_path / "services.yaml")
    )
    for service in (SERVICE_CLIMATISATION_START, SERVICE_CLIMATISATION_STOP):
        async_set_service_schema(hass, LEGACY_DOMAIN, service, described[service])

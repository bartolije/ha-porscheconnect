"""Support for the Porsche Connect number entities."""

from __future__ import annotations

import logging
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import PERCENTAGE, UnitOfElectricCurrent
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from pymyporscheconnect.exceptions import PorscheExceptionError
from pymyporscheconnect.vehicle import PorscheVehicle

from .const import DOMAIN
from .coordinator import (
    PorscheConnectConfigEntry,
    PorscheConnectDataUpdateCoordinator,
    ac_current_limits,
    has_charging_target,
)
from .entity import PorscheBaseEntity

_LOGGER = logging.getLogger(__name__)

# One command at a time: the car handles them in sequence.
PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class PorscheNumberEntityDescription(NumberEntityDescription):
    """Describes a Porsche number entity."""

    value_fn: Callable[[PorscheVehicle], float | int | None]
    remote_service: Callable[[PorscheVehicle, float | int], Coroutine[Any, Any, Any]]
    is_available: Callable[[PorscheVehicle], bool] = lambda _: False
    # The values the car accepts, when they are not a plain range.
    allowed_fn: Callable[[PorscheVehicle], list[int]] | None = None


NUMBER_TYPES: list[PorscheNumberEntityDescription] = [
    PorscheNumberEntityDescription(
        key="target_soc",
        translation_key="target_soc",
        device_class=NumberDeviceClass.BATTERY,
        is_available=lambda v: has_charging_target(v) and v.has_remote_services,
        native_max_value=100.0,
        native_min_value=25.0,
        native_unit_of_measurement=PERCENTAGE,
        native_step=5.0,
        mode=NumberMode.SLIDER,
        value_fn=lambda v: v.charging_target,
        remote_service=lambda v, o: v.remote_services.set_target_soc(
            target_soc=int(o),
        ),
    ),
    PorscheNumberEntityDescription(
        key="ac_charging_current_limit",
        translation_key="ac_charging_current_limit",
        device_class=NumberDeviceClass.CURRENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        native_step=1.0,
        mode=NumberMode.BOX,
        is_available=lambda v: bool(ac_current_limits(v)) and v.has_remote_services,
        allowed_fn=ac_current_limits,
        value_fn=lambda v: v.ac_charging_current_limit,
        remote_service=lambda v, o: v.remote_services.set_ac_charging_current_limit(
            int(o)
        ),
    ),
]


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: PorscheConnectConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Porsche number from config entry."""
    coordinator: PorscheConnectDataUpdateCoordinator = config_entry.runtime_data

    known_vins: dict[str, object] = {}

    @callback
    def _async_add_entities() -> None:
        new_entities: list[PorscheNumber] = []
        for vehicle in coordinator.vehicles:
            if known_vins.get(vehicle.vin) is vehicle:
                continue
            known_vins[vehicle.vin] = vehicle
            new_entities.extend(
                PorscheNumber(coordinator, vehicle, description)
                for description in NUMBER_TYPES
                if description.is_available(vehicle)
            )
        if new_entities:
            async_add_entities(new_entities)

    _async_add_entities()
    config_entry.async_on_unload(coordinator.async_add_listener(_async_add_entities))


class PorscheNumber(PorscheBaseEntity, NumberEntity):
    """Class describing Porsche Connect number entities."""

    entity_description: PorscheNumberEntityDescription

    def __init__(
        self,
        coordinator: PorscheConnectDataUpdateCoordinator,
        vehicle: PorscheVehicle,
        description: PorscheNumberEntityDescription,
    ) -> None:
        """Initialize an Porsche Number."""
        super().__init__(coordinator, vehicle)

        self.entity_description = description
        self._attr_unique_id = f"{self._vin}-{description.key}"
        if description.allowed_fn and (allowed := description.allowed_fn(vehicle)):
            self._attr_native_min_value = allowed[0]
            self._attr_native_max_value = allowed[-1]

    @property
    def native_value(self) -> float | None:
        """Return the entity value to represent the entity state."""
        return self.entity_description.value_fn(self.vehicle)

    async def async_set_native_value(self, value: float) -> None:
        """Update to the vehicle."""
        allowed_fn = self.entity_description.allowed_fn
        if (
            allowed_fn
            and (allowed := allowed_fn(self.vehicle))
            and value not in allowed
        ):
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="value_not_supported",
                translation_placeholders={
                    "value": f"{value:g}",
                    "allowed": ", ".join(str(item) for item in allowed),
                },
            )
        _LOGGER.debug(
            "Executing '%s' on vehicle '%s' to value '%s'",
            self.entity_description.key,
            self.vehicle.vin,
            value,
        )
        try:
            await self.entity_description.remote_service(self.vehicle, value)
        except PorscheExceptionError as ex:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="remote_service_failed",
                translation_placeholders={
                    "service": self.entity_description.key,
                    "vin": self.vehicle.vin,
                    "error": str(ex),
                },
            ) from ex

        self.coordinator.async_update_listeners()

"""Base entity for the Porsche Connect integration."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from pymyporscheconnect.vehicle import PorscheVehicle

from .const import DOMAIN
from .coordinator import (
    PorscheConnectConfigEntry,
    PorscheConnectDataUpdateCoordinator,
)


@callback
def async_add_described_entities(
    config_entry: PorscheConnectConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    descriptions: Iterable[Any],
    create: Callable[
        [PorscheConnectDataUpdateCoordinator, PorscheVehicle, Any], Entity
    ],
) -> None:
    """Add each described entity as soon as its car offers it.

    Checked at every refresh, not only the first: a car in privacy mode or with
    its communication interrupted reports the rest later.
    """
    coordinator = config_entry.runtime_data
    added: dict[tuple[str, str], PorscheVehicle] = {}

    @callback
    def _async_add() -> None:
        new_entities: list[Entity] = []
        for vehicle in coordinator.vehicles:
            for description in descriptions:
                key = (vehicle.vin, description.key)
                if added.get(key) is vehicle or not description.is_available(vehicle):
                    continue
                added[key] = vehicle
                new_entities.append(create(coordinator, vehicle, description))
        if new_entities:
            async_add_entities(new_entities)

    _async_add()
    config_entry.async_on_unload(coordinator.async_add_listener(_async_add))


class PorscheBaseEntity(CoordinatorEntity[PorscheConnectDataUpdateCoordinator]):
    """Common base for entities."""

    coordinator: PorscheConnectDataUpdateCoordinator
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: PorscheConnectDataUpdateCoordinator,
        vehicle: PorscheVehicle,
    ) -> None:
        """Initialise the entity."""
        super().__init__(coordinator)

        self.vehicle = vehicle
        # Cache the VIN locally so unique_ids and device identifiers stay
        # stable even if the user renames the car in the Porsche app.
        self._vin: str = vehicle.vin

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._vin)},
            name=vehicle.data.get("name") or vehicle.model_name,
            model=vehicle.data.get("modelName"),
            model_id=(vehicle.data.get("modelType") or {}).get("code"),
            manufacturer="Porsche",
            serial_number=self._vin,
        )

    @property
    def available(self) -> bool:
        """Unavailable once the car has left the account or cannot be read."""
        return (
            super().available
            and self.vehicle in self.coordinator.vehicles
            and self._vin not in self.coordinator.failed_vins
        )

    async def async_added_to_hass(self) -> None:
        """When entity is added to hass."""
        await super().async_added_to_hass()
        self._handle_coordinator_update()

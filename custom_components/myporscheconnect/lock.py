"""Support for Porsche lock entity."""

from __future__ import annotations

import logging
import re
from typing import Any

from homeassistant.components.lock import CONF_DEFAULT_CODE, LockEntity
from homeassistant.components.lock import DOMAIN as LOCK_DOMAIN
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from pymyporscheconnect.exceptions import PorscheExceptionError
from pymyporscheconnect.vehicle import PorscheVehicle

from .const import DOMAIN
from .coordinator import (
    PorscheConnectConfigEntry,
    PorscheConnectDataUpdateCoordinator,
)
from .entity import PorscheBaseEntity

_LOGGER = logging.getLogger(__name__)

# One command at a time: the car handles them in sequence.
PARALLEL_UPDATES = 1

# The security PIN of the Porsche app.
_PIN_FORMAT = re.compile(r"\d{4}")


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: PorscheConnectConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Porsche Connect lock entity from config entry."""
    coordinator: PorscheConnectDataUpdateCoordinator = config_entry.runtime_data

    known_vins: dict[str, object] = {}

    @callback
    def _async_add_entities() -> None:
        new_entities: list[PorscheLock] = []
        for vehicle in coordinator.vehicles:
            if known_vins.get(vehicle.vin) is vehicle:
                continue
            known_vins[vehicle.vin] = vehicle
            new_entities.append(PorscheLock(coordinator, vehicle))
        if new_entities:
            async_add_entities(new_entities)

    _async_add_entities()
    config_entry.async_on_unload(coordinator.async_add_listener(_async_add_entities))


class PorscheLock(PorscheBaseEntity, LockEntity):
    """Representation of a Porsche vehicle lock."""

    _attr_translation_key = "lock"

    def __init__(
        self,
        coordinator: PorscheConnectDataUpdateCoordinator,
        vehicle: PorscheVehicle,
    ) -> None:
        """Initialize the lock."""
        super().__init__(coordinator, vehicle)

        self._attr_unique_id = self._vin

    async def async_lock(self, **kwargs: Any) -> None:
        """Lock the vehicle."""
        try:
            async with self.coordinator.async_command():
                await self.vehicle.remote_services.lock_vehicle()
        except PorscheExceptionError as ex:
            self._attr_is_locked = None
            self.async_write_ha_state()
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="lock_failed",
                translation_placeholders={
                    "vin": self.vehicle.vin,
                    "error": str(ex),
                },
            ) from ex
        # Success only: an update would overwrite "unknown" with the old state.
        else:
            self.coordinator.async_update_listeners()

    async def async_unlock(self, **kwargs: Any) -> None:
        """Unlock the vehicle."""
        pin = kwargs.get("code")

        if pin is None:
            options = self.registry_entry.options if self.registry_entry else {}
            lock_options: dict[str, Any] = options.get(LOCK_DOMAIN) or {}
            pin = lock_options.get(CONF_DEFAULT_CODE)

        if pin and not _PIN_FORMAT.fullmatch(pin):
            # Refused here, before a challenge is asked from Porsche for nothing.
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="pin_code_invalid",
            )
        if pin:
            try:
                async with self.coordinator.async_command():
                    await self.vehicle.remote_services.unlock_vehicle(pin)
            except PorscheExceptionError as ex:
                self._attr_is_locked = None
                self.async_write_ha_state()
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="unlock_failed",
                    translation_placeholders={
                        "vin": self.vehicle.vin,
                        "error": str(ex),
                    },
                ) from ex
            else:
                self.coordinator.async_update_listeners()
        else:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="pin_code_missing",
            )

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        _LOGGER.debug("Updating lock data of %s", self.vehicle.vin)
        self._attr_is_locked = self.vehicle.vehicle_locked

        super()._handle_coordinator_update()

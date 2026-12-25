"""Data update coordinator for the Porsche Connect integration."""

from __future__ import annotations

import asyncio
import copy
import hashlib
import logging
import operator
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from functools import reduce
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ACCESS_TOKEN
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from pymyporscheconnect.account import PorscheConnectAccount
from pymyporscheconnect.exceptions import (
    PorscheCaptchaRequiredError,
    PorscheExceptionError,
    PorscheLoginThrottledError,
    PorscheWrongCredentialsError,
)
from pymyporscheconnect.vehicle import PorscheVehicle

from .const import DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)
SCAN_INTERVAL = timedelta(seconds=DEFAULT_SCAN_INTERVAL)

HTTP_UNAUTHORIZED = 401
HTTP_TOO_MANY_REQUESTS = 429
# Mobile access disabled, account locked: Porsche will keep refusing until the
# owner acts, so retrying is pointless.
_HTTP_ACCOUNT_BLOCKED = (405, 423)

# Picture locations are cosmetic: when the API has none for a car, ask again
# once a day rather than on every refresh of a rate-limited API.
_PICTURE_RETRY_INTERVAL = timedelta(days=1)

# The list only tells that a car was added or left: read again every 6 hours,
# and at once after a failure.
_VEHICLE_LIST_INTERVAL = timedelta(hours=6)

# Auth0 is throttling the logins: each new try keeps it throttling (seconds).
_LOGIN_THROTTLED_RETRY = 6 * 3600

# Recalls and service appointments change rarely: asked for every 6 hours.
_AFTER_SALES_INTERVAL = timedelta(hours=6)
# A slow after-sales service must not hold back the cars (seconds).
_AFTER_SALES_TIMEOUT = 15

# A car missing from this many refreshes in a row has left the account: one
# odd answer from Porsche must not delete a device and its entity settings.
_STALE_AFTER_REFRESHES = 2

# One refresh: the vehicle list, then one overview per car (seconds).
_UPDATE_TIMEOUT = 60

type PorscheConnectConfigEntry = ConfigEntry[PorscheConnectDataUpdateCoordinator]


def _error_code(exc: PorscheExceptionError) -> int | str | None:
    """Return the HTTP status of an API error, when the library has one."""
    return getattr(exc, "code", None)


def _is_auth_error(exc: PorscheExceptionError) -> bool:
    """Return True if the API error should trigger a reauth flow."""
    # A captcha challenge can only be answered through the (re)auth flow, so a
    # captcha required mid-polling must surface as a reauth, not a plain retry.
    if isinstance(exc, (PorscheWrongCredentialsError, PorscheCaptchaRequiredError)):
        return True
    return _error_code(exc) == HTTP_UNAUTHORIZED


def _concerns_account(exc: PorscheExceptionError) -> bool:
    """Return True if the error is about the account, not about one car."""
    return _is_auth_error(exc) or _error_code(exc) in (
        HTTP_TOO_MANY_REQUESTS,
        *_HTTP_ACCOUNT_BLOCKED,
    )


def get_from_dict(datadict: dict[str, Any] | None, keystring: str) -> Any:
    """Safely get value from dict."""
    maplist = keystring.split(".")

    def safe_getitem(latest_value: Any, key: str) -> Any:
        if latest_value is None or key not in latest_value:
            return None
        return operator.getitem(latest_value, key)

    return reduce(safe_getitem, maplist, datadict)


def has_measurement(key: str) -> Callable[[PorscheVehicle], bool]:
    """Return a check that the vehicle reports the given measurement."""
    return lambda vehicle: key in vehicle.data


def has_charging_target(vehicle: PorscheVehicle) -> bool:
    """Return True if the car has a target state of charge to read and set.

    The target is set through CHARGING_SETTINGS or CHARGING_PROFILES; a car that
    supports neither (Panamera G3 plug-in hybrid) has no target at all.
    """
    return vehicle.has_electric_drivetrain and (
        "CHARGING_SETTINGS" in vehicle.data or "CHARGING_PROFILES" in vehicle.data
    )


def ac_current_limits(vehicle: PorscheVehicle) -> list[int]:
    """Return the AC charging current limits the car accepts, in amperes.

    They come with the capabilities, in the metadata of the command; empty when
    the car has no such limit or the capabilities could not be read.
    """
    commands = (getattr(vehicle, "capabilities", None) or {}).get("commands") or []
    metadata = next(
        (
            command.get("metadata") or {}
            for command in commands
            if command.get("key") == "CHARGING_SETTINGS_AC_CURRENT_LIMIT_EDIT"
            and (command.get("status") or {}).get("isEnabled")
        ),
        {},
    )
    return sorted(
        value
        for value in metadata.get("supportedAcChargingCurrentLimitsA") or []
        if isinstance(value, int)
    )


@callback
def async_save_token(
    hass: HomeAssistant,
    config_entry: PorscheConnectConfigEntry,
    access_token: dict[str, Any] | None,
) -> None:
    """Store the token in the config entry."""
    hass.config_entries.async_update_entry(
        config_entry,
        data={
            **config_entry.data,
            CONF_ACCESS_TOKEN: access_token,
        },
    )


class PorscheConnectDataUpdateCoordinator(DataUpdateCoordinator[None]):
    """Class to manage fetching Porsche data."""

    config_entry: PorscheConnectConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: PorscheConnectConfigEntry,
        controller: PorscheConnectAccount,
    ) -> None:
        """Initialise the controller."""
        self.controller = controller
        self.vehicles: list[PorscheVehicle] = []
        # Every car seen since setup: entities keep their vehicle object, so a
        # car that comes back to the account must get the same one.
        self._seen_vehicles: dict[str, PorscheVehicle] = {}
        self._picture_attempts: dict[str, datetime] = {}
        self._missed_refreshes: dict[str, int] = {}
        # Every car of the account at the last reading of the list.
        self._listed: list[PorscheVehicle] = []
        self._list_read_at: datetime | None = None
        # Cars read at least once, and those the last refresh could not read.
        self._loaded_vins: set[str] = set()
        self.failed_vins: set[str] = set()
        self._saved_token = config_entry.data.get(CONF_ACCESS_TOKEN)
        self._capabilities_read: set[str] = set()
        # Per VIN: {"recalls": [...], "appointments": [...]}; empty until read.
        self.after_sales: dict[str, dict[str, list[dict[str, Any]]]] = {}
        self._after_sales_attempt: datetime | None = None

        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
            config_entry=config_entry,
        )

    def get_vehicle_data_leaf(
        self,
        vehicle: PorscheVehicle,
        node: str | None,
        leaf: str | None,
    ) -> Any:
        """Get data value leaf from dict."""
        if node is None or leaf is None:
            return None
        return get_from_dict(get_from_dict(vehicle.data, node), leaf)

    async def _async_fetch_pictures(self, vehicle: PorscheVehicle) -> None:
        """Fetch picture locations best-effort — cosmetic, must not fail a cycle."""
        self._picture_attempts[vehicle.vin] = dt_util.utcnow()
        try:
            await vehicle.get_picture_locations()
        except PorscheExceptionError as exc:
            _LOGGER.debug(
                "Could not fetch picture locations for %s: %s",
                vehicle.vin,
                exc,
            )

    async def _async_fetch_capabilities(self, vehicle: PorscheVehicle) -> None:
        """Read the capabilities once, for the AC current limits; best-effort."""
        try:
            await vehicle.get_capabilities()
        except PorscheExceptionError as exc:
            _LOGGER.debug("Could not fetch capabilities for %s: %s", vehicle.vin, exc)
        else:
            self._capabilities_read.add(vehicle.vin)

    async def _async_fetch_after_sales(self) -> None:
        """Read recalls and service appointments; best-effort, like the pictures."""
        self._after_sales_attempt = dt_util.utcnow()
        # The API needs a country and a language: Home Assistant's own.
        country = self.hass.config.country
        if not country:
            return
        language = self.hass.config.language
        try:
            async with asyncio.timeout(_AFTER_SALES_TIMEOUT):
                recalls = await self.controller.get_recall_campaigns(country, language)
                appointments = await self.controller.get_service_appointments(
                    country, language
                )
            self.after_sales = self._after_sales_by_vin(recalls, appointments)
        except (PorscheExceptionError, TimeoutError) as exc:
            _LOGGER.debug("Could not fetch recalls and appointments: %r", exc)
        except (AttributeError, TypeError):
            # Not the shape seen so far: the cars must still load.
            _LOGGER.debug("Unexpected recalls or appointments", exc_info=True)

    def _after_sales_by_vin(
        self, recalls: list[dict[str, Any]], appointments: list[dict[str, Any]]
    ) -> dict[str, dict[str, list[dict[str, Any]]]]:
        """Sort the recalls and appointments of the account by car."""
        return {
            vehicle.vin: {
                "recalls": next(
                    (
                        entry.get("campaigns") or []
                        for entry in recalls
                        if entry.get("vin") == vehicle.vin
                    ),
                    [],
                ),
                "appointments": [
                    appointment
                    for appointment in appointments
                    if appointment.get("vin") == vehicle.vin
                ],
            }
            for vehicle in self.vehicles
        }

    async def _async_refresh_extras(self, vehicles: list[PorscheVehicle]) -> None:
        """Fetch what nothing waits for: the pictures and the after-sales."""
        # Pictures are cosmetic and best-effort: fetched at setup, then once a
        # day while still empty; the image platform adds the entities once they
        # appear.
        for vehicle in vehicles:
            if self._picture_retry_due(vehicle):
                await self._async_fetch_pictures(vehicle)
        if self._after_sales_due():
            await self._async_fetch_after_sales()
        self.async_update_listeners()

    def _after_sales_due(self) -> bool:
        """Return True if recalls and appointments should be read again."""
        last = self._after_sales_attempt
        return last is None or dt_util.utcnow() - last >= _AFTER_SALES_INTERVAL

    def _picture_retry_due(self, vehicle: PorscheVehicle) -> bool:
        """Return True if empty picture locations should be fetched again."""
        if vehicle.picture_locations:
            return False
        last = self._picture_attempts.get(vehicle.vin)
        return last is None or dt_util.utcnow() - last >= _PICTURE_RETRY_INTERVAL

    def _vehicle_list_due(self) -> bool:
        """Return True if the list of the account should be read again."""
        return (
            not self._listed
            or bool(self.failed_vins)
            or not self.last_update_success
            or self._list_read_at is None
            or dt_util.utcnow() - self._list_read_at >= _VEHICLE_LIST_INTERVAL
        )

    async def _async_refresh_vehicle_list(self) -> None:
        """Follow the account: add newly paired cars, drop the ones that left."""
        # get_vehicles(force_init=True) appends to the list the account holds.
        self.controller.vehicles = []
        listed = await self.controller.get_vehicles(force_init=True)
        for vehicle in listed:
            self._seen_vehicles.setdefault(vehicle.vin, vehicle)
        self._listed = [self._seen_vehicles[vehicle.vin] for vehicle in listed]
        # An account that suddenly lists no car at all is more likely a fault of
        # Porsche than every car sold at once: nothing is removed then.
        if listed:
            self._async_remove_stale_devices({vehicle.vin for vehicle in listed})
        else:
            self._missed_refreshes = {}
        self._list_read_at = dt_util.utcnow()

    async def _async_refresh_vehicles(self) -> None:
        """Read every car; one that fails must not take the others with it."""
        loaded: list[PorscheVehicle] = []
        failed: dict[str, PorscheExceptionError] = {}
        for vehicle in self._listed:
            try:
                await vehicle.get_stored_overview()
            except PorscheExceptionError as exc:
                if _concerns_account(exc):
                    raise
                failed[vehicle.vin] = exc
                if vehicle.vin not in self.failed_vins:
                    _LOGGER.warning(
                        "Could not read %s: %s",
                        vehicle.data.get("name") or vehicle.model_name,
                        exc,
                    )
                # Never read: nothing to build its entities from yet.
                if vehicle.vin not in self._loaded_vins:
                    continue
            else:
                self._loaded_vins.add(vehicle.vin)
                self._async_update_contract_issue(vehicle)
                if (
                    vehicle.ac_charging_current_limit is not None
                    and vehicle.vin not in self._capabilities_read
                ):
                    await self._async_fetch_capabilities(vehicle)
            loaded.append(vehicle)
        if failed and len(failed) == len(self._listed):
            raise next(iter(failed.values()))
        self.vehicles = loaded
        self.failed_vins = set(failed)

    @callback
    def _async_remove_stale_devices(self, listed_vins: set[str]) -> None:
        """Remove the devices of cars that left the account."""
        device_registry = dr.async_get(self.hass)
        missed: dict[str, int] = {}
        for device in dr.async_entries_for_config_entry(
            device_registry, self.config_entry.entry_id
        ):
            vins = {value for domain, value in device.identifiers if domain == DOMAIN}
            if not vins or vins & listed_vins:
                continue
            vin = next(iter(vins))
            missed[vin] = self._missed_refreshes.get(vin, 0) + 1
            if missed[vin] < _STALE_AFTER_REFRESHES:
                continue
            del missed[vin]
            _LOGGER.info("Removing %s: it is no longer on the account", device.name)
            self.async_forget_vehicle(vin)
            device_registry.async_remove_device(device.id)
        self._missed_refreshes = missed

    @callback
    def async_forget_vehicle(self, vin: str) -> None:
        """Forget a car whose device is removed; back later, it is set up again."""
        self._seen_vehicles.pop(vin, None)
        self._loaded_vins.discard(vin)
        self._capabilities_read.discard(vin)
        self._list_read_at = None
        ir.async_delete_issue(self.hass, DOMAIN, self._contract_issue_id(vin))

    def _contract_issue_id(self, vin: str) -> str:
        """Return the issue of one car of this entry."""
        # Home Assistant adds the issues to the diagnostics file: no VIN here.
        car = hashlib.sha256(vin.encode()).hexdigest()[:12]
        return f"connect_inactive_{self.config_entry.entry_id}_{car}"

    @callback
    def _async_update_contract_issue(self, vehicle: PorscheVehicle) -> None:
        """Tell the user when a car has no active Porsche Connect contract."""
        issue_id = self._contract_issue_id(vehicle.vin)
        if vehicle.has_porsche_connect:
            if ir.async_get(self.hass).async_get_issue(DOMAIN, issue_id):
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)
                # Entities are created from what the car reports at setup: set
                # it up again now that the contract is back.
                self.hass.config_entries.async_schedule_reload(
                    self.config_entry.entry_id
                )
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue_id,
            config_entry_id=self.config_entry.entry_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="connect_inactive",
            translation_placeholders={
                "vehicle": vehicle.data.get("name") or vehicle.model_name
            },
        )

    @callback
    def async_save_new_token(self) -> None:
        """Store the token if it changed, so that a restart does not log in again."""
        token = self.controller.connection.token
        if (
            isinstance(token, dict)
            and token.get("access_token")
            and token != self._saved_token
        ):
            # A copy: the library updates its own token in place.
            self._saved_token = copy.deepcopy(token)
            async_save_token(self.hass, self.config_entry, self._saved_token)

    @asynccontextmanager
    async def async_command(self) -> AsyncIterator[None]:
        """Run a command: it can renew the token, kept whatever the outcome."""
        try:
            yield
        finally:
            self.async_save_new_token()

    async def _async_update_data(self) -> None:
        """Fetch data from API endpoint."""
        try:
            async with asyncio.timeout(_UPDATE_TIMEOUT):
                if self._vehicle_list_due():
                    await self._async_refresh_vehicle_list()
                await self._async_refresh_vehicles()
            # Out of the way of the start of Home Assistant.
            self.config_entry.async_create_background_task(
                self.hass,
                self._async_refresh_extras(self.vehicles),
                f"{DOMAIN}_extras",
            )

        except PorscheLoginThrottledError as exc:
            # Too many logins: the password is fine, wait for the block to lift.
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="login_throttled",
                retry_after=_LOGIN_THROTTLED_RETRY,
            ) from exc
        except PorscheExceptionError as exc:
            if _is_auth_error(exc):
                raise ConfigEntryAuthFailed(
                    translation_domain=DOMAIN,
                    translation_key="auth_failed",
                    translation_placeholders={"error": str(exc)},
                ) from exc
            if _error_code(exc) in _HTTP_ACCOUNT_BLOCKED:
                raise ConfigEntryError(
                    translation_domain=DOMAIN,
                    translation_key="account_blocked",
                    translation_placeholders={"error": str(exc)},
                ) from exc
            retry_after = None
            if _error_code(exc) == HTTP_TOO_MANY_REQUESTS:
                # Libraries after 2.1.0 pass Porsche's Retry-After on.
                retry_after = max(
                    getattr(exc, "retry_after", None) or 0, DEFAULT_SCAN_INTERVAL
                )
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(exc)},
                retry_after=retry_after,
            ) from exc
        except TimeoutError as exc:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_timeout",
            ) from exc
        finally:
            # Also after a failure: a renewed token must not be lost.
            self.async_save_new_token()

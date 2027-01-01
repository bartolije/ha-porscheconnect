"""Missing data and partial failures must not mislead or lose anything."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_ACCESS_TOKEN, CONF_EMAIL, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.loader import IntegrationNotFound
from pymyporscheconnect.exceptions import (
    PorscheAuthActionRequiredError,
    PorscheExceptionError,
    PorscheLoginThrottledError,
)
from pytest_homeassistant.common import MockConfigEntry

from custom_components.myporscheconnect import (
    _async_adopt_legacy_entry,
    binary_sensor,
    diagnostics,
)
from custom_components.myporscheconnect.const import DOMAIN

from .conftest import TEST_TOKEN, _make_vehicle

ROTATED = {"access_token": "new", "refresh_token": "rotated"}


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _state(hass: HomeAssistant, platform: str, unique_id: str) -> str | None:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    return hass.states.get(entity_id).state if entity_id else None


async def test_nothing_reported_is_unknown(mock_vehicle) -> None:
    """A silent car is neither closed nor free of alerts."""
    mock_vehicle.doors_and_lids = {}
    mock_vehicle.tire_pressures = {}
    values = {
        d.key: d.value_fn(mock_vehicle)
        for d in binary_sensor.SENSOR_TYPES
        if d.value_fn
    }
    assert values == {
        "doors_and_lids": None,
        "tire_pressure_status": None,
        "instrument_cluster_alerts": None,
    }


async def test_entities_appear_when_the_car_reports_more(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_vehicle,
    mock_connection_cls,
    mock_account_cls,
) -> None:
    """Privacy mode at start must not cost entities until a reload."""
    mock_vehicle.has_remote_services = False
    mock_vehicle.ac_charging_current_limit = 16
    mock_vehicle.get_capabilities = AsyncMock(side_effect=PorscheExceptionError(500))
    await _setup(hass, mock_config_entry)
    vin = mock_vehicle.vin
    door = ("binary_sensor", f"{vin}-door_front_left")
    assert _state(hass, *door) is None

    mock_vehicle.has_remote_services = True
    mock_vehicle.data["OPEN_STATE_DOOR_FRONT_LEFT"] = {"isOpen": True}
    await mock_config_entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    assert _state(hass, *door) == "on"
    assert _state(hass, "button", f"{vin}-flash_indicators")
    # Read again after the failure, not given up until the next restart.
    assert mock_vehicle.get_capabilities.await_count == 2


async def test_one_failing_car_keeps_the_others(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_vehicle,
    mock_account,
    mock_connection_cls,
    mock_account_cls,
) -> None:
    other = _make_vehicle()
    other.vin = "WP0ZZZY1ZLSA00002"
    other.data = other.data | {"vin": other.vin}
    other.get_stored_overview = AsyncMock(side_effect=PorscheExceptionError(404))
    mock_account.get_vehicles.return_value = [mock_vehicle, other]
    await _setup(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.LOADED
    coordinator = mock_config_entry.runtime_data
    assert coordinator.vehicles == [mock_vehicle]

    # Read once, then failing: unavailable, not stale.
    other.get_stored_overview = AsyncMock()
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    mileage = ("sensor", f"{other.vin}-mileage")
    assert _state(hass, *mileage) != STATE_UNAVAILABLE
    other.get_stored_overview.side_effect = PorscheExceptionError(404)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _state(hass, *mileage) == STATE_UNAVAILABLE


async def test_vehicle_list_read_every_six_hours(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_account,
    mock_connection_cls,
    mock_account_cls,
    freezer,
) -> None:
    await _setup(hass, mock_config_entry)
    coordinator = mock_config_entry.runtime_data
    await coordinator.async_refresh()
    assert mock_account.get_vehicles.await_count == 1
    freezer.tick(6 * 3600)
    await coordinator.async_refresh()
    assert mock_account.get_vehicles.await_count == 2


async def test_an_empty_list_removes_nothing(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_account,
    mock_connection_cls,
    mock_account_cls,
) -> None:
    await _setup(hass, mock_config_entry)
    registry = er.async_get(hass)
    before = er.async_entries_for_config_entry(registry, mock_config_entry.entry_id)
    mock_account.get_vehicles.return_value = []
    coordinator = mock_config_entry.runtime_data
    for _ in range(3):
        coordinator._list_read_at = None
        await coordinator.async_refresh()
    await hass.async_block_till_done()
    after = er.async_entries_for_config_entry(registry, mock_config_entry.entry_id)
    assert len(after) == len(before)


async def test_renewed_token_kept_after_a_failure(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_account,
    mock_connection_cls,
    mock_account_cls,
) -> None:
    mock_account.connection.token = ROTATED
    mock_account.get_vehicles.side_effect = PorscheExceptionError(500)
    await _setup(hass, mock_config_entry)
    assert mock_config_entry.data[CONF_ACCESS_TOKEN] == ROTATED


async def test_renewed_token_kept_after_a_failed_command(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_account,
    mock_connection_cls,
    mock_account_cls,
) -> None:
    await _setup(hass, mock_config_entry)
    assert mock_config_entry.data[CONF_ACCESS_TOKEN] == TEST_TOKEN
    mock_account.connection.token = ROTATED
    with pytest.raises(PorscheExceptionError):
        async with mock_config_entry.runtime_data.async_command():
            raise PorscheExceptionError(500)
    assert mock_config_entry.data[CONF_ACCESS_TOKEN] == ROTATED


@pytest.mark.parametrize(
    ("error", "delay"),
    [
        (PorscheLoginThrottledError("x"), 6 * 3600),
        (PorscheExceptionError(429), 1920),
        (PorscheExceptionError(500), None),
    ],
)
async def test_backs_off_when_porsche_refuses(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_vehicle,
    mock_connection_cls,
    mock_account_cls,
    error: PorscheExceptionError,
    delay: int | None,
) -> None:
    await _setup(hass, mock_config_entry)
    mock_vehicle.get_stored_overview.side_effect = error
    with pytest.raises(UpdateFailed) as raised:
        await mock_config_entry.runtime_data._async_update_data()
    assert raised.value.retry_after == delay


async def test_throttled_login_is_not_a_wrong_password(
    hass: HomeAssistant, mock_connection_cls
) -> None:
    mock_connection_cls.instance.get_token.side_effect = PorscheLoginThrottledError("x")
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={"email": "a@b.c", "password": "p"},
    )
    assert result["errors"] == {"base": "login_throttled"}


async def test_target_set_on_fresh_profiles(mock_vehicle) -> None:
    from custom_components.myporscheconnect.number import NUMBER_TYPES

    calls: list[str] = []
    mock_vehicle.get_stored_overview = AsyncMock(
        side_effect=lambda: calls.append("read")
    )
    mock_vehicle.remote_services.set_target_soc = AsyncMock(
        side_effect=lambda **_: calls.append("set")
    )
    await NUMBER_TYPES[0].remote_service(mock_vehicle, 80.0)
    assert calls == ["read", "set"]


async def test_diagnostics_of_an_entry_that_did_not_load(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    mock_config_entry.add_to_hass(hass)
    report = await diagnostics.async_get_config_entry_diagnostics(
        hass, mock_config_entry
    )
    assert set(report) == {"entry"}


async def test_take_over_when_the_old_folder_is_gone(hass: HomeAssistant) -> None:
    data = {CONF_EMAIL: "a@b.c"}
    old = MockConfigEntry(domain="porscheconnect", unique_id="a@b.c", data=data)
    new = MockConfigEntry(domain=DOMAIN, unique_id="a@b.c", data=data)
    old.add_to_hass(hass)
    new.add_to_hass(hass)
    registry = er.async_get(hass)
    entity = registry.async_get_or_create(
        "sensor", "porscheconnect", "V-mileage", config_entry=old
    )
    with patch(
        "custom_components.myporscheconnect.async_get_integration",
        AsyncMock(side_effect=IntegrationNotFound("porscheconnect")),
    ):
        await _async_adopt_legacy_entry(hass, new)
    moved = registry.async_get(entity.entity_id)
    assert (moved.platform, moved.config_entry_id) == (DOMAIN, new.entry_id)
    assert hass.config_entries.async_get_entry(old.entry_id) is None


async def test_a_screen_for_the_user_is_not_reported_as_a_bad_password(
    hass: HomeAssistant, mock_connection_cls: Any
) -> None:
    """Porsche wants the app to be used first: say so."""
    mock_connection_cls.instance.get_token = AsyncMock(
        side_effect=PorscheAuthActionRequiredError("mfa")
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
        data={"email": "a@b.c", "password": "p"},
    )
    assert result["errors"] == {"base": "app_action_required"}

"""Hibernation mode, AC charging current limit, recalls and service appointments."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pymyporscheconnect.exceptions import PorscheExceptionError
from pytest_homeassistant.common import MockConfigEntry

from custom_components.myporscheconnect.coordinator import ac_current_limits
from custom_components.myporscheconnect.number import NUMBER_TYPES, PorscheNumber
from custom_components.myporscheconnect.switch import SWITCH_TYPES, PorscheSwitch

AC_LIMIT_COMMAND = {
    "key": "CHARGING_SETTINGS_AC_CURRENT_LIMIT_EDIT",
    "status": {"isEnabled": True},
    "metadata": {
        "supportedAcChargingCurrentLimitsA": [16, 6, 10, 8],
        "maxAcChargingCurrentLimitA": 16,
    },
}


def _vehicle(**overrides) -> SimpleNamespace:
    attrs = {
        "vin": "VIN1",
        "model_name": "Taycan",
        "data": {"name": "Taycan", "modelName": "Taycan", "vin": "VIN1"},
        "has_remote_services": True,
        "hibernation_mode": False,
        "ac_charging_current_limit": 16,
        "capabilities": {"commands": [AC_LIMIT_COMMAND]},
        "remote_services": SimpleNamespace(
            hibernation_on=AsyncMock(),
            hibernation_off=AsyncMock(),
            set_ac_charging_current_limit=AsyncMock(),
        ),
    }
    attrs.update(overrides)
    return SimpleNamespace(**attrs)


def test_ac_current_limits_come_from_the_command_metadata():
    """Sorted, and empty when the command is missing or disabled."""
    assert ac_current_limits(_vehicle()) == [6, 8, 10, 16]
    assert ac_current_limits(_vehicle(capabilities={})) == []
    disabled = {**AC_LIMIT_COMMAND, "status": {"isEnabled": False, "cause": "NOT_SUPPORTED"}}
    assert ac_current_limits(_vehicle(capabilities={"commands": [disabled]})) == []


@pytest.mark.asyncio
async def test_hibernation_switch():
    desc = next(d for d in SWITCH_TYPES if d.key == "hibernation")
    assert desc.is_available(_vehicle()) is True
    # The car does not report the measurement: no switch.
    assert desc.is_available(_vehicle(hibernation_mode=None)) is False
    # A 718 reports it without REMOTE_ACCESS_AUTHORIZATION.
    assert desc.is_available(_vehicle(has_remote_services=False)) is True

    vehicle = _vehicle(hibernation_mode=True)
    switch = PorscheSwitch(MagicMock(), vehicle, desc)
    assert switch.is_on is True
    await switch.async_turn_off()
    vehicle.remote_services.hibernation_off.assert_awaited_once()
    await switch.async_turn_on()
    vehicle.remote_services.hibernation_on.assert_awaited_once()


@pytest.mark.asyncio
async def test_ac_current_limit_number_takes_only_the_values_the_car_accepts():
    desc = next(d for d in NUMBER_TYPES if d.key == "ac_charging_current_limit")
    assert desc.is_available(_vehicle()) is True
    assert desc.is_available(_vehicle(capabilities={})) is False

    vehicle = _vehicle()
    number = PorscheNumber(MagicMock(), vehicle, desc)
    assert (number.native_min_value, number.native_max_value, number.native_value) == (6, 16, 16)

    with pytest.raises(ServiceValidationError) as err:
        await number.async_set_native_value(12)
    assert err.value.translation_placeholders == {"value": "12", "allowed": "6, 8, 10, 16"}
    vehicle.remote_services.set_ac_charging_current_limit.assert_not_awaited()

    await number.async_set_native_value(10)
    vehicle.remote_services.set_ac_charging_current_limit.assert_awaited_once_with(10)


async def _setup(hass: HomeAssistant, entry: MockConfigEntry, account: MagicMock) -> None:
    entry.add_to_hass(hass)
    with (
        patch("custom_components.myporscheconnect.PorscheConnectAccount", return_value=account),
        patch("custom_components.myporscheconnect.Connection", return_value=MagicMock()),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


async def test_recalls_and_next_appointment_sensors(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_account,
    mock_vehicle,
    freezer,
) -> None:
    """Read with Home Assistant's country and language, one pair of sensors per car."""
    freezer.move_to("2026-12-22T12:00:00+00:00")
    hass.config.country = "FR"
    hass.config.language = "en"
    vin = mock_vehicle.vin
    mock_account.get_recall_campaigns.return_value = [
        {"vin": vin, "campaignsCount": 1, "campaigns": [{"id": "AMB1", "description": "Airbag", "remedy": "Replace", "safetyRisk": True, "publicationDate": "2026-12-01"}]},
        {"vin": "OTHER", "campaignsCount": 2, "campaigns": [{}, {}]},
    ]
    mock_account.get_service_appointments.return_value = [
        {"id": "2", "vin": vin, "timeSlot": "2027-02-03T09:00:00+01:00", "dealerDisplayName": "Centre B"},
        {"id": "1", "vin": vin, "timeSlot": "2027-01-10T14:30:00+01:00", "dealerDisplayName": "Centre A"},
        {"id": "0", "vin": vin, "timeSlot": "2026-11-05T09:00:00+01:00", "dealerDisplayName": "Past"},
        {"id": "3", "vin": "OTHER", "timeSlot": "2026-12-20T08:00:00+01:00", "dealerDisplayName": "Elsewhere"},
    ]

    await _setup(hass, mock_config_entry, mock_account)

    mock_account.get_recall_campaigns.assert_awaited_once_with("FR", "en")
    recalls = hass.states.get("sensor.taycan_recall_campaigns")
    assert recalls.state == "1"
    assert recalls.attributes["campaigns"] == [
        {"description": "Airbag", "remedy": "Replace", "safety_risk": True, "publication_date": "2026-12-01"}
    ]
    appointment = hass.states.get("sensor.taycan_next_service_appointment")
    assert appointment.state == "2027-01-10T13:30:00+00:00"
    assert appointment.attributes["dealer"] == "Centre A"


async def test_appointment_without_time_zone_takes_home_assistants(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_account,
    mock_vehicle,
    freezer,
) -> None:
    freezer.move_to("2026-12-22T12:00:00+00:00")
    hass.config.country = "FR"
    await hass.config.async_set_time_zone("Europe/Paris")
    mock_account.get_service_appointments.return_value = [
        {"vin": mock_vehicle.vin, "timeSlot": "2027-01-10T14:30:00"},
        {"vin": mock_vehicle.vin, "timeSlot": "2027-02-03T09:00:00+01:00"},
    ]
    await _setup(hass, mock_config_entry, mock_account)
    state = hass.states.get("sensor.taycan_next_service_appointment")
    assert state.state == "2027-01-10T13:30:00+00:00"


async def _hang(*_args) -> None:
    await asyncio.sleep(30)


@pytest.mark.parametrize(
    "recalls",
    [_hang, AsyncMock(return_value={"message": "maintenance"}), AsyncMock(return_value=None)],
    ids=["slow", "other shape", "nothing"],
)
async def test_after_sales_trouble_does_not_stop_the_cars(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_account,
    recalls,
) -> None:
    hass.config.country = "FR"
    mock_account.get_recall_campaigns = recalls
    with patch("custom_components.myporscheconnect.coordinator._AFTER_SALES_TIMEOUT", 0.05):
        await _setup(hass, mock_config_entry, mock_account)
    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert hass.states.get("lock.taycan_door_lock") is not None
    assert hass.states.get("sensor.taycan_recall_campaigns") is None


async def test_after_sales_skipped_without_country_and_failures_tolerated(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_account,
    freezer,
) -> None:
    """No country: nothing asked. A refused call fails neither the refresh nor the car's sensors."""
    hass.config.country = None
    await _setup(hass, mock_config_entry, mock_account)
    mock_account.get_recall_campaigns.assert_not_awaited()
    assert hass.states.get("sensor.taycan_recall_campaigns") is None

    hass.config.country = "FR"
    mock_account.get_recall_campaigns.side_effect = PorscheExceptionError(403)
    coordinator = mock_config_entry.runtime_data
    freezer.tick(timedelta(hours=6))
    await coordinator._async_update_data()
    mock_account.get_recall_campaigns.assert_awaited_once()
    assert coordinator.after_sales == {}

    # Asked again 6 hours later, not on every refresh.
    await coordinator._async_update_data()
    mock_account.get_recall_campaigns.assert_awaited_once()


async def test_capabilities_read_once_for_a_car_with_an_ac_limit(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_account,
    mock_vehicle,
) -> None:
    mock_vehicle.ac_charging_current_limit = 16
    mock_vehicle.get_capabilities = AsyncMock(side_effect=lambda: setattr(mock_vehicle, "capabilities", {"commands": [AC_LIMIT_COMMAND]}))

    await _setup(hass, mock_config_entry, mock_account)
    await mock_config_entry.runtime_data._async_update_data()

    mock_vehicle.get_capabilities.assert_awaited_once()
    state = hass.states.get("number.taycan_ac_charging_current_limit")
    assert (state.state, state.attributes["min"], state.attributes["max"]) == ("16", 6, 16)

"""Tests for the theft mode and the anti-theft modes (THEFT_STATE, VTS_MODES).

Payloads have the shape the API returns for a 718 with the Porsche Vehicle
Tracking System; the phone number is made up.
"""

from __future__ import annotations

import pytest
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.myporscheconnect.const import DOMAIN

THEFT = {"lastModified": "2026-12-01T07:39:26Z", "isEnabled": False, "socPhoneNumber": "+33100000000"}


def _vts(enabled: str | None = None, ends_at: str | None = None) -> dict:
    modes = []
    for kind in ("FORCED_DISARM", "GARAGE", "TRANSPORT"):
        mode = {"type": kind, "isEnabled": kind == enabled, "maxDuration": 11515}
        if kind == enabled and ends_at:
            mode["endsAt"] = ends_at
        modes.append(mode)
    return {"lastModified": "2026-12-01T07:39:28Z", "list": modes}


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _get(hass: HomeAssistant, platform: str, vin: str, key: str) -> State | None:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{vin}-{key}")
    return hass.states.get(entity_id) if entity_id else None


async def test_no_entity_when_the_car_does_not_report_them(
    hass: HomeAssistant, mock_config_entry, mock_vehicle, mock_connection_cls, mock_account_cls
) -> None:
    """Cars without the tracking system get neither entity."""
    mock_vehicle.data.pop("THEFT_STATE", None)
    mock_vehicle.data.pop("VTS_MODES", None)
    await _setup(hass, mock_config_entry)

    assert _get(hass, "binary_sensor", mock_vehicle.vin, "theft_mode") is None
    assert _get(hass, "sensor", mock_vehicle.vin, "vts_mode") is None


@pytest.mark.parametrize(("enabled", "expected"), [(False, STATE_OFF), (True, STATE_ON)])
async def test_theft_mode(
    hass: HomeAssistant,
    mock_config_entry,
    mock_vehicle,
    mock_connection_cls,
    mock_account_cls,
    enabled: bool,
    expected: str,
) -> None:
    """The theft mode follows THEFT_STATE.isEnabled and carries the security center number."""
    mock_vehicle.data |= {"THEFT_STATE": THEFT | {"isEnabled": enabled}, "VTS_MODES": _vts()}
    await _setup(hass, mock_config_entry)

    state = _get(hass, "binary_sensor", mock_vehicle.vin, "theft_mode")
    assert state.state == expected
    assert state.attributes["soc_phone_number"] == "+33100000000"


@pytest.mark.parametrize(
    ("enabled", "ends_at", "expected"),
    [
        (None, None, "none"),
        ("GARAGE", "2026-12-08T09:00:00Z", "garage"),
        ("TRANSPORT", None, "transport"),
        ("FORCED_DISARM", None, "forced_disarm"),
        ("SOMETHING_NEW", None, STATE_UNKNOWN),
    ],
)
async def test_vts_mode(
    hass: HomeAssistant,
    mock_config_entry,
    mock_vehicle,
    mock_connection_cls,
    mock_account_cls,
    enabled: str | None,
    ends_at: str | None,
    expected: str,
) -> None:
    """The anti-theft mode is the enabled entry of VTS_MODES, with its end time."""
    vts = _vts(enabled, ends_at)
    if enabled == "SOMETHING_NEW":
        vts["list"].append({"type": enabled, "isEnabled": True})
    mock_vehicle.data |= {"THEFT_STATE": THEFT, "VTS_MODES": vts}
    await _setup(hass, mock_config_entry)

    state = _get(hass, "sensor", mock_vehicle.vin, "vts_mode")
    assert state.state == expected
    assert state.attributes["ends_at"] == ends_at
    assert state.attributes["options"] == ["none", "garage", "transport", "forced_disarm"]

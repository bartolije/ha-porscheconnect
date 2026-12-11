"""1.3.0 hands its entries over to myporscheconnect (2.0) once it is installed."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import SOURCE_IMPORT
from homeassistant.core import HomeAssistant
from homeassistant.loader import IntegrationNotFound
from pytest_homeassistant.common import MockConfigEntry

import custom_components.porscheconnect as porscheconnect
from custom_components.porscheconnect.const import DOMAIN


def _new_domain(*, installed: bool):
    side_effect = None if installed else IntegrationNotFound("myporscheconnect")
    return patch(
        "custom_components.porscheconnect.async_get_integration",
        AsyncMock(return_value=SimpleNamespace(), side_effect=side_effect),
    )


async def test_hands_the_entry_over_without_logging_in(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_connection_cls,
    mock_account_cls,
) -> None:
    """With the new domain installed: no login, no platform, an import flow."""
    mock_config_entry.add_to_hass(hass)
    with (
        _new_domain(installed=True),
        patch.object(hass.config_entries.flow, "async_init", AsyncMock()) as init,
        patch.object(hass.config_entries, "async_forward_entry_setups") as forward,
    ):
        await porscheconnect.async_setup_entry(hass, mock_config_entry)
        await hass.async_block_till_done()
    init.assert_awaited_once_with(
        "myporscheconnect",
        context={"source": SOURCE_IMPORT},
        data={"entry_id": mock_config_entry.entry_id},
    )
    forward.assert_not_called()
    mock_connection_cls.assert_not_called()
    mock_account_cls.assert_not_called()
    # Nothing was loaded, so nothing to unload.
    await porscheconnect.async_unload_entry(hass, mock_config_entry)


async def test_actions_left_to_the_new_domain(hass: HomeAssistant) -> None:
    """The actions keep their names in the new domain, not here."""
    with _new_domain(installed=True):
        assert await porscheconnect.async_setup(hass, {})
    assert not hass.services.has_service(DOMAIN, "climatisation_start")
    with _new_domain(installed=False):
        assert await porscheconnect.async_setup(hass, {})
    assert hass.services.has_service(DOMAIN, "climatisation_start")

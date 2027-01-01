"""2.0 renamed the domain porscheconnect -> myporscheconnect: the old entry is taken over."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.const import (
    CONF_ACCESS_TOKEN,
    CONF_EMAIL,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import IntegrationNotFound
from pytest_homeassistant.common import MockConfigEntry

from custom_components.myporscheconnect import _async_adopt_legacy_entry, services
from custom_components.myporscheconnect.const import (
    CONF_LEGACY,
    DOCUMENTATION_URL,
    DOMAIN,
    LEGACY_DOMAIN,
)

EMAIL = "tester@example.com"
VIN = "WP0ZZZY1ZLSA00001"
DATA = {
    CONF_EMAIL: EMAIL,
    CONF_PASSWORD: "hunter2",
    CONF_ACCESS_TOKEN: {"access_token": "abc123", "expires_in": 3600},
}
OLD_FOLDER = Path("/config/custom_components/porscheconnect")


def _legacy_entry(hass: HomeAssistant, data: dict = DATA) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=LEGACY_DOMAIN, unique_id=EMAIL, title="Garage", data=data
    )
    entry.add_to_hass(hass)
    return entry


def _new_entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=EMAIL, data=DATA)
    entry.add_to_hass(hass)
    return entry


def _legacy_integration(
    documentation: str = DOCUMENTATION_URL, folder: Path = OLD_FOLDER
):
    integration = SimpleNamespace(
        is_built_in=False, documentation=documentation, file_path=folder
    )
    return patch(
        "custom_components.myporscheconnect.async_get_integration",
        AsyncMock(return_value=integration),
    )


def _import(hass: HomeAssistant, entry_id: str):
    return hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_IMPORT},
        data={"entry_id": entry_id},
    )


@pytest.fixture
def no_setup():
    with patch(
        "custom_components.myporscheconnect.async_setup_entry", AsyncMock()
    ) as setup:
        yield setup


async def test_import_reuses_the_stored_token(hass: HomeAssistant, no_setup) -> None:
    """No login: the new entry starts from the old one's data."""
    old = _legacy_entry(hass)
    result = await _import(hass, old.entry_id)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Garage"
    assert result["data"] == DATA
    assert result["result"].unique_id == EMAIL


async def test_import_cleans_an_entry_older_than_1_1(
    hass: HomeAssistant, no_setup
) -> None:
    """An entry the user never upgraded: email as typed, polling interval, captcha."""
    old = _legacy_entry(
        hass,
        DATA
        | {CONF_EMAIL: " Tester@Example.com", CONF_SCAN_INTERVAL: 600, "state": "s"},
    )
    result = await _import(hass, old.entry_id)
    assert result["data"] == DATA
    assert result["result"].unique_id == EMAIL


async def test_import_aborts_when_already_taken_over(hass: HomeAssistant) -> None:
    old = _legacy_entry(hass)
    _new_entry(hass)
    result = await _import(hass, old.entry_id)
    assert result["type"] is FlowResultType.ABORT


async def test_import_aborts_when_the_old_entry_is_gone(hass: HomeAssistant) -> None:
    result = await _import(hass, "gone")
    assert result["type"] is FlowResultType.ABORT


def _folder(tmp_path: Path, documentation: str) -> Path:
    folder = tmp_path / LEGACY_DOMAIN
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps({"documentation": documentation}))
    return folder


async def test_moves_devices_and_entities_then_removes_old_entry(
    hass: HomeAssistant, tmp_path: Path
) -> None:
    """Same entity_id (history), same device id (automations), old entry and folder gone."""
    old = _legacy_entry(hass)
    new = _new_entry(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=old.entry_id, identifiers={(LEGACY_DOMAIN, VIN)}
    )
    entity = er.async_get(hass).async_get_or_create(
        "sensor",
        LEGACY_DOMAIN,
        f"{VIN}-mileage",
        config_entry=old,
        device_id=device.id,
        suggested_object_id="garage_mileage",
    )
    folder = _folder(tmp_path, DOCUMENTATION_URL)
    with _legacy_integration(folder=folder):
        await _async_adopt_legacy_entry(hass, new)

    moved = er.async_get(hass).async_get(entity.entity_id)
    assert moved.entity_id == "sensor.garage_mileage"
    assert moved.platform == DOMAIN
    assert moved.unique_id == f"{VIN}-mileage"
    assert moved.config_entry_id == new.entry_id
    assert moved.device_id == device.id
    device = dr.async_get(hass).async_get(device.id)
    assert device.identifiers == {(DOMAIN, VIN)}
    assert device.config_entry_id == new.entry_id
    assert hass.config_entries.async_get_entry(old.entry_id) is None
    assert new.data[CONF_LEGACY] is True
    assert not folder.exists()


async def test_keeps_the_upstream_integration_installed_since_start_up(
    hass: HomeAssistant, tmp_path: Path
) -> None:
    """HA still holds our old manifest, the folder is now CJNE's."""
    folder = _folder(tmp_path, "https://github.com/CJNE/ha-porscheconnect")
    with _legacy_integration(folder=folder):
        await _async_adopt_legacy_entry(hass, _new_entry(hass))
    assert folder.exists()


async def test_another_account_is_left_for_its_own_entry(hass: HomeAssistant) -> None:
    old = _legacy_entry(hass, DATA | {CONF_EMAIL: "other@example.com"})
    new = _new_entry(hass)
    with (
        _legacy_integration(),
        patch("custom_components.myporscheconnect.shutil.rmtree") as rmtree,
    ):
        await _async_adopt_legacy_entry(hass, new)
    assert hass.config_entries.async_get_entry(old.entry_id) is not None
    assert CONF_LEGACY not in new.data
    rmtree.assert_not_called()  # still holds an entry


async def test_leaves_the_upstream_integration_alone(hass: HomeAssistant) -> None:
    """CJNE's integration has the same domain: never touch its entries or folder."""
    old = _legacy_entry(hass)
    new = _new_entry(hass)
    with (
        _legacy_integration("https://github.com/CJNE/ha-porscheconnect"),
        patch("custom_components.myporscheconnect.shutil.rmtree") as rmtree,
    ):
        await _async_adopt_legacy_entry(hass, new)
    assert hass.config_entries.async_get_entry(old.entry_id) is not None
    assert CONF_LEGACY not in new.data
    rmtree.assert_not_called()


async def test_nothing_to_do_without_the_old_folder(hass: HomeAssistant) -> None:
    new = _new_entry(hass)
    with patch(
        "custom_components.myporscheconnect.async_get_integration",
        AsyncMock(side_effect=IntegrationNotFound(LEGACY_DOMAIN)),
    ):
        await _async_adopt_legacy_entry(hass, new)
    assert CONF_LEGACY not in new.data


async def test_old_action_names_work_and_are_described(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """HA must not look for a services.yaml in the gone `porscheconnect` folder."""
    from homeassistant.helpers.service import async_get_all_descriptions

    await services.async_setup_legacy_services(hass)
    assert hass.services.has_service(LEGACY_DOMAIN, "climatisation_start")
    assert hass.services.has_service(LEGACY_DOMAIN, "climatisation_stop")
    descriptions = await async_get_all_descriptions(hass)
    assert "temperature" in descriptions[LEGACY_DOMAIN]["climatisation_start"]["fields"]
    assert "Failed to load services.yaml" not in caplog.text


async def test_old_entry_still_loading_retries_later(hass: HomeAssistant) -> None:
    """The old entry is mid-setup: retry rather than move half of it."""
    from homeassistant.config_entries import OperationNotAllowed
    from homeassistant.exceptions import ConfigEntryNotReady

    old = _legacy_entry(hass)
    new = _new_entry(hass)
    with (
        _legacy_integration(),
        patch.object(
            hass.config_entries,
            "async_unload",
            AsyncMock(side_effect=OperationNotAllowed),
        ),
        pytest.raises(ConfigEntryNotReady),
    ):
        await _async_adopt_legacy_entry(hass, new)
    assert hass.config_entries.async_get_entry(old.entry_id) is not None


async def test_entities_and_device_already_in_the_new_domain_win(
    hass: HomeAssistant,
) -> None:
    """2.0 already created them (e.g. set up before the old folder came back)."""
    old = _legacy_entry(hass)
    new = _new_entry(hass)
    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)
    old_device = device_registry.async_get_or_create(
        config_entry_id=old.entry_id, identifiers={(LEGACY_DOMAIN, VIN)}
    )
    new_device = device_registry.async_get_or_create(
        config_entry_id=new.entry_id, identifiers={(DOMAIN, VIN)}
    )
    old_entity = entity_registry.async_get_or_create(
        "sensor", LEGACY_DOMAIN, f"{VIN}-mileage", config_entry=old
    )
    new_entity = entity_registry.async_get_or_create(
        "sensor", DOMAIN, f"{VIN}-mileage", config_entry=new
    )
    with (
        _legacy_integration(),
        patch("custom_components.myporscheconnect.shutil.rmtree"),
    ):
        await _async_adopt_legacy_entry(hass, new)
    assert entity_registry.async_get(old_entity.entity_id) is None
    assert entity_registry.async_get(new_entity.entity_id) is not None
    assert device_registry.async_get(old_device.id) is None
    assert device_registry.async_get(new_device.id) is not None


async def test_taken_over_entry_registers_the_old_action_names(
    hass: HomeAssistant,
    mock_connection_cls,
    mock_account_cls,
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=EMAIL,
        version=2,
        minor_version=2,
        data=DATA | {CONF_LEGACY: True},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.services.has_service(LEGACY_DOMAIN, "climatisation_start")


async def test_old_action_names_left_to_whoever_has_them(hass: HomeAssistant) -> None:
    """Another integration (the upstream one) already registered them."""

    async def theirs(call) -> None:
        """Stand-in for the other integration's action."""

    hass.services.async_register(LEGACY_DOMAIN, "climatisation_start", theirs)
    await services.async_setup_legacy_services(hass)
    assert not hass.services.has_service(LEGACY_DOMAIN, "climatisation_stop")

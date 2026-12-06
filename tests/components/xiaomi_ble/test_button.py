"""Test Xiaomi BLE buttons."""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch

from bleak.exc import BleakError
from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.bluetooth import (
    inject_bluetooth_service_info_bleak,
)
from xiaomi_ble import XiaomiBluetoothDeviceData

from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS
from homeassistant.components.xiaomi_ble.const import DOMAIN
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from . import make_advertisement

LYWSD02_ADDRESS = "A4:C1:38:B4:94:4C"
LYWSD02_PAYLOAD = b"P0[\x04\x03L\x94\xb48\xc1\xa4\r\x10\x04\x10\x01\xea\x01"
LYWSDCGQ_ADDRESS = "58:2D:34:3B:2E:BF"
LYWSDCGQ_PAYLOAD = b"P \xaa\x01\xa3\xbf.;4-X\r\x10\x04\xb4\x00\x95\x02\n\x10\x01;"

SET_TIME_ENTITY_ID = "button.temperature_humidity_sensor_944c_set_date_time"


async def _setup_entry(hass: HomeAssistant, address: str) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=address)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _press(hass: HomeAssistant) -> None:
    await hass.services.async_call(
        BUTTON_DOMAIN,
        SERVICE_PRESS,
        {ATTR_ENTITY_ID: SET_TIME_ENTITY_ID},
        blocking=True,
    )


async def test_set_time(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Test the set time button sends the Home Assistant local time."""
    await hass.config.async_set_time_zone("Asia/Kolkata")
    freezer.move_to("2024-01-02 03:04:05+00:00")
    entry = await _setup_entry(hass, LYWSD02_ADDRESS)

    inject_bluetooth_service_info_bleak(
        hass, make_advertisement(LYWSD02_ADDRESS, LYWSD02_PAYLOAD)
    )
    await hass.async_block_till_done()

    state = hass.states.get(SET_TIME_ENTITY_ID)
    assert state is not None
    assert state.state == STATE_UNKNOWN

    with patch.object(
        XiaomiBluetoothDeviceData, "async_set_time", AsyncMock()
    ) as mock_set_time:
        await _press(hass)

    mock_set_time.assert_awaited_once()
    ble_device, dt = mock_set_time.await_args.args
    assert ble_device.address == LYWSD02_ADDRESS
    assert isinstance(dt, datetime)
    assert dt.utcoffset() == timedelta(hours=5, minutes=30)
    assert (
        dt.timestamp()
        == datetime.fromisoformat("2024-01-02T03:04:05+00:00").timestamp()
    )

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_no_button_for_other_devices(hass: HomeAssistant) -> None:
    """Test devices that have no clock get no button."""
    entry = await _setup_entry(hass, LYWSDCGQ_ADDRESS)

    inject_bluetooth_service_info_bleak(
        hass, make_advertisement(LYWSDCGQ_ADDRESS, LYWSDCGQ_PAYLOAD)
    )
    await hass.async_block_till_done()

    assert hass.states.async_all("sensor")
    assert not hass.states.async_all(BUTTON_DOMAIN)

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_set_time_no_connectable_adapter(hass: HomeAssistant) -> None:
    """Test pressing the button when only passive scanners hear the device."""
    entry = await _setup_entry(hass, LYWSD02_ADDRESS)

    inject_bluetooth_service_info_bleak(
        hass, make_advertisement(LYWSD02_ADDRESS, LYWSD02_PAYLOAD, connectable=False)
    )
    await hass.async_block_till_done()

    with (
        patch.object(
            XiaomiBluetoothDeviceData, "async_set_time", AsyncMock()
        ) as mock_set_time,
        pytest.raises(HomeAssistantError) as exc_info,
    ):
        await _press(hass)

    assert exc_info.value.translation_key == "no_connectable_adapter"
    mock_set_time.assert_not_awaited()

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


@pytest.mark.parametrize("error", [BleakError("write failed"), TimeoutError()])
async def test_set_time_fails(hass: HomeAssistant, error: Exception) -> None:
    """Test a connection or write error is reported to the user."""
    entry = await _setup_entry(hass, LYWSD02_ADDRESS)

    inject_bluetooth_service_info_bleak(
        hass, make_advertisement(LYWSD02_ADDRESS, LYWSD02_PAYLOAD)
    )
    await hass.async_block_till_done()

    with (
        patch.object(
            XiaomiBluetoothDeviceData, "async_set_time", AsyncMock(side_effect=error)
        ),
        pytest.raises(HomeAssistantError) as exc_info,
    ):
        await _press(hass)

    assert exc_info.value.translation_key == "set_time_failed"

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

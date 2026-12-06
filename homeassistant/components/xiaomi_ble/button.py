"""Support for Xiaomi BLE buttons."""

from functools import partial
from typing import override

from bleak.exc import BleakError
from xiaomi_ble import SensorUpdate, XiaomiBluetoothDeviceData

from homeassistant.components.bluetooth import async_ble_device_from_address
from homeassistant.components.bluetooth.passive_update_processor import (
    PassiveBluetoothDataUpdate,
    PassiveBluetoothEntityKey,
    PassiveBluetoothProcessorEntity,
)
from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.sensor import sensor_device_info_to_hass_device_info
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import XiaomiPassiveBluetoothDataProcessor
from .types import XiaomiBLEConfigEntry

# Each button press opens a GATT connection to the device
PARALLEL_UPDATES = 1

SET_TIME_DESCRIPTION = ButtonEntityDescription(
    key="set_time",
    translation_key="set_time",
    entity_category=EntityCategory.CONFIG,
)
SET_TIME_ENTITY_KEY = PassiveBluetoothEntityKey(SET_TIME_DESCRIPTION.key, None)


def sensor_update_to_bluetooth_data_update(
    device_data: XiaomiBluetoothDeviceData, sensor_update: SensorUpdate
) -> PassiveBluetoothDataUpdate[None]:
    """Convert a sensor update to a bluetooth data update for buttons."""
    update: PassiveBluetoothDataUpdate[None] = PassiveBluetoothDataUpdate(
        devices={
            device_id: sensor_device_info_to_hass_device_info(device_info)
            for device_id, device_info in sensor_update.devices.items()
        },
    )
    if device_data.supports_set_time:
        update.entity_descriptions[SET_TIME_ENTITY_KEY] = SET_TIME_DESCRIPTION
        update.entity_data[SET_TIME_ENTITY_KEY] = None
    return update


async def async_setup_entry(
    hass: HomeAssistant,
    entry: XiaomiBLEConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Xiaomi BLE buttons."""
    coordinator = entry.runtime_data
    processor = XiaomiPassiveBluetoothDataProcessor[None](
        partial(sensor_update_to_bluetooth_data_update, coordinator.device_data)
    )
    entry.async_on_unload(
        processor.async_add_entities_listener(
            XiaomiBluetoothButtonEntity, async_add_entities
        )
    )
    entry.async_on_unload(
        coordinator.async_register_processor(processor, ButtonEntityDescription)
    )


class XiaomiBluetoothButtonEntity(
    PassiveBluetoothProcessorEntity[XiaomiPassiveBluetoothDataProcessor[None]],
    ButtonEntity,
):
    """Representation of a Xiaomi BLE button."""

    @override
    async def async_press(self) -> None:
        """Set the time on the device to the current Home Assistant time."""
        coordinator = self.processor.coordinator
        address = coordinator.address
        ble_device = async_ble_device_from_address(self.hass, address, connectable=True)
        if ble_device is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="no_connectable_adapter",
                translation_placeholders={"address": address},
            )
        try:
            await coordinator.device_data.async_set_time(ble_device, dt_util.now())
        except (BleakError, TimeoutError) as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="set_time_failed",
                translation_placeholders={"address": address, "error": str(err)},
            ) from err

"""Range-hood master power switch entity."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEVICE_KIND_RANGE_HOOD, SID_POWER_SWITCH
from .coordinator import FotileDataUpdateCoordinator
from .core.mapping import to_bool
from .entity import FotileEntity

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create a power switch for every range hood exposing PowerSwitch."""
    coordinator: FotileDataUpdateCoordinator = entry.runtime_data

    entities = [
        FotileHoodPowerSwitch(coordinator, device)
        for device in coordinator.selected_devices.values()
        if DEVICE_KIND_RANGE_HOOD in device.kinds
        and device.supports_service(SID_POWER_SWITCH)
    ]
    if entities:
        _LOGGER.debug("Adding %d hood power switch entity(ies)", len(entities))
        async_add_entities(entities)


class FotileHoodPowerSwitch(FotileEntity, SwitchEntity):
    """Master power (PowerSwitch) of a range hood.

    Kept separate from the fan entity: the hood can be powered while the motor
    stays in standby (FanLevel 0), and HA's fan contract treats percentage 0
    as "off". A dedicated switch makes the power state unambiguous.
    """

    _attr_translation_key = "power"
    _attr_icon = "mdi:power"

    def __init__(
        self, coordinator: FotileDataUpdateCoordinator, device: Any
    ) -> None:
        super().__init__(coordinator, device, "power")

    @property
    def is_on(self) -> bool | None:
        return self._state_with_pending("power", to_bool)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_set_power(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_set_power(False)

    async def _async_set_power(self, on: bool) -> None:
        if on:
            await self.async_execute_command(
                self.coordinator.client.turn_on(
                    self._device.device_id, self._device.product_id or None
                )
            )
        else:
            await self.async_execute_command(
                self.coordinator.client.turn_off(
                    self._device.device_id, self._device.product_id or None
                )
            )

        self._set_pending_state("power", on)
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()

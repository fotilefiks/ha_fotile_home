"""Range-hood fan entity (power + FanLevel)."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DEVICE_KIND_RANGE_HOOD,
    FAN_LEVEL_AUTO,
    FAN_LEVEL_HIGH,
    FAN_LEVEL_LOW,
    FAN_LEVEL_STANDBY,
)
from .coordinator import FotileDataUpdateCoordinator
from .core.mapping import to_bool, to_int
from .entity import FotileEntity

_LOGGER = logging.getLogger(__name__)

# FanLevel(1..3) -> HA percentage. Standby (0) is treated as off.
LEVEL_TO_PERCENTAGE: dict[int, int] = {
    FAN_LEVEL_LOW: 33,
    FAN_LEVEL_AUTO: 67,
    FAN_LEVEL_HIGH: 100,
}
PERCENTAGE_TO_LEVEL: dict[int, int] = {v: k for k, v in LEVEL_TO_PERCENTAGE.items()}


def _nearest_level(percentage: int) -> int:
    if percentage <= 0:
        return FAN_LEVEL_STANDBY
    nearest = min(PERCENTAGE_TO_LEVEL, key=lambda p: abs(p - percentage))
    return PERCENTAGE_TO_LEVEL[nearest]


def _level_to_percentage(value: Any) -> int | None:
    """Convert a raw FanLevel value to a HA percentage."""
    level = to_int(value)
    if level is None:
        return None
    if level == FAN_LEVEL_STANDBY:
        return 0
    return LEVEL_TO_PERCENTAGE.get(level)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: FotileDataUpdateCoordinator = entry.runtime_data

    entities = [
        FotileRangeHoodFan(coordinator, device)
        for device in coordinator.selected_devices.values()
        if DEVICE_KIND_RANGE_HOOD in device.kinds
    ]
    if entities:
        _LOGGER.debug("Adding %d range hood fan entity(ies)", len(entities))
        async_add_entities(entities)


class FotileRangeHoodFan(FotileEntity, FanEntity):
    """Range-hood fan: power + 3 speed levels (low/auto/high)."""

    _attr_supported_features = (
        FanEntityFeature.SET_SPEED
        | FanEntityFeature.TURN_ON
        | FanEntityFeature.TURN_OFF
    )
    _attr_speed_count = 3
    _attr_translation_key = "range_hood"
    _attr_icon = "mdi:fan"

    def __init__(
        self, coordinator: FotileDataUpdateCoordinator, device: Any
    ) -> None:
        super().__init__(coordinator, device, "fan")

    @property
    def is_on(self) -> bool | None:
        """True while the fan runs (percentage > 0).

        Main power is a separate switch entity; standby (0) means the fan is
        off even if the hood itself is still powered.
        """
        percentage = self.percentage
        if percentage is None:
            return None
        return percentage > 0

    @property
    def percentage(self) -> int | None:
        return self._state_with_pending("fan_level", _level_to_percentage)

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        prod_id = self._device.product_id or None
        current = _level_to_percentage(self._device.get_status_value("fan_level"))

        if percentage is not None:
            level = _nearest_level(percentage)
            if level == FAN_LEVEL_STANDBY:
                level = FAN_LEVEL_LOW
            # Always ensure the main power is on before setting a level.
            if not to_bool(self._device.get_status_value("power"), default=False):
                await self.async_execute_command(
                    self.coordinator.client.turn_on(self._device.device_id, prod_id)
                )
            await self.async_execute_command(
                self.coordinator.client.set_fan_level(
                    self._device.device_id, level, prod_id
                )
            )
            expected = LEVEL_TO_PERCENTAGE.get(level, percentage)
        else:
            await self.async_execute_command(
                self.coordinator.client.turn_on(self._device.device_id, prod_id)
            )
            if (current or 0) == 0:
                await self.async_execute_command(
                    self.coordinator.client.set_fan_level(
                        self._device.device_id, FAN_LEVEL_LOW, prod_id
                    )
                )
                expected = LEVEL_TO_PERCENTAGE[FAN_LEVEL_LOW]
            else:
                expected = current

        self._set_pending_state("fan_level", expected)
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop the fan (standby) but keep the hood powered for the light."""
        await self.async_execute_command(
            self.coordinator.client.set_fan_level(
                self._device.device_id,
                FAN_LEVEL_STANDBY,
                self._device.product_id or None,
            )
        )
        self._set_pending_state("fan_level", 0)
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()

    async def async_set_percentage(self, percentage: int) -> None:
        prod_id = self._device.product_id or None

        if percentage == 0:
            await self.async_turn_off()
            return

        level = _nearest_level(percentage)
        if level == FAN_LEVEL_STANDBY:
            level = FAN_LEVEL_LOW

        if not to_bool(self._device.get_status_value("power"), default=False):
            await self.async_execute_command(
                self.coordinator.client.turn_on(self._device.device_id, prod_id)
            )
        await self.async_execute_command(
            self.coordinator.client.set_fan_level(
                self._device.device_id, level, prod_id
            )
        )
        self._set_pending_state(
            "fan_level", LEVEL_TO_PERCENTAGE.get(level, percentage)
        )
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()

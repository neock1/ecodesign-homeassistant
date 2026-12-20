"""Water heater entity for EcoDesign."""

from __future__ import annotations

from typing import Any

from homeassistant.components.water_heater import (
    WaterHeaterEntity,
    WaterHeaterEntityFeature,
)
from homeassistant.const import ATTR_TEMPERATURE, PRECISION_TENTHS, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import HR_OPERATING_MODE, HR_T_MAX, HR_T_SETPOINT, IR_T2_WATER, OPERATING_MODES
from .coordinator import EcodesignConfigEntry, EcodesignCoordinator
from .entity import EcodesignEntity

PARALLEL_UPDATES = 1
DEFAULT_MAX_TEMP = 62
MIN_TEMP = 5


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcodesignConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the water heater."""
    async_add_entities([EcodesignWaterHeater(entry.runtime_data)])


class EcodesignWaterHeater(EcodesignEntity, WaterHeaterEntity):
    """The hot water tank."""

    _attr_name = None
    _attr_translation_key = "water_heater"
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_precision = PRECISION_TENTHS
    _attr_target_temperature_step = 1
    _attr_operation_list = list(OPERATING_MODES.values())
    _attr_supported_features = (
        WaterHeaterEntityFeature.TARGET_TEMPERATURE
        | WaterHeaterEntityFeature.OPERATION_MODE
        | WaterHeaterEntityFeature.ON_OFF
    )
    _attr_min_temp = MIN_TEMP

    def __init__(self, coordinator: EcodesignCoordinator) -> None:
        """Initialize."""
        super().__init__(coordinator, "water_heater")
        self._last_on_mode = coordinator.holding(HR_OPERATING_MODE) or 1

    @callback
    def _handle_coordinator_update(self) -> None:
        if mode := self.coordinator.holding(HR_OPERATING_MODE):
            self._last_on_mode = mode
        super()._handle_coordinator_update()

    @property
    def current_temperature(self) -> float | None:
        """Return the water temperature."""
        value = self.coordinator.input(IR_T2_WATER)
        return None if value is None else value / 10

    @property
    def target_temperature(self) -> float | None:
        """Return the setpoint."""
        return self.coordinator.holding(HR_T_SETPOINT)

    @property
    def max_temp(self) -> float:
        """Return the configured maximum temperature."""
        return self.coordinator.holding(HR_T_MAX) or DEFAULT_MAX_TEMP

    @property
    def current_operation(self) -> str | None:
        """Return the operating mode."""
        value = self.coordinator.holding(HR_OPERATING_MODE)
        return None if value is None else OPERATING_MODES.get(value)

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set the setpoint."""
        if (temperature := kwargs.get(ATTR_TEMPERATURE)) is not None:
            await self.coordinator.async_write(HR_T_SETPOINT, round(temperature))

    async def async_set_operation_mode(self, operation_mode: str) -> None:
        """Set the operating mode."""
        for value, key in OPERATING_MODES.items():
            if key == operation_mode:
                await self.coordinator.async_write(HR_OPERATING_MODE, value)
                return

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on with the last used mode."""
        await self.coordinator.async_write(HR_OPERATING_MODE, self._last_on_mode)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off."""
        await self.coordinator.async_write(HR_OPERATING_MODE, 0)

"""Buttons for EcoDesign."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CALIBRATION_MIN_SAMPLES, CONF_HOUSE_POWER_ENTITY, DOMAIN
from .coordinator import EcodesignConfigEntry, EcodesignCoordinator
from .entity import EcodesignEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcodesignConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the button."""
    buttons: list[ButtonEntity] = [EcodesignSyncClockButton(entry.runtime_data)]
    if entry.options.get(CONF_HOUSE_POWER_ENTITY):
        buttons.append(EcodesignApplyCalibrationButton(entry.runtime_data))
    async_add_entities(buttons)


class EcodesignSyncClockButton(EcodesignEntity, ButtonEntity):
    """Set the device clock to Home Assistant's local time."""

    _attr_translation_key = "sync_clock"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: EcodesignCoordinator) -> None:
        """Initialize."""
        super().__init__(coordinator, "sync_clock")

    async def async_press(self) -> None:
        """Write the current local time to the device."""
        await self.coordinator.async_sync_clock()


class EcodesignApplyCalibrationButton(EcodesignEntity, ButtonEntity):
    """Use the measured compressor and heating element power from now on."""

    _attr_translation_key = "apply_calibration"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: EcodesignCoordinator) -> None:
        """Initialize."""
        super().__init__(coordinator, "apply_calibration")

    async def async_press(self) -> None:
        """Write the measured values into the options (this reloads the entry)."""
        options = self.coordinator.energy.calibrated_options()
        if options is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="not_enough_measurements",
                translation_placeholders={"count": str(CALIBRATION_MIN_SAMPLES)},
            )
        self.hass.config_entries.async_update_entry(self.coordinator.config_entry, options=options)

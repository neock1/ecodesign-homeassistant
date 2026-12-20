"""Button to set the EcoDesign device clock."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import EcodesignConfigEntry, EcodesignCoordinator
from .entity import EcodesignEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcodesignConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the button."""
    async_add_entities([EcodesignSyncClockButton(entry.runtime_data)])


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

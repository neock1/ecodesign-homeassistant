"""Switches for EcoDesign."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import HR_ANODE, HR_BOOST, HR_TIMER
from .coordinator import EcodesignConfigEntry, EcodesignCoordinator
from .entity import EcodesignEntity

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class EcodesignSwitchDescription(SwitchEntityDescription):
    """Describes a switch backed by a holding register."""

    address: int


SWITCHES: tuple[EcodesignSwitchDescription, ...] = (
    EcodesignSwitchDescription(key="boost", translation_key="boost", address=HR_BOOST),
    EcodesignSwitchDescription(key="timer", translation_key="timer", address=HR_TIMER),
    EcodesignSwitchDescription(
        key="anode",
        translation_key="anode",
        address=HR_ANODE,
        entity_category=EntityCategory.CONFIG,
        entity_registry_enabled_default=False,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcodesignConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up switches."""
    coordinator = entry.runtime_data
    async_add_entities(EcodesignSwitch(coordinator, d) for d in SWITCHES)


class EcodesignSwitch(EcodesignEntity, SwitchEntity):
    """A switch backed by a holding register."""

    entity_description: EcodesignSwitchDescription

    def __init__(
        self, coordinator: EcodesignCoordinator, description: EcodesignSwitchDescription
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Return the state."""
        value = self.coordinator.holding(self.entity_description.address)
        return None if value is None else value != 0

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on."""
        await self.coordinator.async_write(self.entity_description.address, 1)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off."""
        await self.coordinator.async_write(self.entity_description.address, 0)

"""Time entities for the EcoDesign heat pump timer window."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time

from homeassistant.components.time import TimeEntity, TimeEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import HR_START_HOUR, HR_START_MIN, HR_STOP_HOUR, HR_STOP_MIN
from .coordinator import EcodesignConfigEntry, EcodesignCoordinator
from .entity import EcodesignEntity

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class EcodesignTimeDescription(TimeEntityDescription):
    """Describes a time made of an hour and a minute register."""

    hour_address: int
    minute_address: int


TIMES: tuple[EcodesignTimeDescription, ...] = (
    EcodesignTimeDescription(
        key="timer_start",
        translation_key="timer_start",
        hour_address=HR_START_HOUR,
        minute_address=HR_START_MIN,
    ),
    EcodesignTimeDescription(
        key="timer_stop",
        translation_key="timer_stop",
        hour_address=HR_STOP_HOUR,
        minute_address=HR_STOP_MIN,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcodesignConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up time entities."""
    coordinator = entry.runtime_data
    async_add_entities(EcodesignTime(coordinator, d) for d in TIMES)


class EcodesignTime(EcodesignEntity, TimeEntity):
    """Heat pump timer start or stop time."""

    entity_description: EcodesignTimeDescription

    def __init__(
        self, coordinator: EcodesignCoordinator, description: EcodesignTimeDescription
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> time | None:
        """Return the time."""
        hour = self.coordinator.holding(self.entity_description.hour_address)
        minute = self.coordinator.holding(self.entity_description.minute_address)
        if hour is None or minute is None:
            return None
        try:
            return time(hour, minute)
        except ValueError:
            return None

    async def async_set_value(self, value: time) -> None:
        """Write hour and minute."""
        await self.coordinator.async_write(self.entity_description.hour_address, value.hour)
        await self.coordinator.async_write(self.entity_description.minute_address, value.minute)

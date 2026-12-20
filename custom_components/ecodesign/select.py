"""Selects for EcoDesign."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    DEFROST_OPTIONS,
    DOMAIN,
    FAN_PAUSE_OPTIONS,
    FAN_SPEED_AC_OPTIONS,
    FAN_SPEED_EC_OPTIONS,
    HOLIDAY_OPTIONS,
    HR_DEFROST,
    HR_FAN_PAUSE,
    HR_FAN_SPEED_HP,
    HR_FAN_TYPE,
    HR_HOLIDAY,
    HR_LANGUAGE,
    HR_LEGIONELLA,
    HR_OPERATING_MODE,
    HR_PV_MODE,
    HR_VENTILATION,
    LANGUAGE_OPTIONS,
    LEGIONELLA_OPTIONS,
    OPERATING_MODES,
    PV_MODE_OPTIONS,
    VENTILATION_OPTIONS,
)
from .coordinator import EcodesignConfigEntry, EcodesignCoordinator
from .entity import EcodesignEntity

PARALLEL_UPDATES = 1


def _fan_speed_options(coordinator: EcodesignCoordinator) -> dict[int, str]:
    if coordinator.holding(HR_FAN_TYPE) == 0:
        return FAN_SPEED_AC_OPTIONS
    return FAN_SPEED_EC_OPTIONS


@dataclass(frozen=True, kw_only=True)
class EcodesignSelectDescription(SelectEntityDescription):
    """Describes a select backed by a holding register."""

    address: int
    value_map: dict[int, str] | None = None
    value_map_fn: Callable[[EcodesignCoordinator], dict[int, str]] | None = None


SELECTS: tuple[EcodesignSelectDescription, ...] = (
    EcodesignSelectDescription(
        key="operating_mode",
        translation_key="operating_mode",
        address=HR_OPERATING_MODE,
        value_map=OPERATING_MODES,
    ),
    EcodesignSelectDescription(
        key="pv_mode",
        translation_key="pv_mode",
        address=HR_PV_MODE,
        value_map=PV_MODE_OPTIONS,
    ),
    EcodesignSelectDescription(
        key="ventilation",
        translation_key="ventilation",
        address=HR_VENTILATION,
        value_map=VENTILATION_OPTIONS,
    ),
    EcodesignSelectDescription(
        key="fan_speed_heat_pump",
        translation_key="fan_speed_heat_pump",
        address=HR_FAN_SPEED_HP,
        value_map_fn=_fan_speed_options,
    ),
    EcodesignSelectDescription(
        key="holiday",
        translation_key="holiday",
        address=HR_HOLIDAY,
        value_map=HOLIDAY_OPTIONS,
    ),
    EcodesignSelectDescription(
        key="legionella",
        translation_key="legionella",
        address=HR_LEGIONELLA,
        value_map=LEGIONELLA_OPTIONS,
        entity_category=EntityCategory.CONFIG,
    ),
    EcodesignSelectDescription(
        key="fan_pause",
        translation_key="fan_pause",
        address=HR_FAN_PAUSE,
        value_map=FAN_PAUSE_OPTIONS,
        entity_category=EntityCategory.CONFIG,
    ),
    EcodesignSelectDescription(
        key="language",
        translation_key="language",
        address=HR_LANGUAGE,
        value_map=LANGUAGE_OPTIONS,
        entity_category=EntityCategory.CONFIG,
        entity_registry_enabled_default=False,
    ),
    EcodesignSelectDescription(
        # The manual says not to change this; shipped disabled.
        key="defrost",
        translation_key="defrost",
        address=HR_DEFROST,
        value_map=DEFROST_OPTIONS,
        entity_category=EntityCategory.CONFIG,
        entity_registry_enabled_default=False,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcodesignConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up selects."""
    coordinator = entry.runtime_data
    async_add_entities(EcodesignSelect(coordinator, d) for d in SELECTS)


class EcodesignSelect(EcodesignEntity, SelectEntity):
    """A select backed by a holding register."""

    entity_description: EcodesignSelectDescription

    def __init__(
        self, coordinator: EcodesignCoordinator, description: EcodesignSelectDescription
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def _value_map(self) -> dict[int, str]:
        desc = self.entity_description
        if desc.value_map_fn is not None:
            return desc.value_map_fn(self.coordinator)
        assert desc.value_map is not None
        return desc.value_map

    @property
    def options(self) -> list[str]:
        """Return the options."""
        return list(self._value_map.values())

    @property
    def current_option(self) -> str | None:
        """Return the selected option."""
        value = self.coordinator.holding(self.entity_description.address)
        return None if value is None else self._value_map.get(value)

    async def async_select_option(self, option: str) -> None:
        """Write the selected option."""
        for value, key in self._value_map.items():
            if key == option:
                await self.coordinator.async_write(self.entity_description.address, value)
                return
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_option",
            translation_placeholders={"option": option},
        )

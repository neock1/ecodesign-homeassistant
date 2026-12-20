"""Numbers for EcoDesign."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    EC_ONLY_KEYS,
    HR_EC_LEVEL1,
    HR_EC_LEVEL2,
    HR_EC_LEVEL3,
    HR_HOLIDAY_DAYS,
    HR_LEGIONELLA_DAYS,
    HR_T2_MIN,
    HR_T_MAX,
    HR_T_MIN,
    HR_T_MIN_RL,
    HR_T_PV_EL,
    HR_T_PV_HP,
    HR_T_SETPOINT,
)
from .coordinator import EcodesignConfigEntry, EcodesignCoordinator
from .entity import EcodesignEntity

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class EcodesignNumberDescription(NumberEntityDescription):
    """Describes a number backed by a holding register."""

    address: int


def _temp(key: str, address: int, maximum: float = 62, **kwargs) -> EcodesignNumberDescription:
    return EcodesignNumberDescription(
        key=key,
        translation_key=key,
        address=address,
        device_class=NumberDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        native_min_value=5,
        native_max_value=maximum,
        native_step=1,
        mode=NumberMode.BOX,
        **kwargs,
    )


def _percent(key: str, address: int) -> EcodesignNumberDescription:
    return EcodesignNumberDescription(
        key=key,
        translation_key=key,
        address=address,
        native_unit_of_measurement=PERCENTAGE,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        entity_category=EntityCategory.CONFIG,
    )


NUMBERS: tuple[EcodesignNumberDescription, ...] = (
    _temp("target_temperature", HR_T_SETPOINT),
    _temp("pv_temperature_heat_pump", HR_T_PV_HP),
    _temp("pv_temperature_electric", HR_T_PV_EL),
    _temp("min_temperature_second_source", HR_T_MIN, entity_category=EntityCategory.CONFIG),
    _temp("frost_protection_temperature", HR_T2_MIN, entity_category=EntityCategory.CONFIG),
    _temp("min_return_temperature", HR_T_MIN_RL, maximum=20, entity_category=EntityCategory.CONFIG),
    _temp("max_temperature", HR_T_MAX, entity_category=EntityCategory.CONFIG),
    EcodesignNumberDescription(
        key="holiday_days",
        translation_key="holiday_days",
        address=HR_HOLIDAY_DAYS,
        native_unit_of_measurement=UnitOfTime.DAYS,
        native_min_value=1,
        native_max_value=99,
        native_step=1,
        mode=NumberMode.BOX,
    ),
    EcodesignNumberDescription(
        key="legionella_interval",
        translation_key="legionella_interval",
        address=HR_LEGIONELLA_DAYS,
        native_unit_of_measurement=UnitOfTime.DAYS,
        native_min_value=3,
        native_max_value=14,
        native_step=1,
        entity_category=EntityCategory.CONFIG,
    ),
    _percent("ec_fan_level_1", HR_EC_LEVEL1),
    _percent("ec_fan_level_2", HR_EC_LEVEL2),
    _percent("ec_fan_level_3", HR_EC_LEVEL3),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcodesignConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up numbers."""
    coordinator = entry.runtime_data
    async_add_entities(
        EcodesignNumber(coordinator, d)
        for d in NUMBERS
        if not (coordinator.has_ac_fan and d.key in EC_ONLY_KEYS)
    )


class EcodesignNumber(EcodesignEntity, NumberEntity):
    """A number backed by a holding register."""

    entity_description: EcodesignNumberDescription

    def __init__(
        self, coordinator: EcodesignCoordinator, description: EcodesignNumberDescription
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | None:
        """Return the value."""
        return self.coordinator.holding(self.entity_description.address)

    async def async_set_native_value(self, value: float) -> None:
        """Write the value."""
        await self.coordinator.async_write(self.entity_description.address, round(value))

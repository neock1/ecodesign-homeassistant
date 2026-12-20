"""Binary sensors for EcoDesign."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    IR_ALARM,
    IR_PRESSOSTAT,
    IR_PV_CONTACT,
    IR_RELAY_BOILER,
    IR_RELAY_COMPRESSOR,
    IR_RELAY_CONDENSER,
    IR_RELAY_FAN,
    IR_RELAY_HEATING_ELEMENT,
    IR_RELAY_SOLENOID_VALVE,
)
from .coordinator import EcodesignConfigEntry, EcodesignCoordinator
from .entity import EcodesignEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class EcodesignBinarySensorDescription(BinarySensorEntityDescription):
    """Describes an EcoDesign binary sensor backed by an input register."""

    address: int


BINARY_SENSORS: tuple[EcodesignBinarySensorDescription, ...] = (
    EcodesignBinarySensorDescription(
        key="compressor",
        translation_key="compressor",
        address=IR_RELAY_COMPRESSOR,
        device_class=BinarySensorDeviceClass.RUNNING,
    ),
    EcodesignBinarySensorDescription(
        key="heating_element",
        translation_key="heating_element",
        address=IR_RELAY_HEATING_ELEMENT,
        device_class=BinarySensorDeviceClass.RUNNING,
    ),
    EcodesignBinarySensorDescription(
        key="boiler",
        translation_key="boiler",
        address=IR_RELAY_BOILER,
        device_class=BinarySensorDeviceClass.RUNNING,
    ),
    EcodesignBinarySensorDescription(
        key="solenoid_valve",
        translation_key="solenoid_valve",
        address=IR_RELAY_SOLENOID_VALVE,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    EcodesignBinarySensorDescription(
        key="relay_condenser",
        translation_key="relay_condenser",
        address=IR_RELAY_CONDENSER,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    EcodesignBinarySensorDescription(
        key="relay_fan",
        translation_key="relay_fan",
        address=IR_RELAY_FAN,
        device_class=BinarySensorDeviceClass.RUNNING,
    ),
    EcodesignBinarySensorDescription(
        key="pressostat",
        translation_key="pressostat",
        address=IR_PRESSOSTAT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    EcodesignBinarySensorDescription(
        key="pv_contact",
        translation_key="pv_contact",
        address=IR_PV_CONTACT,
    ),
    EcodesignBinarySensorDescription(
        key="alarm",
        translation_key="alarm",
        address=IR_ALARM,
        device_class=BinarySensorDeviceClass.PROBLEM,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcodesignConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up binary sensors."""
    coordinator = entry.runtime_data
    async_add_entities(EcodesignBinarySensor(coordinator, d) for d in BINARY_SENSORS)


class EcodesignBinarySensor(EcodesignEntity, BinarySensorEntity):
    """An EcoDesign binary sensor."""

    entity_description: EcodesignBinarySensorDescription

    def __init__(
        self,
        coordinator: EcodesignCoordinator,
        description: EcodesignBinarySensorDescription,
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Return true if the register is non-zero."""
        value = self.coordinator.input(self.entity_description.address)
        return None if value is None else value != 0

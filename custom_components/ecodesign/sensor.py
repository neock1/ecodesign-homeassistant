"""Sensors for EcoDesign."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import (
    DEFROST_OPTIONS,
    HR_DEFROST,
    HR_RTC_DATE,
    HR_RTC_HOUR,
    HR_RTC_MIN,
    HR_RTC_MONTH,
    HR_RTC_SEC,
    HR_RTC_YEAR,
    IR_ALARM,
    IR_FAN_OUTPUT,
    IR_FW_VERSION,
    IR_REST_DAYS,
    IR_STATUS,
    IR_T1_EVAPORATOR,
    IR_T2_WATER,
    STATUS_FLAGS,
)
from .coordinator import EcodesignConfigEntry, EcodesignCoordinator
from .entity import EcodesignEntity

PARALLEL_UPDATES = 0


def _scaled(address: int, factor: float) -> Callable[[EcodesignCoordinator], Any]:
    def _get(coordinator: EcodesignCoordinator) -> float | None:
        value = coordinator.input(address)
        return None if value is None else round(value * factor, 1)

    return _get


def _raw(address: int) -> Callable[[EcodesignCoordinator], Any]:
    return lambda coordinator: coordinator.input(address)


def active_status_flags(value: int | None) -> list[str]:
    """Return the status flags set in the status bit field."""
    if value is None:
        return []
    return [key for bit, key in STATUS_FLAGS.items() if value & bit]


def _status(coordinator: EcodesignCoordinator) -> str | None:
    flags = active_status_flags(coordinator.input(IR_STATUS))
    if not flags:
        return None
    # The most significant flag is the most specific one.
    return flags[-1]


def _device_clock(coordinator: EcodesignCoordinator) -> datetime | None:
    regs = [
        coordinator.holding(a)
        for a in (HR_RTC_YEAR, HR_RTC_MONTH, HR_RTC_DATE, HR_RTC_HOUR, HR_RTC_MIN, HR_RTC_SEC)
    ]
    if any(r is None for r in regs):
        return None
    year, month, day, hour, minute, second = regs
    if year < 100:
        year += 2000
    try:
        return datetime(
            year, month, day, hour, minute, second, tzinfo=dt_util.get_default_time_zone()
        )
    except ValueError:
        return None


@dataclass(frozen=True, kw_only=True)
class EcodesignSensorDescription(SensorEntityDescription):
    """Describes an EcoDesign sensor."""

    value_fn: Callable[[EcodesignCoordinator], Any]
    attr_fn: Callable[[EcodesignCoordinator], dict[str, Any]] | None = None


SENSORS: tuple[EcodesignSensorDescription, ...] = (
    EcodesignSensorDescription(
        key="water_temperature",
        translation_key="water_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1,
        value_fn=_scaled(IR_T2_WATER, 0.1),
    ),
    EcodesignSensorDescription(
        key="evaporator_temperature",
        translation_key="evaporator_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1,
        value_fn=_scaled(IR_T1_EVAPORATOR, 0.1),
    ),
    EcodesignSensorDescription(
        key="fan_output",
        translation_key="fan_output",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=_scaled(IR_FAN_OUTPUT, 0.1),
    ),
    EcodesignSensorDescription(
        key="status",
        translation_key="status",
        device_class=SensorDeviceClass.ENUM,
        options=list(STATUS_FLAGS.values()),
        value_fn=_status,
        attr_fn=lambda c: {
            "active_flags": active_status_flags(c.input(IR_STATUS)),
            "raw_value": c.input(IR_STATUS),
        },
    ),
    EcodesignSensorDescription(
        key="remaining_holiday_days",
        translation_key="remaining_holiday_days",
        native_unit_of_measurement=UnitOfTime.DAYS,
        value_fn=_raw(IR_REST_DAYS),
    ),
    EcodesignSensorDescription(
        key="alarm_code",
        translation_key="alarm_code",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_raw(IR_ALARM),
    ),
    EcodesignSensorDescription(
        key="firmware_version",
        translation_key="firmware_version",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda c: None if (v := c.input(IR_FW_VERSION)) is None else f"{v / 10:.1f}",
    ),
    EcodesignSensorDescription(
        # Read only on purpose: the manual says this must not be changed.
        key="defrost",
        translation_key="defrost",
        device_class=SensorDeviceClass.ENUM,
        options=list(DEFROST_OPTIONS.values()),
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda c: DEFROST_OPTIONS.get(c.holding(HR_DEFROST)),
    ),
    EcodesignSensorDescription(
        key="device_clock",
        translation_key="device_clock",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=_device_clock,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcodesignConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors."""
    coordinator = entry.runtime_data
    async_add_entities(EcodesignSensor(coordinator, desc) for desc in SENSORS)


class EcodesignSensor(EcodesignEntity, SensorEntity):
    """An EcoDesign sensor."""

    entity_description: EcodesignSensorDescription

    def __init__(
        self, coordinator: EcodesignCoordinator, description: EcodesignSensorDescription
    ) -> None:
        """Initialize."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        """Return the value."""
        return self.entity_description.value_fn(self.coordinator)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra attributes."""
        if self.entity_description.attr_fn is None:
            return None
        return self.entity_description.attr_fn(self.coordinator)

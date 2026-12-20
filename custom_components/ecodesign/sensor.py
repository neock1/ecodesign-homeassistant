"""Sensors for EcoDesign."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    EntityCategory,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    CONF_HOUSE_ENERGY_TODAY_ENTITY,
    CONF_HOUSE_POWER_ENTITY,
    DEFROST_OPTIONS,
    EC_ONLY_KEYS,
    HR_DEFROST,
    IR_ALARM,
    IR_FAN_OUTPUT,
    IR_FW_VERSION,
    IR_REST_DAYS,
    IR_STATUS,
    IR_T1_EVAPORATOR,
    IR_T2_WATER,
    STATUS_FLAGS,
)
from .coordinator import EcodesignConfigEntry, EcodesignCoordinator, device_time_of_day
from .energy import PART_BASE, PART_COMPRESSOR, PART_HEATER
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


@dataclass(frozen=True, kw_only=True)
class EcodesignSensorDescription(SensorEntityDescription):
    """Describes an EcoDesign sensor."""

    value_fn: Callable[[EcodesignCoordinator], Any]
    attr_fn: Callable[[EcodesignCoordinator], dict[str, Any]] | None = None
    # Only created when this option is set
    requires_option: str | None = None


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
        key="clock_drift",
        translation_key="clock_drift",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda c: c.data.clock_drift if c.data else None,
    ),
    EcodesignSensorDescription(
        key="device_clock",
        translation_key="device_clock",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda c: (
            None if (t := device_time_of_day(c.data)) is None else t.isoformat(timespec="seconds")
        ),
    ),
)


def _power_attrs(c: EcodesignCoordinator) -> dict[str, Any]:
    parts = c.energy.power_parts() or {}
    return {
        "compressor": parts.get(PART_COMPRESSOR),
        "heating_element": parts.get(PART_HEATER),
        "base_load": parts.get(PART_BASE),
    }


def _house_share_today(c: EcodesignCoordinator) -> float | None:
    entity_id = c.config_entry.options.get(CONF_HOUSE_ENERGY_TODAY_ENTITY)
    state = c.hass.states.get(entity_id) if entity_id else None
    if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
        return None
    try:
        house = float(state.state)
    except ValueError:
        return None
    if state.attributes.get("unit_of_measurement") == UnitOfEnergy.WATT_HOUR:
        house /= 1000
    if house <= 0:
        return None
    return round(100 * c.energy.energy_today / house, 1)


def _samples_attrs(part: str) -> Callable[[EcodesignCoordinator], dict[str, Any]]:
    def _get(c: EcodesignCoordinator) -> dict[str, Any]:
        values = c.energy.samples[part]
        return {"measurements": len(values), "last": values[-1] if values else None}

    return _get


ENERGY_SENSORS: tuple[EcodesignSensorDescription, ...] = (
    EcodesignSensorDescription(
        key="power",
        translation_key="power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        suggested_display_precision=0,
        value_fn=lambda c: c.energy.power,
        attr_fn=_power_attrs,
    ),
    EcodesignSensorDescription(
        key="energy_total",
        translation_key="energy_total",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda c: round(c.energy.energy_total, 4),
    ),
    EcodesignSensorDescription(
        key="energy_compressor",
        translation_key="energy_compressor",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda c: round(c.energy.energy[PART_COMPRESSOR], 4),
    ),
    EcodesignSensorDescription(
        key="energy_heating_element",
        translation_key="energy_heating_element",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda c: round(c.energy.energy[PART_HEATER], 4),
    ),
    EcodesignSensorDescription(
        key="energy_today",
        translation_key="energy_today",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda c: round(c.energy.energy_today, 4),
    ),
    EcodesignSensorDescription(
        key="heat_energy",
        translation_key="heat_energy",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda c: round(c.energy.heat, 4),
    ),
    EcodesignSensorDescription(
        key="heat_today",
        translation_key="heat_today",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda c: round(c.energy.heat_today, 4),
    ),
    EcodesignSensorDescription(
        key="performance_factor_today",
        translation_key="performance_factor_today",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda c: c.energy.performance_factor_today,
    ),
    EcodesignSensorDescription(
        key="performance_factor",
        translation_key="performance_factor",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda c: c.energy.performance_factor,
    ),
    EcodesignSensorDescription(
        key="cop_median",
        translation_key="cop_median",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda c: c.energy.cop_median,
        attr_fn=lambda c: {
            "runs": len(c.energy.cop_samples),
            "cop_in_use": round(c.energy.cop, 2),
        },
    ),
    EcodesignSensorDescription(
        key="cop_last_run",
        translation_key="cop_last_run",
        suggested_display_precision=2,
        value_fn=lambda c: (c.energy.last_run or {}).get("cop"),
        attr_fn=lambda c: dict(c.energy.last_run or {}),
    ),
    EcodesignSensorDescription(
        key="heat_last_run",
        translation_key="heat_last_run",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value_fn=lambda c: (c.energy.last_run or {}).get("heat_kwh"),
    ),
    EcodesignSensorDescription(
        key="house_share_today",
        translation_key="house_share_today",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=1,
        requires_option=CONF_HOUSE_ENERGY_TODAY_ENTITY,
        value_fn=_house_share_today,
    ),
    EcodesignSensorDescription(
        key="measured_power_compressor",
        translation_key="measured_power_compressor",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        entity_category=EntityCategory.DIAGNOSTIC,
        requires_option=CONF_HOUSE_POWER_ENTITY,
        value_fn=lambda c: c.energy.measured(PART_COMPRESSOR),
        attr_fn=_samples_attrs(PART_COMPRESSOR),
    ),
    EcodesignSensorDescription(
        key="measured_power_heating_element",
        translation_key="measured_power_heating_element",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        entity_category=EntityCategory.DIAGNOSTIC,
        requires_option=CONF_HOUSE_POWER_ENTITY,
        value_fn=lambda c: c.energy.measured(PART_HEATER),
        attr_fn=_samples_attrs(PART_HEATER),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EcodesignConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors."""
    coordinator = entry.runtime_data
    options = entry.options
    async_add_entities(
        [
            *(
                EcodesignSensor(coordinator, d)
                for d in SENSORS
                if not (coordinator.has_ac_fan and d.key in EC_ONLY_KEYS)
            ),
            *(
                EcodesignEnergySensor(coordinator, d)
                for d in ENERGY_SENSORS
                if d.requires_option is None or options.get(d.requires_option)
            ),
        ]
    )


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


class EcodesignEnergySensor(EcodesignSensor):
    """A sensor based on the power estimate, also updated by calibration results."""

    async def async_added_to_hass(self) -> None:
        """Also listen for calibration measurements."""
        await super().async_added_to_hass()
        self.async_on_remove(self.coordinator.energy.async_add_listener(self.async_write_ha_state))

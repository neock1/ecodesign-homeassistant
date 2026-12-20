"""Base entity for EcoDesign."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DEFAULT_MODEL, DOMAIN, IR_FW_VERSION, MANUFACTURER
from .coordinator import EcodesignCoordinator


class EcodesignEntity(CoordinatorEntity[EcodesignCoordinator]):
    """Common entity base."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: EcodesignCoordinator, key: str) -> None:
        """Initialize."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        fw = coordinator.input(IR_FW_VERSION)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer=MANUFACTURER,
            model=DEFAULT_MODEL,
            sw_version=f"{fw / 10:.1f}" if fw is not None else None,
        )

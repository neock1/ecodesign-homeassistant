"""Diagnostics for EcoDesign."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from .coordinator import EcodesignConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EcodesignConfigEntry
) -> dict[str, Any]:
    """Return diagnostics with the raw register values."""
    data = entry.runtime_data.data
    return {
        "entry": async_redact_data(dict(entry.data), {CONF_HOST}),
        "options": dict(entry.options),
        "holding_registers": dict(sorted(data.holding.items())) if data else None,
        "input_registers": dict(sorted(data.input.items())) if data else None,
    }

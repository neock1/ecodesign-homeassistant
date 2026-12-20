"""The EcoDesign hot water heat pump integration."""

from __future__ import annotations

from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .api import EcodesignClient
from .const import CONF_DEVICE_ID, CONF_FRAMER, DOMAIN, EC_ONLY_KEYS, FRAMER_TCP
from .coordinator import EcodesignConfigEntry, EcodesignCoordinator

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
    Platform.WATER_HEATER,
]


async def async_setup_entry(hass: HomeAssistant, entry: EcodesignConfigEntry) -> bool:
    """Set up EcoDesign from a config entry."""
    client = EcodesignClient(
        entry.data[CONF_HOST],
        entry.data[CONF_PORT],
        entry.data[CONF_DEVICE_ID],
        entry.data.get(CONF_FRAMER, FRAMER_TCP),
    )
    coordinator = EcodesignCoordinator(hass, entry, client)
    await coordinator.energy.async_load()
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await client.close()
        raise
    entry.runtime_data = coordinator
    coordinator.energy.async_start()
    if coordinator.has_ac_fan:
        _remove_ec_only_entities(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: EcodesignConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: EcodesignConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.energy.async_stop()
        await entry.runtime_data.client.close()
    return unloaded


def _remove_ec_only_entities(hass: HomeAssistant, entry: EcodesignConfigEntry) -> None:
    """Remove EC fan entities left over from earlier versions on devices with an AC fan."""
    registry = er.async_get(hass)
    for platform in (Platform.NUMBER, Platform.SENSOR):
        for key in EC_ONLY_KEYS:
            entity_id = registry.async_get_entity_id(platform, DOMAIN, f"{entry.entry_id}_{key}")
            if entity_id:
                registry.async_remove(entity_id)

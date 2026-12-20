"""Data update coordinator for EcoDesign."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import EcodesignClient, EcodesignData, EcodesignError
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)

type EcodesignConfigEntry = ConfigEntry[EcodesignCoordinator]


class EcodesignCoordinator(DataUpdateCoordinator[EcodesignData]):
    """Poll the heat pump."""

    config_entry: EcodesignConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: EcodesignConfigEntry, client: EcodesignClient
    ) -> None:
        """Initialize."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(
                seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
        )
        self.client = client

    async def _async_update_data(self) -> EcodesignData:
        try:
            return await self.client.async_read_all()
        except EcodesignError as err:
            raise UpdateFailed(str(err)) from err

    def holding(self, address: int) -> int | None:
        """Return a holding register value."""
        return self.data.holding.get(address) if self.data else None

    def input(self, address: int) -> int | None:
        """Return an input register value."""
        return self.data.input.get(address) if self.data else None

    async def async_write(self, address: int, value: int) -> None:
        """Write a holding register and update local state."""
        try:
            await self.client.async_write(address, value)
        except EcodesignError as err:
            raise HomeAssistantError(str(err)) from err
        self.data.holding[address] = int(value)
        self.async_update_listeners()
        await self.async_request_refresh()

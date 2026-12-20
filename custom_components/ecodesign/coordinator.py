"""Data update coordinator for EcoDesign."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, time, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import EcodesignClient, EcodesignData, EcodesignError
from .const import (
    CLOCK_READ_INTERVAL,
    CLOCK_SYNC_MIN_INTERVAL,
    CONF_CLOCK_MAX_DRIFT,
    CONF_CLOCK_SYNC,
    DEFAULT_CLOCK_MAX_DRIFT,
    DEFAULT_CLOCK_SYNC,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    HR_FAN_TYPE,
    HR_RTC_HOUR,
    HR_RTC_MIN,
    HR_RTC_SEC,
    HR_RTC_YEAR,
)
from .energy import EcodesignEnergy

_LOGGER = logging.getLogger(__name__)

CLOCK_REGISTERS = range(HR_RTC_SEC, HR_RTC_YEAR + 1)

# Indirection so tests can skip the wait for the next full minute.
_sleep = asyncio.sleep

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
        self.energy = EcodesignEnergy(hass, entry)
        self._last_clock_sync: datetime | None = None
        self._last_clock_read: datetime | None = None

    async def _async_update_data(self) -> EcodesignData:
        now = dt_util.utcnow()
        read_clock = (
            self._last_clock_read is None
            or (now - self._last_clock_read).total_seconds() >= CLOCK_READ_INTERVAL
        )
        try:
            data = await self.client.async_read_all(read_clock=read_clock)
        except EcodesignError as err:
            raise UpdateFailed(str(err)) from err
        if read_clock:
            self._last_clock_read = now
            data.clock_drift = clock_drift(data)
            if self.config_entry.options.get(CONF_CLOCK_SYNC, DEFAULT_CLOCK_SYNC):
                await self._async_auto_sync_clock(data)
        elif self.data is not None:
            # Keep the last clock reading between the hourly reads.
            for address in CLOCK_REGISTERS:
                if address in self.data.holding:
                    data.holding[address] = self.data.holding[address]
            data.clock_drift = self.data.clock_drift
        self.energy.async_process(data, now)
        return data

    async def _async_auto_sync_clock(self, data: EcodesignData) -> None:
        drift = data.clock_drift
        max_drift = self.config_entry.options.get(CONF_CLOCK_MAX_DRIFT, DEFAULT_CLOCK_MAX_DRIFT)
        if drift is None or abs(drift) <= max_drift:
            return
        now = dt_util.utcnow()
        if (
            self._last_clock_sync is not None
            and (now - self._last_clock_sync).total_seconds() < CLOCK_SYNC_MIN_INTERVAL
        ):
            return
        _LOGGER.info("Device clock is off by %s s, setting it to the current time", drift)
        # Also wait a day after a failed attempt instead of retrying every poll.
        self._last_clock_sync = now
        # Setting the clock waits for the next full minute, so do it in the
        # background instead of holding up this update.
        self.config_entry.async_create_background_task(
            self.hass, self._async_auto_sync_task(data), "ecodesign_clock_sync"
        )

    async def _async_auto_sync_task(self, data: EcodesignData) -> None:
        try:
            await self._async_write_clock(data)
        except EcodesignError as err:
            _LOGGER.warning("Could not set the device clock: %s", err)
            return
        self._last_clock_read = None
        await self.async_request_refresh()

    @property
    def has_ac_fan(self) -> bool:
        """Return True if the device reports an AC fan (register VrntTyp = 0)."""
        return self.holding(HR_FAN_TYPE) == 0

    def holding(self, address: int) -> int | None:
        """Return a holding register value."""
        return self.data.holding.get(address) if self.data else None

    def input(self, address: int) -> int | None:
        """Return an input register value."""
        return self.data.input.get(address) if self.data else None

    async def async_sync_clock(self) -> None:
        """Set the device clock to Home Assistant's local time."""
        try:
            await self._async_write_clock(self.data)
        except EcodesignError as err:
            raise HomeAssistantError(str(err)) from err
        self._last_clock_sync = dt_util.utcnow()
        # Read the clock back on the next refresh to confirm.
        self._last_clock_read = None
        await self.async_request_refresh()

    async def _async_write_clock(self, data: EcodesignData) -> None:
        """Set hour, minute and second exactly at the next full minute.

        The device menu only lets you set hour and minute, so only the time of
        day is written; the date registers are left alone. Writing at a full
        minute with seconds = 0 keeps the result exact even if the device
        resets its seconds when the minute is written.
        """
        now = dt_util.now()
        target = (now + timedelta(minutes=1)).replace(second=0, microsecond=0)
        await _sleep((target - now).total_seconds())
        for address, value in (
            (HR_RTC_HOUR, target.hour),
            (HR_RTC_MIN, target.minute),
            (HR_RTC_SEC, 0),
        ):
            await self.client.async_write(address, value)
            data.holding[address] = value
        data.clock_drift = 0

    async def async_write(self, address: int, value: int) -> None:
        """Write a holding register and update local state."""
        try:
            await self.client.async_write(address, value)
        except EcodesignError as err:
            raise HomeAssistantError(str(err)) from err
        self.data.holding[address] = int(value)
        self.async_update_listeners()
        await self.async_request_refresh()


def device_time_of_day(data: EcodesignData | None) -> time | None:
    """Return the device clock's time of day."""
    if data is None:
        return None
    hour = data.holding.get(HR_RTC_HOUR)
    minute = data.holding.get(HR_RTC_MIN)
    second = data.holding.get(HR_RTC_SEC)
    if hour is None or minute is None or second is None:
        return None
    try:
        return time(hour, minute, second)
    except ValueError:
        return None


def clock_drift(data: EcodesignData | None) -> int | None:
    """Return how many seconds the device clock is ahead (+) or behind (-).

    Only the time of day is compared, because the date cannot be set on the
    device and is usually wrong. The result is folded into -12 h .. +12 h.
    """
    device = device_time_of_day(data)
    if device is None:
        return None
    now = dt_util.now()
    device_seconds = device.hour * 3600 + device.minute * 60 + device.second
    now_seconds = now.hour * 3600 + now.minute * 60 + now.second
    return (device_seconds - now_seconds + 43200) % 86400 - 43200

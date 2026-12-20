"""Data update coordinator for EcoDesign."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import EcodesignClient, EcodesignData, EcodesignError
from .const import (
    CLOCK_SYNC_MIN_INTERVAL,
    CONF_CLOCK_MAX_DRIFT,
    CONF_CLOCK_SYNC,
    DEFAULT_CLOCK_MAX_DRIFT,
    DEFAULT_CLOCK_SYNC,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    HR_RTC_DATE,
    HR_RTC_DAY,
    HR_RTC_HOUR,
    HR_RTC_MIN,
    HR_RTC_MONTH,
    HR_RTC_SEC,
    HR_RTC_YEAR,
)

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
        self._last_clock_sync: datetime | None = None

    async def _async_update_data(self) -> EcodesignData:
        try:
            data = await self.client.async_read_all()
        except EcodesignError as err:
            raise UpdateFailed(str(err)) from err
        if self.config_entry.options.get(CONF_CLOCK_SYNC, DEFAULT_CLOCK_SYNC):
            await self._async_auto_sync_clock(data)
        return data

    async def _async_auto_sync_clock(self, data: EcodesignData) -> None:
        drift = clock_drift(data)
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
        try:
            await self._async_write_clock(data)
        except EcodesignError as err:
            _LOGGER.warning("Could not set the device clock: %s", err)
        # Also wait a day after a failed attempt instead of retrying every poll.
        self._last_clock_sync = now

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
        await self.async_request_refresh()

    async def _async_write_clock(self, data: EcodesignData) -> None:
        # Stay clear of a minute rollover while the registers are written one by one.
        now = dt_util.now()
        if now.second >= 55:
            await asyncio.sleep(60.5 - now.second - now.microsecond / 1e6)
        now = dt_util.now()
        year_reg = data.holding.get(HR_RTC_YEAR)
        year = now.year if year_reg is not None and year_reg >= 100 else now.year % 100
        values = [
            (HR_RTC_SEC, now.second),
            (HR_RTC_MIN, now.minute),
            (HR_RTC_HOUR, now.hour),
            (HR_RTC_DATE, now.day),
            (HR_RTC_MONTH, now.month),
            (HR_RTC_YEAR, year),
        ]
        if (weekday := weekday_value(data, now)) is not None:
            values.append((HR_RTC_DAY, weekday))
        for address, value in values:
            await self.client.async_write(address, value)
            data.holding[address] = value

    async def async_write(self, address: int, value: int) -> None:
        """Write a holding register and update local state."""
        try:
            await self.client.async_write(address, value)
        except EcodesignError as err:
            raise HomeAssistantError(str(err)) from err
        self.data.holding[address] = int(value)
        self.async_update_listeners()
        await self.async_request_refresh()


# Possible weekday numberings of the device clock, as functions of
# Python's weekday() (Monday = 0).
_WEEKDAY_CONVENTIONS = (
    lambda wd: wd,  # Monday = 0
    lambda wd: wd + 1,  # Monday = 1
    lambda wd: (wd + 1) % 7,  # Sunday = 0
    lambda wd: (wd + 1) % 7 + 1,  # Sunday = 1
)


def device_time(data: EcodesignData | None) -> datetime | None:
    """Return the device clock as an aware datetime in Home Assistant's time zone."""
    if data is None:
        return None
    regs = [
        data.holding.get(a)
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


def clock_drift(data: EcodesignData | None) -> int | None:
    """Return how many seconds the device clock is ahead (+) or behind (-)."""
    device = device_time(data)
    if device is None:
        return None
    return round((device - dt_util.now()).total_seconds())


def weekday_value(data: EcodesignData, now: datetime) -> int | None:
    """Return the weekday register value for now, in the device's own numbering.

    The manual does not say how the weekday is numbered, so the numbering is
    derived from the date and weekday the device currently reports.
    """
    device = device_time(data)
    current = data.holding.get(HR_RTC_DAY)
    if device is None or current is None:
        return None
    for convention in _WEEKDAY_CONVENTIONS:
        if convention(device.weekday()) == current:
            return convention(now.weekday())
    return None

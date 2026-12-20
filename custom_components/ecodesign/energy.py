"""Estimated power and energy consumption of the EcoDesign heat pump.

The device has no power meter. Its consumption is estimated from the relay
states (compressor, heating element, fan) and the power values set in the
options. The energy is the left Riemann sum of that estimate over each poll.

If a house power sensor is configured (e.g. a hybrid inverter's smart meter),
every compressor or heating element switch is used as a measurement: the
house load before the switch is compared with the load shortly after. The
median of the last measurements shows how good the configured values are and
can be applied with a button.
"""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime
from statistics import median
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CALIBRATION_DELAY,
    CALIBRATION_HISTORY,
    CALIBRATION_MAX_RATIO,
    CALIBRATION_MIN_RATIO,
    CALIBRATION_MIN_SAMPLES,
    CALIBRATION_SAMPLES,
    CONF_HOUSE_POWER_ENTITY,
    CONF_POWER_COMPRESSOR,
    CONF_POWER_FAN,
    CONF_POWER_HEATER,
    CONF_POWER_STANDBY,
    CONF_STANDING_LOSS,
    CONF_TANK_VOLUME,
    COP_MAX,
    COP_MIN,
    COP_MIN_SAMPLES,
    COP_SAMPLES,
    DEFAULT_COP,
    DEFAULT_POWER_COMPRESSOR,
    DEFAULT_POWER_FAN,
    DEFAULT_POWER_HEATER,
    DEFAULT_POWER_STANDBY,
    DEFAULT_STANDING_LOSS,
    DEFAULT_TANK_VOLUME,
    DOMAIN,
    ENERGY_MAX_GAP,
    IR_RELAY_COMPRESSOR,
    IR_RELAY_FAN,
    IR_RELAY_HEATING_ELEMENT,
    IR_T2_WATER,
    RUN_DRAW_OFF_DROP,
    RUN_MIN_DURATION,
    RUN_MIN_RISE,
    WATER_HEAT_CAPACITY,
)

if TYPE_CHECKING:
    from .api import EcodesignData
    from .coordinator import EcodesignConfigEntry

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
SAVE_DELAY = 60  # seconds

PART_COMPRESSOR = "compressor"
PART_HEATER = "heater"
PART_BASE = "base"
PARTS = (PART_COMPRESSOR, PART_HEATER, PART_BASE)


@dataclass(frozen=True)
class Relays:
    """The relay states that matter for the power estimate."""

    compressor: bool
    heater: bool
    fan: bool

    @classmethod
    def from_data(cls, data: EcodesignData | None) -> Relays | None:
        if data is None:
            return None
        values = [
            data.input.get(a) for a in (IR_RELAY_COMPRESSOR, IR_RELAY_HEATING_ELEMENT, IR_RELAY_FAN)
        ]
        if any(v is None for v in values):
            return None
        return cls(*(bool(v) for v in values))


def water_temperature(data: EcodesignData | None) -> float | None:
    """Return the tank temperature T2 in °C."""
    if data is None or (raw := data.input.get(IR_T2_WATER)) is None:
        return None
    return raw / 10


@dataclass
class Run:
    """A compressor run being evaluated."""

    start: datetime
    start_temperature: float
    start_energy: float
    max_temperature: float
    spoiled: bool = False


class EcodesignEnergy:
    """Power estimate, energy counters and calibration for one device."""

    def __init__(self, hass: HomeAssistant, entry: EcodesignConfigEntry) -> None:
        """Initialize."""
        self.hass = hass
        self.entry = entry
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.energy"
        )
        self.energy: dict[str, float] = dict.fromkeys(PARTS, 0.0)
        self.energy_today = 0.0
        self._today: date | None = None
        self.samples: dict[str, deque[float]] = {
            PART_COMPRESSOR: deque(maxlen=CALIBRATION_SAMPLES),
            PART_HEATER: deque(maxlen=CALIBRATION_SAMPLES),
        }
        self.relays: Relays | None = None
        # Heat
        self.heat = 0.0
        self.heat_today = 0.0
        self.cop_samples: deque[float] = deque(maxlen=COP_SAMPLES)
        self.last_run: dict[str, Any] | None = None
        self._run: Run | None = None
        self._last_time: datetime | None = None
        self._house: deque[tuple[datetime, float]] = deque()
        self._pending: CALLBACK_TYPE | None = None
        self._unsubs: list[CALLBACK_TYPE] = []
        self._update_callbacks: list[CALLBACK_TYPE] = []

    # ------------------------------------------------------------------
    # Options
    # ------------------------------------------------------------------
    def _option(self, key: str, default: float) -> float:
        return float(self.entry.options.get(key, default))

    @property
    def power_compressor(self) -> float:
        return self._option(CONF_POWER_COMPRESSOR, DEFAULT_POWER_COMPRESSOR)

    @property
    def power_heater(self) -> float:
        return self._option(CONF_POWER_HEATER, DEFAULT_POWER_HEATER)

    @property
    def power_fan(self) -> float:
        return self._option(CONF_POWER_FAN, DEFAULT_POWER_FAN)

    @property
    def power_standby(self) -> float:
        return self._option(CONF_POWER_STANDBY, DEFAULT_POWER_STANDBY)

    @property
    def tank_volume(self) -> float:
        return self._option(CONF_TANK_VOLUME, DEFAULT_TANK_VOLUME)

    @property
    def standing_loss(self) -> float:
        return self._option(CONF_STANDING_LOSS, DEFAULT_STANDING_LOSS)

    @property
    def house_power_entity(self) -> str | None:
        return self.entry.options.get(CONF_HOUSE_POWER_ENTITY) or None

    # ------------------------------------------------------------------
    # Power model
    # ------------------------------------------------------------------
    def _fan_alone(self, relays: Relays) -> float:
        """Fan power counted on its own (with the compressor it is included there)."""
        return self.power_fan if relays.fan and not relays.compressor else 0.0

    def power_parts(self, relays: Relays | None = None) -> dict[str, float] | None:
        """Return the estimated power per part in W."""
        relays = relays or self.relays
        if relays is None:
            return None
        return {
            PART_COMPRESSOR: self.power_compressor if relays.compressor else 0.0,
            PART_HEATER: self.power_heater if relays.heater else 0.0,
            PART_BASE: self.power_standby + self._fan_alone(relays),
        }

    @property
    def power(self) -> float | None:
        """Return the estimated total power in W."""
        parts = self.power_parts()
        return None if parts is None else round(sum(parts.values()), 1)

    # ------------------------------------------------------------------
    # Set up / tear down
    # ------------------------------------------------------------------
    async def async_load(self) -> None:
        """Restore counters and calibration samples."""
        stored = await self._store.async_load() or {}
        for part in PARTS:
            self.energy[part] = float(stored.get("energy", {}).get(part, 0.0))
        today = stored.get("today")
        if today == dt_util.now().date().isoformat():
            self._today = date.fromisoformat(today)
            self.energy_today = float(stored.get("energy_today", 0.0))
        for part, values in stored.get("samples", {}).items():
            if part in self.samples:
                self.samples[part].extend(float(v) for v in values)
        self.heat = float(stored.get("heat", 0.0))
        if self._today is not None:
            self.heat_today = float(stored.get("heat_today", 0.0))
        self.cop_samples.extend(float(v) for v in stored.get("cop_samples", []))
        self.last_run = stored.get("last_run")

    @callback
    def async_start(self) -> None:
        """Start tracking the house power sensor."""
        if entity_id := self.house_power_entity:
            self._unsubs.append(
                async_track_state_change_event(self.hass, entity_id, self._async_house_changed)
            )
            if (state := self.hass.states.get(entity_id)) is not None:
                self._add_house_value(state.state, dt_util.utcnow())

    async def async_stop(self) -> None:
        """Stop tracking and save."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._cancel_pending()
        await self._store.async_save(self._data_to_save())

    def _data_to_save(self) -> dict[str, Any]:
        return {
            "energy": dict(self.energy),
            "today": self._today.isoformat() if self._today else None,
            "energy_today": self.energy_today,
            "samples": {part: list(values) for part, values in self.samples.items()},
            "heat": self.heat,
            "heat_today": self.heat_today,
            "cop_samples": list(self.cop_samples),
            "last_run": self.last_run,
        }

    @callback
    def async_add_listener(self, update_callback: CALLBACK_TYPE) -> CALLBACK_TYPE:
        """Call back when a calibration measurement arrives."""
        self._update_callbacks.append(update_callback)

        def remove() -> None:
            self._update_callbacks.remove(update_callback)

        return remove

    @callback
    def _notify(self) -> None:
        for update_callback in list(self._update_callbacks):
            update_callback()

    # ------------------------------------------------------------------
    # Energy
    # ------------------------------------------------------------------
    @callback
    def async_process(self, data: EcodesignData | None, now: datetime | None = None) -> None:
        """Integrate the power since the last poll and look for relay changes."""
        now = now or dt_util.utcnow()
        relays = Relays.from_data(data)
        if relays is None:
            return
        previous, previous_time = self.relays, self._last_time
        if previous is not None and previous_time is not None:
            seconds = (now - previous_time).total_seconds()
            if 0 < seconds <= ENERGY_MAX_GAP:
                parts = self.power_parts(previous) or {}
                self._roll_day(now)
                for part, watts in parts.items():
                    kwh = watts * seconds / 3_600_000
                    self.energy[part] += kwh
                    self.energy_today += kwh
                # Heat: compressor energy x COP, heating element with COP 1.
                heat = (
                    (parts.get(PART_COMPRESSOR, 0.0) * self.cop + parts.get(PART_HEATER, 0.0))
                    * seconds
                    / 3_600_000
                )
                self.heat += heat
                self.heat_today += heat
            if relays != previous:
                self._relays_changed(previous, relays, previous_time)
        else:
            self._roll_day(now)
        self._track_run(previous, relays, water_temperature(data), now)
        self.relays, self._last_time = relays, now
        self._store.async_delay_save(self._data_to_save, SAVE_DELAY)

    def _roll_day(self, now: datetime) -> None:
        today = dt_util.as_local(now).date()
        if self._today != today:
            self._today = today
            self.energy_today = 0.0
            self.heat_today = 0.0

    @property
    def energy_total(self) -> float:
        return sum(self.energy.values())

    # ------------------------------------------------------------------
    # Heat
    # ------------------------------------------------------------------
    @property
    def cop(self) -> float:
        """COP used for the heat estimate: measured median, or the data sheet value."""
        if len(self.cop_samples) >= COP_MIN_SAMPLES:
            return median(self.cop_samples)
        return DEFAULT_COP

    @property
    def cop_median(self) -> float | None:
        return round(median(self.cop_samples), 2) if self.cop_samples else None

    @staticmethod
    def _ratio(heat: float, energy: float) -> float | None:
        return round(heat / energy, 2) if energy > 0.01 else None

    @property
    def performance_factor_today(self) -> float | None:
        return self._ratio(self.heat_today, self.energy_today)

    @property
    def performance_factor(self) -> float | None:
        return self._ratio(self.heat, self.energy_total)

    def _track_run(
        self, previous: Relays | None, relays: Relays, temperature: float | None, now: datetime
    ) -> None:
        """Evaluate each compressor run from the rise of the tank temperature."""
        run = self._run
        if run is not None:
            if temperature is None or relays.heater:
                run.spoiled = True  # no reading, or the heating element helped
            else:
                run.max_temperature = max(run.max_temperature, temperature)
                if temperature < run.max_temperature - RUN_DRAW_OFF_DROP:
                    run.spoiled = True  # hot water was drawn during the run
            if not relays.compressor:
                self._finish_run(run, temperature, now)
                self._run = None
        elif (
            relays.compressor
            and previous is not None
            and not previous.compressor
            and not relays.heater
            and temperature is not None
        ):
            self._run = Run(
                start=now,
                start_temperature=temperature,
                start_energy=self.energy[PART_COMPRESSOR],
                max_temperature=temperature,
            )

    def _finish_run(self, run: Run, temperature: float | None, now: datetime) -> None:
        seconds = (now - run.start).total_seconds()
        if run.spoiled or temperature is None or seconds < RUN_MIN_DURATION:
            return
        rise = temperature - run.start_temperature
        if rise < RUN_MIN_RISE:
            return
        heat = (
            self.tank_volume * WATER_HEAT_CAPACITY * rise + self.standing_loss * seconds / 3600
        ) / 1000
        energy = self.energy[PART_COMPRESSOR] - run.start_energy
        if energy <= 0:
            return
        cop = heat / energy
        _LOGGER.debug("Compressor run: %.1f K, %.2f kWh heat, COP %.2f", rise, heat, cop)
        self.last_run = {
            "end": now.isoformat(),
            "duration_min": round(seconds / 60),
            "start_temperature": run.start_temperature,
            "end_temperature": temperature,
            "heat_kwh": round(heat, 3),
            "energy_kwh": round(energy, 3),
            "cop": round(cop, 2),
        }
        if COP_MIN <= cop <= COP_MAX:
            self.cop_samples.append(round(cop, 3))

    # ------------------------------------------------------------------
    # Calibration
    # ------------------------------------------------------------------
    @callback
    def _async_house_changed(self, event: Event[EventStateChangedData]) -> None:
        if (state := event.data["new_state"]) is not None:
            self._add_house_value(state.state, state.last_updated)

    def _add_house_value(self, value: str, when: datetime) -> None:
        if value in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return
        try:
            watts = float(value)
        except ValueError:
            return
        self._house.append((when, watts))
        while self._house and (when - self._house[0][0]).total_seconds() > CALIBRATION_HISTORY:
            self._house.popleft()

    def _house_at(self, when: datetime) -> float | None:
        """Return the last house reading at or before the given time."""
        value = None
        for time_, watts in self._house:
            if time_ > when:
                break
            value = watts
        return value

    def _cancel_pending(self) -> None:
        if self._pending is not None:
            self._pending()
            self._pending = None

    def _relays_changed(self, before: Relays, after: Relays, before_time: datetime) -> None:
        # A second change while a measurement is running spoils it.
        if self._pending is not None:
            self._cancel_pending()
            return
        if self.house_power_entity is None:
            return
        compressor = before.compressor != after.compressor
        heater = before.heater != after.heater
        if compressor == heater:  # neither (only the fan) or both at once
            return
        part = PART_COMPRESSOR if compressor else PART_HEATER
        house_before = self._house_at(before_time)
        if house_before is None:
            return
        # Change of the other parts of the estimate (fan alone, standby)
        # that happens together with the switch.
        other = self._fan_alone(after) - self._fan_alone(before)
        switched_on = after.compressor if compressor else after.heater

        @callback
        def _measure(_now: datetime) -> None:
            self._pending = None
            if self.relays != after or not self._house:
                return
            step = self._house[-1][1] - house_before - other
            value = step if switched_on else -step
            configured = self.power_compressor if compressor else self.power_heater
            if (
                not CALIBRATION_MIN_RATIO * configured
                <= value
                <= CALIBRATION_MAX_RATIO * configured
            ):
                _LOGGER.debug("Discarding %s measurement of %.0f W", part, value)
                return
            _LOGGER.debug("Measured %s at %.0f W", part, value)
            self.samples[part].append(round(value, 1))
            self._store.async_delay_save(self._data_to_save, SAVE_DELAY)
            self._notify()

        self._pending = async_call_later(self.hass, CALIBRATION_DELAY, _measure)

    def measured(self, part: str) -> float | None:
        """Return the median of the measurements for a part."""
        values = self.samples[part]
        return round(median(values), 0) if values else None

    def calibrated_options(self) -> dict[str, Any] | None:
        """Return options with the measured values applied, or None."""
        options = dict(self.entry.options)
        changed = False
        for part, key in (
            (PART_COMPRESSOR, CONF_POWER_COMPRESSOR),
            (PART_HEATER, CONF_POWER_HEATER),
        ):
            if len(self.samples[part]) >= CALIBRATION_MIN_SAMPLES:
                options[key] = int(self.measured(part) or 0)
                changed = True
        return options if changed else None

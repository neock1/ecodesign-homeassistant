"""End-to-end tests against the simulated heat pump."""

from __future__ import annotations

from datetime import datetime, time
from unittest.mock import patch
from zoneinfo import ZoneInfo

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.ecodesign.const import CONF_DEVICE_ID, CONF_FRAMER, DOMAIN

from .conftest import DEVICE_ID


async def _setup(hass: HomeAssistant, heat_pump) -> config_entries.ConfigEntry:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Warmwasser",
            CONF_HOST: "127.0.0.1",
            CONF_PORT: heat_pump.port,
            CONF_DEVICE_ID: DEVICE_ID,
            CONF_FRAMER: "tcp",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY, result
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.state is config_entries.ConfigEntryState.LOADED
    assert entry.options["scan_interval"] == 60
    assert "scan_interval" not in entry.data
    return entry


async def test_config_flow_cannot_connect(hass: HomeAssistant, heat_pump) -> None:
    """A wrong device address is reported as cannot_connect."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "x",
            CONF_HOST: "127.0.0.1",
            CONF_PORT: heat_pump.port,
            CONF_DEVICE_ID: 9,
            CONF_FRAMER: "tcp",
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_entities_and_writes(hass: HomeAssistant, heat_pump) -> None:
    """Set up, read every platform and write back to the device."""
    entry = await _setup(hass, heat_pump)

    assert hass.states.get("sensor.warmwasser_water_temperature").state == "48.7"
    assert hass.states.get("sensor.warmwasser_evaporator_temperature").state == "-2.0"
    assert hass.states.get("sensor.warmwasser_fan_output").state == "60.0"
    status = hass.states.get("sensor.warmwasser_status")
    assert status.state == "pv_heat_pump"
    assert status.attributes["active_flags"] == ["running", "pv_heat_pump"]
    assert hass.states.get("sensor.warmwasser_firmware_version").state == "3.1"
    assert hass.states.get("binary_sensor.warmwasser_compressor").state == "on"
    assert hass.states.get("binary_sensor.warmwasser_heating_element").state == "off"
    assert hass.states.get("binary_sensor.warmwasser_alarm").state == "off"
    assert hass.states.get("select.warmwasser_operating_mode").state == "heat_pump"
    assert hass.states.get("select.warmwasser_heat_pump_fan_speed").state == "mid"
    assert hass.states.get("number.warmwasser_target_temperature").state == "52"
    assert hass.states.get("switch.warmwasser_boost").state == "off"
    # EC fan: EC-only entities exist, KWL offers all four levels.
    assert hass.states.get("number.warmwasser_ec_fan_level_1").state == "40"
    assert hass.states.get("select.warmwasser_ventilation_kwl").attributes["options"] == [
        "off",
        "low",
        "mid",
        "high",
    ]
    assert hass.states.get("time.warmwasser_timer_start").state == "06:30:00"

    wh = hass.states.get("water_heater.warmwasser")
    assert wh.state == "heat_pump"
    assert wh.attributes["current_temperature"] == 48.7
    assert wh.attributes["temperature"] == 52

    # Writes
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.warmwasser_operating_mode", "option": "heat_pump_electric"},
        blocking=True,
    )
    assert heat_pump.holding(12) == 3
    await hass.services.async_call(
        "water_heater",
        "set_temperature",
        {"entity_id": "water_heater.warmwasser", "temperature": 55},
        blocking=True,
    )
    assert heat_pump.holding(4) == 55
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.warmwasser_boost"}, blocking=True
    )
    assert heat_pump.holding(22) == 1
    await hass.services.async_call(
        "time",
        "set_value",
        {"entity_id": "time.warmwasser_timer_stop", "time": time(21, 45)},
        blocking=True,
    )
    assert (heat_pump.holding(10), heat_pump.holding(11)) == (21, 45)
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.warmwasser_pv_target_temperature_heat_pump", "value": 58},
        blocking=True,
    )
    assert heat_pump.holding(18) == 58
    await hass.services.async_call(
        "water_heater", "turn_off", {"entity_id": "water_heater.warmwasser"}, blocking=True
    )
    assert heat_pump.holding(12) == 0
    await hass.services.async_call(
        "water_heater", "turn_on", {"entity_id": "water_heater.warmwasser"}, blocking=True
    )
    assert heat_pump.holding(12) == 3

    # Disabled-by-default entities exist in the registry.
    registry = er.async_get(hass)
    language = registry.async_get("select.warmwasser_display_language")
    assert language is not None and language.disabled_by is not None
    # Defrost method is read only.
    assert hass.states.get("select.warmwasser_defrost_method") is None
    assert hass.states.get("sensor.warmwasser_defrost_method").state == "air"

    # The undocumented holding register 24 forced the first block to be
    # read register by register; the input block was read in one request.
    assert (3, 4, 30) in heat_pump.requests
    assert (3, 23, 1) in heat_pump.requests
    assert heat_pump.requests.count((4, 0, 19)) >= 1

    # The device clock is read only once per hour, not on every poll.
    assert heat_pump.requests.count((3, 103, 7)) == 1
    drift = hass.states.get("sensor.warmwasser_device_clock_deviation").state
    heat_pump.holding_regs[105] = (heat_pump.holding_regs[105] + 5) % 24
    await entry.runtime_data.async_refresh()
    assert heat_pump.requests.count((3, 103, 7)) == 1
    assert hass.states.get("sensor.warmwasser_device_clock_deviation").state == drift

    # Polling picks up device-side changes.
    heat_pump.set_input(10, 1)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.warmwasser_heating_element").state == "on"

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_duplicate_aborts(hass: HomeAssistant, heat_pump) -> None:
    """The same gateway and address can only be added once."""
    await _setup(hass, heat_pump)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "x",
            CONF_HOST: "127.0.0.1",
            CONF_PORT: heat_pump.port,
            CONF_DEVICE_ID: DEVICE_ID,
            CONF_FRAMER: "tcp",
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_clock_sync(hass: HomeAssistant, heat_pump) -> None:
    """The button and the automatic sync write local time in the device's numbering."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    fake_now = datetime(2026, 12, 21, 8, 15, 20, tzinfo=ZoneInfo("Europe/Berlin"))  # Monday
    with (
        patch("custom_components.ecodesign.coordinator.dt_util.now", return_value=fake_now),
        patch("custom_components.ecodesign.coordinator._sleep") as sleep,
    ):
        await _test_clock_sync(hass, heat_pump)
    # The clock is set exactly at the next full minute.
    sleep.assert_called_with(40.0)


async def _test_clock_sync(hass: HomeAssistant, heat_pump) -> None:
    entry = await _setup(hass, heat_pump)

    # Device clock says 12:30:05, 4 h 14 min 45 s ahead of 08:15:20. The date is ignored.
    assert hass.states.get("sensor.warmwasser_device_clock_deviation").state == "15285"

    await hass.services.async_call(
        "button", "press", {"entity_id": "button.warmwasser_set_device_clock"}, blocking=True
    )
    # Set to the next full minute (08:16:00); weekday and date stay untouched.
    assert [heat_pump.holding(a) for a in range(103, 110)] == [0, 16, 8, 0, 20, 12, 26]
    await hass.async_block_till_done()
    # Read back after setting: the frozen "now" is 08:15:20, the device says 08:16:00.
    assert hass.states.get("sensor.warmwasser_device_clock_deviation").state == "40"

    # Automatic sync after a daylight saving time like jump of one hour.
    heat_pump.holding_regs[105] = 9
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 30, "clock_sync": True, "clock_max_drift": 60}
    )
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert heat_pump.holding(105) == 8

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_ac_fan(hass: HomeAssistant, heat_pump) -> None:
    """With an AC fan, EC-only entities are not created and old ones are removed."""
    heat_pump.holding_regs[29] = 0  # VrntTyp = AC
    heat_pump.holding_regs[15] = 1  # WP_LS = high
    heat_pump.holding_regs[16] = 2  # KWL = high (AC numbering)

    # An EC entity left over from an earlier version.
    registry = er.async_get(hass)
    entry = await _setup(hass, heat_pump)
    registry.async_get_or_create(
        "number", DOMAIN, f"{entry.entry_id}_ec_fan_level_1", config_entry=entry
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    assert (
        registry.async_get_entity_id("number", DOMAIN, f"{entry.entry_id}_ec_fan_level_1") is None
    )
    assert registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_fan_output") is None

    ventilation = hass.states.get("select.warmwasser_ventilation_kwl")
    assert ventilation.attributes["options"] == ["off", "low", "high"]
    assert ventilation.state == "high"
    fan = hass.states.get("select.warmwasser_heat_pump_fan_speed")
    assert fan.attributes["options"] == ["low", "high"]
    assert fan.state == "high"

    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.warmwasser_ventilation_kwl", "option": "low"},
        blocking=True,
    )
    assert heat_pump.holding(16) == 1
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_energy_and_calibration(hass: HomeAssistant, heat_pump) -> None:
    """Power estimate, energy counters, house share and calibration."""
    from datetime import timedelta

    import pytest
    from homeassistant.exceptions import HomeAssistantError
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    entry = await _setup(hass, heat_pump)
    # Compressor and fan run: the fan is part of the compressor value.
    assert hass.states.get("sensor.warmwasser_power").state == "400.0"
    assert hass.states.get("sensor.warmwasser_measured_compressor_power") is None
    assert hass.states.get("button.warmwasser_apply_measured_power") is None

    hass.states.async_set("sensor.house", "900", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.house_today", "10", {"unit_of_measurement": "kWh"})
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "scan_interval": 60,
            "clock_sync": False,
            "clock_max_drift": 60,
            "house_power_entity": "sensor.house",
            "house_energy_today_entity": "sensor.house_today",
        },
    )
    await hass.async_block_till_done()
    assert entry.options["power_compressor"] == 395
    coordinator = entry.runtime_data
    energy = coordinator.energy

    # Energy: one hour with compressor + standby.
    start = energy._last_time
    for minutes in range(10, 61, 10):
        energy.async_process(coordinator.data, start + timedelta(minutes=minutes))
    assert energy.energy["compressor"] == pytest.approx(0.395)
    assert energy.energy_total == pytest.approx(0.4)
    coordinator.async_update_listeners()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.warmwasser_energy_heat_pump").state == "0.395"
    assert hass.states.get("sensor.warmwasser_energy_today").state == "0.4"
    assert hass.states.get("sensor.warmwasser_share_of_house_consumption_today").state == "4.0"
    # A gap longer than 15 minutes is not integrated.
    energy.async_process(coordinator.data, start + timedelta(hours=3))
    assert energy.energy_total == pytest.approx(0.4)

    # Compressor switches off, the fan keeps running on its own (40 W).
    # House load drops from 900 W to 520 W: compressor = 380 + 40 = 420 W.
    heat_pump.set_input(9, 0)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.warmwasser_power").state == "45.0"
    hass.states.async_set("sensor.house", "520", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=31))
    await hass.async_block_till_done()
    measured = hass.states.get("sensor.warmwasser_measured_compressor_power")
    assert measured.state == "420.0"
    assert measured.attributes["measurements"] == 1

    # An implausible step (another load switched at the same time) is discarded.
    heat_pump.set_input(9, 1)
    await coordinator.async_refresh()
    hass.states.async_set("sensor.house", "3000", {"unit_of_measurement": "W"})
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=62))
    await hass.async_block_till_done()
    assert len(energy.samples["compressor"]) == 1

    # Applying needs enough measurements.
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "button",
            "press",
            {"entity_id": "button.warmwasser_apply_measured_power"},
            blocking=True,
        )
    energy.samples["compressor"].extend([410, 430, 425, 415])
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.warmwasser_apply_measured_power"}, blocking=True
    )
    await hass.async_block_till_done()
    assert entry.options["power_compressor"] == 420
    assert entry.options["power_heater"] == 2000

    # Counters and measurements survive the reload.
    energy = entry.runtime_data.energy
    assert energy.energy["compressor"] == pytest.approx(0.395)
    assert len(energy.samples["compressor"]) == 5
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_heat_estimate(hass: HomeAssistant, heat_pump) -> None:
    """Heat of a compressor run from the rise of the tank temperature."""
    from datetime import timedelta

    import pytest

    from custom_components.ecodesign.api import EcodesignData

    entry = await _setup(hass, heat_pump)
    energy = entry.runtime_data.energy
    energy.relays = None

    def data(compressor: int, temperature: float, heater: int = 0) -> EcodesignData:
        return EcodesignData(
            input={9: compressor, 10: heater, 14: compressor, 8: round(temperature * 10)}
        )

    t = energy._last_time
    energy.async_process(data(0, 45.0), t)
    heat_before = energy.heat
    # 65 min run, 45 -> 49 °C: 296 l x 1.163 Wh/(l K) x 4 K + 20 W x 65 min = 1.399 kWh
    for step in range(13):
        t += timedelta(minutes=5)
        energy.async_process(data(1, 45.0 + step * 4 / 12), t)
    t += timedelta(minutes=5)
    energy.async_process(data(0, 49.0), t)
    run = energy.last_run
    assert run["heat_kwh"] == pytest.approx(1.399, abs=0.001)
    assert run["energy_kwh"] == pytest.approx(0.428, abs=0.001)  # 395 W x 65 min
    assert run["cop"] == pytest.approx(3.27, abs=0.01)
    assert len(energy.cop_samples) == 1
    # Until three runs were measured the data sheet COP is used.
    assert energy.heat - heat_before == pytest.approx(0.395 * 65 / 60 * 3.32, abs=0.001)

    # Hot water drawn during the run: not evaluated.
    t += timedelta(minutes=5)
    energy.async_process(data(1, 49.0), t)
    for temperature in (50.0, 51.0, 48.0, 49.0, 50.0, 51.0, 52.0, 53.0):
        t += timedelta(minutes=5)
        energy.async_process(data(1, temperature), t)
    t += timedelta(minutes=5)
    energy.async_process(data(0, 53.0), t)
    assert len(energy.cop_samples) == 1

    # Heating element: counted with COP 1.
    heat_before = energy.heat
    t += timedelta(minutes=10)
    energy.async_process(data(0, 53.0, heater=1), t)
    t += timedelta(minutes=10)
    energy.async_process(data(0, 54.0, heater=1), t)
    assert energy.heat - heat_before == pytest.approx(2.0 / 6, abs=0.001)

    entry.runtime_data.async_update_listeners()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.warmwasser_cop_last_run").state == "3.27"
    assert float(hass.states.get("sensor.warmwasser_heat").state) == pytest.approx(
        energy.heat, abs=0.001
    )
    assert hass.states.get("sensor.warmwasser_cop_median").attributes["runs"] == 1
    assert await hass.config_entries.async_unload(entry.entry_id)

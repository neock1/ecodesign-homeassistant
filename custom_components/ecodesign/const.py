"""Constants and Modbus register map for EcoDesign hot water heat pumps.

Register map taken from the EcoDesign ED300 KWL / VC200 manual, chapter 9.5
"Modbus-Parameter".
"""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "ecodesign"
MANUFACTURER: Final = "EcoDesign"
DEFAULT_MODEL: Final = "ED300 KWL"

CONF_DEVICE_ID: Final = "device_id"
CONF_FRAMER: Final = "framer"

FRAMER_TCP: Final = "tcp"
FRAMER_RTU_OVER_TCP: Final = "rtuovertcp"

DEFAULT_PORT: Final = 502
DEFAULT_DEVICE_ID: Final = 1
DEFAULT_SCAN_INTERVAL: Final = 60
MIN_SCAN_INTERVAL: Final = 10
MAX_SCAN_INTERVAL: Final = 600
DEFAULT_TIMEOUT: Final = 5

CONF_CLOCK_SYNC: Final = "clock_sync"
CONF_CLOCK_MAX_DRIFT: Final = "clock_max_drift"
DEFAULT_CLOCK_SYNC: Final = False
DEFAULT_CLOCK_MAX_DRIFT: Final = 60  # seconds
CLOCK_SYNC_MIN_INTERVAL: Final = 86400  # at most one automatic sync per day
CLOCK_READ_INTERVAL: Final = 3600  # the device clock is read once per hour

# ---------------------------------------------------------------------------
# Holding registers (function 3 read / function 6 write)
# ---------------------------------------------------------------------------
HR_T_SETPOINT: Final = 4  # °C, 5..62
HR_T_MIN: Final = 5  # °C, second heat source T min
HR_T2_MIN: Final = 6  # °C, frost protection
HR_TIMER: Final = 7  # 0/1
HR_START_HOUR: Final = 8
HR_START_MIN: Final = 9
HR_STOP_HOUR: Final = 10
HR_STOP_MIN: Final = 11
HR_OPERATING_MODE: Final = 12  # 0..5
HR_LEGIONELLA: Final = 13  # 0 off, 1 60°C, 2 65°C
HR_T_MIN_RL: Final = 14  # °C, 5..20
HR_FAN_SPEED_HP: Final = 15  # AC: 0..1, EC: 0..3
HR_VENTILATION: Final = 16  # 0..3
HR_PV_MODE: Final = 17  # 0..3
HR_T_PV_HP: Final = 18  # °C
HR_T_PV_EL: Final = 19  # °C
HR_HOLIDAY: Final = 20  # 0..5
HR_HOLIDAY_DAYS: Final = 21  # 1..99
HR_BOOST: Final = 22  # 0/1
HR_FAN_PAUSE: Final = 23  # 0..6
HR_LANGUAGE: Final = 25  # 0..11
HR_DEFROST: Final = 26  # 0 air, 1 gas, 2 Tmin RF
HR_ANODE: Final = 27  # 0/1
HR_T_MAX: Final = 28  # °C
HR_FAN_TYPE: Final = 29  # 0 AC, 1 EC
HR_EC_LEVEL1: Final = 30  # %
HR_EC_LEVEL2: Final = 31  # %
HR_EC_LEVEL3: Final = 32  # %
HR_LEGIONELLA_DAYS: Final = 33  # 3..14
HR_RTC_SEC: Final = 103
HR_RTC_MIN: Final = 104
HR_RTC_HOUR: Final = 105
HR_RTC_DAY: Final = 106  # day of week (numbering not documented)
HR_RTC_DATE: Final = 107  # day of month
HR_RTC_MONTH: Final = 108
HR_RTC_YEAR: Final = 109

# ---------------------------------------------------------------------------
# Input registers (function 4, read only)
# ---------------------------------------------------------------------------
IR_PRESSOSTAT: Final = 0
IR_PV_CONTACT: Final = 1
IR_T1_EVAPORATOR: Final = 7  # 0.1 °C
IR_T2_WATER: Final = 8  # 0.1 °C
IR_RELAY_COMPRESSOR: Final = 9
IR_RELAY_HEATING_ELEMENT: Final = 10
IR_RELAY_BOILER: Final = 11
IR_RELAY_SOLENOID_VALVE: Final = 12
IR_RELAY_CONDENSER: Final = 13
IR_RELAY_FAN: Final = 14
IR_FAN_OUTPUT: Final = 15  # 0..1000 = 0..10 V
IR_STATUS: Final = 16  # bit field
IR_REST_DAYS: Final = 17
IR_ALARM: Final = 18  # bit field
IR_FW_VERSION: Final = 119  # 0.1

HOLDING_REGISTERS: Final = frozenset(
    {
        *range(HR_T_SETPOINT, HR_LANGUAGE - 1),  # 4..23
        *range(HR_LANGUAGE, HR_LEGIONELLA_DAYS + 1),  # 25..33
        *range(HR_RTC_SEC, HR_RTC_YEAR + 1),  # 103..109
    }
)
INPUT_REGISTERS: Final = frozenset(
    {
        IR_PRESSOSTAT,
        IR_PV_CONTACT,
        *range(IR_T1_EVAPORATOR, IR_ALARM + 1),  # 7..18
        IR_FW_VERSION,
    }
)
# Input registers that hold signed 16 bit values.
SIGNED_INPUT_REGISTERS: Final = frozenset({IR_T1_EVAPORATOR, IR_T2_WATER})

# Status bit field (input register 16): bit value -> translation key
STATUS_FLAGS: Final[dict[int, str]] = {
    1: "off",
    2: "standby",
    4: "running",
    8: "legionella",
    16: "bit_4",
    32: "legionella_end",
    64: "defrost",
    128: "defrost_end",
    256: "fault",
    512: "boost",
    1024: "heat_pump_locked",
    2048: "holiday",
    4096: "smart_grid",
    8192: "pv_heat_pump",
    16384: "pv_electric",
    32768: "pv_heat_pump_electric",
}

# Select option tables: register value -> option key
OPERATING_MODES: Final[dict[int, str]] = {
    0: "off",
    1: "heat_pump",
    2: "electric",
    3: "heat_pump_electric",
    4: "boiler",
    5: "heat_pump_boiler",
}
LEGIONELLA_OPTIONS: Final[dict[int, str]] = {0: "off", 1: "t60", 2: "t65"}
FAN_SPEED_AC_OPTIONS: Final[dict[int, str]] = {0: "low", 1: "high"}
FAN_SPEED_EC_OPTIONS: Final[dict[int, str]] = {0: "off", 1: "low", 2: "mid", 3: "high"}
VENTILATION_EC_OPTIONS: Final[dict[int, str]] = {0: "off", 1: "low", 2: "mid", 3: "high"}
VENTILATION_AC_OPTIONS: Final[dict[int, str]] = {0: "off", 1: "low", 2: "high"}

# Entities that only make sense with an EC fan (removed when the device reports an AC fan).
EC_ONLY_KEYS: Final = ("ec_fan_level_1", "ec_fan_level_2", "ec_fan_level_3", "fan_output")
PV_MODE_OPTIONS: Final[dict[int, str]] = {
    0: "off",
    1: "heat_pump",
    2: "electric",
    3: "heat_pump_electric",
}
HOLIDAY_OPTIONS: Final[dict[int, str]] = {
    0: "off",
    1: "one_week",
    2: "two_weeks",
    3: "three_weeks",
    4: "three_days",
    5: "manual",
}
FAN_PAUSE_OPTIONS: Final[dict[int, str]] = {
    0: "off",
    1: "p30m_15s",
    2: "p30m_30s",
    3: "p60m_15s",
    4: "p60m_30s",
    5: "p90m_15s",
    6: "p90m_30s",
}
LANGUAGE_OPTIONS: Final[dict[int, str]] = {
    0: "english",
    1: "german",
    2: "french",
    3: "dutch",
    4: "spanish",
    5: "italian",
    6: "danish",
    7: "swedish",
    8: "norwegian",
    9: "polish",
    10: "slovenian",
    11: "croatian",
}
DEFROST_OPTIONS: Final[dict[int, str]] = {0: "air", 1: "gas", 2: "tmin_rf"}

# ---------------------------------------------------------------------------
# Estimated power consumption (options)
# ---------------------------------------------------------------------------
# The device has no power meter. Its consumption is estimated from the relay
# states. Defaults from the ED 300 WT/E data sheet (compressor 0.395 kW,
# auxiliary heater 2.0 kW); fan alone and standby are estimates.
CONF_POWER_COMPRESSOR: Final = "power_compressor"
CONF_POWER_HEATER: Final = "power_heater"
CONF_POWER_FAN: Final = "power_fan"
CONF_POWER_STANDBY: Final = "power_standby"
CONF_HOUSE_POWER_ENTITY: Final = "house_power_entity"
CONF_HOUSE_ENERGY_TODAY_ENTITY: Final = "house_energy_today_entity"

DEFAULT_POWER_COMPRESSOR: Final = 395
DEFAULT_POWER_HEATER: Final = 2000
DEFAULT_POWER_FAN: Final = 40
DEFAULT_POWER_STANDBY: Final = 5.0

# Calibration against the house power meter
CALIBRATION_DELAY: Final = 30  # seconds after a relay change was seen
CALIBRATION_SAMPLES: Final = 20  # median over the last n measurements
CALIBRATION_MIN_SAMPLES: Final = 5  # needed before a value can be applied
CALIBRATION_HISTORY: Final = 600  # seconds of house power readings kept
# Accept a measured step between these multiples of the configured power.
CALIBRATION_MIN_RATIO: Final = 0.4
CALIBRATION_MAX_RATIO: Final = 2.5
# Do not integrate across gaps longer than this (e.g. connection lost).
ENERGY_MAX_GAP: Final = 900  # seconds

# ---------------------------------------------------------------------------
# Estimated heat output
# ---------------------------------------------------------------------------
# Heat of each compressor run from the rise of the tank temperature T2:
# volume x 1.163 Wh/(l*K) x rise + standing losses over the run time.
CONF_TANK_VOLUME: Final = "tank_volume"
CONF_STANDING_LOSS: Final = "standing_loss"
DEFAULT_TANK_VOLUME: Final = 296  # l, ED 300 WT/E
DEFAULT_STANDING_LOSS: Final = 20  # W, ED 300 data sheet (WPZ Buchs)
DEFAULT_COP: Final = 3.32  # data sheet, used until enough runs were measured
WATER_HEAT_CAPACITY: Final = 1.163  # Wh/(l*K)
COP_SAMPLES: Final = 20  # median over the last n clean runs
COP_MIN_SAMPLES: Final = 3  # use the measured median from this many runs on
RUN_MIN_DURATION: Final = 600  # s, shorter runs are not evaluated
RUN_MIN_RISE: Final = 2.0  # K
RUN_DRAW_OFF_DROP: Final = 0.5  # K below the maximum during a run = hot water was drawn
COP_MIN: Final = 1.0
COP_MAX: Final = 8.0

"""Config flow for EcoDesign."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT, CONF_SCAN_INTERVAL
from homeassistant.core import callback
from homeassistant.data_entry_flow import AbortFlow
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .api import EcodesignClient, EcodesignError
from .const import (
    CONF_CLOCK_MAX_DRIFT,
    CONF_CLOCK_SYNC,
    CONF_DEVICE_ID,
    CONF_FRAMER,
    CONF_HOUSE_ENERGY_TODAY_ENTITY,
    CONF_HOUSE_POWER_ENTITY,
    CONF_POWER_COMPRESSOR,
    CONF_POWER_FAN,
    CONF_POWER_HEATER,
    CONF_POWER_STANDBY,
    CONF_STANDING_LOSS,
    CONF_TANK_VOLUME,
    DEFAULT_CLOCK_MAX_DRIFT,
    DEFAULT_CLOCK_SYNC,
    DEFAULT_DEVICE_ID,
    DEFAULT_PORT,
    DEFAULT_POWER_COMPRESSOR,
    DEFAULT_POWER_FAN,
    DEFAULT_POWER_HEATER,
    DEFAULT_POWER_STANDBY,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_STANDING_LOSS,
    DEFAULT_TANK_VOLUME,
    DOMAIN,
    FRAMER_RTU_OVER_TCP,
    FRAMER_TCP,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

DEFAULT_NAME = "EcoDesign"


def _scan_interval_field(default: int) -> dict[Any, Any]:
    default = min(max(default, MIN_SCAN_INTERVAL), MAX_SCAN_INTERVAL)
    return {
        vol.Required(CONF_SCAN_INTERVAL, default=default): vol.All(
            NumberSelector(
                NumberSelectorConfig(
                    min=MIN_SCAN_INTERVAL,
                    max=MAX_SCAN_INTERVAL,
                    unit_of_measurement="s",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Coerce(int),
        )
    }


def _watts(maximum: float, step: float = 1) -> vol.All:
    return vol.All(
        NumberSelector(
            NumberSelectorConfig(
                min=0, max=maximum, step=step, unit_of_measurement="W", mode=NumberSelectorMode.BOX
            )
        ),
        vol.Coerce(float),
    )


def _energy_fields(options: dict[str, Any]) -> dict[Any, Any]:
    """Power values for the consumption estimate and the house meter sensors."""
    fields: dict[Any, Any] = {}
    for key, default, maximum, step in (
        (CONF_POWER_COMPRESSOR, DEFAULT_POWER_COMPRESSOR, 2000, 1),
        (CONF_POWER_HEATER, DEFAULT_POWER_HEATER, 5000, 1),
        (CONF_POWER_FAN, DEFAULT_POWER_FAN, 500, 1),
        (CONF_POWER_STANDBY, DEFAULT_POWER_STANDBY, 100, 0.5),
    ):
        fields[vol.Required(key, default=options.get(key, default))] = _watts(maximum, step)
    fields[
        vol.Required(CONF_TANK_VOLUME, default=options.get(CONF_TANK_VOLUME, DEFAULT_TANK_VOLUME))
    ] = vol.All(
        NumberSelector(
            NumberSelectorConfig(
                min=50, max=1000, unit_of_measurement="l", mode=NumberSelectorMode.BOX
            )
        ),
        vol.Coerce(float),
    )
    fields[
        vol.Required(
            CONF_STANDING_LOSS, default=options.get(CONF_STANDING_LOSS, DEFAULT_STANDING_LOSS)
        )
    ] = _watts(200)
    for key, device_class in (
        (CONF_HOUSE_POWER_ENTITY, "power"),
        (CONF_HOUSE_ENERGY_TODAY_ENTITY, "energy"),
    ):
        # Optional with a suggested value, so the field can be cleared again.
        fields[vol.Optional(key, description={"suggested_value": options.get(key)})] = (
            EntitySelector(EntitySelectorConfig(domain="sensor", device_class=device_class))
        )
    return fields


def _connection_schema(defaults: dict[str, Any], with_name: bool) -> vol.Schema:
    fields: dict[Any, Any] = {}
    if with_name:
        fields[vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, DEFAULT_NAME))] = str
    fields.update(
        {
            vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, vol.UNDEFINED)): str,
            vol.Required(CONF_PORT, default=defaults.get(CONF_PORT, DEFAULT_PORT)): vol.All(
                NumberSelector(NumberSelectorConfig(min=1, max=65535, mode=NumberSelectorMode.BOX)),
                vol.Coerce(int),
            ),
            vol.Required(
                CONF_DEVICE_ID, default=defaults.get(CONF_DEVICE_ID, DEFAULT_DEVICE_ID)
            ): vol.All(
                NumberSelector(NumberSelectorConfig(min=1, max=247, mode=NumberSelectorMode.BOX)),
                vol.Coerce(int),
            ),
            vol.Required(
                CONF_FRAMER, default=defaults.get(CONF_FRAMER, FRAMER_TCP)
            ): SelectSelector(
                SelectSelectorConfig(
                    options=[FRAMER_TCP, FRAMER_RTU_OVER_TCP],
                    mode=SelectSelectorMode.LIST,
                    translation_key="framer",
                )
            ),
        }
    )
    if with_name:
        fields.update(_scan_interval_field(defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)))
    return vol.Schema(fields)


async def _async_validate(data: dict[str, Any]) -> None:
    client = EcodesignClient(
        data[CONF_HOST], data[CONF_PORT], data[CONF_DEVICE_ID], data[CONF_FRAMER]
    )
    try:
        await client.async_read_firmware()
    finally:
        await client.close()


def _unique_id(data: dict[str, Any]) -> str:
    return f"{data[CONF_HOST]}:{data[CONF_PORT]}:{data[CONF_DEVICE_ID]}"


class EcodesignConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for EcoDesign."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the connection details."""
        errors: dict[str, str] = {}
        if user_input is not None:
            await self.async_set_unique_id(_unique_id(user_input))
            self._abort_if_unique_id_configured()
            errors = await self._async_try_connect(user_input)
            if not errors:
                data = dict(user_input)
                name = data.pop(CONF_NAME)
                scan_interval = data.pop(CONF_SCAN_INTERVAL)
                return self.async_create_entry(
                    title=name, data=data, options={CONF_SCAN_INTERVAL: scan_interval}
                )
        return self.async_show_form(
            step_id="user",
            data_schema=_connection_schema(user_input or {}, with_name=True),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the connection details."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            await self.async_set_unique_id(_unique_id(user_input))
            self._abort_if_used_by_other_entry(entry)
            errors = await self._async_try_connect(user_input)
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, unique_id=_unique_id(user_input), data_updates=user_input
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_connection_schema(user_input or dict(entry.data), with_name=False),
            errors=errors,
        )

    def _abort_if_used_by_other_entry(self, entry: ConfigEntry) -> None:
        for other in self._async_current_entries(include_ignore=False):
            if other.entry_id != entry.entry_id and other.unique_id == self.unique_id:
                raise AbortFlow("already_configured")

    async def _async_try_connect(self, data: dict[str, Any]) -> dict[str, str]:
        try:
            await _async_validate(data)
        except EcodesignError as err:
            _LOGGER.debug("Connection test failed: %s", err)
            return {"base": "cannot_connect"}
        except Exception:
            _LOGGER.exception("Unexpected error while testing the connection")
            return {"base": "unknown"}
        return {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return EcodesignOptionsFlow()


class EcodesignOptionsFlow(OptionsFlow):
    """Polling interval and device clock options."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        options = self.config_entry.options
        current = options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    **_scan_interval_field(current),
                    vol.Required(
                        CONF_CLOCK_SYNC, default=options.get(CONF_CLOCK_SYNC, DEFAULT_CLOCK_SYNC)
                    ): BooleanSelector(),
                    vol.Required(
                        CONF_CLOCK_MAX_DRIFT,
                        default=options.get(CONF_CLOCK_MAX_DRIFT, DEFAULT_CLOCK_MAX_DRIFT),
                    ): vol.All(
                        NumberSelector(
                            NumberSelectorConfig(
                                min=10,
                                max=3600,
                                unit_of_measurement="s",
                                mode=NumberSelectorMode.BOX,
                            )
                        ),
                        vol.Coerce(int),
                    ),
                    **_energy_fields(options),
                }
            ),
        )

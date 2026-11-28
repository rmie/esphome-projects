"""Config flow for MCZ Maestro."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback

from .const import (
    CONF_HOST,
    CONF_INTERFACE,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    DEFAULT_HOST,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


def _get_user_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(
                CONF_HOST,
                default=defaults.get(CONF_HOST, DEFAULT_HOST),
            ): str,
            vol.Required(
                CONF_PORT,
                default=defaults.get(CONF_PORT, DEFAULT_PORT),
            ): int,
            vol.Optional(
                CONF_INTERFACE,
                description={"suggested_value": defaults.get(CONF_INTERFACE, "")},
            ): str,
            vol.Optional(
                CONF_SCAN_INTERVAL,
                default=defaults.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): int,
        }
    )


class MaestroConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle config flow for MCZ Maestro."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            # Normalize interface
            interface = user_input.get(CONF_INTERFACE)
            if not interface or not str(interface).strip():
                user_input[CONF_INTERFACE] = None
            else:
                user_input[CONF_INTERFACE] = str(interface).strip()

            # Ensure unique entry per host
            await self.async_set_unique_id(f"{user_input[CONF_HOST]}:{user_input[CONF_PORT]}")
            self._abort_if_unique_id_configured()

            # Try basic connection test (non-fatal if offline right now)
            try:
                import websockets
                uri = f"ws://{user_input[CONF_HOST]}:{user_input[CONF_PORT]}"
                async with websockets.connect(
                    uri,
                    open_timeout=3,
                    origin="",
                ):
                    pass
            except Exception as exc:
                _LOGGER.warning("Initial connection test failed (%s), creating entry anyway", exc)

            return self.async_create_entry(
                title=f"MCZ Stove ({user_input[CONF_HOST]})",
                data=user_input,
            )

        return self.async_show_form(
            step_id="user",
            data_schema=_get_user_schema(),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        return MaestroOptionsFlow(config_entry)


class MaestroOptionsFlow(config_entries.OptionsFlow):
    """Options flow for adjusting scan interval and interface."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        if user_input is not None:
            interface = user_input.get(CONF_INTERFACE)
            if not interface or not str(interface).strip():
                user_input[CONF_INTERFACE] = None
            else:
                user_input[CONF_INTERFACE] = str(interface).strip()
            return self.async_create_entry(title="", data=user_input)

        current = self._config_entry.data
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_INTERFACE,
                    description={"suggested_value": current.get(CONF_INTERFACE) or ""},
                ): str,
                vol.Optional(
                    CONF_SCAN_INTERVAL,
                    default=current.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): int,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)

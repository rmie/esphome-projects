"""Config flow for MCZ Maestro."""
from __future__ import annotations

import asyncio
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

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST, default=DEFAULT_HOST): str,
        vol.Required(CONF_PORT, default=DEFAULT_PORT): int,
        vol.Optional(CONF_INTERFACE, default=""): str,
        vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): int,
    }
)


class MaestroConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle config flow for MCZ Maestro."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            # Normalize empty interface to None
            if not user_input.get(CONF_INTERFACE):
                user_input[CONF_INTERFACE] = None

            # Basic connectivity check
            try:
                import websockets
                uri = f"ws://{user_input[CONF_HOST]}:{user_input[CONF_PORT]}"
                async with websockets.connect(
                    uri,
                    open_timeout=5,
                    origin="",
                ) as ws:
                    await ws.send("C|RecuperoInfo")
                    # We just need to confirm we can connect; don't wait for data
            except Exception as exc:
                _LOGGER.debug("Connection test failed: %s", exc)
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(
                    title=f"MCZ Stove ({user_input[CONF_HOST]})",
                    data=user_input,
                )

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_SCHEMA,
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return MaestroOptionsFlow(config_entry)


class MaestroOptionsFlow(config_entries.OptionsFlow):
    """Options flow for adjusting scan interval and interface."""

    def __init__(self, config_entry):
        self._config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        if user_input is not None:
            if not user_input.get(CONF_INTERFACE):
                user_input[CONF_INTERFACE] = None
            return self.async_create_entry(title="", data=user_input)

        current = self._config_entry.data
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_INTERFACE,
                    default=current.get(CONF_INTERFACE) or "",
                ): str,
                vol.Optional(
                    CONF_SCAN_INTERVAL,
                    default=current.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): int,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)

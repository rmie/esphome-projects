"""Coordinator: owns the MaestroClient and distributes state to entities."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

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
from .maestro_client import MaestroClient

_LOGGER = logging.getLogger(__name__)


class MaestroCoordinator(DataUpdateCoordinator):
    """Central coordinator for one stove connection.

    Uses DataUpdateCoordinator so all entities get automatic update signals,
    driven by WebSocket push callbacks wrapped via loop.call_soon_threadsafe.
    """

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
        )
        self._entry = entry
        self._client: MaestroClient | None = None
        self.available = False

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def async_connect(self) -> None:
        """Create and start the WebSocket client."""
        opts = self._entry.data
        self._client = MaestroClient(
            host=opts.get(CONF_HOST, DEFAULT_HOST),
            port=opts.get(CONF_PORT, DEFAULT_PORT),
            scan_interval=opts.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            interface=opts.get(CONF_INTERFACE),
            on_state=self._threadsafe_on_state,
            on_connected=self._threadsafe_on_connected,
            on_disconnected=self._threadsafe_on_disconnected,
        )
        self._client.start()
        # Give the connection a moment to establish
        await asyncio.sleep(1)

    async def async_disconnect(self) -> None:
        if self._client:
            await self._client.stop()
            self._client = None

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------

    def send_command(self, name: str, value: Any) -> None:
        """Queue a command to be sent to the stove."""
        if self._client is None:
            _LOGGER.warning("Cannot send command %s — client not running", name)
            return
        self._client.enqueue_command(name, value)

    # ------------------------------------------------------------------
    # Threadsafe dispatches into HA loop
    # ------------------------------------------------------------------

    def _threadsafe_on_state(self, state: dict) -> None:
        self.hass.loop.call_soon_threadsafe(self._handle_state, state)

    def _threadsafe_on_connected(self) -> None:
        self.hass.loop.call_soon_threadsafe(self._handle_connected)

    def _threadsafe_on_disconnected(self) -> None:
        self.hass.loop.call_soon_threadsafe(self._handle_disconnected)

    # ------------------------------------------------------------------
    # Callbacks executed in HA asyncio loop
    # ------------------------------------------------------------------

    @callback
    def _handle_state(self, state: dict) -> None:
        self.available = True
        self.async_set_updated_data(state)

    @callback
    def _handle_connected(self) -> None:
        _LOGGER.info("Stove WebSocket connected")
        self.available = True
        self.async_update_listeners()

    @callback
    def _handle_disconnected(self) -> None:
        _LOGGER.warning("Stove WebSocket disconnected")
        self.available = False
        self.async_update_listeners()

"""Coordinator: owns the MaestroClient, integrates pellet consumption, and distributes state."""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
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

STORAGE_VERSION = 1
STORAGE_KEY = f"{DOMAIN}.storage"

DEFAULT_BAG_CAPACITY = 350000.0  # rotations per bag (~15kg)


class MaestroCoordinator(DataUpdateCoordinator):
    """Central coordinator for one stove connection with pellet tracking.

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

        # Persistent storage for pellet tracking
        self._store = Store(hass, STORAGE_VERSION, f"{STORAGE_KEY}_{entry.entry_id}")
        self.total_rotations: float = 0.0
        self.rotations_since_refill: float = 0.0
        self.bag_capacity: float = DEFAULT_BAG_CAPACITY
        self.last_refill: str | None = None
        self._last_rpm_time: float | None = None

    @property
    def client_connected(self) -> bool:
        """Return True if WebSocket is actively connected."""
        return self._client.connected if self._client else False

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def async_connect(self) -> None:
        """Load persistent pellet data, create and start the WebSocket client."""
        # Load saved pellet tracking state
        stored_data = await self._store.async_load()
        if stored_data:
            self.total_rotations = float(stored_data.get("total_rotations", 0.0))
            self.rotations_since_refill = float(stored_data.get("rotations_since_refill", 0.0))
            self.bag_capacity = float(stored_data.get("bag_capacity", DEFAULT_BAG_CAPACITY))
            self.last_refill = stored_data.get("last_refill")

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
        await self._async_save_pellet_data()
        if self._client:
            await self._client.stop()
            self._client = None

    async def _async_save_pellet_data(self) -> None:
        """Persist pellet counter data to disk."""
        await self._store.async_save(
            {
                "total_rotations": round(self.total_rotations, 1),
                "rotations_since_refill": round(self.rotations_since_refill, 1),
                "bag_capacity": self.bag_capacity,
                "last_refill": self.last_refill,
            }
        )

    # ------------------------------------------------------------------
    # Pellet Tracking Actions
    # ------------------------------------------------------------------

    async def async_refill_pellets(self) -> None:
        """Reset the counter since last refill and save."""
        self.rotations_since_refill = 0.0
        self.last_refill = datetime.now(timezone.utc).isoformat()
        await self._async_save_pellet_data()
        _LOGGER.info("Pellet refill recorded: reset rotations to 0")
        if self.data:
            self._inject_pellet_metrics(self.data)
            self.async_set_updated_data(dict(self.data))

    async def async_set_bag_capacity(self, capacity: float) -> None:
        """Update bag capacity setting."""
        self.bag_capacity = max(1000.0, float(capacity))
        await self._async_save_pellet_data()
        if self.data:
            self._inject_pellet_metrics(self.data)
            self.async_set_updated_data(dict(self.data))

    def _inject_pellet_metrics(self, state: dict) -> None:
        """Add calculated pellet metrics into the state dict for entities."""
        state["Pellet_Total_Rotations"] = round(self.total_rotations)
        state["Pellet_Rotations_Since_Refill"] = round(self.rotations_since_refill)
        state["Pellet_Last_Refill"] = self.last_refill
        state["Pellet_Bag_Capacity"] = self.bag_capacity

        # Calculate remaining hopper level % (0 to 100)
        remaining_pct = max(0.0, min(100.0, 100.0 * (1.0 - (self.rotations_since_refill / self.bag_capacity))))
        state["Pellet_Hopper_Level"] = round(remaining_pct, 1)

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
        now = time.monotonic()

        # Integrate RPM over elapsed time
        rpm = state.get("RPM_WormWheel_Live")
        if rpm is not None and self._last_rpm_time is not None:
            elapsed_sec = now - self._last_rpm_time
            # Cap elapsed time at 60s in case of disconnect gaps
            if 0 < elapsed_sec <= 60:
                delta_rotations = (float(rpm) * elapsed_sec) / 60.0
                if delta_rotations > 0:
                    self.total_rotations += delta_rotations
                    self.rotations_since_refill += delta_rotations
                    # Save periodically every 500 rotations
                    if int(self.rotations_since_refill) % 500 < int(delta_rotations) + 1:
                        self.hass.async_create_task(self._async_save_pellet_data())

        self._last_rpm_time = now

        # Inject pellet fields into coordinator data
        self._inject_pellet_metrics(state)
        self.async_set_updated_data(state)

    @callback
    def _handle_connected(self) -> None:
        _LOGGER.info("Stove WebSocket connected")
        self.available = True
        self._last_rpm_time = time.monotonic()
        self.async_update_listeners()

    @callback
    def _handle_disconnected(self) -> None:
        _LOGGER.warning("Stove WebSocket disconnected")
        self.available = False
        self._last_rpm_time = None
        self.hass.async_create_task(self._async_save_pellet_data())
        self.async_update_listeners()

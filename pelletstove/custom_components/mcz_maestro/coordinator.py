"""Coordinator: owns the MaestroClient, integrates pellet consumption, and predicts remaining time."""
from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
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

DEFAULT_BAG_CAPACITY = 350000.0   # rotations per bag (~15kg)
BAG_WEIGHT_KG = 15.0              # standard pellet bag weight
ROLLING_WINDOW_SECONDS = 900.0    # 15 minutes rolling window for rate calculation
MIN_ACTIVE_BURN_RATE_KG_H = 0.25  # minimum plausible burn rate (stoves min is ~0.6 kg/h)
DEFAULT_NOMINAL_BURN_RATE = 0.90  # fallback nominal burn rate if no history yet (~Power 2)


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
        self._last_active_burn_rate_kg_h: float = DEFAULT_NOMINAL_BURN_RATE
        self._last_rpm_time: float | None = None

        # Rolling window history for burn rate: deque of (monotonic_timestamp, total_rotations)
        self._rate_history: deque[tuple[float, float]] = deque()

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
            stored_rate = stored_data.get("last_active_burn_rate")
            if stored_rate and float(stored_rate) >= MIN_ACTIVE_BURN_RATE_KG_H:
                self._last_active_burn_rate_kg_h = float(stored_rate)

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
                "last_active_burn_rate": round(self._last_active_burn_rate_kg_h, 3),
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
        """Add calculated pellet metrics and predictions into state dict."""
        now = time.monotonic()
        state["Pellet_Total_Rotations"] = round(self.total_rotations)
        state["Pellet_Rotations_Since_Refill"] = round(self.rotations_since_refill)
        state["Pellet_Last_Refill"] = self.last_refill
        state["Pellet_Bag_Capacity"] = self.bag_capacity

        # Remaining capacity
        remaining_rotations = max(0.0, self.bag_capacity - self.rotations_since_refill)
        remaining_pct = max(0.0, min(100.0, 100.0 * (remaining_rotations / self.bag_capacity)))
        remaining_weight_kg = (remaining_rotations / self.bag_capacity) * BAG_WEIGHT_KG

        state["Pellet_Hopper_Level"] = round(remaining_pct, 1)
        state["Pellet_Remaining_Weight"] = round(remaining_weight_kg, 1)

        # Check if the stove is in an active feeding/burning state (Power 1..5)
        raw_state = state.get("Stove_State")
        try:
            stove_state = int(raw_state) if raw_state is not None else 0
        except (ValueError, TypeError):
            stove_state = 0

        rpm = state.get("RPM_WormWheel_Live") or 0
        is_actively_feeding = (11 <= stove_state <= 15) and (rpm > 0)

        current_rate_kg_h = 0.0

        if is_actively_feeding and len(self._rate_history) >= 2:
            oldest_time, oldest_rot = self._rate_history[0]
            elapsed_window = now - oldest_time
            delta_rot = self.total_rotations - oldest_rot

            if elapsed_window >= 60.0 and delta_rot > 0:
                rotations_per_hour = (delta_rot / elapsed_window) * 3600.0
                calc_rate = (rotations_per_hour / self.bag_capacity) * BAG_WEIGHT_KG
                if calc_rate >= MIN_ACTIVE_BURN_RATE_KG_H:
                    current_rate_kg_h = calc_rate
                    self._last_active_burn_rate_kg_h = calc_rate

        # Live burn rate: only positive if actively feeding
        state["Pellet_Burn_Rate"] = round(current_rate_kg_h, 2)

        # Time remaining:
        # When actively burning, use current rate;
        # When cooling down or off, use the last active rate (prevents division by zero / decaying rate explosion)
        effective_pred_rate = current_rate_kg_h if current_rate_kg_h >= MIN_ACTIVE_BURN_RATE_KG_H else self._last_active_burn_rate_kg_h

        if effective_pred_rate >= MIN_ACTIVE_BURN_RATE_KG_H and remaining_weight_kg > 0:
            state["Pellet_Time_Remaining"] = round(remaining_weight_kg / effective_pred_rate, 1)
        else:
            state["Pellet_Time_Remaining"] = None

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

        # Only accumulate rate history while actively feeding pellets
        raw_state = state.get("Stove_State")
        try:
            stove_state = int(raw_state) if raw_state is not None else 0
        except (ValueError, TypeError):
            stove_state = 0

        if (11 <= stove_state <= 15) and ((rpm or 0) > 0):
            self._rate_history.append((now, self.total_rotations))
            cutoff = now - ROLLING_WINDOW_SECONDS
            while self._rate_history and self._rate_history[0][0] < cutoff:
                self._rate_history.popleft()
        else:
            # Feeder is stopped (cooling down, extinguishing, off, or pause)
            # Clear the rate history buffer so old rotations don't create a false decaying rate
            if self._rate_history:
                self._rate_history.clear()

        # Inject pellet fields & predictions into coordinator data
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

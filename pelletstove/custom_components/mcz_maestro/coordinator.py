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

# Keep envelope version at 1: HA Store raises on version mismatch without a
# migrate func. Schema evolution is handled inside _load_stored_data by key
# presence ("pellets_kg_in_hopper" marks schema v2 payloads).
STORAGE_VERSION = 1
STORAGE_KEY = f"{DOMAIN}.storage"

# Pellet mass-balance model. Rotations are converted to kg via a learned
# kg_per_rotation factor; hopper level is tracked in kg, not rotations.
DEFAULT_KG_PER_ROTATION = 15.0 / 350000.0  # ~4.29e-5 kg per worm-wheel rotation
DEFAULT_HOPPER_CAPACITY_KG = 12.0
DEFAULT_REFILL_AMOUNT_KG = 15.0
KG_PER_ROTATION_MIN = 1.0e-5
KG_PER_ROTATION_MAX = 1.0e-4
HOPPER_CAPACITY_MIN_KG = 3.0
HOPPER_CAPACITY_MAX_KG = 30.0
KG_EWMA_ALPHA = 0.3
MIN_CLEAN_CYCLE_ROTATIONS = 1000.0

# Fume-temperature starvation detector. Per-feed-rate (RPM band) EMA baseline
# of fume temperature; starvation = sustained deficit below baseline while
# feed RPM stays constant.
FUME_BASELINE_ALPHA_UP = 0.05      # upward EMA — learn healthy fume quickly
FUME_BASELINE_ALPHA_DOWN = 0.0005  # downward leak — ~frozen so starvation
                                   # cannot drag the baseline down with it
FUME_BASELINE_DOWN_BAND_C = 8.0    # downward baseline updates blocked beyond this
FUME_MIN_BURN_TEMP_C = 60.0        # don't seed a baseline below this
STARVATION_DEFICIT_C = 10.0        # fume must be this far below baseline
STARVATION_CONFIRM_S = 600.0       # deficit must persist this long
STARVATION_DROP_C = 12.0           # fume must be this far below ~30 min ago
STARVATION_DROP_WINDOW_S = 1800.0
MIN_FEED_RPM = 50.0
RPM_BAND_WIDTH = 25.0               # worm-wheel RPM band per fume baseline
RPM_EMA_ALPHA = 0.15                # spike-rejection filter on feed RPM
RPM_STABILITY_PCT = 0.15            # max spread of filtered RPM over window
RPM_SAMPLE_WINDOW_S = 900.0         # retention for RPM stability samples
FLAME_ERROR_CONFIRM_S = 120.0       # error state must persist this long
BURN_RECENT_S = 1800.0              # error only counts within 30 min of burning

# Stove states meaning "actively burning at a power level"
POWER_STATES = range(11, 16)
# Stove error states that indicate flame/feed failure (A01 ignition, A02 no flame)
FLAME_ERROR_STATES = {50, 51}

ROLLING_WINDOW_SECONDS = 900.0    # 15 minutes rolling window for rate calculation
MIN_ACTIVE_BURN_RATE_KG_H = 0.25  # minimum plausible burn rate (stoves min is ~0.6 kg/h)
DEFAULT_NOMINAL_BURN_RATE = 0.90  # fallback nominal burn rate if no history yet (~Power 2)
PELLET_KWH_PER_KG = 4.8           # typical wood pellet calorific value (~4.8-4.9 kWh/kg)
# Natural gas calorific value for the gas-equivalent sensor (~10-11 kWh/m3 for
# Central European H-gas). Lets pellet consumption join an existing m3 gas meter
# in the energy dashboard, which cannot mix volume and energy gas sources.
GAS_EQUIVALENT_KWH_PER_M3 = 10.5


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
        # When True the integration intentionally holds no WS connection so an
        # external controller (e.g. the ESPHome wall display) can own the stove.
        self._released = False

        # Persistent storage for pellet tracking
        self._store = Store(hass, STORAGE_VERSION, f"{STORAGE_KEY}_{entry.entry_id}")

        # Rotation counters
        self.total_rotations: float = 0.0          # every revolution, incl. dry spin
        self.fed_rotations: float = 0.0            # revolutions while delivering pellets
        self.fed_rotations_since_refill: float = 0.0
        self.dry_rotations_since_refill: float = 0.0

        # Mass-balance pellet model
        self.pellets_kg_in_hopper: float = DEFAULT_HOPPER_CAPACITY_KG
        self.total_pellets_kg: float = 0.0
        self.kg_per_rotation: float = DEFAULT_KG_PER_ROTATION
        self.hopper_capacity_kg: float = DEFAULT_HOPPER_CAPACITY_KG
        self.refill_amount_kg: float = DEFAULT_REFILL_AMOUNT_KG

        # Empty detection state
        self.pellet_empty: bool = False
        self.empty_detected_at: str | None = None
        self.last_empty_detected_at: str | None = None
        self._starvation_since: float | None = None
        self._flame_error_since: float | None = None
        self._last_power_state_at: float | None = None
        self._kg_at_empty_flag: float = 0.0
        # Fume baseline per worm-wheel RPM band (feed rate), not power level —
        # fume temp tracks actual feed, which eco/modulation decouples from the
        # configured power level.
        self._fume_baselines: dict[int, float] = {}
        self._rpm_ema: float | None = None
        self._rpm_samples: deque[tuple[float, float]] = deque()
        self._fume_history: deque[tuple[float, float]] = deque()
        self._last_clean_refill: dict[str, float] | None = None

        self.last_refill: str | None = None
        self._last_active_burn_rate_kg_h: float = DEFAULT_NOMINAL_BURN_RATE
        self._last_rpm_time: float | None = None

        # Rolling window history for burn rate: deque of (monotonic_timestamp, fed_rotations)
        self._rate_history: deque[tuple[float, float]] = deque()

    @property
    def client_connected(self) -> bool:
        """Return True if WebSocket is actively connected."""
        return self._client.connected if self._client else False

    @property
    def stove_released(self) -> bool:
        """Return True if the stove WS was released to an external controller."""
        return self._released

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def async_connect(self) -> None:
        """Load persistent pellet data, create and start the WebSocket client."""
        stored_data = await self._store.async_load()
        if stored_data:
            self._load_stored_data(stored_data)

        if self._released:
            _LOGGER.info("Stove is released to an external controller; not connecting")
            return
        self._start_client()
        # Give the connection a moment to establish
        await asyncio.sleep(1)

    def _start_client(self) -> None:
        """Create and start the WebSocket client (unless already running)."""
        if self._client is not None:
            return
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

    def _load_stored_data(self, stored_data: dict) -> None:
        """Load persisted pellet data, migrating schema v1 (rotations/bag) to v2 (kg)."""
        self.total_rotations = float(stored_data.get("total_rotations", 0.0))
        self.last_refill = stored_data.get("last_refill")

        if "pellets_kg_in_hopper" in stored_data:
            # Schema v2
            self.fed_rotations = float(stored_data.get("fed_rotations", self.total_rotations))
            self.fed_rotations_since_refill = float(stored_data.get("fed_rotations_since_refill", 0.0))
            self.dry_rotations_since_refill = float(stored_data.get("dry_rotations_since_refill", 0.0))
            self.pellets_kg_in_hopper = float(stored_data.get("pellets_kg_in_hopper", DEFAULT_HOPPER_CAPACITY_KG))
            self.total_pellets_kg = float(stored_data.get("total_pellets_kg", 0.0))
            self.kg_per_rotation = float(stored_data.get("kg_per_rotation", DEFAULT_KG_PER_ROTATION))
            self.hopper_capacity_kg = float(stored_data.get("hopper_capacity_kg", DEFAULT_HOPPER_CAPACITY_KG))
            self.refill_amount_kg = float(stored_data.get("refill_amount_kg", DEFAULT_REFILL_AMOUNT_KG))
            self.pellet_empty = bool(stored_data.get("pellet_empty", False))
            self.empty_detected_at = stored_data.get("empty_detected_at")
            self.last_empty_detected_at = stored_data.get("last_empty_detected_at")
            self._last_clean_refill = stored_data.get("last_clean_refill")
            # fume_baselines (power-level keyed) was replaced by
            # fume_band_baselines (RPM-band keyed); old data is ignored and
            # relearned within the first burn.
            baselines = stored_data.get("fume_band_baselines") or {}
            self._fume_baselines = {int(k): float(v) for k, v in baselines.items()}
        else:
            # Schema v1: rotations_since_refill + bag_capacity (rotations per 15kg bag)
            rotations_since_refill = float(stored_data.get("rotations_since_refill", 0.0))
            bag_capacity = float(stored_data.get("bag_capacity", 350000.0))
            self.fed_rotations = self.total_rotations
            self.fed_rotations_since_refill = rotations_since_refill
            remaining_fraction = max(0.0, min(1.0, 1.0 - rotations_since_refill / bag_capacity))
            self.pellets_kg_in_hopper = remaining_fraction * DEFAULT_HOPPER_CAPACITY_KG
            self.kg_per_rotation = DEFAULT_KG_PER_ROTATION

        self._released = bool(stored_data.get("stove_released", False))

        stored_rate = stored_data.get("last_active_burn_rate")
        if stored_rate and float(stored_rate) >= MIN_ACTIVE_BURN_RATE_KG_H:
            self._last_active_burn_rate_kg_h = float(stored_rate)

        # Sanity-clamp learned/config values
        self.kg_per_rotation = min(max(self.kg_per_rotation, KG_PER_ROTATION_MIN), KG_PER_ROTATION_MAX)
        self.hopper_capacity_kg = min(max(self.hopper_capacity_kg, HOPPER_CAPACITY_MIN_KG), HOPPER_CAPACITY_MAX_KG)
        self.pellets_kg_in_hopper = min(max(self.pellets_kg_in_hopper, 0.0), self.hopper_capacity_kg)
        self.refill_amount_kg = min(max(self.refill_amount_kg, 0.5), 30.0)

    async def async_disconnect(self) -> None:
        await self._async_save_pellet_data()
        if self._client:
            await self._client.stop()
            self._client = None

    # ------------------------------------------------------------------
    # External controller handoff (release / resume the stove WS)
    # ------------------------------------------------------------------

    async def async_release_stove(self) -> None:
        """Disconnect from the stove WebSocket so an external controller can own it.

        The released flag is persisted so an HA restart does not silently
        steal the socket back while the display is in direct mode.
        """
        if self._released:
            return
        self._released = True
        if self._client is not None:
            await self._client.stop()
            self._client = None
        self.available = False
        self._last_rpm_time = None
        await self._async_save_pellet_data()
        _LOGGER.info("Stove released to external controller")
        self.async_update_listeners()

    async def async_resume_stove(self) -> None:
        """Reconnect to the stove WebSocket and resume HA control."""
        if not self._released:
            return
        self._released = False
        self._start_client()
        # Give the connection a moment to establish
        await asyncio.sleep(1)
        await self._async_save_pellet_data()
        _LOGGER.info("Stove resumed under HA control")
        self.async_update_listeners()

    async def _async_save_pellet_data(self) -> None:
        """Persist pellet counter data to disk."""
        await self._store.async_save(
            {
                "total_rotations": round(self.total_rotations, 1),
                "fed_rotations": round(self.fed_rotations, 1),
                "fed_rotations_since_refill": round(self.fed_rotations_since_refill, 1),
                "dry_rotations_since_refill": round(self.dry_rotations_since_refill, 1),
                "pellets_kg_in_hopper": round(self.pellets_kg_in_hopper, 3),
                "total_pellets_kg": round(self.total_pellets_kg, 3),
                "kg_per_rotation": self.kg_per_rotation,
                "hopper_capacity_kg": self.hopper_capacity_kg,
                "refill_amount_kg": self.refill_amount_kg,
                "pellet_empty": self.pellet_empty,
                "empty_detected_at": self.empty_detected_at,
                "last_empty_detected_at": self.last_empty_detected_at,
                "last_refill": self.last_refill,
                "last_clean_refill": self._last_clean_refill,
                "fume_band_baselines": {str(k): round(v, 2) for k, v in self._fume_baselines.items()},
                "last_active_burn_rate": round(self._last_active_burn_rate_kg_h, 3),
                "stove_released": self._released,
            }
        )

    # ------------------------------------------------------------------
    # Pellet Tracking Actions
    # ------------------------------------------------------------------

    async def async_refill_pellets(self, kg: float | None = None) -> None:
        """Record a pellet refill: add kg to the hopper mass balance.

        If the hopper was flagged empty, this completes a clean fill cycle and
        feeds the kg_per_rotation / hopper_capacity learners.
        """
        amount = self.refill_amount_kg if kg is None else float(kg)
        amount = min(max(amount, 0.1), 30.0)

        pellets_before = self.pellets_kg_in_hopper
        was_empty = self.pellet_empty or pellets_before <= 0.05

        # Learning from a completed empty -> fill -> empty cycle:
        # the previous clean refill's kg was fully delivered since then.
        if was_empty and self._last_clean_refill is not None:
            prev_rot = float(self._last_clean_refill.get("rot", 0.0))
            prev_kg = float(self._last_clean_refill.get("kg", 0.0))
            interval_rot = self.fed_rotations - prev_rot
            if interval_rot >= MIN_CLEAN_CYCLE_ROTATIONS and prev_kg > 0:
                sample = prev_kg / interval_rot
                if KG_PER_ROTATION_MIN <= sample <= KG_PER_ROTATION_MAX:
                    self.kg_per_rotation += KG_EWMA_ALPHA * (sample - self.kg_per_rotation)
                    _LOGGER.info(
                        "Updated kg_per_rotation -> %.3e (sample %.3e from %.1f kg / %.0f rot)",
                        self.kg_per_rotation, sample, prev_kg, interval_rot,
                    )
            # Hopper capacity ≈ amount the user puts in from empty
            if prev_kg > 0:
                self.hopper_capacity_kg += KG_EWMA_ALPHA * (prev_kg - self.hopper_capacity_kg)
                self.hopper_capacity_kg = min(
                    max(self.hopper_capacity_kg, HOPPER_CAPACITY_MIN_KG), HOPPER_CAPACITY_MAX_KG
                )

        self.pellets_kg_in_hopper = min(
            self.hopper_capacity_kg, self.pellets_kg_in_hopper + amount
        )
        effective_added = self.pellets_kg_in_hopper - pellets_before

        # Chain tracking for the next clean cycle
        if was_empty:
            self._last_clean_refill = {"rot": self.fed_rotations, "kg": effective_added}
        else:
            self._last_clean_refill = None

        self.pellet_empty = False
        self.empty_detected_at = None
        self._kg_at_empty_flag = 0.0
        self._flame_error_since = None
        self.fed_rotations_since_refill = 0.0
        self.dry_rotations_since_refill = 0.0
        self.last_refill = datetime.now(timezone.utc).isoformat()
        await self._async_save_pellet_data()
        _LOGGER.info(
            "Pellet refill recorded: +%.1f kg (effective %.1f), hopper now %.1f kg",
            amount, effective_added, self.pellets_kg_in_hopper,
        )
        if self.data:
            self._inject_pellet_metrics(self.data)
            self.async_set_updated_data(dict(self.data))

    async def async_clear_pellet_empty(self) -> None:
        """Clear the empty flag after a false positive.

        Reclassifies rotations counted as dry spin back into pellet delivery
        and restores the hopper estimate from its value at detection time.
        Only use when the stove kept burning normally — if the hopper really
        was empty, record a refill instead.
        """
        if not self.pellet_empty:
            return
        dry_rot = self.dry_rotations_since_refill
        dry_kg = dry_rot * self.kg_per_rotation
        self.fed_rotations += dry_rot
        self.fed_rotations_since_refill += dry_rot
        self.total_pellets_kg += dry_kg
        self.pellets_kg_in_hopper = min(
            self.hopper_capacity_kg,
            max(0.0, self._kg_at_empty_flag - dry_kg),
        )
        self.dry_rotations_since_refill = 0.0
        self.pellet_empty = False
        self.empty_detected_at = None
        self._starvation_since = None
        self._flame_error_since = None
        _LOGGER.info(
            "Pellet empty flag cleared: restored %.1f kg, reclassified %.0f rotations",
            self.pellets_kg_in_hopper, dry_rot,
        )
        await self._async_save_pellet_data()
        if self.data:
            self._inject_pellet_metrics(self.data)
            self.async_set_updated_data(dict(self.data))

    async def async_set_hopper_capacity(self, capacity_kg: float) -> None:
        """Update hopper capacity setting (kg)."""
        self.hopper_capacity_kg = min(
            max(float(capacity_kg), HOPPER_CAPACITY_MIN_KG), HOPPER_CAPACITY_MAX_KG
        )
        self.pellets_kg_in_hopper = min(self.pellets_kg_in_hopper, self.hopper_capacity_kg)
        await self._async_save_pellet_data()
        if self.data:
            self._inject_pellet_metrics(self.data)
            self.async_set_updated_data(dict(self.data))

    async def async_set_refill_amount(self, amount_kg: float) -> None:
        """Update the default refill amount (kg) used by the refill button."""
        self.refill_amount_kg = min(max(float(amount_kg), 0.5), 30.0)
        await self._async_save_pellet_data()
        if self.data:
            self._inject_pellet_metrics(self.data)
            self.async_set_updated_data(dict(self.data))

    def _inject_pellet_metrics(self, state: dict) -> None:
        """Add calculated pellet metrics and predictions into state dict."""
        now = time.monotonic()
        state["Pellet_Total_Rotations"] = round(self.total_rotations)
        state["Pellet_Fed_Rotations"] = round(self.fed_rotations)
        state["Pellet_Rotations_Since_Refill"] = round(self.fed_rotations_since_refill)
        state["Pellet_Dry_Rotations_Since_Refill"] = round(self.dry_rotations_since_refill)
        state["Pellet_Last_Refill"] = self.last_refill
        state["Pellet_KG_Per_Rotation"] = self.kg_per_rotation * 1000.0  # g per rotation
        state["Pellet_Empty"] = self.pellet_empty
        state["Pellet_Empty_Detected_At"] = self.last_empty_detected_at

        # Remaining capacity (mass balance)
        remaining_kg = max(0.0, min(self.pellets_kg_in_hopper, self.hopper_capacity_kg))
        remaining_pct = 100.0 * remaining_kg / self.hopper_capacity_kg

        state["Pellet_Hopper_Level"] = round(remaining_pct, 1)
        state["Pellet_Remaining_Weight"] = round(remaining_kg, 2)
        state["Pellet_Total_Pellets"] = round(self.total_pellets_kg, 2)
        state["Pellet_Total_Energy"] = round(self.total_pellets_kg * PELLET_KWH_PER_KG, 2)
        state["Pellet_Total_Gas_Equivalent"] = round(
            self.total_pellets_kg * PELLET_KWH_PER_KG / GAS_EQUIVALENT_KWH_PER_M3, 3
        )

        # Check if the stove is in an active feeding/burning state (Power 1..5)
        raw_state = state.get("Stove_State")
        try:
            stove_state = int(raw_state) if raw_state is not None else 0
        except (ValueError, TypeError):
            stove_state = 0

        rpm = state.get("RPM_WormWheel_Live") or 0
        is_actively_feeding = (11 <= stove_state <= 15) and (rpm > 0) and not self.pellet_empty

        current_rate_kg_h = 0.0

        if is_actively_feeding and len(self._rate_history) >= 2:
            oldest_time, oldest_rot = self._rate_history[0]
            elapsed_window = now - oldest_time
            delta_rot = self.fed_rotations - oldest_rot

            if elapsed_window >= 60.0 and delta_rot > 0:
                rotations_per_hour = (delta_rot / elapsed_window) * 3600.0
                calc_rate = rotations_per_hour * self.kg_per_rotation
                if calc_rate >= MIN_ACTIVE_BURN_RATE_KG_H:
                    current_rate_kg_h = calc_rate
                    self._last_active_burn_rate_kg_h = calc_rate

        # Live burn rate: only positive if actively feeding
        state["Pellet_Burn_Rate"] = round(current_rate_kg_h, 2)

        # Time remaining:
        # When actively burning, use current rate;
        # When cooling down or off, use the last active rate (prevents division by zero / decaying rate explosion)
        effective_pred_rate = current_rate_kg_h if current_rate_kg_h >= MIN_ACTIVE_BURN_RATE_KG_H else self._last_active_burn_rate_kg_h

        if self.pellet_empty:
            state["Pellet_Time_Remaining"] = 0.0
        elif effective_pred_rate >= MIN_ACTIVE_BURN_RATE_KG_H and remaining_kg > 0:
            state["Pellet_Time_Remaining"] = round(remaining_kg / effective_pred_rate, 1)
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
                    if self.pellet_empty:
                        # Feeder is spinning dry — do not credit pellet consumption
                        self.dry_rotations_since_refill += delta_rotations
                    else:
                        self.fed_rotations += delta_rotations
                        self.fed_rotations_since_refill += delta_rotations
                        consumed_kg = delta_rotations * self.kg_per_rotation
                        self.pellets_kg_in_hopper = max(0.0, self.pellets_kg_in_hopper - consumed_kg)
                        self.total_pellets_kg += consumed_kg
                        # Save periodically every 500 rotations
                        if int(self.fed_rotations_since_refill) % 500 < int(delta_rotations) + 1:
                            self.hass.async_create_task(self._async_save_pellet_data())

        self._last_rpm_time = now

        # Flame-error detection: a sustained A01/A02 shortly after burning
        # suggests the fire went out — possible empty hopper. The error must
        # persist so transient flame flickers don't latch a false positive,
        # and it must follow actual burning so cold-start ignition failures
        # (full hopper) don't count either.
        raw_state = state.get("Stove_State")
        try:
            stove_state = int(raw_state) if raw_state is not None else 0
        except (ValueError, TypeError):
            stove_state = 0
        recently_burning = (
            self._last_power_state_at is not None
            and now - self._last_power_state_at <= BURN_RECENT_S
        )
        if (
            stove_state in FLAME_ERROR_STATES
            and recently_burning
            and not self.pellet_empty
        ):
            if self._flame_error_since is None:
                self._flame_error_since = now
            elif now - self._flame_error_since >= FLAME_ERROR_CONFIRM_S:
                self._mark_pellet_empty("stove_error", state)
        else:
            self._flame_error_since = None
        if stove_state in POWER_STATES:
            self._last_power_state_at = now

        # Only accumulate rate history while actively feeding pellets
        if (11 <= stove_state <= 15) and ((rpm or 0) > 0) and not self.pellet_empty:
            self._rate_history.append((now, self.fed_rotations))
            cutoff = now - ROLLING_WINDOW_SECONDS
            while self._rate_history and self._rate_history[0][0] < cutoff:
                self._rate_history.popleft()
        elif self._rate_history:
            # Feeder is stopped (cooling down, extinguishing, off, or pause)
            # Clear the rate history buffer so old rotations don't create a false decaying rate
            self._rate_history.clear()

        # Fume-temperature starvation detection
        self._update_starvation_detection(state, now)

        # Inject pellet fields & predictions into coordinator data
        self._inject_pellet_metrics(state)
        self.async_set_updated_data(state)

    def _update_starvation_detection(self, state: dict, now: float) -> None:
        """Detect pellet starvation: fume temp falls below the baseline learned
        for the current feed-rate (RPM) band while RPM stays constant.

        The baseline is keyed by worm-wheel RPM rather than configured power
        level: eco/thermostat modulation lowers both RPM and fume together at
        an unchanged power level, which must not look like starvation. Only a
        sustained fume deficit at a *steady* feed rate indicates an empty
        hopper (the motor keeps spinning on an empty auger).
        """
        raw_state = state.get("Stove_State")
        try:
            stove_state = int(raw_state) if raw_state is not None else 0
        except (ValueError, TypeError):
            self._rpm_samples.clear()
            return

        rpm = state.get("RPM_WormWheel_Live") or 0
        fume = state.get("Fume_Temperature")

        feeding = (
            stove_state in POWER_STATES
            and rpm > MIN_FEED_RPM
            and fume is not None
        )
        if not feeding:
            self._starvation_since = None
            self._rpm_ema = None
            self._rpm_samples.clear()
            return

        # EMA-filter the feed RPM: instantaneous readings spike (~550 vs ~355
        # mean) and would jitter the band and poison the stability check.
        if self._rpm_ema is None:
            self._rpm_ema = float(rpm)
        else:
            self._rpm_ema += RPM_EMA_ALPHA * (float(rpm) - self._rpm_ema)
        self._rpm_samples.append((now, self._rpm_ema))
        cutoff = now - RPM_SAMPLE_WINDOW_S
        while self._rpm_samples and self._rpm_samples[0][0] < cutoff:
            self._rpm_samples.popleft()

        self._fume_history.append((now, float(fume)))
        fume_cutoff = now - 3600.0
        while self._fume_history and self._fume_history[0][0] < fume_cutoff:
            self._fume_history.popleft()

        # No reset on band change: adjacent bands learn similar baselines, so
        # the deficit stays continuous while RPM jitters across a boundary.
        band = int(self._rpm_ema // RPM_BAND_WIDTH)
        baseline = self._fume_baselines.get(band)
        if baseline is None:
            # Seed baseline once burning hot enough
            if fume >= FUME_MIN_BURN_TEMP_C:
                self._fume_baselines[band] = float(fume)
                baseline = float(fume)
            else:
                return
        else:
            # Asymmetric EMA: upward updates learn the healthy level quickly;
            # downward updates leak extremely slowly and are blocked beyond a
            # band, so a starving fire cannot drag the baseline down with it.
            diff = fume - baseline
            if diff >= 0:
                self._fume_baselines[band] = baseline + FUME_BASELINE_ALPHA_UP * diff
            elif diff >= -FUME_BASELINE_DOWN_BAND_C:
                self._fume_baselines[band] = (
                    baseline + FUME_BASELINE_ALPHA_DOWN * diff
                )
            baseline = self._fume_baselines[band]

        if baseline - fume < STARVATION_DEFICIT_C:
            self._starvation_since = None
            return

        # Recent-drop proof: fume must be well below its peak over the last
        # ~30 min. A chronically lower but stable operating point (draft,
        # pellet batch, seasonal drift) cannot produce this drop rate, while
        # starvation falls ~1 °C/min.
        drop_start = now - STARVATION_DROP_WINDOW_S
        recent_peak = fume
        for t, fv in reversed(self._fume_history):
            if t < drop_start:
                break
            if fv > recent_peak:
                recent_peak = fv
        if recent_peak - fume < STARVATION_DROP_C:
            self._starvation_since = None
            return

        # Deficit present — only accumulate while feed RPM is steady over the
        # confirm window. A moving RPM means normal modulation, not starvation.
        # Samples are EMA-filtered, so spikes don't count as instability.
        window_start = now - STARVATION_CONFIRM_S
        window = [r for t, r in self._rpm_samples if t >= window_start]
        rpm_stable = (
            len(window) >= 3
            and (max(window) - min(window))
            <= RPM_STABILITY_PCT * (sum(window) / len(window))
        )
        if not rpm_stable:
            self._starvation_since = None
            return

        if self._starvation_since is None:
            self._starvation_since = now
        elif (
            now - self._starvation_since >= STARVATION_CONFIRM_S
            and not self.pellet_empty
        ):
            self._mark_pellet_empty("fume_starvation", state)

    def _mark_pellet_empty(self, reason: str, state: dict) -> None:
        """Latch the hopper-empty flag, freeze consumption accounting, notify."""
        self.pellet_empty = True
        now_iso = datetime.now(timezone.utc).isoformat()
        self.empty_detected_at = now_iso
        self.last_empty_detected_at = now_iso
        self._kg_at_empty_flag = self.pellets_kg_in_hopper
        self.pellets_kg_in_hopper = 0.0
        self._starvation_since = None
        self._flame_error_since = None

        _LOGGER.warning(
            "Pellet hopper empty detected (%s): fume=%.1f, power_level=%s, rpm=%s",
            reason,
            state.get("Fume_Temperature") or -1,
            state.get("Power_Level"),
            state.get("RPM_WormWheel_Live"),
        )
        self.hass.bus.async_fire(
            f"{DOMAIN}_pellet_empty",
            {
                "reason": reason,
                "power_level": state.get("Power_Level"),
                "fume_temperature": state.get("Fume_Temperature"),
                "rpm_worm_wheel": state.get("RPM_WormWheel_Live"),
                "total_rotations": round(self.total_rotations),
            },
        )
        self.hass.async_create_task(self._async_save_pellet_data())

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

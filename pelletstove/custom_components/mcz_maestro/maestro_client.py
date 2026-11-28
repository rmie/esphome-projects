"""MCZ Maestro WebSocket client — protocol layer using websocket-client.

Runs a WebSocketApp in a background thread matching maestrogateway's proven behavior.
Dispatches parsed state updates into Home Assistant via threadsafe callbacks.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Callable

import websocket

from .const import (
    CMD_GET_INFO,
    CMD_ID,
    CMD_WRITE,
    FRAME_FIELDS,
    MSG_TYPE_INFO,
    MSG_TYPE_PING,
    MSG_TYPE_STRING_DATA,
    STOVE_ON_STATES,
)

_LOGGER = logging.getLogger(__name__)

RECONNECT_DELAY = 5  # seconds between reconnects
PING_INTERVAL = 5    # seconds
PING_TIMEOUT = 2     # seconds


def _seconds_to_hms(seconds: int) -> str:
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}"


def _parse_info_frame(message: str) -> dict:
    """Parse a '01|hex|hex|...' info frame into a dict of named values."""
    parts = message.split("|")
    result: dict = {}

    for name, (idx, vtype) in FRAME_FIELDS.items():
        if idx <= 0 or idx >= len(parts):
            continue
        raw = parts[idx]
        try:
            int_val = int(raw, 16)
        except ValueError:
            _LOGGER.debug("Cannot parse field %s raw=%r", name, raw)
            continue

        if vtype == "temperature":
            result[name] = int_val / 2.0
        elif vtype == "timespan":
            result[name] = _seconds_to_hms(int_val)
        elif vtype == "3way":
            result[name] = "Sani" if int_val == 1 else "Risc"
        elif vtype == "brazier":
            result[name] = "OK" if int_val == 0 else "CLR"
        else:
            result[name] = int_val

    # Derive synthetic fields
    stove_state = result.get("Stove_State")
    if stove_state is not None:
        result["Power"] = 1 if stove_state in STOVE_ON_STATES else 0
        result["Diagnostics"] = 1 if stove_state in (30, 48) else 0

    # Normalize Power_Level: in active/auto modes, firmware returns 11-15 for power 1-5
    power_level = result.get("Power_Level")
    if power_level is not None:
        if 11 <= power_level <= 15:
            result["Power_Level"] = power_level - 10
        elif 1 <= power_level <= 5:
            result["Power_Level"] = power_level

    return result


def _build_command(name: str, value) -> str | None:
    """Build the WebSocket wire string for a named command + value."""
    if name == "GetInfo":
        return CMD_GET_INFO

    cmd_id = CMD_ID.get(name)
    if cmd_id is None:
        _LOGGER.warning("Unknown command: %s", name)
        return None

    if isinstance(value, str):
        value = 1 if value.upper() == "ON" else 0

    fval = float(value)

    if name == "Power":
        wire_val = 1 if fval != 0 else 40
    elif name in ("Temperature_Setpoint", "Boiler_Setpoint",
                  "Chronostat_T1", "Chronostat_T2", "Chronostat_T3"):
        wire_val = int(fval * 2)
    else:
        wire_val = int(fval)

    return f"{CMD_WRITE}|{cmd_id}|{wire_val}"


class MaestroClient:
    """Threaded WebSocket connection to an MCZ Maestro pellet stove using websocket-client."""

    def __init__(
        self,
        host: str,
        port: int,
        scan_interval: int,
        interface: str | None,
        on_state: Callable[[dict], None],
        on_connected: Callable[[], None],
        on_disconnected: Callable[[], None],
    ) -> None:
        self._host = host
        self._port = port
        self._scan_interval = scan_interval
        self._interface = interface
        self._on_state = on_state
        self._on_connected = on_connected
        self._on_disconnected = on_disconnected

        self._command_queue: queue.Queue[str] = queue.Queue()
        self._ws: websocket.WebSocketApp | None = None
        self._connected = False
        self._running = False
        self._thread: threading.Thread | None = None
        self._poll_timer: threading.Timer | None = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Start the background connection thread."""
        self._running = True
        self._thread = threading.Thread(
            target=self._run_loop,
            name="MaestroClientWorker",
            daemon=True,
        )
        self._thread.start()

    async def stop(self) -> None:
        """Stop client and tear down WebSocket."""
        self._running = False
        if self._poll_timer:
            self._poll_timer.cancel()
        if self._ws is not None:
            try:
                self._ws.close()
            except Exception:
                pass

    def enqueue_command(self, name: str, value) -> None:
        """Queue a command to be sent on next tick."""
        wire = _build_command(name, value)
        if wire:
            _LOGGER.debug("Enqueuing command: %s", wire)
            self._command_queue.put(wire)

    @property
    def connected(self) -> bool:
        return self._connected

    # ------------------------------------------------------------------
    # Worker thread
    # ------------------------------------------------------------------

    def _run_loop(self) -> None:
        """Main loop runs until self._running is False."""
        uri = f"ws://{self._host}:{self._port}"

        while self._running:
            _LOGGER.info("Connecting to stove at %s", uri)
            self._ws = websocket.WebSocketApp(
                uri,
                on_open=self._on_ws_open,
                on_message=self._on_ws_message,
                on_error=self._on_ws_error,
                on_close=self._on_ws_close,
            )

            # Exactly matching maestrogateway's arguments
            self._ws.run_forever(
                ping_interval=PING_INTERVAL,
                ping_timeout=PING_TIMEOUT,
                suppress_origin=True,
            )

            self._connected = False
            self._on_disconnected()

            if self._running:
                _LOGGER.info("Stove connection dropped — reconnecting in %ds", RECONNECT_DELAY)
                time.sleep(RECONNECT_DELAY)

    def _schedule_poll(self) -> None:
        """Schedule next periodic poll."""
        if not self._running:
            return
        self._poll_timer = threading.Timer(self._scan_interval, self._schedule_poll)
        self._poll_timer.daemon = True
        self._poll_timer.start()

        if self._connected and self._ws is not None:
            self.enqueue_command("GetInfo", 0)

    # ------------------------------------------------------------------
    # WebSocketApp Callbacks
    # ------------------------------------------------------------------

    def _on_ws_open(self, ws: websocket.WebSocketApp) -> None:
        _LOGGER.info("Connected to stove WebSocket")
        self._connected = True
        self._on_connected()

        # Send initial info poll immediately
        ws.send(CMD_GET_INFO)

        # Start periodic polling timer
        self._schedule_poll()

        # Sender thread: flushes command queue while connected
        def _drain_queue():
            while self._connected and self._running:
                try:
                    cmd = self._command_queue.get(timeout=0.25)
                    _LOGGER.info("Sending command: %s", cmd)
                    ws.send(cmd)
                except queue.Empty:
                    pass
                except Exception as exc:
                    _LOGGER.warning("Error sending command: %s", exc)
                    break

        sender_thread = threading.Thread(target=_drain_queue, daemon=True)
        sender_thread.start()

    def _on_ws_message(self, ws: websocket.WebSocketApp, message: str) -> None:
        if not isinstance(message, str):
            return

        parts = message.split("|")
        msg_type = parts[0] if parts else ""

        if msg_type == MSG_TYPE_INFO:
            state = _parse_info_frame(message)
            _LOGGER.debug("State update: %d fields parsed", len(state))
            self._on_state(state)
        elif msg_type == MSG_TYPE_STRING_DATA:
            _LOGGER.debug("String data: %s", message)
        else:
            _LOGGER.debug("Message received (%s): %s", msg_type, message[:80])

    def _on_ws_error(self, ws: websocket.WebSocketApp, error: Exception) -> None:
        _LOGGER.warning("WebSocket error: %s", error)

    def _on_ws_close(self, ws: websocket.WebSocketApp, close_status_code, close_msg) -> None:
        _LOGGER.info("WebSocket closed: %s - %s", close_status_code, close_msg)
        self._connected = False
        self._on_disconnected()

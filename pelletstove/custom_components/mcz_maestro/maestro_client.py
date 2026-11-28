"""MCZ Maestro WebSocket client — protocol layer.

Maintains a persistent WebSocket connection to the stove.
Polls for state every SCAN_INTERVAL seconds.
Dispatches parsed state updates to registered callbacks.
Enqueues commands and sends them on the next send opportunity.
"""
from __future__ import annotations

import asyncio
import logging
import socket
import struct
from collections import deque
from datetime import datetime

import websockets
from websockets.exceptions import ConnectionClosed

from .const import (
    CMD_DIAGNOSTICS,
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

RECONNECT_DELAY = 5  # seconds between reconnection attempts
PING_INTERVAL = 5    # seconds between WebSocket ping frames
PING_TIMEOUT = 3     # seconds to wait for pong before declaring dead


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

    return result


def _build_command(name: str, value) -> str | None:
    """Build the WebSocket wire string for a named command + value."""
    if name == "GetInfo":
        return CMD_GET_INFO

    cmd_id = CMD_ID.get(name)
    if cmd_id is None:
        _LOGGER.warning("Unknown command: %s", name)
        return None

    # Resolve ON/OFF strings
    if isinstance(value, str):
        value = 1 if value.upper() == "ON" else 0

    fval = float(value)

    if name == "Power":
        # on=1, off=40 (quirk of the protocol)
        wire_val = 1 if fval != 0 else 40
    elif name in ("Temperature_Setpoint", "Boiler_Setpoint",
                  "Chronostat_T1", "Chronostat_T2", "Chronostat_T3"):
        # Temperature is encoded as int * 2
        wire_val = int(fval * 2)
    else:
        wire_val = int(fval)

    return f"{CMD_WRITE}|{cmd_id}|{wire_val}"


class MaestroClient:
    """Persistent WebSocket connection to an MCZ Maestro pellet stove."""

    def __init__(
        self,
        host: str,
        port: int,
        scan_interval: int,
        interface: str | None,
        on_state: callable,
        on_connected: callable,
        on_disconnected: callable,
    ) -> None:
        self._host = host
        self._port = port
        self._scan_interval = scan_interval
        self._interface = interface
        self._on_state = on_state
        self._on_connected = on_connected
        self._on_disconnected = on_disconnected

        self._command_queue: deque[str] = deque()
        self._ws = None
        self._connected = False
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task | None = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Start the background connection loop."""
        self._stop_event.clear()
        self._task = asyncio.ensure_future(self._run())

    async def stop(self) -> None:
        """Stop the client gracefully."""
        self._stop_event.set()
        if self._ws is not None:
            await self._ws.close()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=5)
            except asyncio.TimeoutError:
                self._task.cancel()

    def enqueue_command(self, name: str, value) -> None:
        """Thread-safe: queue a command to be sent on next loop tick."""
        wire = _build_command(name, value)
        if wire:
            _LOGGER.debug("Enqueuing command: %s", wire)
            self._command_queue.append(wire)

    @property
    def connected(self) -> bool:
        return self._connected

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _build_socket_kwargs(self) -> dict:
        """Build extra kwargs to bind to a specific network interface."""
        if not self._interface:
            return {}
        # Bind the underlying TCP socket to the given interface name.
        # This works on Linux (HA OS / supervised).
        return {"sock": self._create_bound_socket()}

    def _create_bound_socket(self) -> socket.socket:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE,
                        self._interface.encode())
        sock.setblocking(False)
        # Connect will be done by websockets; we just pre-bind the device.
        return sock

    async def _run(self) -> None:
        """Main reconnect loop."""
        while not self._stop_event.is_set():
            try:
                await self._connect_and_run()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                _LOGGER.warning("Stove connection error: %s — retrying in %ds",
                                exc, RECONNECT_DELAY)
                self._set_disconnected()
            if not self._stop_event.is_set():
                await asyncio.sleep(RECONNECT_DELAY)

    async def _connect_and_run(self) -> None:
        uri = f"ws://{self._host}:{self._port}"
        _LOGGER.info("Connecting to stove at %s (interface=%s)", uri, self._interface)

        extra_kwargs: dict = {}
        if self._interface:
            # SO_BINDTODEVICE is the Linux-native way; available on HA OS
            raw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            raw_sock.setsockopt(
                socket.SOL_SOCKET,
                socket.SO_BINDTODEVICE,
                self._interface.encode(),
            )
            raw_sock.setblocking(False)
            # Let websockets do the actual TCP connect on this pre-bound socket
            extra_kwargs["sock"] = raw_sock

        async with websockets.connect(
            uri,
            ping_interval=PING_INTERVAL,
            ping_timeout=PING_TIMEOUT,
            origin="",          # suppress origin header (stove expects none)
            **extra_kwargs,
        ) as ws:
            self._ws = ws
            self._connected = True
            _LOGGER.info("Connected to stove")
            self._on_connected()

            # Kick off poll + send loops concurrently
            await asyncio.gather(
                self._poll_loop(ws),
                self._receive_loop(ws),
                self._send_loop(ws),
            )

    async def _poll_loop(self, ws) -> None:
        """Send RecuperoInfo every scan_interval seconds."""
        while not self._stop_event.is_set():
            _LOGGER.debug("Polling stove info")
            await ws.send(CMD_GET_INFO)
            await asyncio.sleep(self._scan_interval)

    async def _receive_loop(self, ws) -> None:
        """Read and dispatch incoming WebSocket messages."""
        async for message in ws:
            if self._stop_event.is_set():
                break
            await self._handle_message(message)

    async def _send_loop(self, ws) -> None:
        """Drain the command queue every 250 ms."""
        while not self._stop_event.is_set():
            while self._command_queue:
                cmd = self._command_queue.popleft()
                _LOGGER.info("Sending command: %s", cmd)
                await ws.send(cmd)
            await asyncio.sleep(0.25)

    async def _handle_message(self, message: str) -> None:
        parts = message.split("|")
        msg_type = parts[0] if parts else ""

        if msg_type == MSG_TYPE_INFO:
            state = _parse_info_frame(message)
            _LOGGER.debug("State update: %s fields", len(state))
            self._on_state(state)
        elif msg_type == MSG_TYPE_PING:
            pass  # handled by websockets keep-alive
        elif msg_type == MSG_TYPE_STRING_DATA:
            _LOGGER.debug("String data: %s", message)
        else:
            _LOGGER.debug("Unknown message type %r: %s", msg_type, message[:80])

    def _set_disconnected(self) -> None:
        if self._connected:
            self._connected = False
            self._on_disconnected()

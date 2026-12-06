"""Finding the Arduino, keeping the connection alive and reconnecting.

``DeviceLink`` is plain Python driven by ``step()``, so disconnects and timeouts
can be tested without hardware. ``DeviceThread`` runs it in the background.
"""

from __future__ import annotations

import queue
import time
from dataclasses import dataclass
from typing import Callable, Protocol

import serial
from serial.tools import list_ports

from . import protocol

# USB vendor ids of genuine Arduino boards and the common UNO-compatible chips.
ARDUINO_VENDOR_IDS = {0x2341, 0x2A03, 0x1A86, 0x10C4, 0x0403}

CONNECT_TIMEOUT = 6.0   # the UNO resets when the port opens (about 2 s)
PING_INTERVAL = 2.0
SILENCE_TIMEOUT = 7.0
SEARCH_INTERVAL = 1.5


class Transport(Protocol):
    def read(self) -> bytes: ...
    def write(self, data: bytes) -> None: ...
    def close(self) -> None: ...


class SerialTransport:
    def __init__(self, port: str):
        self._serial = serial.Serial(port, protocol.BAUD_RATE, timeout=0.02, write_timeout=1)

    def read(self) -> bytes:
        return self._serial.read(self._serial.in_waiting or 1)

    def write(self, data: bytes) -> None:
        self._serial.write(data)

    def close(self) -> None:
        self._serial.close()


def candidate_ports() -> list[str]:
    return [p.device for p in list_ports.comports() if p.vid in ARDUINO_VENDOR_IDS]


def all_ports() -> list[tuple[str, str]]:
    return [(p.device, p.description) for p in list_ports.comports()]


def port_names() -> set[str]:
    return {p.device for p in list_ports.comports()}


NO_BOARD = "لم يُعثر على Arduino. وصّل كابل USB وتأكد أن ضوء اللوحة مضاء."
LOST = "انقطع الاتصال بـ Arduino. افحص كابل USB؛ البرنامج يعيد المحاولة تلقائياً."
SILENT = "توقف Arduino عن الرد. افحص كابل USB؛ البرنامج يعيد المحاولة تلقائياً."


def missing_port(port: str) -> str:
    return f"المنفذ {port} المحفوظ في الإعدادات غير موجود. اختر «تلقائي» من الإعدادات ← الاتصال."


def busy_port(port: str) -> str:
    return f"المنفذ {port} مشغول. أغلق Arduino IDE وأداة «فحص القطع»، والبرنامج يعيد المحاولة."


def wrong_program(port: str) -> str:
    return f"اللوحة على {port} لا ترد ببرنامج الحضور. شغّل «فحص القطع» ليعيد رفعه إليها."


@dataclass(frozen=True)
class DeviceStatus:
    state: str = "searching"        # searching | connecting | connected
    port: str = ""
    reader_ok: bool | None = None   # None until the Arduino has reported
    chip: str = ""
    firmware: str = ""
    problem: str = ""               # Arabic hint shown when not connected


class DeviceLink:
    def __init__(
        self,
        on_status: Callable[[DeviceStatus], None],
        on_card: Callable[[int, str], None],
        on_reset: Callable[[], None] = lambda: None,
        ports: Callable[[], list[str]] = candidate_ports,
        opener: Callable[[str], Transport] = SerialTransport,
        clock: Callable[[], float] = time.monotonic,
        present: Callable[[], set[str]] = port_names,
    ):
        self.on_status, self.on_card, self.on_reset = on_status, on_card, on_reset
        self.ports, self.opener, self.clock, self.present = ports, opener, clock, present
        self.preferred_port = ""          # empty means automatic
        self.status = DeviceStatus()
        self.outgoing: "queue.Queue[bytes]" = queue.Queue()
        self._transport: Transport | None = None
        self._lines = protocol.LineAssembler()
        self._next_search = 0.0
        self._attempt = 0
        self._opened_at = self._last_heard = self._last_ping = 0.0

    # thread safe
    def send(self, data: bytes) -> None:
        if self.status.state == "connected":
            self.outgoing.put(data)

    def _set_status(self, status: DeviceStatus) -> None:
        if status != self.status:
            self.status = status
            self.on_status(status)

    def disconnect(self, problem: str = "") -> None:
        if self._transport is not None:
            try:
                self._transport.close()
            except (OSError, serial.SerialException):
                pass
            self._transport = None
        while not self.outgoing.empty():      # stale replies must not be replayed
            self.outgoing.get_nowait()
        self._next_search = self.clock() + SEARCH_INTERVAL
        self._set_status(DeviceStatus(problem=problem))

    def close(self) -> None:
        if self._transport is not None and self.status.state == "connected":
            try:
                self._transport.write(protocol.encode("BYE"))
            except (OSError, serial.SerialException):
                pass
        self.disconnect()

    def _search(self, now: float) -> None:
        if now < self._next_search:
            return
        self._next_search = now + SEARCH_INTERVAL
        if self.preferred_port and self.preferred_port not in self.present():
            self._set_status(DeviceStatus(problem=missing_port(self.preferred_port)))
            return
        available = [self.preferred_port] if self.preferred_port else self.ports()
        if not available:
            self._set_status(DeviceStatus(problem=NO_BOARD))
            return
        port = available[self._attempt % len(available)]
        self._attempt += 1
        try:
            self._transport = self.opener(port)
        except (OSError, serial.SerialException):
            self._set_status(DeviceStatus(port=port, problem=busy_port(port)))
            return
        self._lines = protocol.LineAssembler()
        self._opened_at = self._last_heard = now
        self._last_ping = 0.0
        self._set_status(DeviceStatus(state="connecting", port=port))

    def step(self) -> None:
        now = self.clock()
        if self._transport is None:
            self._search(now)
            return
        try:
            interval = 1.0 if self.status.state == "connecting" else PING_INTERVAL
            if now - self._last_ping >= interval:
                self._transport.write(protocol.encode("PING"))
                self._last_ping = now
            while not self.outgoing.empty():
                self._transport.write(self.outgoing.get_nowait())
            for line in self._lines.feed(self._transport.read()):
                self._handle(line, now)
        except (OSError, serial.SerialException):
            self.disconnect(LOST)
            return

        if self.status.state == "connecting" and now - self._opened_at > CONNECT_TIMEOUT:
            self.disconnect(wrong_program(self.status.port))
        elif self.status.state == "connected" and now - self._last_heard > SILENCE_TIMEOUT:
            self.disconnect(SILENT)

    def _handle(self, line: bytes, now: float) -> None:
        fields = protocol.decode(line)
        if fields is None:
            return
        kind = fields[0]
        if kind in ("HELLO", "PONG") and len(fields) == 5 and fields[1] == protocol.DEVICE_ID:
            self._last_heard = now
            was_connected = self.status.state == "connected"
            self._set_status(
                DeviceStatus("connected", self.status.port, fields[3] == "1", fields[4], fields[2])
            )
            # A HELLO means the board restarted and its card counter began again.
            if kind == "HELLO" or not was_connected:
                self.on_reset()
        elif kind == "CARD" and len(fields) == 3 and self.status.state == "connected":
            self._last_heard = now
            if fields[1].isdigit():
                self.on_card(int(fields[1]), fields[2])

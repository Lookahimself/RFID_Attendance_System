"""A software stand-in for the Arduino, speaking the same serial protocol.

Used by the automated tests and by demo mode.
"""

from __future__ import annotations

import threading

from . import protocol

SIMULATED_PORT = "SIM"


class VirtualArduino:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._incoming = bytearray()      # bytes waiting for the PC to read
        self._from_pc = protocol.LineAssembler()
        self.received: list[list[str]] = []
        self.lcd = ("Starting...", "")
        self.seq = 0
        self.reader_ok = True
        self.plugged = True
        self.responsive = True

    # -- Transport interface -------------------------------------------------
    def open(self, port: str) -> "VirtualArduino":
        if not self.plugged:
            raise OSError("not connected")
        with self._lock:
            self._incoming.clear()
        self.seq = 0
        self._emit("HELLO", protocol.DEVICE_ID, "sim", int(self.reader_ok), "92")
        return self

    def read(self) -> bytes:
        if not self.plugged:
            raise OSError("device removed")
        with self._lock:
            data = bytes(self._incoming)
            self._incoming.clear()
        return data

    def write(self, data: bytes) -> None:
        if not self.plugged:
            raise OSError("device removed")
        for line in self._from_pc.feed(data):
            fields = protocol.decode(line)
            if fields is None:
                continue
            self.received.append(fields)
            if fields[0] == "PING" and self.responsive:
                self._emit("PONG", protocol.DEVICE_ID, "sim", int(self.reader_ok), "92")
            elif fields[0] == "RESULT" and len(fields) == 5:
                self.lcd = (fields[3], fields[4])
            elif fields[0] == "IDLE" and len(fields) == 3:
                self.lcd = (fields[1], fields[2])

    def close(self) -> None:
        pass

    # -- actions ----------------------------------------------------------------
    def _emit(self, *fields: object) -> None:
        self.inject(protocol.encode(*fields))

    def inject(self, data: bytes) -> None:
        with self._lock:
            self._incoming.extend(data)

    def tap(self, uid: str) -> int:
        """Present a card to the virtual reader."""
        self.seq += 1
        self._emit("CARD", self.seq, uid)
        return self.seq

    def ports(self) -> list[str]:
        return [SIMULATED_PORT] if self.plugged else []

    def results(self) -> list[list[str]]:
        return [f for f in self.received if f[0] == "RESULT"]

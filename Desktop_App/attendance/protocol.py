"""Serial protocol shared with the Arduino firmware.

One message per line:   $FIELD,FIELD,...*HH\n
HH is the XOR of every byte between '$' and '*', in two hex digits.
Lines that are incomplete or fail the checksum are silently discarded.

Arduino -> PC
    HELLO,RFIDATT,<version>,<reader 0|1>,<chip hex>    after every reset
    PONG,RFIDATT,<version>,<reader 0|1>,<chip hex>     answer to PING
    CARD,<seq>,<uid hex>                               a card was presented
PC -> Arduino
    PING
    RESULT,<seq>,<code>,<lcd line 1>,<lcd line 2>
    IDLE,<lcd line 1>,<lcd line 2>                     text shown while waiting
    BYE                                                the application is closing
"""

from __future__ import annotations

BAUD_RATE = 115200
DEVICE_ID = "RFIDATT"
MAX_LINE = 80


def checksum(body: str) -> int:
    value = 0
    for byte in body.encode("ascii"):
        value ^= byte
    return value


def lcd_text(text: str) -> str:
    """Printable ASCII without protocol delimiters, at most 16 characters."""
    return "".join(c for c in text if 32 <= ord(c) < 127 and c not in ",*$\\~")[:16]


def encode(*fields: object) -> bytes:
    body = ",".join(str(f) for f in fields)
    if any(c in body for c in "$*\r\n"):
        raise ValueError("reserved character in message")
    line = f"${body}*{checksum(body):02X}\n"
    if len(line) > MAX_LINE:
        raise ValueError("message too long")
    return line.encode("ascii")


def decode(line: bytes) -> list[str] | None:
    """Return the fields of a valid line, or None."""
    try:
        text = line.decode("ascii").strip()
    except UnicodeDecodeError:
        return None
    start = text.rfind("$")  # skip any noise before the last start marker
    if start < 0 or len(text) - start > MAX_LINE:
        return None
    body, star, digits = text[start + 1 :].rpartition("*")
    if not star or len(digits) != 2 or not body:
        return None
    try:
        expected = int(digits, 16)
    except ValueError:
        return None
    return body.split(",") if checksum(body) == expected else None


class LineAssembler:
    """Turns arbitrary byte chunks into complete lines."""

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._overflow = False

    def feed(self, data: bytes) -> list[bytes]:
        lines = []
        for byte in data:
            if byte == 0x0A:
                if not self._overflow:
                    lines.append(bytes(self._buffer))
                self._buffer.clear()
                self._overflow = False
            elif len(self._buffer) >= MAX_LINE * 2:
                self._overflow = True
                self._buffer.clear()
            else:
                self._buffer.append(byte)
        return lines

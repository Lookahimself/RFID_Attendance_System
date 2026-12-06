"""Building, uploading and talking to the UNO for the bring-up tool.

Every call has a timeout. Errors are raised as ``BoardError`` with an Arabic message
that tells the owner what to do.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

import serial
from serial.tools import list_ports

APP_DIR = Path(__file__).resolve().parent.parent
ROOT = APP_DIR.parent
SKETCHES = ROOT / "Arduino_Firmware"
FQBN = "arduino:avr:uno"
BAUD = 115200
CH340 = (0x1A86, 0x7523)
ATMEGA328P = bytes([0x1E, 0x95, 0x0F])

COMPILE_TIMEOUT = 300
UPLOAD_TIMEOUT = 300

# STK500 v1, the protocol of the UNO bootloader (optiboot): command, then CRC_EOP.
STK_OK = b"\x14\x10"
STK_GET_SYNC = b"\x30\x20"
STK_READ_SIGN = b"\x75\x20"
STK_LEAVE_PROGMODE = b"\x51\x20"


class BoardError(Exception):
    """A failure the owner can act on; the message is Arabic."""


@dataclass(frozen=True)
class PortInfo:
    device: str
    description: str
    vid: int | None
    pid: int | None

    @property
    def is_ch340(self) -> bool:
        return (self.vid, self.pid) == CH340


@dataclass(frozen=True)
class BuildReport:
    sketch: str
    flash: int
    sram: int
    warnings: list[str]


def arduino_cli() -> str:
    bundled = (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Arduino IDE"
               / "resources" / "app" / "lib" / "backend" / "resources" / "arduino-cli.exe")
    found = shutil.which("arduino-cli") or (str(bundled) if bundled.is_file() else None)
    if not found:
        raise BoardError("لم يُعثر على أداة الرفع arduino-cli. ثبّت Arduino IDE 2 من arduino.cc.")
    return found


def firmware_version() -> str:
    source = (SKETCHES / "attendance_firmware" / "attendance_firmware.ino").read_text("utf-8")
    return re.search(r'FIRMWARE_VERSION\[\] = "([^"]+)"', source).group(1)


def _run(arguments: list[str], timeout: float) -> str:
    try:
        done = subprocess.run(
            arguments, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as error:
        raise BoardError("توقفت أداة الرفع عن الاستجابة. افصل كابل USB ثم أعد توصيله.") from error
    output = done.stdout + done.stderr
    if done.returncode != 0:
        raise BoardError(_explain_cli_failure(output))
    return output


def _explain_cli_failure(output: str) -> str:
    text = output.lower()
    if "access is denied" in text or "busy" in text or "can't open device" in text:
        return "المنفذ مشغول. أغلق برنامج الحضور و Arduino IDE ثم أعد الفحص."
    if "not in sync" in text or "programmer is not responding" in text:
        return "اللوحة لم ترد أثناء الرفع. افصل كابل USB، أعد توصيله، ثم أعد الفحص."
    if "error:" in text and "compil" in text:
        return "فشل بناء البرنامج. تأكد أن مكتبتي MFRC522 و LiquidCrystal مثبتتان (راجع README)."
    return "فشلت أداة الرفع:\n" + output.strip()[-600:]


def build(sketch: str) -> BuildReport:
    """Compile with every warning enabled; report memory and warnings in project code."""
    output = _run(
        [arduino_cli(), "compile", "--fqbn", FQBN, "--warnings", "all", str(SKETCHES / sketch)],
        COMPILE_TIMEOUT,
    )
    flash = re.search(r"Sketch uses (\d+) bytes", output)
    sram = re.search(r"Global variables use (\d+) bytes", output)
    # The Arduino core itself (new.cpp) warns on clean builds; that code is not ours.
    warnings = [line for line in output.splitlines()
                if "warning:" in line and "cores" not in line.replace("/", "\\").split("\\")]
    return BuildReport(sketch, int(flash.group(1)), int(sram.group(1)), warnings)


def upload(sketch: str, port: str) -> None:
    _run(
        [arduino_cli(), "compile", "--fqbn", FQBN, "--upload", "--port", port,
         str(SKETCHES / sketch)],
        UPLOAD_TIMEOUT,
    )


def device_options(port: str) -> dict:
    """Arguments for ``attendance.controller.DeviceThread`` that pin it to the tested port."""
    return {"ports": lambda: [port]}


def find_ports() -> list[PortInfo]:
    return [PortInfo(p.device, p.description, p.vid, p.pid) for p in list_ports.comports()]


def _open(port: str, timeout: float) -> serial.Serial:
    try:
        return serial.Serial(port, BAUD, timeout=timeout, write_timeout=1)
    except serial.SerialException as error:
        if "denied" in str(error).lower() or "busy" in str(error).lower():
            raise BoardError(
                f"المنفذ {port} مشغول. أغلق برنامج الحضور و Arduino IDE ثم أعد الفحص."
            ) from error
        raise BoardError(f"تعذر فتح المنفذ {port}. افصل كابل USB ثم أعد توصيله.") from error


def _command(link: serial.Serial, command: bytes, answer_length: int) -> bytes:
    link.write(command)
    return link.read(answer_length)


def read_signature(port: str) -> bytes:
    """Reset the board into its bootloader and read the chip signature (nothing is written)."""
    with _open(port, timeout=0.2) as link:
        # The same reset pulse avrdude uses: DTR low, then high, through the reset capacitor.
        link.dtr = link.rts = False
        time.sleep(0.25)
        link.dtr = link.rts = True
        time.sleep(0.05)
        link.reset_input_buffer()
        for _ in range(12):
            if _command(link, STK_GET_SYNC, 2) == STK_OK:
                break
        else:
            raise BoardError(
                "اللوحة لا ترد على أمر الرفع (لا يوجد bootloader يستجيب). "
                "افصل كابل USB وأعد توصيله؛ إن تكرر فجرّب كابلاً آخر."
            )
        reply = _command(link, STK_READ_SIGN, 5)
        _command(link, STK_LEAVE_PROGMODE, 2)   # the bootloader then starts the sketch
    if len(reply) != 5 or reply[0] != STK_OK[0] or reply[4] != STK_OK[1]:
        raise BoardError("ردّ اللوحة على أمر قراءة التوقيع غير مكتمل. أعد الفحص.")
    return reply[1:4]


class Monitor:
    """An open serial port that yields text lines until a deadline."""

    def __init__(self, port: str):
        self._link = _open(port, timeout=0.1)
        self._pending = b""

    def close(self) -> None:
        self._link.close()

    def __enter__(self) -> "Monitor":
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def lines(self, seconds: float, cancelled: Callable[[], bool] = lambda: False) -> Iterator[str]:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline and not cancelled():
            try:
                self._pending += self._link.read(self._link.in_waiting or 1)
            except serial.SerialException as error:
                raise BoardError("انقطع الاتصال باللوحة. افحص كابل USB.") from error
            while b"\n" in self._pending:
                raw, self._pending = self._pending.split(b"\n", 1)
                text = raw.decode("ascii", "replace").strip()
                if text:
                    yield text

    def write(self, data: bytes) -> None:
        self._link.write(data)

"""Connects the device to the database and tells the interface what happened."""

from __future__ import annotations

import logging
import time
from typing import Callable

from PySide6.QtCore import QObject, QThread, Signal

from . import backup, protocol
from .device import DeviceLink, DeviceStatus
from .paths import DataPaths
from .store import AttendanceStore, ScanCode, ScanResult, Student

log = logging.getLogger(__name__)

# The firmware repeats an unanswered card within 3 s. An older (seq, uid) match is not a
# repeat: the board restarted and reused the number, so the card must be processed again.
REPLAY_WINDOW = 10.0


class DeviceThread(QThread):
    status_changed = Signal(object)
    card_read = Signal(int, str)
    device_reset = Signal()

    def __init__(self, **link_options):
        super().__init__()
        self.link = DeviceLink(
            on_status=self.status_changed.emit,
            on_card=self.card_read.emit,
            on_reset=self.device_reset.emit,
            **link_options,
        )
        self._stop_requested = False
        self._reconnect_requested = False

    def run(self) -> None:
        while not self._stop_requested:
            try:
                if self._reconnect_requested:
                    self._reconnect_requested = False
                    self.link.disconnect()
                self.link.step()
            except Exception:             # the link must survive anything
                log.exception("device loop error")
                self.link.disconnect("خطأ غير متوقع في الاتصال. جارٍ إعادة المحاولة…")
            self.msleep(20)
        self.link.close()

    def set_port(self, port: str) -> None:
        self.link.preferred_port = port
        self._reconnect_requested = True

    def stop(self) -> None:
        self._stop_requested = True
        self.wait(3000)


def lcd_name(student: Student) -> str:
    """The LCD cannot draw Arabic: use the Latin name, else the student number."""
    if student.lcd_name:
        return student.lcd_name
    latin = " ".join(protocol.lcd_text(student.name).split())
    if len(latin) >= 2 and student.name.isascii():
        return latin
    return protocol.lcd_text(f"Student {student.student_no or student.id}")


def lcd_reply(result: ScanResult) -> tuple[str, str]:
    code = result.code
    if code is ScanCode.RECORDED:
        return lcd_name(result.student), f"Present {result.check_in_at[11:16]}"
    if code is ScanCode.DUPLICATE:
        return lcd_name(result.student), "Already recorded"
    if code is ScanCode.UNKNOWN_CARD:
        return "Unknown card", result.uid[:16]
    if code is ScanCode.NO_SESSION:
        return lcd_name(result.student), "No open session"
    if code is ScanCode.STALE_SESSION:
        return "Old session open", "Close it on PC"
    return "Read error", "Try again"


class Controller(QObject):
    device_changed = Signal(object)      # DeviceStatus
    scan_processed = Signal(object)      # ScanResult
    data_changed = Signal()
    error_occurred = Signal(str)

    def __init__(
        self,
        store: AttendanceStore,
        paths: DataPaths,
        device: DeviceThread | None,
        clock: Callable[[], float] = time.monotonic,
    ):
        super().__init__()
        self.store, self.paths, self.device, self.clock = store, paths, device, clock
        self.device_status = DeviceStatus()
        self._replies: dict[tuple[int, str], tuple[float, bytes]] = {}
        self._enrollment: Callable[[str], None] | None = None
        self._stopped = False
        if device is not None:
            device.status_changed.connect(self._on_status)
            device.card_read.connect(self.handle_card)
            device.device_reset.connect(self._on_reset)

    def start(self) -> None:
        if self.device is not None:
            self.device.link.preferred_port = self.store.get_setting("serial_port")
            self.device.start()

    def stop(self) -> None:
        # The thread's last "disconnected" status is queued and may arrive after the
        # store is closed; from here on device events are ignored.
        self._stopped = True
        if self.device is not None:
            self.device.stop()

    def send(self, *fields: object) -> None:
        if self.device is not None:
            self.device.link.send(protocol.encode(*fields))

    # ------------------------------------------------------------- device
    def _on_status(self, status: DeviceStatus) -> None:
        if self._stopped:
            return
        previous, self.device_status = self.device_status, status
        if status.state != previous.state:
            self.store.log("device", f"{status.state} {status.port}".strip())
            if status.state == "connected":
                self.send_idle_text()
        self.device_changed.emit(status)

    def _on_reset(self) -> None:
        if self._stopped:
            return
        self._replies.clear()
        self.send_idle_text()

    def idle_text(self) -> tuple[str, str]:
        session = self.store.open_session()
        if session is None:
            return "No session", "Start it on PC"
        if self.store.is_stale(session):
            return "Old session open", "Close it on PC"
        return "Scan your card", f"Present {session.present}/{session.total}"

    def send_idle_text(self) -> None:
        self.send("IDLE", *(protocol.lcd_text(t) for t in self.idle_text()))

    # -------------------------------------------------------------- cards
    def begin_enrollment(self, callback: Callable[[str], None]) -> None:
        """Route the next card to the student form instead of attendance."""
        self._enrollment = callback

    def end_enrollment(self) -> None:
        self._enrollment = None

    def handle_card(self, seq: int, uid: str) -> None:
        if self._stopped:
            return
        key = (seq, uid)
        sent_at, reply = self._replies.get(key, (None, b""))
        if sent_at is not None and self.clock() - sent_at < REPLAY_WINDOW:
            if self.device is not None:   # the Arduino repeated: it missed our reply
                self.device.link.send(reply)
            return

        if self._enrollment is not None:
            callback, self._enrollment = self._enrollment, None
            self._reply(key, "ENROLL", "Card captured", uid[:16])
            callback(uid.upper())
            return

        try:
            result = self.store.process_scan(uid)
        except Exception as error:
            log.exception("scan failed")
            self._reply(key, ScanCode.INVALID.value, "PC error", "Not recorded")
            self.error_occurred.emit(
                "تعذر حفظ الحضور، ولم يُسجل الطالب. اطلب منه تمرير البطاقة مرة أخرى؛ "
                f"إن تكرر الخطأ فأغلق البرنامج وافتحه من جديد.\n\nالتفاصيل: {error}"
            )
            return

        # The record is committed before the card holder is told it succeeded.
        self._reply(key, result.code.value, *lcd_reply(result))
        self.send_idle_text()
        self.scan_processed.emit(result)
        self.data_changed.emit()

    def _reply(self, key: tuple[int, str], code: str, line1: str, line2: str) -> None:
        data = protocol.encode(
            "RESULT", key[0], code, protocol.lcd_text(line1), protocol.lcd_text(line2)
        )
        self._replies[key] = (self.clock(), data)
        while len(self._replies) > 50:
            del self._replies[next(iter(self._replies))]
        if self.device is not None:
            self.device.link.send(data)

    # ------------------------------------------------------------ actions
    def notify_changed(self) -> None:
        self.send_idle_text()
        self.data_changed.emit()

    def close_session(self, session_id: int) -> int:
        absent = self.store.close_session(session_id)
        try:
            backup.create_backup(self.store, self.paths.backups, "session")
        except Exception as error:
            log.exception("backup failed")
            self.error_occurred.emit(f"أُغلقت الجلسة لكن تعذر إنشاء النسخة الاحتياطية: {error}")
        self.notify_changed()
        return absent

"""Short audible feedback for a card read; silent when muted or when there is no sound device."""

from __future__ import annotations

import sys
import threading

from PySide6.QtWidgets import QApplication

from ..store import ScanCode

# (frequency Hz, milliseconds) per beep: rising for success, double for a repeat, low for a problem.
PATTERNS = {
    ScanCode.RECORDED: [(880, 90), (1320, 130)],
    ScanCode.DUPLICATE: [(740, 90), (740, 90)],
    ScanCode.UNKNOWN_CARD: [(330, 260)],
    ScanCode.NO_SESSION: [(440, 200)],
    ScanCode.STALE_SESSION: [(440, 200)],
    ScanCode.INVALID: [(330, 260)],
}


def play(code: ScanCode) -> None:
    if sys.platform != "win32" or QApplication.platformName() == "offscreen":
        return
    import winsound

    def run() -> None:
        try:
            for frequency, duration in PATTERNS[code]:
                winsound.Beep(frequency, duration)
        except RuntimeError:     # no usable sound device
            pass

    threading.Thread(target=run, daemon=True).start()

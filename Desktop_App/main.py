"""Entry point.

    python main.py            normal use
    python main.py --demo     no hardware, fictional data in a separate database
"""

from __future__ import annotations

import argparse
import logging
import sys
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import QLibraryInfo, QLocale, QLockFile, Qt, QTranslator
from PySide6.QtWidgets import QApplication

from attendance import backup, demo_data, paths
from attendance.controller import Controller, DeviceThread
from attendance.simulator import VirtualArduino
from attendance.store import AttendanceStore
from attendance.ui import theme
from attendance.ui.main_window import MainWindow
from attendance.ui.widgets import show_message


def create_application(argv: list[str]) -> QApplication:
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName("RFIDAttendance")
    app.setStyle("Fusion")
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)   # the app has its own light and dark mode
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    # The UAE Arabic locale keeps Western digits, matching the tables.
    locale = QLocale(QLocale.Language.Arabic, QLocale.Country.UnitedArabEmirates)
    locale.setNumberOptions(QLocale.NumberOption.OmitGroupSeparator)
    QLocale.setDefault(locale)
    translator = QTranslator(app)
    if translator.load("qtbase_ar", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)
    theme.set_mode(app, "light")
    return app


def build(data: paths.DataPaths, demo: bool):
    """Create the store, device and window (also used by the tests)."""
    store = AttendanceStore(data.database)
    simulator = None
    if demo:
        demo_data.seed(store)
        simulator = VirtualArduino()
        device = DeviceThread(ports=simulator.ports, opener=simulator.open)
    else:
        device = DeviceThread()
    controller = Controller(store, data, device)
    if demo:
        store.set_setting("serial_port", "")      # the demo ignores any saved port
    window = MainWindow(controller, simulator)
    return store, controller, window


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--self-test", action="store_true",
                        help="start, check that everything loads, then exit")
    args, qt_args = parser.parse_known_args()

    app = create_application(sys.argv[:1] + qt_args)
    data = paths.resolve(demo=args.demo or args.self_test)

    handler = RotatingFileHandler(data.log_file, maxBytes=500_000, backupCount=2, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler],
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.self_test:
        store, controller, window = build(data, demo=True)
        window.grab()
        store.close()
        return 0

    # Two copies would fight over the serial port.
    lock = QLockFile(str(data.database_dir / ("demo.lock" if args.demo else "app.lock")))
    if not lock.tryLock(200):
        show_message(None, "البرنامج يعمل", "البرنامج مفتوح بالفعل.")
        return 0

    def report_crash(kind, value, trace):
        logging.getLogger("main").error("unhandled error", exc_info=(kind, value, trace))
        show_message(None, "خطأ غير متوقع",
                     f"{value}\n\nالتفاصيل في الملف:\n{data.log_file}", error=True)

    sys.excepthook = report_crash

    try:
        store, controller, window = build(data, args.demo)
    except Exception as error:
        logging.getLogger("main").exception("startup failed")
        show_message(None, "تعذر تشغيل البرنامج",
                     f"{error}\n\nقد تكون قاعدة البيانات تالفة. النسخ الاحتياطية في:\n{data.backups}",
                     error=True)
        return 1

    try:
        backup.backup_once_today(store, data.backups)
    except Exception:
        logging.getLogger("main").exception("startup backup failed")

    window.show()
    controller.start()
    try:
        return app.exec()
    finally:
        controller.stop()
        store.close()
        lock.unlock()


if __name__ == "__main__":
    sys.exit(main())

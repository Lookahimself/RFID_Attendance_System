"""End to end: virtual card -> serial protocol -> database -> reply -> interface."""

import time

import pytest
from PySide6.QtCore import Qt

from attendance.controller import Controller, DeviceThread, lcd_name
from attendance.simulator import VirtualArduino
from attendance.store import ScanCode


def wait_until(qapp, condition, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if condition():
            return
        time.sleep(0.01)
    raise AssertionError("condition not met in time")


@pytest.fixture
def system(qapp, store, paths):
    arduino = VirtualArduino()
    controller = Controller(store, paths, DeviceThread(ports=arduino.ports, opener=arduino.open))
    scans = []
    controller.scan_processed.connect(scans.append)
    controller.start()
    wait_until(qapp, lambda: controller.device_status.state == "connected")
    yield controller, arduino, scans
    controller.stop()


def test_card_to_database_and_lcd(qapp, store, three_students, system):
    controller, arduino, scans = system
    store.start_session("حصة")
    controller.notify_changed()
    wait_until(qapp, lambda: arduino.lcd == ("Scan your card", "Present 0/3"))

    arduino.tap("AA000001")
    wait_until(qapp, lambda: len(arduino.results()) == 1)
    assert arduino.results()[0][1:4] == ["1", "OK", "First"]
    assert scans[0].code is ScanCode.RECORDED
    assert store.open_session().present == 1

    arduino.tap("AA000001")
    wait_until(qapp, lambda: len(arduino.results()) == 2)
    assert arduino.results()[1][2] == "DUP"

    arduino.tap("CCCCCCCC")
    wait_until(qapp, lambda: len(arduino.results()) == 3)
    assert arduino.results()[2][2:4] == ["UNKNOWN", "Unknown card"]
    assert store.open_session().present == 1


def test_repeated_message_gets_same_answer_without_second_record(qapp, store, three_students, system):
    controller, arduino, scans = system
    store.start_session()
    arduino.tap("AA000002")
    wait_until(qapp, lambda: len(arduino.results()) == 1)
    from attendance import protocol

    arduino.inject(protocol.encode("CARD", 1, "AA000002"))   # the reply was "lost"
    wait_until(qapp, lambda: len(arduino.results()) == 2)
    assert arduino.results()[0] == arduino.results()[1]
    assert len(scans) == 1


def test_unplug_during_use_then_recover(qapp, store, three_students, system):
    controller, arduino, scans = system
    store.start_session()
    arduino.tap("AA000001")
    wait_until(qapp, lambda: len(scans) == 1)
    arduino.plugged = False
    wait_until(qapp, lambda: controller.device_status.state != "connected")
    arduino.plugged = True
    wait_until(qapp, lambda: controller.device_status.state == "connected", timeout=8)
    arduino.tap("AA000001")                      # sequence restarts at 1 after reset
    wait_until(qapp, lambda: len(scans) == 2)
    assert scans[1].code is ScanCode.DUPLICATE


def test_enrollment_does_not_record_attendance(qapp, store, three_students, system):
    controller, arduino, scans = system
    store.start_session()
    captured = []
    controller.begin_enrollment(captured.append)
    arduino.tap("AA000001")
    wait_until(qapp, lambda: captured)
    assert captured == ["AA000001"] and not scans
    assert store.open_session().present == 0


def test_database_error_is_never_reported_as_success(qapp, store, three_students, system, monkeypatch):
    controller, arduino, scans = system
    errors = []
    controller.error_occurred.connect(errors.append)

    def broken(_):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(store, "process_scan", broken)
    arduino.tap("AA000001")
    wait_until(qapp, lambda: arduino.results())
    assert arduino.results()[0][2] == "ERR" and errors and not scans


def test_old_reply_is_not_replayed_after_a_board_restart(qapp, store, paths, three_students):
    """A (seq, uid) seen long ago is a new card from a restarted board, not a repeat."""
    now = [100.0]
    controller = Controller(store, paths, None, clock=lambda: now[0])
    scans = []
    controller.scan_processed.connect(scans.append)
    session_id = store.start_session("أولى")
    controller.handle_card(1, "AA000001")
    controller.handle_card(1, "AA000001")            # quick repeat: replayed, not processed
    assert [s.code for s in scans] == [ScanCode.RECORDED]
    store.close_session(session_id)
    store.start_session("ثانية")
    now[0] += 3600                                    # the board restarted, counter reused
    controller.handle_card(1, "AA000001")
    assert [s.code for s in scans] == [ScanCode.RECORDED, ScanCode.RECORDED]
    assert store.open_session().present == 1


def test_events_after_shutdown_do_not_touch_the_closed_database(qapp, paths, clock):
    from attendance.store import AttendanceStore

    store = AttendanceStore(paths.database, clock)
    arduino = VirtualArduino()
    controller = Controller(store, paths, DeviceThread(ports=arduino.ports, opener=arduino.open))
    controller.start()
    wait_until(qapp, lambda: controller.device_status.state == "connected")
    controller.stop()
    store.close()
    for _ in range(20):                 # deliver the thread's queued "disconnected" status
        qapp.processEvents()
    controller.handle_card(1, "AA000001")


def test_reader_problem_is_explained_with_a_next_step(qapp, tmp_path):
    from attendance.device import DeviceStatus
    from attendance.paths import DataPaths
    from main import build

    store, controller, window = build(DataPaths(tmp_path, demo=True).ensure(), demo=True)
    try:
        status = DeviceStatus("connected", "COM3", False, "FF", "1.1.0")
        controller._on_status(status)
        window.dashboard.show_device(status)
        assert "FF" in window.dashboard.connection_hint.text()
        assert "فحص القطع" in window.dashboard.connection_hint.text()

        from attendance.ui.dialogs import StudentDialog

        dialog = StudentDialog(window, controller)
        dialog.start_scan()
        assert "يدوياً" in dialog.hint.text()
        assert controller._enrollment is None     # no 30 s wait for a reader that cannot read
    finally:
        controller.stop()
        store.close()


def test_arabic_only_name_falls_back_on_lcd(store, three_students):
    assert lcd_name(store.get_student(three_students[2])) == "Student T-3"


def test_all_pages_build_and_refresh(qapp, tmp_path):
    from attendance.paths import DataPaths
    from main import build

    store, controller, window = build(DataPaths(tmp_path, demo=True).ensure(), demo=True)
    try:
        assert qapp.layoutDirection() == Qt.LayoutDirection.RightToLeft
        for index in range(len(window.pages)):
            window.show_page(index)
        store.start_session("اختبار الواجهة")
        window.show_page(0)
        for uid in ("DE000001", "DE000001", "DEFFFFFF"):
            controller.handle_card(int(uid[-1], 16) + len(uid), uid)
        # The newest session is selected automatically and its roster is listed.
        window.show_page(2)
        assert window.sessions.current() is not None
        assert window.sessions.roster.rowCount() == 8
        window.students.search.setText("لا يوجد اسم كهذا")
        window.show_page(1)
        assert window.students.table.rowCount() == 0
        assert "لا توجد نتائج" in window.students.table.empty_text
        window.students.search.setText("سارة")
        window.show_page(1)
        assert window.students.table.rowCount() == 1
        window.students.table.select_index(0)
        assert window.students.edit_button.isEnabled()
        window.show_page(3)
        assert window.reports.table.rowCount() == 8
        assert not store.path.name == "attendance.db"
    finally:
        controller.stop()
        store.close()

"""Interface behaviour: theme, filters, live scan view, notifications and the data table."""

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent

from attendance.paths import DataPaths
from attendance.ui import theme
from attendance.ui.controls import Counter, Segmented
from attendance.ui.table import RATE_ROLE, TONE_ROLE, Table
from attendance.ui.widgets import notify


@pytest.fixture
def demo_window(qapp, tmp_path):
    from main import build

    store, controller, window = build(DataPaths(tmp_path, demo=True).ensure(), demo=True)
    yield store, controller, window
    controller.stop()
    store.close()
    window.close()
    window.deleteLater()
    qapp.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    if theme.T.name != "light":
        theme.set_mode(qapp, "light")


def test_theme_choice_is_saved_and_applied(qapp, demo_window):
    store, _, window = demo_window
    window.set_theme("dark")
    assert theme.T.name == "dark"
    assert store.get_setting("theme") == "dark"
    assert window.settings.theme_choice.value() == "dark"
    window.toggle_theme()
    assert theme.T.name == "light"
    assert store.get_setting("theme") == "light"


def test_every_page_renders_in_both_modes(qapp, demo_window):
    _, _, window = demo_window
    for mode in ("dark", "light"):
        window.set_theme(mode)
        for index in range(len(window.pages)):
            window.show_page(index)
            assert not window.grab().isNull()


def test_sound_choice_is_saved(demo_window):
    store, _, window = demo_window
    assert window.sound_on
    window.toggle_sound()
    assert not window.sound_on
    assert store.get_setting("sound") == "off"
    assert not window.settings.sound_switch.isChecked()
    window.set_sound(True)
    assert window.settings.sound_switch.isChecked()


def test_student_filter_separates_cards(demo_window):
    _, _, window = demo_window
    page = window.students
    window.show_page(1)
    assert page.table.rowCount() == 8
    page.filter.set_value("unlinked", emit=True)
    assert page.table.rowCount() == 1
    page.filter.set_value("linked", emit=True)
    assert page.table.rowCount() == 7
    assert "7" in page.filter._labels[1]


def test_report_scope_changes_the_selection(demo_window):
    _, _, window = demo_window
    reports = window.reports
    window.show_page(3)
    assert reports.selection() == {}
    reports.scope.set_value("range", emit=True)
    assert set(reports.selection()) == {"date_from", "date_to"}
    reports.scope.set_value("session", emit=True)
    assert reports.selection()["session_id"] == reports.session.currentData()


def test_card_read_colours_the_live_view(demo_window):
    store, controller, window = demo_window
    store.start_session("حصة")
    controller.handle_card(1, "DE000001")
    dashboard = window.dashboard
    assert dashboard.scan_card.property("tone") == "success"
    assert "أحمد" in dashboard.scan_name.text()
    controller.handle_card(2, "DE000001")
    assert dashboard.scan_card.property("tone") == "warning"
    controller.handle_card(3, "DEFFFFFF")
    assert dashboard.scan_card.property("tone") == "danger"
    assert dashboard.assign_button.isVisibleTo(dashboard)


def test_lcd_replica_has_the_full_character_set(qapp):
    from attendance.ui.lcd import _FONT, glyph

    assert len(_FONT) == (0x7E - 0x20 + 1) * 5
    assert glyph("A") == bytes.fromhex("7E1111117E")
    assert glyph("é") == glyph("?")          # the real LCD cannot draw it either


def test_dashboard_mirrors_the_device_display(demo_window):
    from attendance.controller import lcd_reply
    from attendance.device import DeviceStatus

    store, controller, window = demo_window
    dashboard = window.dashboard
    dashboard.show_device(DeviceStatus("connected", "COM3", True, "92", "1.1.0"))
    assert dashboard.lcd.lines() == controller.idle_text()

    store.start_session("حصة")
    controller.handle_card(1, "DE000001")
    first, second = dashboard.lcd.lines()
    assert first == "Demo Ahmed" and second.startswith("Present ")
    controller.handle_card(2, "DEFFFFFF")
    assert dashboard.lcd.lines() == ("Unknown card", "DEFFFFFF")

    dashboard.lcd_timer.stop()
    dashboard.show_lcd_idle()
    assert dashboard.lcd.lines() == ("Scan your card", "Present 1/8")
    dashboard.show_device(DeviceStatus("connected", "COM3", False, "FF", "1.1.0"))
    assert dashboard.lcd.lines() == ("RFID reader", "not responding")


def test_tally_has_one_mark_per_student(demo_window):
    store, controller, window = demo_window
    store.start_session("حصة")
    controller.handle_card(1, "DE000001")
    marks = window.dashboard.tally._marks
    assert len(marks) == 8
    assert marks[0][0] == "present" and [status for status, _ in marks].count("present") == 1


def test_notification_reaches_the_window_toast(demo_window):
    _, _, window = demo_window
    window.show()
    notify(window.dashboard, "تم الحفظ", "success")
    assert window.toaster.toast.isVisible()
    assert window.toaster.toast.message.text() == "تم الحفظ"


def test_counter_shows_final_value_without_animation_when_hidden(qapp):
    counter = Counter()
    counter.show_value(7)
    assert counter.text() == "7"
    counter.show_value(None)
    assert counter.text() == "—"
    percent = Counter(fmt=lambda v: f"{v:.0%}")
    percent.show_value(0.5)
    assert percent.text() == "50%"


def test_segmented_selects_by_keyboard(qapp):
    control = Segmented([("أ", 1), ("ب", 2), ("ج", 3)], 1)
    seen = []
    control.changed.connect(seen.append)
    # Right-to-left: the Left arrow moves towards the end of the list.
    qapp.sendEvent(control, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Left, Qt.KeyboardModifier.NoModifier))
    assert control.value() == 2 and seen == [2]
    qapp.sendEvent(control, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier))
    assert control.value() == 1


def test_table_marks_chips_and_rate_bars(qapp):
    table = Table(["أ", "ب", "ج"], people=(0,))
    table.fill([("اسم", "x", "y")], ids=[5], tones={(0, 1): "success"}, rates={(0, 2): (0.4, "warning")})
    assert table.item(0, 1).data(TONE_ROLE) == "success"
    assert table.item(0, 2).data(RATE_ROLE) == (0.4, "warning")
    assert table.item(0, 0).data(TONE_ROLE) is None
    table.select_id(5)
    assert table.selected_id() == 5

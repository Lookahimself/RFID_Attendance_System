"""Connection settings, backups, the operation log and the look of the application."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QStackedWidget, QVBoxLayout, QWidget

from .. import backup
from ..controller import Controller
from ..device import DeviceStatus, all_ports
from ..diagnosis import reader_problem
from ..store import StoreError
from . import theme
from .controls import Banner, Combo, IconBadge, Segmented, Switch
from .widgets import (
    Card, Page, Table, button, confirm, label, ltr, notify, open_path, row, show_message,
)

ACTIONS = {
    "scan": "قراءة بطاقة", "student_added": "إضافة طالب", "student_updated": "تعديل طالب",
    "student_deleted": "حذف طالب", "card_assigned": "ربط بطاقة", "card_changed": "تغيير بطاقة",
    "card_unassigned": "إلغاء ربط", "session_started": "بدء جلسة", "session_closed": "إغلاق جلسة",
    "session_deleted": "حذف جلسة", "manual_status": "تعديل يدوي", "excel_export": "تصدير Excel",
    "device": "اتصال Arduino", "restored": "استعادة نسخة",
}


def _tab() -> tuple[QWidget, QVBoxLayout]:
    widget = QWidget()
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(16)
    return widget, layout


class SettingsPage(Page):
    def __init__(self, controller: Controller, main_window=None):
        super().__init__("الإعدادات", "الاتصال والنسخ الاحتياطي وسجل العمليات والمظهر")
        self.controller, self.store, self.main_window = controller, controller.store, main_window
        self.tabs = Segmented([("الاتصال", 0), ("النسخ الاحتياطي", 1), ("سجل العمليات", 2),
                               ("المظهر والصوت", 3)])
        self.pages = QStackedWidget()
        self.root.addLayout(row(self.tabs, stretch_end=True))
        self.root.addWidget(self.pages, 1)

        # connection
        connection, layout = _tab()
        status = Card("حالة الجهاز")
        self.device_badge = IconBadge("plug", "neutral", 48)
        self.device_title = label("", "sectionTitle", wrap=True)
        self.device_info = label("", "muted", wrap=True)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        texts.addWidget(self.device_title)
        texts.addWidget(self.device_info)
        header = row(self.device_badge, texts, spacing=16)
        header.setStretch(1, 1)
        status.body.addLayout(header)
        self.device_hint = Banner("", "danger")
        self.device_hint.hide()
        status.body.addWidget(self.device_hint)
        layout.addWidget(status)

        picker = Card("منفذ Arduino")
        self.ports = Combo()
        self.ports.setMinimumWidth(380)
        self.ports.activated.connect(lambda _: self.change_port())
        picker.body.addLayout(row(self.ports, button("تحديث القائمة", "secondary", self.fill_ports,
                                                    icon="refresh"), stretch_end=True))
        picker.body.addWidget(label("اترك الاختيار «تلقائي» ما لم يتعذر العثور على اللوحة.", "faint"))
        layout.addWidget(picker)
        layout.addStretch(1)
        self.pages.addWidget(connection)

        # backups
        backups, layout = _tab()
        layout.addWidget(label(
            "تُنشأ نسخة تلقائياً عند أول تشغيل كل يوم وعند إغلاق كل جلسة.", "muted"))
        self.backup_table = Table(["الملف", "التاريخ", "الحجم"],
                                  empty_text="لا توجد نسخ احتياطية بعد.", empty_icon="archive")
        self.backup_table.itemSelectionChanged.connect(self.update_buttons)
        layout.addWidget(self.backup_table, 1)
        self.restore_button = button("استعادة المحددة", "danger", self.restore_selected,
                                     icon="refresh")
        layout.addLayout(row(
            button("إنشاء نسخة الآن", "primary", self.create_backup, icon="archive"),
            self.restore_button,
            button("استعادة من ملف…", "secondary", self.restore_from_file, icon="folder"), None,
            button("فتح مجلد النسخ", "ghost", lambda: open_path(controller.paths.backups),
                   icon="folder"),
        ))
        self.pages.addWidget(backups)

        # log
        log_tab, layout = _tab()
        self.log_table = Table(["الوقت", "العملية", "التفاصيل"], stretch=2,
                               empty_text="السجل فارغ.", empty_icon="list")
        layout.addWidget(self.log_table, 1)
        self.pages.addWidget(log_tab)

        # appearance
        appearance, layout = _tab()
        look = Card("المظهر")
        look.body.addWidget(label("اختر الألوان الأنسب لإضاءة الغرفة وعينيك.", "muted"))
        self.theme_choice = Segmented([("فاتح", "light"), ("داكن", "dark")], theme.T.name)
        self.theme_choice.changed.connect(self.choose_theme)
        look.body.addLayout(row(self.theme_choice, stretch_end=True))
        layout.addWidget(look)
        sound = Card("الصوت")
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label("صوت التنبيه عند قراءة البطاقة", "cardTitle"))
        texts.addWidget(label("نغمة قصيرة للنجاح، ونغمتان للتكرار، ونغمة منخفضة للبطاقة غير المسجلة.",
                              "muted", wrap=True))
        self.sound_switch = Switch(True)
        self.sound_switch.toggled.connect(self.choose_sound)
        sound.body.addLayout(row(texts, None, self.sound_switch, spacing=16))
        layout.addWidget(sound)
        layout.addStretch(1)
        self.pages.addWidget(appearance)

        self.tabs.changed.connect(self.show_tab)
        self.fill_ports()
        self.show_device(controller.device_status)

    # ------------------------------------------------------------------- tabs
    def show_tab(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        self.refresh()

    def sync_appearance(self) -> None:
        self.theme_choice.set_value(theme.T.name)
        if self.main_window is not None:
            self.sound_switch.set_silently(self.main_window.sound_on)

    def choose_theme(self, mode: str) -> None:
        if self.main_window is not None:
            self.main_window.set_theme(mode)

    def choose_sound(self, enabled: bool) -> None:
        if self.main_window is not None:
            self.main_window.set_sound(enabled)

    # ------------------------------------------------------------- connection
    def fill_ports(self) -> None:
        saved = self.store.get_setting("serial_port")
        self.ports.clear()
        self.ports.addItem("تلقائي (موصى به)", "")
        for device, description in all_ports():
            self.ports.addItem(ltr(f"{device} — {description}"), device)
        if saved and self.ports.findData(saved) < 0:
            self.ports.addItem(f"{saved} (غير متصل)", saved)
        self.ports.setCurrentIndex(max(self.ports.findData(saved), 0))

    def change_port(self) -> None:
        port = self.ports.currentData()
        self.store.set_setting("serial_port", port)
        if self.controller.device is not None:
            self.controller.device.set_port(port)

    def show_device(self, status: DeviceStatus) -> None:
        self.device_hint.hide()
        if status.state == "connected":
            reader = "يعمل" if status.reader_ok else "لا يستجيب"
            # Each text starts with an Arabic word so the label keeps right-to-left order.
            self.device_title.setText("لوحة Arduino متصلة" if status.reader_ok
                                      else "لوحة Arduino متصلة، لكن القارئ لا يستجيب")
            self.device_badge.set("plug" if status.reader_ok else "alert",
                                  "success" if status.reader_ok else "danger")
            self.device_info.setText(
                f"المنفذ {ltr(status.port)}، إصدار برنامج اللوحة {ltr(status.firmware)}\n"
                f"قارئ البطاقات {reader}، رمز الشريحة {ltr(status.chip)}"
            )
            if not status.reader_ok:
                self.device_hint.setText(reader_problem(status.chip))
                self.device_hint.set_tone("danger")
                self.device_hint.show()
        else:
            self.device_title.setText("لوحة Arduino غير متصلة")
            self.device_badge.set("plug", "warning" if status.state == "connecting" else "neutral")
            self.device_info.setText(status.problem or "جارٍ البحث عن Arduino…")

    # ------------------------------------------------------------------ lists
    def refresh(self) -> None:
        items = backup.list_backups(self.controller.paths.backups)
        self.backup_table.fill(
            [(ltr(p.name), ltr(when.strftime("%Y-%m-%d %H:%M")), ltr(f"{size / 1024:.0f} KB"))
             for p, when, size in items],
            ids=[str(p) for p, _, _ in items],
        )
        self.log_table.fill(
            [(ltr(at), ACTIONS.get(action, action), ltr(details))
             for at, action, details in self.store.recent_log()]
        )
        self.update_buttons()

    def update_buttons(self) -> None:
        self.restore_button.setEnabled(self.backup_table.selected_id() is not None)

    def create_backup(self) -> None:
        try:
            created = backup.create_backup(self.store, self.controller.paths.backups)
        except Exception as error:
            show_message(self, "تعذر إنشاء النسخة", str(error), error=True)
            return
        self.refresh()
        notify(self, f"أُنشئت النسخة الاحتياطية: {created.name}")

    def restore_selected(self) -> None:
        if chosen := self.backup_table.selected_id():
            self.restore(Path(chosen))

    def restore_from_file(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self, "اختر نسخة احتياطية", str(self.controller.paths.backups), "Database (*.db)"
        )
        if chosen:
            self.restore(Path(chosen))

    def restore(self, source: Path) -> None:
        try:
            students = backup.validate_backup(source)
            if not confirm(
                self, "استعادة البيانات",
                f"ستحل بيانات النسخة ({students} طالباً) محل البيانات الحالية.\n"
                "تُحفظ نسخة من البيانات الحالية أولاً. متابعة؟", "استعادة", danger=True,
            ):
                return
            backup.restore_backup(self.store, source, self.controller.paths.backups)
        except (StoreError, OSError) as error:
            show_message(self, "تعذرت الاستعادة", str(error), error=True)
            return
        self.controller.notify_changed()
        self.refresh()
        notify(self, "استُعيدت البيانات بنجاح.")

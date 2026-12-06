"""Attendance sessions and their rosters."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSplitter, QVBoxLayout, QWidget

from .. import backup
from ..controller import Controller
from ..store import StoreError
from .export_action import export_with_feedback
from .widgets import (
    STATUS_TEXT, STATUS_TONE, Chip, Page, Table, button, confirm, label, ltr, notify, row,
    show_message,
)


class SessionsPage(Page):
    def __init__(self, controller: Controller):
        super().__init__("الجلسات", "سجل الجلسات وقوائم الحضور والغياب")
        self.controller, self.store = controller, controller.store

        self.sessions = Table(
            ["الجلسة", "البداية", "النهاية", "حاضر", "غائب", "لم يسجل", "الحالة"],
            empty_text="لا توجد جلسات بعد. ابدأ جلسة من لوحة التحكم.", empty_icon="calendar",
        )
        self.sessions.itemSelectionChanged.connect(self.show_roster)
        self.roster = Table(["الطالب", "رقم الطالب", "الصف", "الحالة", "وقت الحضور", "الطريقة"],
                            empty_text="اختر جلسة من القائمة أعلاه لعرض طلابها.",
                            people=(0,), empty_icon="users")
        self.roster.itemSelectionChanged.connect(self.update_buttons)
        self.roster_title = label("", "sectionTitle")
        self.present_chip = Chip("", "success", compact=True)
        self.absent_chip = Chip("", "danger", compact=True)
        self.pending_chip = Chip("", "warning", compact=True)

        self.present_button = button("تسجيل حضور يدوي", "secondary", lambda: self.mark(True),
                                     icon="user-check")
        self.absent_button = button("إلغاء الحضور", "ghost", lambda: self.mark(False), icon="user-x")
        self.close_button = button("إغلاق الجلسة", "primary", self.close_session, icon="stop")
        self.export_button = button("تصدير الجلسة إلى Excel", "soft", self.export, icon="download")
        self.delete_button = button("حذف الجلسة", "danger", self.delete, icon="trash")

        lower = QWidget()
        layout = QVBoxLayout(lower)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(12)
        layout.addLayout(row(self.roster_title, None, self.present_chip, self.absent_chip,
                             self.pending_chip))
        layout.addWidget(self.roster, 1)
        layout.addLayout(row(self.present_button, self.absent_button, None,
                             self.export_button, self.close_button, self.delete_button))

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.sessions)
        splitter.addWidget(lower)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(14)
        self.root.addWidget(splitter, 1)

    def refresh(self) -> None:
        sessions = self.store.list_sessions()
        self.sessions.blockSignals(True)
        self.sessions.fill(
            [
                (s.title, ltr(s.started_at[:16]), ltr(s.ended_at[:16]) if s.ended_at else "—",
                 s.present, s.absent, s.pending, "مفتوحة" if s.is_open else "مغلقة")
                for s in sessions
            ],
            ids=[s.id for s in sessions],
            tones={(i, 6): "success" if s.is_open else "neutral" for i, s in enumerate(sessions)},
        )
        if sessions and self.sessions.selected_id() is None:
            self.sessions.select_index(0)
        self.sessions.blockSignals(False)
        self.show_roster()

    def current(self):
        session_id = self.sessions.selected_id()
        return None if session_id is None else self.store.get_session(session_id)

    def show_roster(self) -> None:
        session = self.current()
        entries = self.store.roster(session.id) if session else []
        self.roster_title.setText(
            f"طلاب جلسة «{session.title}»" if session else "لا توجد جلسات بعد"
        )
        for chip, word, status in ((self.present_chip, "حاضر", "present"),
                                   (self.absent_chip, "غائب", "absent"),
                                   (self.pending_chip, "لم يسجل", "pending")):
            chip.set(f"{word}  {sum(e.status == status for e in entries)}")
            chip.setVisible(session is not None)
        self.roster.fill(
            [
                (e.name, ltr(e.student_no or ""), e.class_name, STATUS_TEXT[e.status],
                 ltr(e.check_in_at[11:]) if e.check_in_at else "—",
                 {"card": "بطاقة", "manual": "يدوي", None: ""}[e.source])
                for e in entries
            ],
            ids=[e.student_id for e in entries],
            tones={(i, 3): STATUS_TONE[e.status] for i, e in enumerate(entries)},
        )
        self.update_buttons()

    def update_buttons(self) -> None:
        session = self.current()
        selected = self.roster.selected_id() is not None
        self.present_button.setEnabled(selected)
        self.absent_button.setEnabled(selected)
        self.export_button.setEnabled(session is not None)
        self.delete_button.setEnabled(session is not None)
        self.close_button.setEnabled(bool(session and session.is_open))

    def mark(self, present: bool) -> None:
        session, student_id = self.current(), self.roster.selected_id()
        if session is None or student_id is None:
            return
        student = self.store.get_student(student_id)
        action = "تسجيل حضور" if present else "إلغاء حضور"
        if not confirm(self, action, f"{action} الطالب «{student.name}» يدوياً؟", "تأكيد"):
            return
        try:
            self.store.set_manual_status(session.id, student_id, present)
        except StoreError as error:
            show_message(self, "تعذر التعديل", str(error), error=True)
            return
        self.controller.notify_changed()
        notify(self, "تم التعديل اليدوي.", "info")

    def close_session(self) -> None:
        session = self.current()
        if session and session.is_open and confirm(
            self, "إغلاق الجلسة", f"سيُسجل {session.pending} من الطلاب غائبين. متابعة؟", "إغلاق",
            danger=True,
        ):
            absent = self.controller.close_session(session.id)
            notify(self, f"أُغلقت الجلسة وسُجل {absent} غائباً.", "info")

    def delete(self) -> None:
        session = self.current()
        if not session or not confirm(
            self, "حذف الجلسة",
            f"حذف «{session.title}» وكل سجلات حضورها؟\nتُحفظ نسخة احتياطية قبل الحذف.", "حذف",
            danger=True,
        ):
            return
        try:
            backup.create_backup(self.store, self.controller.paths.backups, "before-delete")
            self.store.delete_session(session.id)
        except Exception as error:
            show_message(self, "تعذر الحذف", str(error), error=True)
            return
        self.controller.notify_changed()
        notify(self, "حُذفت الجلسة. تُركت نسخة احتياطية قبل الحذف.", "info")

    def export(self) -> None:
        if session := self.current():
            export_with_feedback(self, self.controller, session_id=session.id)

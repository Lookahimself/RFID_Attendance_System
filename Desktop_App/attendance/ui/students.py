"""Student management and card linking."""

from __future__ import annotations

from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QDialog

from ..controller import Controller
from ..store import StoreError
from .controls import SearchField, Segmented
from .dialogs import StudentDialog
from .widgets import Page, Table, button, confirm, label, ltr, notify, row, show_message


class StudentsPage(Page):
    def __init__(self, controller: Controller, simulator=None):
        super().__init__("الطلاب", "إضافة الطلاب وربط البطاقات")
        self.controller, self.store, self.simulator = controller, controller.store, simulator
        self.header.addWidget(button("إضافة طالب", "primary", self.add, icon="plus"))

        self.search = SearchField("ابحث بالاسم أو رقم الطالب أو رقم البطاقة…")
        self.search.textChanged.connect(lambda _: self.refresh())
        self.filter = Segmented([("الكل", "all"), ("مربوطة", "linked"), ("بدون بطاقة", "unlinked")])
        self.filter.changed.connect(lambda _: self.refresh())
        toolbar = row(self.search, self.filter, spacing=14)
        toolbar.setStretch(0, 1)
        self.root.addLayout(toolbar)

        self.table = Table(["اسم الطالب", "رقم الطالب", "الصف", "UID البطاقة", "اسم الشاشة"],
                           people=(0,))
        self.table.itemSelectionChanged.connect(self.update_buttons)
        self.table.doubleClicked.connect(lambda _: self.edit())
        self.root.addWidget(self.table, 1)

        self.count = label("", "muted")
        self.edit_button = button("تعديل", "secondary", self.edit, icon="edit")
        self.card_button = button("ربط بطاقة", "soft", self.link_card, icon="card")
        self.unlink_button = button("إلغاء ربط البطاقة", "ghost", self.unlink, icon="unlink")
        self.delete_button = button("حذف الطالب", "danger", self.delete, icon="trash")
        self.root.addLayout(row(self.edit_button, self.card_button, self.unlink_button,
                                self.delete_button, None, self.count))

        QShortcut(QKeySequence("Ctrl+F"), self, self.search.setFocus)
        QShortcut(QKeySequence("Ctrl+N"), self, self.add)

    def refresh(self) -> None:
        found = self.store.list_students(self.search.text())
        linked = [s for s in found if s.card_uid]
        unlinked = [s for s in found if not s.card_uid]
        self.filter.set_label("all", f"الكل  {ltr(str(len(found)))}")
        self.filter.set_label("linked", f"مربوطة  {ltr(str(len(linked)))}")
        self.filter.set_label("unlinked", f"بدون بطاقة  {ltr(str(len(unlinked)))}")
        students = {"all": found, "linked": linked, "unlinked": unlinked}[self.filter.value()]
        searching = bool(self.search.text().strip())
        self.table.empty_text = (
            "لا توجد نتائج لهذا البحث." if searching or self.filter.value() != "all"
            else "لا يوجد طلاب بعد. اضغط «إضافة طالب» للبدء."
        )
        tones = {(i, 3): "warning" for i, s in enumerate(students) if not s.card_uid}
        self.table.fill(
            [
                (s.name, ltr(s.student_no or ""), s.class_name,
                 ltr(s.card_uid) if s.card_uid else "غير مربوطة", ltr(s.lcd_name))
                for s in students
            ],
            ids=[s.id for s in students],
            tones=tones,
        )
        self.count.setText(f"عدد النتائج: {len(students)}")
        self.update_buttons()

    def selected(self):
        student_id = self.table.selected_id()
        return None if student_id is None else self.store.get_student(student_id)

    def update_buttons(self) -> None:
        student = self.selected()
        for widget in (self.edit_button, self.card_button, self.delete_button):
            widget.setEnabled(student is not None)
        self.unlink_button.setEnabled(bool(student and student.card_uid))

    def _form(self, **options) -> None:
        dialog = StudentDialog(self, self.controller, simulator=self.simulator, **options)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.controller.notify_changed()
            self.table.select_id(dialog.saved_id)
            notify(self, "حُفظت بيانات الطالب.")

    def add(self) -> None:
        self._form()

    def edit(self) -> None:
        if student := self.selected():
            self._form(student=student)

    def link_card(self) -> None:
        if student := self.selected():
            self._form(student=student, start_scanning=True)

    def unlink(self) -> None:
        student = self.selected()
        if student and confirm(self, "إلغاء ربط البطاقة",
                               f"إلغاء ربط بطاقة الطالب «{student.name}»؟", "إلغاء الربط"):
            self.store.unassign_card(student.id)
            self.controller.notify_changed()
            notify(self, "أُلغي ربط البطاقة.", "info")

    def delete(self) -> None:
        student = self.selected()
        if not student or not confirm(
            self, "حذف طالب",
            f"حذف الطالب «{student.name}»؟\nستتحرر بطاقته، ويبقى سجل حضوره السابق في التقارير.",
            "حذف", danger=True,
        ):
            return
        try:
            self.store.delete_student(student.id)
        except StoreError as error:
            show_message(self, "تعذر الحذف", str(error), error=True)
            return
        self.controller.notify_changed()
        notify(self, "حُذف الطالب.", "info")

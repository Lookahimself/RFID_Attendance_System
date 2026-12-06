"""Student form and unknown-card dialog."""

from __future__ import annotations

import secrets

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLineEdit

from ..controller import Controller
from ..store import Student, StoreError, normalize_uid
from .controls import Avatar, Combo
from .widgets import BaseDialog, Card, Chip, button, field, label, ltr, row

ENROLL_TIMEOUT_MS = 30_000


class StudentDialog(BaseDialog):
    def __init__(self, parent, controller: Controller, student: Student | None = None,
                 card_uid: str = "", simulator=None, start_scanning: bool = False):
        avatar = Avatar(student.name if student else "", 54)
        super().__init__(
            parent, "تعديل بيانات طالب" if student else "إضافة طالب",
            "عدّل البيانات ثم احفظ" if student else "أدخل بيانات الطالب واربط بطاقته",
            width=560, badge=avatar,
        )
        self.avatar = avatar
        self.controller, self.student, self.simulator = controller, student, simulator
        self.saved_id: int | None = None

        self.name = QLineEdit(student.name if student else "")
        self.name.setPlaceholderText("الاسم الكامل")
        self.name.textChanged.connect(self.avatar.set_name)
        self.number = QLineEdit((student.student_no or "") if student else "")
        self.number.setPlaceholderText("اختياري، ولا يتكرر")
        self.class_name = QLineEdit(student.class_name if student else "")
        self.class_name.setPlaceholderText("اختياري")
        self.lcd = QLineEdit(student.lcd_name if student else "")
        self.lcd.setMaxLength(16)
        self.lcd.setPlaceholderText("بالإنجليزية، مثال: Ahmed Ali")
        self.uid = QLineEdit((student.card_uid or "") if student else card_uid)
        self.uid.setPlaceholderText("لم تربط بطاقة")
        self.uid.setLayoutDirection(Qt.LayoutDirection.LeftToRight)

        self.scan_button = button("مسح البطاقة", "primary", self.start_scan, icon="card")
        self.unlink_button = button("إلغاء الربط", "ghost", self.uid.clear, icon="unlink")
        self.hint = label("", "muted", wrap=True)
        self.error = label("", "error", wrap=True)

        self.content.addLayout(field("اسم الطالب *", self.name))
        self.content.addLayout(row(field("رقم الطالب", self.number), field("الصف", self.class_name),
                                   spacing=14))
        self.content.addLayout(field(
            "الاسم على الشاشة", self.lcd,
            "شاشة LCD لا تعرض العربية؛ إن تُرك فارغاً يظهر رقم الطالب."))
        card = Card(padding=16)
        card.body.setSpacing(10)
        card.body.addWidget(label("بطاقة RFID", "fieldLabel"))
        card.body.addLayout(row(self.uid, self.scan_button, self.unlink_button))
        card.body.addWidget(self.hint)
        self.content.addWidget(card)
        self.content.addWidget(self.error)

        save = button("حفظ", "primary", self.save, icon="check")
        save.setDefault(True)
        self.footer.addStretch(1)
        self.footer.addWidget(button("إلغاء", "secondary", self.reject))
        self.footer.addWidget(save)

        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(self.stop_scan)
        self.finished.connect(lambda _: self.stop_scan())
        if start_scanning:
            QTimer.singleShot(0, self.start_scan)

    def start_scan(self) -> None:
        status = self.controller.device_status
        if status.state != "connected":
            self.hint.setText("Arduino غير متصل. وصّله أو اكتب رقم البطاقة يدوياً.")
            return
        if not status.reader_ok:
            self.hint.setText("قارئ البطاقات لا يستجيب الآن. اكتب رقم البطاقة يدوياً، "
                              "أو راجع رسالة القارئ في لوحة التحكم.")
            return
        self.controller.begin_enrollment(self.captured)
        self.scan_button.setEnabled(False)
        self.hint.setText("مرّر البطاقة الآن أمام القارئ…")
        self.timeout.start(ENROLL_TIMEOUT_MS)
        if self.simulator is not None:
            new_card = "DE" + secrets.token_hex(3).upper()
            QTimer.singleShot(700, lambda: self.simulator.tap(new_card))

    def stop_scan(self) -> None:
        self.timeout.stop()
        self.controller.end_enrollment()
        self.scan_button.setEnabled(True)
        if self.hint.text().startswith("مرّر"):
            self.hint.setText("انتهى وقت انتظار البطاقة.")

    def captured(self, uid: str) -> None:
        self.timeout.stop()
        self.scan_button.setEnabled(True)
        self.uid.setText(uid)
        owner = self.controller.store.student_by_uid(uid)
        if owner and (self.student is None or owner.id != self.student.id):
            self.hint.setText(f"تنبيه: هذه البطاقة مربوطة بالطالب {owner.name}.")
        else:
            self.hint.setText("تمت قراءة البطاقة. اضغط حفظ.")

    def save(self) -> None:
        store = self.controller.store
        values = dict(
            name=self.name.text(), student_no=self.number.text(),
            class_name=self.class_name.text(), lcd_name=self.lcd.text(),
        )
        try:
            uid = self.uid.text().strip()
            values["card_uid"] = normalize_uid(uid) if uid else None
            if self.student:
                store.update_student(self.student.id, **values)
                self.saved_id = self.student.id
            else:
                self.saved_id = store.add_student(**values)
        except StoreError as error:
            self.error.setText(str(error))
            return
        self.accept()


class AssignCardDialog(BaseDialog):
    """Link an unknown card to an existing student, only on explicit request."""

    def __init__(self, parent, controller: Controller, uid: str):
        super().__init__(parent, "تسجيل بطاقة جديدة",
                         "اختر طالباً موجوداً، أو أنشئ طالباً جديداً بهذه البطاقة.",
                         "link", "primary", 480)
        self.controller, self.uid = controller, uid
        self.choice: str = ""   # "assigned" | "new"

        self.students = Combo()
        for student in controller.store.list_students():
            suffix = " (له بطاقة وستُستبدل)" if student.card_uid else ""
            self.students.addItem(f"{student.name}{suffix}", student.id)
        self.error = label("", "error", wrap=True)
        assign = button("ربط بالطالب المختار", "primary", self.assign, icon="link")
        assign.setEnabled(self.students.count() > 0)

        self.content.addLayout(row(label("رقم البطاقة", "muted"),
                                   Chip(ltr(uid), "primary", dot=False, compact=True),
                                   stretch_end=True))
        self.content.addLayout(field("الطالب", self.students))
        self.content.addWidget(self.error)
        self.footer.addWidget(button("إلغاء", "secondary", self.reject))
        self.footer.addStretch(1)
        self.footer.addWidget(button("طالب جديد", "secondary", self.new_student, icon="plus"))
        self.footer.addWidget(assign)

    def assign(self) -> None:
        try:
            self.controller.store.assign_card(self.students.currentData(), self.uid)
        except StoreError as error:
            self.error.setText(str(error))
            return
        self.choice = "assigned"
        self.accept()

    def new_student(self) -> None:
        self.choice = "new"
        self.accept()

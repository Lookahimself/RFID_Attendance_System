"""Home page: what the device shows right now, the running session and who has arrived."""

from __future__ import annotations

from PySide6.QtCore import QDate, QLocale, Qt, QTimer
from PySide6.QtWidgets import QBoxLayout, QDialog, QLineEdit, QVBoxLayout

from ..controller import Controller, lcd_reply
from ..device import DeviceStatus
from ..diagnosis import reader_problem
from ..store import ScanCode, ScanResult, StoreError
from .controls import Banner, Chip, Combo, Tally, set_tone
from .dialogs import AssignCardDialog, StudentDialog
from .lcd import LcdDisplay
from .widgets import Card, Figure, Page, Table, button, confirm, label, ltr, notify, row, rule, show_message

SCAN_VIEW = {
    ScanCode.RECORDED: ("success", "تم تسجيل الحضور"),
    ScanCode.DUPLICATE: ("warning", "مسجل مسبقاً في هذه الجلسة"),
    ScanCode.UNKNOWN_CARD: ("danger", "بطاقة غير مسجلة"),
    ScanCode.NO_SESSION: ("info", "لا توجد جلسة مفتوحة، لم يُسجل الحضور"),
    ScanCode.STALE_SESSION: ("warning", "الجلسة المفتوحة قديمة. أغلقها وابدأ جلسة جديدة"),
    ScanCode.INVALID: ("danger", "قراءة غير صالحة، أعد تمرير البطاقة"),
}

# Matches RESULT_SHOW_MS in the firmware: how long the device shows a reply.
LCD_RESULT_MS = 2500
# Below this page width the two columns stack.
TWO_COLUMNS_FROM = 1000


class DashboardPage(Page):
    def __init__(self, controller: Controller, simulator=None):
        super().__init__("لوحة التحكم")
        self.controller, self.store, self.simulator = controller, controller.store, simulator
        self.unknown_uid = ""
        self.device = DeviceStatus()

        self.connection_hint = Banner("", "warning")
        self.connection_hint.hide()
        self.root.addWidget(self.connection_hint)

        self.columns = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.columns.setSpacing(16)
        start = QVBoxLayout()
        start.setSpacing(16)
        start.addWidget(self._build_scan_card())
        start.addWidget(self._build_session_card())
        if simulator is not None:
            start.addWidget(self._build_demo_card(simulator))
        start.addStretch(1)
        self.columns.addLayout(start, 3)
        self.columns.addLayout(self._build_register(), 2)
        self.root.addLayout(self.columns, 1)

        self.lcd_timer = QTimer(self)
        self.lcd_timer.setSingleShot(True)
        self.lcd_timer.timeout.connect(self.show_lcd_idle)
        self.show_idle(True)

    # ------------------------------------------------------------------ layout
    def _build_scan_card(self) -> Card:
        self.scan_card = Card(padding=20)
        self.lcd = LcdDisplay()
        lcd_column = QVBoxLayout()
        lcd_column.setSpacing(8)
        lcd_column.addWidget(self.lcd)
        lcd_column.addWidget(label("ما تعرضه شاشة الجهاز الآن", "faint"), 0, Qt.AlignmentFlag.AlignHCenter)
        lcd_column.addStretch(1)

        self.scan_caption = label("آخر بطاقة", "muted")
        self.scan_name = label("", "heroName", wrap=True)
        self.scan_status = label("", "heroStatus", wrap=True)
        self.scan_meta = label("", "faint", wrap=True)
        self.assign_button = button("تسجيل هذه البطاقة لطالب", "primary", self.assign_unknown,
                                    icon="link")
        self.assign_button.hide()
        texts = QVBoxLayout()
        texts.setSpacing(4)
        for widget in (self.scan_caption, self.scan_name, self.scan_status):
            texts.addWidget(widget)
        texts.addSpacing(4)
        texts.addWidget(self.scan_meta)
        texts.addStretch(1)
        texts.addLayout(row(self.assign_button, stretch_end=True))
        body = row(lcd_column, texts, spacing=22)
        body.setStretch(1, 1)
        self.scan_card.body.addLayout(body)
        return self.scan_card

    def _build_session_card(self) -> Card:
        self.session_card = Card(padding=20)
        self.session_chip = Chip("لا توجد جلسة", "neutral")
        self.session_title = label("", "sectionTitle", wrap=True)
        self.session_info = label("", "muted", wrap=True)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(self.session_title)
        titles.addWidget(self.session_info)
        heading = row(titles, None, self.session_chip)
        heading.setAlignment(self.session_chip, Qt.AlignmentFlag.AlignTop)
        self.session_card.body.addLayout(heading)

        self.present = Figure("حاضرون", size=38)
        self.absent = Figure("لم يسجلوا بعد", size=38)
        self.rate = Figure("نسبة الحضور", fmt=lambda v: ltr(f"{v:.0%}"), size=38)
        self.session_card.body.addLayout(row(
            self.present, rule(vertical=True), self.absent, rule(vertical=True), self.rate,
            stretch_end=True, spacing=24,
        ))
        self.tally = Tally()
        self.session_card.body.addWidget(self.tally)
        self.session_card.body.addSpacing(4)

        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("عنوان الجلسة (اختياري)، مثال: رياضيات - الأول أ")
        self.title_input.returnPressed.connect(self.start_session)
        self.start_button = button("بدء جلسة", "primary", self.start_session, icon="play")
        self.close_button = button("إغلاق الجلسة وتسجيل الغياب", "danger", self.close_session,
                                   icon="stop")
        actions = row(self.title_input, self.start_button, self.close_button, None)
        actions.setStretch(0, 10)
        self.session_card.body.addLayout(actions)
        return self.session_card

    def _build_demo_card(self, simulator) -> Card:
        demo = Card(padding=14)
        self.demo_cards = Combo()
        self.demo_cards.setMinimumWidth(240)
        tap = button("مرّر البطاقة", "soft", lambda: simulator.tap(self.demo_cards.currentData()),
                     icon="card")
        layout = row(Chip("تجربة", "warning", dot=False, compact=True), label("محاكاة بطاقة:"),
                     self.demo_cards, tap)
        layout.setStretch(2, 1)
        demo.body.addLayout(layout)
        return demo

    def _build_register(self) -> QVBoxLayout:
        self.recent_count = Chip("0", "success", dot=False, compact=True)
        self.recent = Table(["الطالب", "الصف", "الوقت", "الطريقة"],
                            empty_text="لم يسجل أحد حضوره بعد.\nتظهر هنا الأسماء لحظة تمرير البطاقة.",
                            people=(0,), empty_icon="card")
        self.recent.setMinimumHeight(300)
        column = QVBoxLayout()
        column.setSpacing(10)
        column.addLayout(row(label("سجل الحضور", "sectionTitle"), self.recent_count, stretch_end=True))
        column.addWidget(self.recent, 1)
        return column

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        wide = self.width() >= TWO_COLUMNS_FROM
        direction = QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom
        if self.columns.direction() != direction:
            self.columns.setDirection(direction)

    # -------------------------------------------------------------- the device
    def show_lcd_idle(self) -> None:
        status = self.device
        if status.state != "connected":
            self.lcd.set_lines("", "", dimmed=True)
        elif not status.reader_ok:
            self.lcd.set_lines("RFID reader", "not responding")
        else:
            self.lcd.set_lines(*self.controller.idle_text())

    def show_idle(self, ready: bool) -> None:
        self.scan_card.set_tone("")
        self.scan_caption.setText("آخر بطاقة")
        self.scan_name.setText("بانتظار البطاقة" if ready else "القارئ غير جاهز")
        self.scan_status.setText("قرّب البطاقة من القارئ." if ready else "راجع الرسالة أعلى الصفحة.")
        set_tone(self.scan_status, "neutral")
        self.scan_meta.clear()
        self.assign_button.hide()
        self.unknown_uid = ""

    def show_device(self, status: DeviceStatus) -> None:
        self.device = status
        ready = status.state == "connected" and status.reader_ok
        if status.state == "connected":
            if status.reader_ok:
                self.connection_hint.setText("")
            else:
                self.connection_hint.setText(reader_problem(status.chip))
                self.connection_hint.set_tone("danger")
        else:
            self.connection_hint.setText(status.problem)
            self.connection_hint.set_tone("warning")
        self.connection_hint.setVisible(bool(self.connection_hint.text()))
        if not self.lcd_timer.isActive():
            self.show_lcd_idle()
        if not self.unknown_uid and self.scan_card.property("tone") in (None, ""):
            self.show_idle(ready)

    def show_scan(self, result: ScanResult) -> None:
        tone, message = SCAN_VIEW[result.code]
        name = result.student.name if result.student else "بطاقة غير معروفة"
        if result.code is ScanCode.INVALID:
            name = "تعذرت القراءة"
        self.scan_card.set_tone(tone)
        self.scan_caption.setText(f"آخر بطاقة  {ltr(result.at[11:])}")
        self.scan_name.setText(name)
        self.scan_status.setText(message)
        set_tone(self.scan_status, tone)
        meta = f"رقم البطاقة {ltr(result.uid)}"
        if result.code is ScanCode.DUPLICATE and result.check_in_at:
            meta += f"، أول تسجيل {ltr(result.check_in_at[11:])}"
        self.scan_meta.setText(meta)
        self.unknown_uid = result.uid if result.code is ScanCode.UNKNOWN_CARD else ""
        self.assign_button.setVisible(bool(self.unknown_uid))
        self.lcd.set_lines(*lcd_reply(result))
        self.lcd_timer.start(LCD_RESULT_MS)

    # ------------------------------------------------------------------ data
    def refresh(self) -> None:
        self.subtitle.setText(QLocale().toString(QDate.currentDate(), "dddd، d MMMM yyyy"))
        data = self.store.dashboard()
        session = data["session"]
        is_open = session is not None and session.is_open
        entries = self.store.roster(session.id) if session else []
        self.present.title.setText(f"حاضرون من {session.total}" if session else "حاضرون")

        if session is None:
            for figure in (self.present, self.absent, self.rate):
                figure.value.show_value(None)
        else:
            self.present.value.show_value(session.present)
            self.absent.value.show_value(session.pending if is_open else session.absent)
            self.rate.value.show_value(session.rate)
        self.absent.title.setText("لم يسجلوا بعد" if is_open or session is None else "غائبون")
        order = {"present": 0, "absent": 1, "pending": 2}
        self.tally.set_marks([(e.status, e.name) for e in sorted(entries, key=lambda e: order[e.status])])
        self.tally.setVisible(session is not None)

        if is_open:
            stale = self.store.is_stale(session)
            self.session_title.setText(session.title)
            self.session_info.setText(
                f"بدأت {ltr(session.started_at[:16])}"
                + ("\nمفتوحة منذ وقت طويل ولن تقبل بطاقات. أغلقها ثم ابدأ جلسة جديدة." if stale else "")
            )
            self.session_chip.set("قديمة" if stale else "مفتوحة", "warning" if stale else "success",
                                  live=not stale)
        else:
            self.session_title.setText("لا توجد جلسة مفتوحة")
            text = "ابدأ جلسة ليتمكن الطلاب من تسجيل حضورهم."
            if session is not None:
                text = f"الأرقام لآخر جلسة: {session.title}.\n" + text
            self.session_info.setText(text)
            self.session_chip.set("مغلقة" if session else "لا توجد جلسة", "neutral", live=False)
        self.title_input.setVisible(not is_open)
        self.start_button.setVisible(not is_open)
        self.close_button.setVisible(is_open)

        present = sorted((e for e in entries if e.status == "present"),
                         key=lambda e: e.check_in_at, reverse=True)
        self.recent.fill(
            [(e.name, e.class_name, ltr(e.check_in_at[11:16]), "بطاقة" if e.source == "card" else "يدوي")
             for e in present],
            tones={(index, 3): "info" if e.source == "card" else "neutral"
                   for index, e in enumerate(present)},
        )
        self.recent_count.set(str(len(present)))
        if not self.lcd_timer.isActive():
            self.show_lcd_idle()

        if self.simulator is not None:
            self._fill_demo_cards()

    def _fill_demo_cards(self) -> None:
        from ..demo_data import UNKNOWN_DEMO_UID

        chosen = self.demo_cards.currentData()
        self.demo_cards.clear()
        for student in self.store.list_students():
            if student.card_uid:
                self.demo_cards.addItem(student.name, student.card_uid)
        self.demo_cards.addItem("بطاقة غير مسجلة", UNKNOWN_DEMO_UID)
        self.demo_cards.setCurrentIndex(max(self.demo_cards.findData(chosen), 0))

    # -------------------------------------------------------------- actions
    def start_session(self) -> None:
        try:
            self.store.start_session(self.title_input.text())
        except StoreError as error:
            show_message(self, "تعذر بدء الجلسة", str(error), error=True)
            return
        self.title_input.clear()
        self.controller.notify_changed()
        notify(self, "بدأت الجلسة. يمكن للطلاب تمرير بطاقاتهم الآن.")

    def close_session(self) -> None:
        session = self.store.open_session()
        if session is None:
            return
        if confirm(self, "إغلاق الجلسة",
                   f"سيُسجل {session.pending} من الطلاب غائبين. هل تريد إغلاق «{session.title}»؟",
                   "إغلاق الجلسة", danger=True):
            absent = self.controller.close_session(session.id)
            notify(self, f"أُغلقت الجلسة وسُجل {absent} غائباً.", "info")

    def assign_unknown(self) -> None:
        uid = self.unknown_uid
        dialog = AssignCardDialog(self, self.controller, uid)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if dialog.choice == "new":
            form = StudentDialog(self, self.controller, card_uid=uid, simulator=self.simulator)
            if form.exec() != QDialog.DialogCode.Accepted:
                return
        self.show_idle(True)
        self.scan_status.setText("رُبطت البطاقة. مرّرها مرة أخرى لتسجيل الحضور.")
        self.controller.notify_changed()
        notify(self, "رُبطت البطاقة بالطالب.")

"""The bring-up tool's window: the stages of bringup.py with buttons for the answers.

The stages run in a worker thread; questions travel to the window as signals and the
chosen answer comes back through a queue.
"""

from __future__ import annotations

import queue
import sys
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtGui import QTextOption
from PySide6.QtWidgets import QGridLayout, QPlainTextEdit, QVBoxLayout, QWidget

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from attendance.ui.icons import brand_icon  # noqa: E402
from attendance.ui.widgets import Card, Pill, button, label, row  # noqa: E402
from bringup import STAGES, Bringup, Cancelled  # noqa: E402

STATES = {
    "waiting": ("لم يبدأ", "neutral"),
    "running": ("جارٍ الآن", "info"),
    "passed": ("نجح", "success"),
    "failed": ("فشل", "danger"),
}


class WindowUi(QObject):
    stage_changed = Signal(int, str)
    said = Signal(str)
    instructed = Signal(str)
    asked = Signal(str, list)

    def __init__(self) -> None:
        super().__init__()
        self.answers: "queue.Queue[int]" = queue.Queue()
        self.stop_requested = False

    def stage(self, number: int, state: str) -> None:
        self.stage_changed.emit(number, state)

    def say(self, text: str) -> None:
        self.said.emit(text)

    def instruct(self, text: str) -> None:
        self.instructed.emit(text)
        self.said.emit(f">>> {text}")

    def cancelled(self) -> bool:
        return self.stop_requested

    def ask(self, key: str, question: str, options: list[str]) -> int:
        self.asked.emit(question, options)
        while True:
            try:
                return self.answers.get(timeout=0.1)
            except queue.Empty:
                if self.stop_requested:
                    raise Cancelled from None


class Worker(QThread):
    def __init__(self, ui: WindowUi, port: str | None):
        super().__init__()
        self.ui, self.port = ui, port

    def run(self) -> None:
        try:
            Bringup(self.ui, self.port).run()
        except Exception as error:          # a bug must not leave the window waiting
            self.ui.say(f"خطأ غير متوقع في أداة الفحص: {error}")


class BringupWindow(QWidget):
    def __init__(self, port: str | None = None):
        super().__init__()
        self.port = port
        self.worker: Worker | None = None
        self.ui: WindowUi | None = None
        self.close_when_done = False
        self.setObjectName("page")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setWindowTitle("فحص القطع بعد اللحام")
        self.setWindowIcon(brand_icon())
        self.setMinimumSize(760, 640)
        self.resize(900, 760)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)
        root.addWidget(label("فحص القطع بعد اللحام", "pageTitle"))
        root.addWidget(label(
            "قبل البدء: أغلق برنامج الحضور و Arduino IDE، واترك كابل USB موصولاً. "
            "لا تحرك أي سلك أثناء الفحص. يتوقف الفحص عند أول مشكلة ويشرح سببها.",
            "muted", wrap=True))

        grid = QGridLayout()
        grid.setSpacing(8)
        self.pills: dict[int, Pill] = {}
        for number in STAGES:
            pill = Pill()
            self.pills[number] = pill
            grid.addWidget(pill, (number - 1) // 3, (number - 1) % 3)
        root.addLayout(grid)

        step = Card("الخطوة الحالية")
        self.instruction = label("اضغط «ابدأ الفحص».", "heroStatus", wrap=True)
        step.body.addWidget(self.instruction)
        self.options = QVBoxLayout()
        self.options.setSpacing(8)
        step.body.addLayout(self.options)
        root.addWidget(step)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("تظهر هنا تفاصيل الفحص ثم التقرير.")
        # A plain-text document lays out each line by its first strong character, so lines
        # that start with "COM3" or "VersionReg" would flip to the left; force Arabic order.
        option = QTextOption(Qt.AlignmentFlag.AlignRight)
        option.setTextDirection(Qt.LayoutDirection.RightToLeft)
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.log.document().setDefaultTextOption(option)
        root.addWidget(self.log, 1)

        self.start_button = button("ابدأ الفحص", "primary", self.start)
        root.addLayout(row(self.start_button, None, button("إغلاق", "", self.close)))
        self.reset_pills()

    def reset_pills(self) -> None:
        for number in STAGES:
            self.set_stage(number, "waiting")

    def set_stage(self, number: int, state: str) -> None:
        text, tone = STATES[state]
        self.pills[number].set(f"{number}. {STAGES[number]}: {text}", tone)

    def start(self) -> None:
        self.reset_pills()
        self.log.clear()
        self.start_button.setEnabled(False)
        self.instruction.setText("جارٍ الفحص… اتبع التعليمات التي تظهر هنا.")
        self.ui = WindowUi()
        self.ui.stage_changed.connect(self.set_stage)
        self.ui.said.connect(self.log.appendPlainText)
        self.ui.instructed.connect(self.instruction.setText)
        self.ui.asked.connect(self.show_question)
        self.worker = Worker(self.ui, self.port)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def show_question(self, question: str, options: list[str]) -> None:
        self.instruction.setText(question)
        for index, text in enumerate(options):
            choice = button(f"{index + 1}.  {text}", "", lambda index=index: self.answer(index))
            choice.setMinimumHeight(40)
            self.options.addWidget(choice)
        self.options.itemAt(0).widget().setFocus()

    def answer(self, index: int) -> None:
        while self.options.count():
            self.options.takeAt(0).widget().deleteLater()
        self.instruction.setText("شكراً. أتابع الفحص…")
        self.ui.answers.put(index)

    def finished(self) -> None:
        self.start_button.setEnabled(True)
        self.start_button.setText("أعد الفحص")
        self.instruction.setText("انتهى الفحص. التقرير في أسفل النافذة.")
        if self.close_when_done:
            self.close()

    def closeEvent(self, event) -> None:
        if self.worker is not None and self.worker.isRunning():
            # Never leave the board half-way: let the tool put the attendance firmware back.
            self.ui.stop_requested = True
            self.close_when_done = True
            self.instruction.setText("أُوقف الفحص… أعيد برنامج الحضور إلى اللوحة، لا تفصل الكابل.")
            event.ignore()
            return
        super().closeEvent(event)


def run_window(port: str | None) -> int:
    from main import create_application

    app = create_application(sys.argv[:1])
    window = BringupWindow(port)
    window.show()
    return app.exec()

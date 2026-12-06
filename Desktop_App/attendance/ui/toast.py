"""Short messages that slide in from the top edge and leave on their own."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QTimer, QVariantAnimation
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QWidget

from .controls import BANNER_ICONS, Button, IconBadge

TOP_MARGIN = 16


class Toast(QFrame):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("toast")
        self.badge = IconBadge("check-circle", "success", 26, solid=True)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.action = Button("", "soft", compact=True)
        self.action.hide()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(10)
        layout.addWidget(self.badge)
        layout.addWidget(self.message, 1)
        layout.addWidget(self.action)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 60))
        self.setGraphicsEffect(shadow)
        self.setFixedWidth(420)
        self.hide()


class Toaster(QObject):
    """Owns the single toast of a window; a new message replaces the current one."""

    def __init__(self, window: QWidget):
        super().__init__(window)
        self.window = window
        self.toast = Toast(window)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.dismiss)
        self.slide = QVariantAnimation(self)
        self.slide.valueChanged.connect(self._place)
        self.slide.finished.connect(self._after_slide)
        self.leaving = False
        self._action: Callable[[], None] | None = None
        self.toast.action.clicked.connect(self._run_action)
        window.installEventFilter(self)

    def _run_action(self) -> None:
        if self._action:
            self._action()
        self.dismiss()

    def eventFilter(self, watched, event) -> bool:
        if watched is self.window and event.type() == QEvent.Type.Resize and self.toast.isVisible():
            self._place(self.toast.y())
        return False

    def show(self, text: str, tone: str = "success", action_text: str = "",
             action: Callable[[], None] | None = None, duration: int = 3600) -> None:
        toast = self.toast
        toast.badge.set(BANNER_ICONS[tone], tone)
        toast.message.setText(text)
        self._action = action
        toast.action.setVisible(bool(action_text))
        if action_text:
            toast.action.setText(action_text)
            toast.action.updateGeometry()
        toast.layout().activate()
        toast.setFixedHeight(max(48, toast.layout().totalHeightForWidth(toast.width())))
        toast.raise_()
        self.leaving = False
        start = toast.y() if toast.isVisible() else -toast.height() - 20
        toast.show()
        self.slide.stop()
        self.slide.setDuration(260)
        self.slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.slide.setStartValue(float(start))
        self.slide.setEndValue(float(TOP_MARGIN))
        self.slide.start()
        self.timer.start(duration if not action_text else max(duration, 7000))

    def dismiss(self) -> None:
        if not self.toast.isVisible() or self.leaving:
            return
        self.leaving = True
        self.slide.stop()
        self.slide.setEasingCurve(QEasingCurve.Type.InCubic)
        self.slide.setDuration(200)
        self.slide.setStartValue(float(self.toast.y()))
        self.slide.setEndValue(float(-self.toast.height() - 20))
        self.slide.start()

    def _after_slide(self) -> None:
        if self.leaving:
            self.toast.hide()
            self.leaving = False

    def _place(self, y) -> None:
        self.toast.move((self.window.width() - self.toast.width()) // 2, int(y))

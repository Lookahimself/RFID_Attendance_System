"""Window with the side navigation, the device status and the pages."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QGraphicsOpacityEffect, QHBoxLayout, QMainWindow, QScrollArea,
    QStackedWidget, QVBoxLayout, QWidget,
)

from .. import __version__
from ..controller import Controller
from ..device import DeviceStatus
from . import sound, theme
from .controls import Button, IconBadge, NavButton, draw_text, rtl
from .dashboard import DashboardPage
from .icons import brand_icon
from .reports import ReportsPage
from .sessions import SessionsPage
from .settings import SettingsPage
from .students import StudentsPage
from .toast import Toaster
from .widgets import label, show_message

PAGE_MAX_WIDTH = 1400
SIDEBAR_WIDTH = 232


class StatusRow(QWidget):
    """One line of the sidebar device panel: dot, caption, and the current value."""

    def __init__(self, caption: str):
        super().__init__()
        self.caption, self.value, self.tone = caption, "—", "neutral"
        self.setFixedHeight(28)

    def set(self, value: str, tone: str) -> None:
        self.value, self.tone = value, tone
        self.setToolTip(f"{self.caption}: {value}")
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        right_to_left = rtl(self)
        dot_x = rect.right() - 5 if right_to_left else rect.left() + 5
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.tone(self.tone).solid))
        painter.drawEllipse(QRectF(dot_x - 4, rect.center().y() - 4, 8, 8))
        font = QFont(self.font())
        font.setPointSizeF(9.5)
        painter.setFont(font)
        inner = rect.adjusted(0, 0, -18, 0) if right_to_left else rect.adjusted(18, 0, 0, 0)
        painter.setPen(QColor(theme.T.muted))
        draw_text(painter, inner, self.caption, "start", right_to_left)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(theme.T.text))
        draw_text(painter, inner, self.value, "end", right_to_left)


class MainWindow(QMainWindow):
    def __init__(self, controller: Controller, simulator=None):
        super().__init__()
        self.controller = controller
        self.simulator = simulator
        self.setWindowTitle("نظام الحضور الذكي — RFID" + ("  (وضع تجريبي)" if simulator else ""))
        self.setWindowIcon(brand_icon())
        self.setMinimumSize(1040, 680)
        self.resize(1360, 860)
        self.sound_on = controller.store.get_setting("sound") != "off"
        if controller.store.get_setting("theme") == "dark":
            theme.set_mode(QApplication.instance(), "dark")

        self.dashboard = DashboardPage(controller, simulator)
        self.students = StudentsPage(controller, simulator)
        self.sessions = SessionsPage(controller)
        self.reports = ReportsPage(controller)
        self.settings = SettingsPage(controller, self)
        self.pages = [self.dashboard, self.students, self.sessions, self.reports, self.settings]

        self.stack = QStackedWidget()
        for page in self.pages:
            page.setMaximumWidth(PAGE_MAX_WIDTH)
            holder = QWidget()
            holder.setObjectName("pageHolder")
            holder.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
            layout = QHBoxLayout(holder)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addStretch(1)
            layout.addWidget(page, 100)
            layout.addStretch(1)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(holder)
            self.stack.addWidget(scroll)

        self.navigation = QButtonGroup(self)
        self.nav_buttons: list[NavButton] = []
        sidebar = self._build_sidebar()

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(sidebar)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self.toaster = Toaster(central)

        controller.device_changed.connect(self.dashboard.show_device)
        controller.device_changed.connect(self.settings.show_device)
        controller.device_changed.connect(lambda _status: self.refresh_side_status())
        controller.scan_processed.connect(self.on_scan)
        controller.data_changed.connect(self.refresh_current)
        controller.data_changed.connect(self.refresh_side_status)
        controller.error_occurred.connect(
            lambda text: show_message(self, "خطأ", text, error=True)
        )
        self.nav_buttons[0].setChecked(True)
        self.settings.sync_appearance()
        self._fade: QPropertyAnimation | None = None
        self.show_page(0)
        self.dashboard.show_device(controller.device_status)
        self.refresh_side_status()

        # Notices a session turning stale and keeps the LCD text current.
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.periodic)
        self.timer.start(60_000)

    # ------------------------------------------------------------------ sidebar
    def _build_sidebar(self) -> QWidget:
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        sidebar.setFixedWidth(SIDEBAR_WIDTH)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(14, 22, 14, 14)
        side.setSpacing(0)

        brand_texts = QVBoxLayout()
        brand_texts.setSpacing(0)
        brand_texts.addWidget(label("الحضور الذكي", "brand"))
        brand_texts.addWidget(label("حضور الطلاب ببطاقات RFID", "brandSub"))
        brand = QHBoxLayout()
        brand.setContentsMargins(4, 0, 4, 0)
        brand.setSpacing(10)
        brand.addWidget(IconBadge("card", "primary", 38, solid=True))
        brand.addLayout(brand_texts)
        brand.addStretch(1)
        side.addLayout(brand)
        side.addSpacing(30)

        self.nav = QWidget()
        nav_layout = QVBoxLayout(self.nav)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(2)
        self.indicator = QWidget(self.nav)
        self.indicator.setObjectName("navIndicator")
        self.indicator.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.indicator.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        entries = [("home", "لوحة التحكم"), ("users", "الطلاب"), ("calendar", "الجلسات"),
                   ("report", "التقارير"), ("settings", "الإعدادات")]
        for index, (name, text) in enumerate(entries):
            shortcut = f"Ctrl+{index + 1}"
            item = NavButton(text, name)
            item.setToolTip(f"{text}  ({shortcut})")
            self.navigation.addButton(item, index)
            self.nav_buttons.append(item)
            nav_layout.addWidget(item)
            QShortcut(QKeySequence(shortcut), self, lambda index=index: self.show_page(index))
        self.indicator.lower()
        self.navigation.idClicked.connect(self.show_page)
        side.addWidget(self.nav)
        side.addStretch(1)

        if self.simulator is not None:
            side.addWidget(label("وضع تجريبي: بيانات وهمية منفصلة عن بياناتك الحقيقية.",
                                 "demoBadge", wrap=True))
            side.addSpacing(14)

        panel = QWidget()
        panel.setObjectName("sideStatus")
        panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(4, 14, 4, 6)
        panel_layout.setSpacing(0)
        panel_layout.addWidget(label("الجهاز", "sideLabel"))
        panel_layout.addSpacing(6)
        self.arduino_row = StatusRow("Arduino")
        self.reader_row = StatusRow("قارئ البطاقات")
        self.session_row = StatusRow("الجلسة")
        for status_row in (self.arduino_row, self.reader_row, self.session_row):
            panel_layout.addWidget(status_row)
        side.addWidget(panel)
        side.addSpacing(8)

        self.theme_button = Button("", "ghost", "moon", compact=True)
        self.theme_button.setToolTip("تبديل المظهر: فاتح / داكن")
        self.theme_button.clicked.connect(self.toggle_theme)
        self.sound_button = Button("", "ghost", "volume", compact=True)
        self.sound_button.setToolTip("صوت التنبيه عند قراءة البطاقة")
        self.sound_button.clicked.connect(self.toggle_sound)
        tools = QHBoxLayout()
        tools.setSpacing(4)
        tools.addWidget(self.theme_button)
        tools.addWidget(self.sound_button)
        tools.addStretch(1)
        tools.addWidget(label(f"الإصدار {__version__}", "sideVersion"))
        side.addLayout(tools)
        self._sync_tool_icons()
        return sidebar

    def _move_indicator(self, index: int, animate: bool) -> None:
        target = self.nav_buttons[index].geometry()
        if animate and self.isVisible():
            animation = QPropertyAnimation(self.indicator, b"geometry", self)
            animation.setDuration(260)
            animation.setEasingCurve(QEasingCurve.Type.OutCubic)
            animation.setEndValue(target)
            animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        else:
            self.indicator.setGeometry(target)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, lambda: self._move_indicator(self.stack.currentIndex(), animate=False))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._move_indicator(self.stack.currentIndex(), animate=False)

    def refresh_side_status(self) -> None:
        status: DeviceStatus = self.controller.device_status
        if status.state == "connected":
            self.arduino_row.set(f"متصل {status.port}".strip(), "success")
            self.reader_row.set("يعمل" if status.reader_ok else "لا يستجيب",
                                "success" if status.reader_ok else "danger")
        elif status.state == "connecting":
            self.arduino_row.set("جارٍ الاتصال", "warning")
            self.reader_row.set("—", "neutral")
        else:
            self.arduino_row.set("غير متصل", "danger")
            self.reader_row.set("—", "neutral")
        session = self.controller.store.open_session()
        if session is None:
            self.session_row.set("لا توجد", "neutral")
        else:
            self.session_row.set(f"{session.present} من {session.total}", "success")

    # -------------------------------------------------------------------- theme
    def _sync_tool_icons(self) -> None:
        self.theme_button.set_icon_name("sun" if theme.T.name == "dark" else "moon")
        self.sound_button.set_icon_name("volume" if self.sound_on else "volume-off")

    def set_theme(self, mode: str) -> None:
        theme.set_mode(QApplication.instance(), mode)
        self.controller.store.set_setting("theme", mode)
        self._sync_tool_icons()
        self.settings.sync_appearance()

    def toggle_theme(self) -> None:
        self.set_theme("light" if theme.T.name == "dark" else "dark")

    def set_sound(self, enabled: bool) -> None:
        self.sound_on = enabled
        self.controller.store.set_setting("sound", "on" if enabled else "off")
        self._sync_tool_icons()
        self.settings.sync_appearance()

    def toggle_sound(self) -> None:
        self.set_sound(not self.sound_on)

    # -------------------------------------------------------------------- pages
    def show_page(self, index: int) -> None:
        changed = index != self.stack.currentIndex()
        self.nav_buttons[index].setChecked(True)
        self._move_indicator(index, animate=changed)
        self.stack.setCurrentIndex(index)
        self.pages[index].refresh()
        if changed and self.isVisible():
            self._fade_in(self.stack.currentWidget())

    def _fade_in(self, widget: QWidget) -> None:
        if self._fade is not None:
            self._fade.stop()
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        self._fade = QPropertyAnimation(effect, b"opacity", self)
        self._fade.setDuration(160)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.finished.connect(lambda: widget.setGraphicsEffect(None))
        self._fade.start()

    def refresh_current(self) -> None:
        self.pages[self.stack.currentIndex()].refresh()

    def on_scan(self, result) -> None:
        self.dashboard.show_scan(result)
        if self.sound_on:
            sound.play(result.code)
        QApplication.alert(self)

    def periodic(self) -> None:
        self.controller.send_idle_text()
        self.refresh_side_status()
        if self.stack.currentIndex() == 0:
            self.dashboard.refresh()

    def closeEvent(self, event) -> None:
        self.controller.stop()
        super().closeEvent(event)

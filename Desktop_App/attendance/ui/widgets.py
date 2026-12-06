"""Building blocks shared by the pages: panels, headers, dialogs and small helpers."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QUrl, QVariantAnimation, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from .controls import Banner, Button, Chip, Counter, IconBadge, Pill, set_tone
from .table import Table

__all__ = [
    "Banner", "Card", "Chip", "Figure", "Page", "Pill", "Table", "BaseDialog", "button", "confirm",
    "field", "label", "ltr", "notify", "open_path", "row", "rule", "show_message", "STATUS_TEXT",
    "STATUS_TONE",
]

STATUS_TEXT = {"present": "حاضر", "absent": "غائب", "pending": "لم يسجل بعد"}
STATUS_TONE = {"present": "success", "absent": "danger", "pending": "warning"}


def ltr(text: str) -> str:
    """Isolate dates, times and codes so right-to-left layout does not reorder them."""
    return f"⁦{text}⁩" if text else ""


def label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)   # names are never treated as HTML
    if name:
        widget.setObjectName(name)
    widget.setWordWrap(wrap)
    return widget


def button(text: str, kind: str = "secondary", on_click: Callable[[], None] | None = None,
           icon: str = "", compact: bool = False) -> Button:
    widget = Button(text, kind or "secondary", icon, compact)
    if on_click:
        widget.clicked.connect(lambda _checked=False: on_click())
    return widget


def row(*items, stretch_end: bool = False, spacing: int = 10) -> QHBoxLayout:
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    for item in items:
        if item is None:
            layout.addStretch(1)
        elif isinstance(item, QWidget):
            layout.addWidget(item)
        else:
            layout.addLayout(item)
    if stretch_end:
        layout.addStretch(1)
    return layout


def rule(vertical: bool = False) -> QFrame:
    """A hairline that separates groups inside one panel."""
    line = QFrame()
    line.setObjectName("rule")
    line.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    if vertical:
        line.setFixedWidth(1)
    else:
        line.setFixedHeight(1)
    return line


def field(caption: str, widget: QWidget, hint: str = "") -> QVBoxLayout:
    """A form entry: caption above the input, optional small hint below."""
    layout = QVBoxLayout()
    layout.setSpacing(6)
    layout.addWidget(label(caption, "fieldLabel"))
    layout.addWidget(widget)
    if hint:
        layout.addWidget(label(hint, "faint", wrap=True))
    return layout


class Card(QFrame):
    def __init__(self, title: str = "", padding: int = 20):
        super().__init__()
        self.setObjectName("card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(padding, padding - 2, padding, padding - 2)
        self.body.setSpacing(12)
        if title:
            self.body.addWidget(label(title, "cardTitle"))

    def set_tone(self, tone: str) -> None:
        set_tone(self, tone)


class Figure(QWidget):
    """A count with its caption underneath; several sit side by side in one panel."""

    def __init__(self, title: str, fmt: Callable[[float], str] | None = None, size: int = 34):
        super().__init__()
        self.value = Counter(size, fmt) if fmt else Counter(size)
        self.title = label(title, "figureLabel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.value)
        layout.addWidget(self.title)


class Page(QWidget):
    def __init__(self, title: str, subtitle: str = ""):
        super().__init__()
        self.setObjectName("page")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(32, 26, 32, 28)
        self.root.setSpacing(16)
        self.header = QHBoxLayout()
        self.header.setSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        titles.addWidget(label(title, "pageTitle"))
        self.subtitle = label(subtitle, "muted")
        titles.addWidget(self.subtitle)
        self.header.addLayout(titles)
        self.header.addStretch(1)
        self.root.addLayout(self.header)
        self.root.addSpacing(2)

    def refresh(self) -> None:
        raise NotImplementedError


class BaseDialog(QDialog):
    """Header with an icon, a content area and a footer row; fades in when shown."""

    def __init__(self, parent, title: str, subtitle: str = "", icon_name: str = "info",
                 tone: str = "primary", width: int = 460, badge: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.setMinimumWidth(width)
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(26, 24, 26, 20)
        self.root.setSpacing(18)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(label(title, "sectionTitle", wrap=True))
        if subtitle:
            titles.addWidget(label(subtitle, "muted", wrap=True))
        header = row(badge or IconBadge(icon_name, tone, 44), titles, spacing=14)
        header.setStretch(1, 1)
        self.root.addLayout(header)
        self.content = QVBoxLayout()
        self.content.setSpacing(14)
        self.root.addLayout(self.content)
        self.footer = QHBoxLayout()
        self.footer.setSpacing(10)
        self.root.addLayout(self.footer)
        self._fade = QVariantAnimation(self, duration=160, startValue=0.0, endValue=1.0)
        self._fade.valueChanged.connect(lambda value: self.setWindowOpacity(float(value)))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.setWindowOpacity(0.0)
        self._fade.start()


def confirm(parent, title: str, text: str, yes: str = "نعم", danger: bool = False) -> bool:
    dialog = BaseDialog(parent, title, "", "alert", "danger" if danger else "warning", 440)
    dialog.content.addWidget(label(text, "muted", wrap=True))
    accept = button(yes, "danger" if danger else "primary", dialog.accept)
    cancel = button("إلغاء", "secondary", dialog.reject)
    dialog.footer.addStretch(1)
    dialog.footer.addWidget(cancel)
    dialog.footer.addWidget(accept)
    cancel.setFocus()
    return dialog.exec() == QDialog.DialogCode.Accepted


def show_message(parent, title: str, text: str, error: bool = False) -> None:
    dialog = BaseDialog(parent, title, "", "x-circle" if error else "check-circle",
                        "danger" if error else "success", 440)
    dialog.content.addWidget(label(text, "muted", wrap=True))
    ok = button("حسناً", "primary", dialog.accept)
    dialog.footer.addStretch(1)
    dialog.footer.addWidget(ok)
    ok.setFocus()
    dialog.exec()


def notify(widget: QWidget, text: str, tone: str = "success", action_text: str = "",
           action: Callable[[], None] | None = None) -> None:
    """Show a toast on the window that holds ``widget``."""
    toaster = getattr(widget.window(), "toaster", None)
    if toaster is not None:
        toaster.show(text, tone, action_text, action)


def open_path(path) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

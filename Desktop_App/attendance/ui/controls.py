"""Custom-painted controls: buttons, chips, initials, the attendance tally, switches.

They are drawn by hand so hover and selection can ease instead of jumping, and so every
colour follows the active theme the moment the mode changes.
"""

from __future__ import annotations

import zlib
from typing import Callable

from PySide6.QtCore import (
    QElapsedTimer, QEasingCurve, QObject, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal,
)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeyEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton, QComboBox, QDateEdit, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QSizePolicy, QToolTip, QWidget,
)

from . import icons, theme

CURVE = QEasingCurve.Type.OutCubic
RADIUS = 8


def set_tone(widget: QWidget, tone: str) -> None:
    """Change the ``tone`` property that the style sheet keys on, and restyle."""
    if widget.property("tone") == tone:
        return
    widget.setProperty("tone", tone)
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def rtl(widget: QWidget) -> bool:
    return widget.layoutDirection() == Qt.LayoutDirection.RightToLeft


def weighted(font: QFont, weight: QFont.Weight, delta: float = 0.0) -> QFont:
    result = QFont(font)
    result.setWeight(weight)
    if delta:
        result.setPointSizeF(result.pointSizeF() + delta)
    return result


def draw_text(painter: QPainter, rect: QRectF, text: str, side: str, right_to_left: bool) -> None:
    """Draw one line at the start, end or centre of ``rect`` in reading direction.

    QPainter resolves Left/Right/Leading differently depending on the text's own direction,
    so the position is computed here and the text is drawn into a rectangle that just fits.
    """
    text = painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(rect.width()))
    width = painter.fontMetrics().horizontalAdvance(text) + 2
    if side == "center":
        x = rect.center().x() - width / 2
    elif (side == "start") == right_to_left:
        x = rect.right() - width
    else:
        x = rect.left()
    painter.drawText(QRectF(x, rect.top(), width, rect.height()),
                     Qt.AlignmentFlag.AlignCenter, text)


def keyboard_reason(event) -> bool:
    return event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
                              Qt.FocusReason.ShortcutFocusReason)


def paint_focus_ring(painter: QPainter, rect: QRectF, radius: float) -> None:
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(theme.T.primary), 2))
    painter.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), radius + 1, radius + 1)


class Tween(QObject):
    """A value that eases towards a target; the owner repaints on every step."""

    def __init__(self, owner: QWidget, duration: int = 160, value: float = 0.0,
                 curve: QEasingCurve.Type = CURVE, on_step: Callable[[float], None] | None = None):
        super().__init__(owner)
        self.value = float(value)
        self._owner, self._on_step = owner, on_step
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(duration)
        self._animation.setEasingCurve(curve)
        self._animation.valueChanged.connect(self._step)

    def _step(self, value) -> None:
        self.value = float(value)
        if self._on_step:
            self._on_step(self.value)
        self._owner.update()

    def to(self, target: float, animate: bool = True) -> None:
        self._animation.stop()
        if not animate or not self._owner.isVisible():
            self._step(target)
            return
        self._animation.setStartValue(self.value)
        self._animation.setEndValue(float(target))
        self._animation.start()

    def stop(self) -> None:
        self._animation.stop()


class Pulse(QObject):
    """A looping 0..1 phase for the one ambient motion: a live status dot."""

    def __init__(self, owner: QWidget, period_ms: int):
        super().__init__(owner)
        self.value = 0.0
        self._owner, self._period = owner, period_ms
        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)

    def start(self) -> None:
        if not self._timer.isActive():
            self._clock.start()
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self.value = 0.0

    def _tick(self) -> None:
        self.value = (self._clock.elapsed() % self._period) / self._period
        self._owner.update()


# --------------------------------------------------------------------------- buttons
class Button(QPushButton):
    """Kinds: primary, secondary, soft, ghost and danger."""

    def __init__(self, text: str = "", kind: str = "secondary", icon_name: str = "",
                 compact: bool = False):
        super().__init__(text)
        self.kind, self.icon_name, self.compact = kind, icon_name, compact
        self._keyboard_focus = False
        self._hover = Tween(self, 120)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoDefault(False)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFont(weighted(self.font(), QFont.Weight.DemiBold))
        self.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)

    def set_icon_name(self, name: str) -> None:
        self.icon_name = name
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:
        metrics = QFontMetrics(self.font())
        width = metrics.horizontalAdvance(self.text()) + (26 if self.compact else 34)
        if self.icon_name:
            width += 24 if self.text() else -6
        return QSize(max(width, 36), 34 if self.compact else 40)

    minimumSizeHint = sizeHint

    def enterEvent(self, event) -> None:
        self._hover.to(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover.to(0.0)
        super().leaveEvent(event)

    def focusInEvent(self, event) -> None:
        self._keyboard_focus = keyboard_reason(event)
        super().focusInEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def _look(self) -> tuple[QColor, QColor | None, QColor]:
        t, h = theme.T, self._hover.value
        if self.kind == "primary":
            return theme.mix(t.primary, t.primary_hover, h), None, QColor(t.on_primary)
        if self.kind == "soft":
            return theme.mix(t.primary_soft, t.border, 0.5 * h), None, QColor(t.primary_ink)
        if self.kind == "ghost":
            return theme.color(t.surface_alt, h), None, theme.mix(t.muted, t.text, h)
        if self.kind == "danger":
            tone = theme.tone("danger")
            return (theme.color(tone.soft, h), theme.mix(t.border_strong, tone.solid, 0.6 + 0.4 * h),
                    QColor(tone.ink))
        return (theme.mix(t.surface, t.surface_alt, h), theme.mix(t.border_strong, t.faint, h),
                QColor(t.text))

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(1.0 if self.isEnabled() else 0.4)
        fill, border, foreground = self._look()
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(border, 1) if border else Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, RADIUS, RADIUS)
        if self.isDown():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme.color("#000000", 0.10))
            painter.drawRoundedRect(rect, RADIUS, RADIUS)
        if self._keyboard_focus and self.hasFocus():
            paint_focus_ring(painter, rect, RADIUS)

        painter.setFont(self.font())
        metrics = painter.fontMetrics()
        icon_size, gap = 17, 8
        text = self.text()
        icon_width = icon_size if self.icon_name else 0
        room = rect.width() - 20 - (icon_width + gap if icon_width and text else 0)
        text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(room)) if text else ""
        text_width = metrics.horizontalAdvance(text)
        total = text_width + (gap if text and icon_width else 0) + icon_width
        start = rect.center().x() - total / 2
        top = rect.center().y() - icon_size / 2
        if rtl(self):
            icon_x, text_x = start + total - icon_width, start
        else:
            icon_x, text_x = start, start + icon_width + (gap if icon_width else 0)
        if self.icon_name:
            icons.draw(painter, self.icon_name, foreground.name(),
                       QRectF(icon_x, top, icon_size, icon_size), 2.0)
        if text:
            painter.setPen(foreground)
            painter.drawText(QRectF(text_x, rect.top(), text_width + 2, rect.height()),
                             Qt.AlignmentFlag.AlignCenter, text)


class NavButton(QAbstractButton):
    """Sidebar entry; the sliding highlight behind it is owned by the window."""

    def __init__(self, text: str, icon_name: str):
        super().__init__()
        self.setText(text)
        self.icon_name = icon_name
        self.setCheckable(True)
        self._hover = Tween(self, 120)
        self._keyboard_focus = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFixedHeight(42)

    def focusInEvent(self, event) -> None:
        self._keyboard_focus = keyboard_reason(event)
        super().focusInEvent(event)

    def enterEvent(self, event) -> None:
        self._hover.to(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover.to(0.0)
        super().leaveEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = theme.T
        rect = QRectF(self.rect())
        if not self.isChecked() and self._hover.value:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(theme.color(t.surface_alt, self._hover.value))
            painter.drawRoundedRect(rect, RADIUS, RADIUS)
        if self.hasFocus() and self._keyboard_focus:
            paint_focus_ring(painter, rect.adjusted(1, 1, -1, -1), RADIUS)
        checked = self.isChecked()
        foreground = QColor(t.primary_ink) if checked else theme.mix(t.muted, t.text, self._hover.value)
        font = weighted(self.font(), QFont.Weight.Bold if checked else QFont.Weight.DemiBold)
        right_to_left = rtl(self)
        edge = 14
        icon_rect = QRectF(rect.right() - edge - 20, rect.center().y() - 10, 20, 20)
        text_rect = QRectF(rect.left() + edge, rect.top(), rect.width() - 2 * edge - 32, rect.height())
        if not right_to_left:
            icon_rect.moveLeft(rect.left() + edge)
            text_rect.moveLeft(rect.left() + edge + 32)
        icons.draw(painter, self.icon_name, foreground.name(), icon_rect, 2.0 if checked else 1.8)
        painter.setFont(font)
        painter.setPen(foreground)
        draw_text(painter, text_rect, self.text(), "start", right_to_left)


# ----------------------------------------------------------------------------- chips
class Chip(QWidget):
    """A small status label: tinted background, a dot that can pulse, short text."""

    def __init__(self, text: str = "", tone: str = "neutral", live: bool = False,
                 dot: bool = True, compact: bool = False):
        super().__init__()
        self._text, self._tone, self._live, self._dot, self._compact = text, tone, live, dot, compact
        self._pulse = Pulse(self, 1800)
        self.setFixedHeight(24 if compact else 28)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._update_pulse()

    def text(self) -> str:
        return self._text

    def set(self, text: str, tone: str | None = None, live: bool | None = None) -> None:
        self._text = text
        self._tone = tone or self._tone
        self._live = self._live if live is None else live
        self.updateGeometry()
        self._update_pulse()
        self.update()

    def _update_pulse(self) -> None:
        if self._live and self.isVisible():
            self._pulse.start()
        else:
            self._pulse.stop()

    def showEvent(self, event) -> None:
        self._update_pulse()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self._pulse.stop()
        super().hideEvent(event)

    def _font(self) -> QFont:
        return weighted(self.font(), QFont.Weight.DemiBold, -0.5 if self._compact else 0)

    def sizeHint(self) -> QSize:
        width = QFontMetrics(self._font()).horizontalAdvance(self._text) + (20 if self._compact else 24)
        if self._dot:
            width += 14
        return QSize(width, self.height())

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        tone = theme.tone(self._tone)
        rect = QRectF(self.rect())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tone.soft))
        painter.drawRoundedRect(rect, 6, 6)
        pad = 10 if self._compact else 12
        text_rect = rect.adjusted(pad, 0, -pad, 0)
        if self._dot:
            cx = rect.right() - pad - 3 if rtl(self) else rect.left() + pad + 3
            center = QPointF(cx, rect.center().y())
            if self._live and self._pulse.value:
                painter.setBrush(theme.color(tone.solid, 0.4 * (1 - self._pulse.value)))
                radius = 3.5 + 6 * self._pulse.value
                painter.drawEllipse(center, radius, radius)
            painter.setBrush(QColor(tone.solid))
            painter.drawEllipse(center, 3.5, 3.5)
            if rtl(self):
                text_rect.setRight(text_rect.right() - 14)
            else:
                text_rect.setLeft(text_rect.left() + 14)
        painter.setFont(self._font())
        painter.setPen(QColor(tone.ink))
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, self._text)


class Pill(Chip):
    """Kept under its old name for the bring-up window."""


# --------------------------------------------------------------------------- initials
# Muted hues so a long register reads as names first, colour second.
INITIAL_HUES = ["#0D6B52", "#3B73A6", "#8A5A12", "#7A4A86", "#9C3B2E", "#4F6B2A", "#2F6F7A", "#6B5B4A"]


def initials(name: str) -> str:
    name = name.rsplit(":", 1)[-1].strip()
    words = [word for word in name.split() if word]
    if not words:
        return "؟"
    letters = words[0][0] if len(words) == 1 else words[0][0] + words[1][0]
    return letters.upper()


def draw_avatar(painter: QPainter, rect: QRectF, name: str, tone: str | None = None) -> None:
    if tone:
        hue = theme.tone(tone).solid
        fill, ink = QColor(hue), QColor("#FFFFFF")
    else:
        hue = INITIAL_HUES[zlib.crc32(name.encode()) % len(INITIAL_HUES)]
        fill = theme.mix(theme.T.surface, hue, 0.16 if theme.T.name == "light" else 0.30)
        ink = theme.mix(hue, theme.T.text, 0.15 if theme.T.name == "light" else 0.55)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(fill)
    painter.drawEllipse(rect)
    font = QFont(painter.font())
    font.setPixelSize(max(9, int(rect.height() * 0.4)))
    font.setWeight(QFont.Weight.Bold)
    painter.setFont(font)
    painter.setPen(ink)
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, initials(name))


class Avatar(QWidget):
    def __init__(self, name: str = "", size: int = 44):
        super().__init__()
        self._name = name
        self.setFixedSize(size, size)

    def set_name(self, name: str) -> None:
        self._name = name
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw_avatar(painter, QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self._name)


class IconBadge(QWidget):
    """A rounded square holding one icon, tinted by tone; ``solid`` fills it with the tone."""

    def __init__(self, icon_name: str, tone: str = "primary", size: int = 40, solid: bool = False):
        super().__init__()
        self.icon_name, self._tone, self._solid = icon_name, tone, solid
        self.setFixedSize(size, size)

    def set(self, icon_name: str, tone: str | None = None) -> None:
        self.icon_name = icon_name
        self._tone = tone or self._tone
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        tone = theme.tone(self._tone)
        fill, ink = (QColor(tone.solid), theme.T.on_primary) if self._solid else (QColor(tone.soft), tone.ink)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        radius = rect.height() * 0.24
        painter.drawRoundedRect(rect, radius, radius)
        side = rect.height() * 0.52
        icons.draw(painter, self.icon_name, ink,
                   QRectF(rect.center().x() - side / 2, rect.center().y() - side / 2, side, side), 2.0)


# ----------------------------------------------------------------------------- progress
def paint_bar(painter: QPainter, rect: QRectF, fraction: float, tone: str | None, right_to_left: bool) -> None:
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(theme.T.border))
    radius = rect.height() / 2
    painter.drawRoundedRect(rect, radius, radius)
    width = rect.width() * fraction
    if width < 1:
        return
    fill = QRectF(rect.right() - width if right_to_left else rect.left(), rect.top(),
                  max(width, rect.height()), rect.height())
    painter.setBrush(QColor(theme.tone(tone).solid if tone else theme.T.primary))
    painter.drawRoundedRect(fill, radius, radius)


class Tally(QWidget):
    """One mark per student of the session, like ticks in a paper register.

    Filled pine = present, filled brick = absent, an empty outline = not yet. Hovering a
    mark names the student.
    """

    CELL, GAP = 16, 5

    def __init__(self):
        super().__init__()
        self._marks: list[tuple[str, str]] = []     # (status, name)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(self.CELL)

    def set_marks(self, marks: list[tuple[str, str]]) -> None:
        self._marks = marks
        self._fit_height()
        self.update()

    def _per_row(self) -> int:
        return max(1, (self.width() + self.GAP) // (self.CELL + self.GAP))

    def _fit_height(self) -> None:
        rows = max(1, -(-len(self._marks) // self._per_row()))
        self.setFixedHeight(rows * self.CELL + (rows - 1) * self.GAP)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_height()

    def _cell(self, index: int) -> QRectF:
        per_row = self._per_row()
        row, col = divmod(index, per_row)
        step = self.CELL + self.GAP
        x = self.width() - (col + 1) * step + self.GAP if rtl(self) else col * step
        return QRectF(x, row * step, self.CELL, self.CELL)

    def mouseMoveEvent(self, event) -> None:
        for index, (_, name) in enumerate(self._marks):
            if self._cell(index).contains(event.position()):
                QToolTip.showText(event.globalPosition().toPoint(), name, self)
                return
        QToolTip.hideText()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = theme.T
        colours = {"present": theme.tone("success").solid, "absent": theme.tone("danger").solid}
        for index, (status, _) in enumerate(self._marks):
            cell = self._cell(index).adjusted(0.5, 0.5, -0.5, -0.5)
            if status in colours:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(colours[status]))
            else:
                painter.setPen(QPen(QColor(t.border_strong), 1.2))
                painter.setBrush(QColor(t.surface_alt))
            painter.drawRoundedRect(cell, 3, 3)


class Counter(QLabel):
    """A figure set in Bahnschrift that counts to its new value instead of jumping."""

    def __init__(self, pixel_size: int = 34, fmt: Callable[[float], str] = lambda v: str(round(v))):
        super().__init__("—")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setFont(theme.figure_font(pixel_size))
        self._fmt = fmt
        self._target: float | None = None
        self._tween = Tween(self, 500, on_step=lambda v: self.setText(self._fmt(v)))

    def show_value(self, number: float | None) -> None:
        if number is None:
            self._target = None
            self._tween.stop()
            self.setText("—")
            return
        if number == self._target:
            return
        if self._target is None:
            self._tween.value = 0.0
        self._target = number
        self._tween.to(number)


# ---------------------------------------------------------------------------- selectors
class Segmented(QWidget):
    """Equal-width choices with a raised tile that slides to the selected one."""

    changed = Signal(object)

    def __init__(self, options: list[tuple[str, object]], value: object = None):
        super().__init__()
        self._labels = [label for label, _ in options]
        self._values = [value for _, value in options]
        self._index = self._values.index(value) if value in self._values else 0
        self._slide = Tween(self, 220, value=self._index)
        self._keyboard_focus = False
        self.setFixedHeight(40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def value(self) -> object:
        return self._values[self._index]

    def set_label(self, value: object, text: str) -> None:
        self._labels[self._values.index(value)] = text
        self.updateGeometry()
        self.update()

    def set_value(self, value: object, emit: bool = False) -> None:
        index = self._values.index(value)
        if index == self._index:
            return
        self._index = index
        self._slide.to(index)
        if emit:
            self.changed.emit(value)

    def _font(self) -> QFont:
        return weighted(self.font(), QFont.Weight.DemiBold)

    def _segment_width(self) -> int:
        metrics = QFontMetrics(self._font())
        return max(metrics.horizontalAdvance(text) for text in self._labels) + 32

    def sizeHint(self) -> QSize:
        return QSize(self._segment_width() * len(self._labels) + 8, 40)

    def _slot(self, position: float) -> float:
        width = (self.width() - 8) / len(self._labels)
        index = (len(self._labels) - 1 - position) if rtl(self) else position
        return 4 + index * width

    def mousePressEvent(self, event) -> None:
        width = (self.width() - 8) / len(self._labels)
        slot = int((event.position().x() - 4) // width)
        slot = max(0, min(len(self._labels) - 1, slot))
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self.set_value(self._values[len(self._labels) - 1 - slot if rtl(self) else slot], emit=True)

    def focusInEvent(self, event) -> None:
        self._keyboard_focus = keyboard_reason(event)
        super().focusInEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        if step is None:
            super().keyPressEvent(event)
            return
        if rtl(self):
            step = -step
        target = max(0, min(len(self._labels) - 1, self._index + step))
        self.set_value(self._values[target], emit=True)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = theme.T
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(t.border if t.name == "light" else t.surface_alt))
        painter.drawRoundedRect(rect, RADIUS + 2, RADIUS + 2)
        if self._keyboard_focus and self.hasFocus():
            paint_focus_ring(painter, rect, RADIUS + 2)
        width = (self.width() - 8) / len(self._labels)
        tile = QRectF(self._slot(self._slide.value), 4, width, self.height() - 8)
        painter.setPen(QPen(QColor(t.border_strong), 1) if t.name == "light" else Qt.PenStyle.NoPen)
        painter.setBrush(QColor(t.surface if t.name == "light" else t.border_strong))
        painter.drawRoundedRect(tile, RADIUS - 1, RADIUS - 1)
        font = self._font()
        for index, text in enumerate(self._labels):
            cell = QRectF(self._slot(index), 4, width, self.height() - 8)
            nearness = max(0.0, 1 - abs(self._slide.value - index))
            painter.setFont(font)
            painter.setPen(theme.mix(t.muted, t.text, nearness))
            painter.drawText(cell, Qt.AlignmentFlag.AlignCenter, text)


class Switch(QAbstractButton):
    def __init__(self, checked: bool = False):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self._slide = Tween(self, 180, value=1.0 if checked else 0.0)
        self.setFixedSize(48, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggled.connect(lambda on: self._slide.to(1.0 if on else 0.0))

    def set_silently(self, on: bool) -> None:
        """Change the state without telling anyone who listens to ``toggled``."""
        self.blockSignals(True)
        self.setChecked(on)
        self.blockSignals(False)
        self._slide.to(1.0 if on else 0.0)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        t, progress = theme.T, self._slide.value
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.mix(t.border_strong, t.primary, progress))
        painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        knob = rect.height() - 6
        travel = rect.width() - knob - 6
        offset = travel * (1 - progress if rtl(self) else progress)
        painter.setBrush(QColor("white"))
        painter.drawEllipse(QRectF(rect.left() + 3 + offset, rect.top() + 3, knob, knob))
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(t.primary), 2))
            painter.drawRoundedRect(rect.adjusted(-1, -1, 1, 1), rect.height() / 2, rect.height() / 2)


# -------------------------------------------------------------------------- text inputs
def _paint_chevron(widget: QWidget) -> None:
    painter = QPainter(widget)
    x = 10 if rtl(widget) else widget.width() - 28
    colour = theme.T.faint if not widget.isEnabled() else theme.T.muted
    icons.draw(painter, "chevron", colour, QRectF(x, widget.height() / 2 - 9, 18, 18), 2.0)


class Combo(QComboBox):
    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        _paint_chevron(self)


class DateField(QDateEdit):
    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        _paint_chevron(self)


class SearchField(QLineEdit):
    """Line edit with a magnifier on its leading side."""

    def __init__(self, placeholder: str = ""):
        super().__init__()
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.setMinimumHeight(40)
        margin = 32
        if rtl(self):
            self.setTextMargins(0, 0, margin, 0)
        else:
            self.setTextMargins(margin, 0, 0, 0)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        x = self.width() - 32 if rtl(self) else 12
        icons.draw(painter, "search", theme.T.faint, QRectF(x, self.height() / 2 - 9, 18, 18), 2.0)


# ---------------------------------------------------------------------------- banners
BANNER_ICONS = {"danger": "alert", "warning": "alert", "info": "info", "success": "check-circle",
                "primary": "info", "neutral": "info"}


class Banner(QFrame):
    """A full-width notice with an icon and a message."""

    def __init__(self, text: str = "", tone: str = "warning"):
        super().__init__()
        self.setObjectName("banner")
        self.badge = IconBadge(BANNER_ICONS[tone], tone, 32, solid=True)
        self.message = QLabel(text)
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 10, 14, 10)
        layout.setSpacing(12)
        layout.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.message, 1)
        self.set_tone(tone)

    def set_tone(self, tone: str) -> None:
        self.badge.set(BANNER_ICONS[tone], tone)
        set_tone(self, tone)

    def text(self) -> str:
        return self.message.text()

    def setText(self, text: str) -> None:
        self.message.setText(text)

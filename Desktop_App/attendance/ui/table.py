"""The data table: avatars, status chips and rate bars are painted by one delegate."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QItemSelectionModel, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QHeaderView, QStyle, QStyledItemDelegate, QTableWidget, QTableWidgetItem,
)

from . import icons, theme
from .controls import draw_avatar, draw_text, paint_bar

TONE_ROLE = Qt.ItemDataRole.UserRole + 1
RATE_ROLE = Qt.ItemDataRole.UserRole + 2
ROW_HEIGHT = 46
AVATAR = 28


class CellDelegate(QStyledItemDelegate):
    def __init__(self, table: "Table"):
        super().__init__(table)
        self.table = table

    def sizeHint(self, option, index) -> QSize:
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        width = QFontMetrics(option.font).horizontalAdvance(text) + 36
        if index.data(RATE_ROLE) is not None:
            width = 190
        elif index.data(TONE_ROLE):
            width += 28
        elif index.column() in self.table.people_columns:
            width += AVATAR + 14
        return QSize(width, ROW_HEIGHT)

    def paint(self, painter: QPainter, option, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = theme.T
        rect = QRectF(option.rect)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        if selected:
            painter.fillRect(rect, QColor(t.primary_soft))
        elif index.row() == self.table.hover_row:
            painter.fillRect(rect, QColor(t.surface_alt))
        if index.row() < self.table.rowCount() - 1:
            painter.setPen(QPen(QColor(t.border), 1))
            painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        if selected and index.column() == 0:
            # The selected row is marked on its reading-start edge, like the side navigation.
            painter.fillRect(QRectF(rect.right() - 3 if option.direction == Qt.LayoutDirection.RightToLeft
                                    else rect.left(), rect.top(), 3, rect.height()),
                             QColor(t.primary))

        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        right_to_left = option.direction == Qt.LayoutDirection.RightToLeft
        inner = rect.adjusted(14, 0, -14, 0)
        painter.setFont(option.font)

        tone = index.data(TONE_ROLE)
        rate = index.data(RATE_ROLE)
        if tone:
            self._chip(painter, inner, text, tone)
        elif rate is not None:
            self._rate(painter, inner, text, rate, right_to_left)
        elif index.column() in self.table.people_columns:
            self._person(painter, inner, text, right_to_left, option.font)
        else:
            painter.setPen(QColor(t.faint if text in ("—", "") else t.text))
            align = index.data(Qt.ItemDataRole.TextAlignmentRole)
            centered = align is None or bool(int(align) & int(Qt.AlignmentFlag.AlignHCenter))
            draw_text(painter, inner, text, "center" if centered else "start", right_to_left)
        painter.restore()

    @staticmethod
    def _chip(painter: QPainter, inner: QRectF, text: str, tone: str) -> None:
        colors = theme.tone(tone)
        font = QFont(painter.font())
        font.setWeight(QFont.Weight.DemiBold)
        font.setPointSizeF(font.pointSizeF() - 0.5)
        painter.setFont(font)
        width = min(inner.width(), painter.fontMetrics().horizontalAdvance(text) + 22)
        chip = QRectF(inner.center().x() - width / 2, inner.center().y() - 12, width, 24)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors.soft))
        painter.drawRoundedRect(chip, 6, 6)
        painter.setPen(QColor(colors.ink))
        painter.drawText(chip, Qt.AlignmentFlag.AlignCenter, text)

    @staticmethod
    def _rate(painter: QPainter, inner: QRectF, text: str, rate: tuple, right_to_left: bool) -> None:
        fraction, tone = rate
        label_width = 48
        bar = QRectF(inner.left() + (label_width if right_to_left else 0), inner.center().y() - 4,
                     inner.width() - label_width - 8, 8)
        paint_bar(painter, bar, fraction, tone, right_to_left)
        label = QRectF(inner.left() if right_to_left else inner.right() - label_width,
                       inner.top(), label_width, inner.height())
        font = QFont(painter.font())
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(theme.tone(tone).ink if tone else theme.T.text))
        painter.drawText(label, Qt.AlignmentFlag.AlignCenter, text)

    @staticmethod
    def _person(painter: QPainter, inner: QRectF, text: str, right_to_left: bool, font: QFont) -> None:
        size = AVATAR
        avatar = QRectF(inner.right() - size if right_to_left else inner.left(),
                        inner.center().y() - size / 2, size, size)
        draw_avatar(painter, avatar, text)
        painter.setFont(font)
        name = QRectF(inner.left(), inner.top(), inner.width() - size - 10, inner.height())
        if not right_to_left:
            name.moveLeft(inner.left() + size + 10)
        painter.setPen(QColor(theme.T.text))
        draw_text(painter, name, text, "start", right_to_left)


class Table(QTableWidget):
    """Read-only, whole-row selection; each row may carry an id.

    ``empty_text`` is drawn in the middle of the table while it has no rows.
    """

    def __init__(self, headers: list[str], stretch: int = 0, empty_text: str = "",
                 people: tuple[int, ...] = (), empty_icon: str = "users"):
        super().__init__(0, len(headers))
        self.empty_text, self.empty_icon = empty_text, empty_icon
        self.people_columns = set(people)
        self.hover_row = -1
        self.setHorizontalHeaderLabels(headers)
        self.setItemDelegate(CellDelegate(self))
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setMouseTracking(True)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        header = self.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
        header.setHighlightSections(False)
        header.setFixedHeight(44)
        self.model().setHeaderData(0, Qt.Orientation.Horizontal,
                                   Qt.AlignmentFlag.AlignLeading | Qt.AlignmentFlag.AlignVCenter,
                                   Qt.ItemDataRole.TextAlignmentRole)
        self.setMinimumHeight(170)

    def viewportEvent(self, event) -> bool:
        if event.type() == QEvent.Type.MouseMove:
            row = self.rowAt(int(event.position().y()))
            if row != self.hover_row:
                self.hover_row = row
                self.viewport().update()
        elif event.type() == QEvent.Type.Leave and self.hover_row != -1:
            self.hover_row = -1
            self.viewport().update()
        return super().viewportEvent(event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.rowCount() or not self.empty_text:
            return
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = self.viewport().rect()
        center = area.center()
        icon = QRectF(center.x() - 16, center.y() - 40, 32, 32)
        icons.draw(painter, self.empty_icon, theme.T.faint, icon, 1.6)
        painter.setPen(QColor(theme.T.muted))
        painter.drawText(QRectF(area.left() + 24, icon.bottom() + 12, area.width() - 48, 60),
                         Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                         self.empty_text)
        painter.end()

    def fill(self, rows: list[tuple], ids: list | None = None, tones: dict | None = None,
             rates: dict | None = None) -> None:
        """tones maps (row, column) to a tone name; rates maps it to (fraction, tone)."""
        selected = self.selected_id()
        self.clearSelection()
        self.setRowCount(len(rows))
        for r, values in enumerate(rows):
            for c, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(
                    (Qt.AlignmentFlag.AlignLeading if c == 0 else Qt.AlignmentFlag.AlignCenter)
                    | Qt.AlignmentFlag.AlignVCenter
                )
                if ids:
                    item.setData(Qt.ItemDataRole.UserRole, ids[r])
                if tone := (tones or {}).get((r, c)):
                    item.setData(TONE_ROLE, tone)
                if rate := (rates or {}).get((r, c)):
                    item.setData(RATE_ROLE, rate)
                self.setItem(r, c, item)
        if selected is not None:
            self.select_id(selected)
        self.viewport().update()

    def selected_id(self):
        items = self.selectedItems()
        return items[0].data(Qt.ItemDataRole.UserRole) if items else None

    def select_index(self, r: int) -> None:
        # QTableView.selectRow() silently does nothing in a right-to-left layout.
        flags =(QItemSelectionModel.SelectionFlag.ClearAndSelect
                 | QItemSelectionModel.SelectionFlag.Rows)
        self.selectionModel().setCurrentIndex(self.model().index(r, 0), flags)

    def select_id(self, wanted) -> None:
        for r in range(self.rowCount()):
            if self.item(r, 0) and self.item(r, 0).data(Qt.ItemDataRole.UserRole) == wanted:
                self.select_index(r)
                return

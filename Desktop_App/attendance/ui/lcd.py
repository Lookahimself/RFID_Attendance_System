"""A replica of the 16x2 character LCD on the device, drawn dot by dot.

The dashboard shows here the same two lines the application sends to the real display,
so whoever sits at the PC sees what the student in front of the reader sees.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import theme

COLUMNS, ROWS = 16, 2
DOT_COLUMNS, DOT_ROWS = 5, 8

# Classic 5x7 character set for printable ASCII (0x20-0x7E). Each glyph is five column
# bytes; bit 0 is the top dot. The protocol never carries "~", so its slot stays blank.
_FONT = bytes.fromhex(
    "0000000000" "00005F0000" "0007000700" "147F147F14" "242A7F2A12" "2313086462" "3649552250"
    "0005030000" "001C224100" "0041221C00" "082A1C2A08" "08083E0808" "0050300000" "0808080808"
    "0060600000" "2010080402" "3E5149453E" "00427F4000" "4261514946" "2141454B31" "1814127F10"
    "2745454539" "3C4A494930" "0171090503" "3649494936" "064949291E" "0036360000" "0056360000"
    "0008142241" "1414141414" "4122140800" "0201510906" "324979413E" "7E1111117E" "7F49494936"
    "3E41414122" "7F4141221C" "7F49494941" "7F09090101" "3E41415132" "7F0808087F" "00417F4100"
    "2040413F01" "7F08142241" "7F40404040" "7F0204027F" "7F0408107F" "3E4141413E" "7F09090906"
    "3E4151215E" "7F09192946" "4649494931" "01017F0101" "3F4040403F" "1F2040201F" "7F2018207F"
    "6314081463" "0304780403" "6151494543" "00007F4141" "0204081020" "41417F0000" "0402010204"
    "4040404040" "0001020400" "2054545478" "7F48444438" "3844444420" "384444487F" "3854545418"
    "087E090102" "081454543C" "7F08040478" "00447D4000" "2040443D00" "007F102844" "00417F4000"
    "7C04180478" "7C08040478" "3844444438" "7C14141408" "081414187C" "7C08040408" "4854545420"
    "043F444020" "3C4040207C" "1C2040201C" "3C4030403C" "4428102844" "0C5050503C" "4464544C44"
    "0008364100" "00007F0000" "0041360800" "0000000000"
)


def glyph(char: str) -> bytes:
    code = ord(char) if len(char) == 1 else 0x3F
    if not 0x20 <= code <= 0x7E:
        code = 0x3F
    start = (code - 0x20) * DOT_COLUMNS
    return _FONT[start:start + DOT_COLUMNS]


class LcdDisplay(QWidget):
    """Bezel, backlit glass and a 16x2 grid of 5x8 dot cells."""

    DOT, DOT_GAP, CHAR_GAP, LINE_GAP = 3.0, 0.8, 3.6, 7.0
    GLASS_PAD, BEZEL_PAD = 14.0, 10.0

    def __init__(self):
        super().__init__()
        self._lines = ("", "")
        self._dimmed = False
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedSize(self.sizeHint())
        self.setAccessibleName("شاشة الجهاز")

    def lines(self) -> tuple[str, str]:
        return self._lines

    def set_lines(self, first: str, second: str, dimmed: bool = False) -> None:
        """``dimmed`` shows a display whose backlight is off (no device connected)."""
        lines = (first[:COLUMNS], second[:COLUMNS])
        if (lines, dimmed) == (self._lines, self._dimmed):
            return
        self._lines, self._dimmed = lines, dimmed
        self.setToolTip("\n".join(lines))
        self.update()

    def _char_size(self) -> tuple[float, float]:
        pitch = self.DOT + self.DOT_GAP
        return DOT_COLUMNS * pitch - self.DOT_GAP, DOT_ROWS * pitch - self.DOT_GAP

    def sizeHint(self) -> QSize:
        char_w, char_h = self._char_size()
        glass_w = COLUMNS * char_w + (COLUMNS - 1) * self.CHAR_GAP + 2 * self.GLASS_PAD
        glass_h = ROWS * char_h + self.LINE_GAP + 2 * self.GLASS_PAD
        return QSize(round(glass_w + 2 * self.BEZEL_PAD), round(glass_h + 2 * self.BEZEL_PAD))

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bezel = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.LCD_BEZEL))
        painter.drawRoundedRect(bezel, 10, 10)

        glass = bezel.adjusted(self.BEZEL_PAD, self.BEZEL_PAD, -self.BEZEL_PAD, -self.BEZEL_PAD)
        backlight = QColor(theme.LCD_GLASS)
        off = QColor(theme.LCD_DOT_OFF)
        on = QColor(theme.LCD_DOT_ON)
        if self._dimmed:
            backlight = theme.mix(theme.LCD_GLASS, theme.LCD_BEZEL, 0.72)
            off = theme.mix(theme.LCD_DOT_OFF, theme.LCD_BEZEL, 0.7)
            on = theme.mix(theme.LCD_DOT_ON, theme.LCD_BEZEL, 0.4)
        painter.setPen(QPen(QColor(theme.LCD_GLASS_EDGE if not self._dimmed else theme.LCD_BEZEL), 1))
        painter.setBrush(backlight)
        painter.drawRoundedRect(glass, 4, 4)

        # The glass is a physical object: its text always runs left to right.
        char_w, char_h = self._char_size()
        pitch = self.DOT + self.DOT_GAP
        painter.setPen(Qt.PenStyle.NoPen)
        for row, text in enumerate(self._lines):
            top = glass.top() + self.GLASS_PAD + row * (char_h + self.LINE_GAP)
            for column in range(COLUMNS):
                left = glass.left() + self.GLASS_PAD + column * (char_w + self.CHAR_GAP)
                columns = glyph(text[column]) if column < len(text) else bytes(DOT_COLUMNS)
                for x in range(DOT_COLUMNS):
                    bits = columns[x]
                    for y in range(DOT_ROWS):
                        painter.setBrush(on if bits >> y & 1 else off)
                        painter.drawRect(QRectF(left + x * pitch, top + y * pitch, self.DOT, self.DOT))

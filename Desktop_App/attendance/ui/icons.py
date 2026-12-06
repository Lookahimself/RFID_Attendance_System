"""Line icons drawn from inline SVG paths, so no image files are needed."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

PATHS = {
    "home": "M3 9l9-7 9 7v11a2 2 0 01-2 2H5a2 2 0 01-2-2zM9 22V12h6v10",
    "users": "M16 20v-2a4 4 0 00-4-4H6a4 4 0 00-4 4v2M9 10a4 4 0 100-8 4 4 0 000 8"
             "M22 20v-2a4 4 0 00-3-3.9M16 2.1a4 4 0 010 7.8",
    "user": "M20 21v-2a4 4 0 00-4-4H8a4 4 0 00-4 4v2M12 11a4 4 0 100-8 4 4 0 000 8",
    "calendar": "M4 5h16v16H4zM4 10h16M8 2v5M16 2v5M8 15l3 3 5-6",
    "report": "M6 2h9l5 5v15H6zM14 2v6h6M9 13h7M9 17h7",
    "settings": "M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0M16 4v4M10 10v4M18 16v4",
    "card": "M2 6h20v12H2zM6 14h4M15 9c1.5 1.7 1.5 4.3 0 6M18 8c2.3 2.4 2.3 5.6 0 8",
    "plus": "M12 5v14M5 12h14",
    "search": "M11 19a8 8 0 100-16 8 8 0 000 16M21 21l-4.35-4.35",
    "check": "M20 6L9 17l-5-5",
    "check-circle": "M22 11.1V12a10 10 0 11-5.9-9.1M22 4L12 14l-3-3",
    "x": "M18 6L6 18M6 6l12 12",
    "x-circle": "M12 22a10 10 0 100-20 10 10 0 000 20M15 9l-6 6M9 9l6 6",
    "alert": "M10.3 3.9L1.8 18a2 2 0 001.7 3h17a2 2 0 001.7-3L13.7 3.9a2 2 0 00-3.4 0zM12 9v4M12 17h.01",
    "info": "M12 22a10 10 0 100-20 10 10 0 000 20M12 16v-4M12 8h.01",
    "edit": "M12 20h9M16.5 3.5a2.1 2.1 0 013 3L7 19l-4 1 1-4z",
    "trash": "M3 6h18M19 6v14a2 2 0 01-2 2H7a2 2 0 01-2-2V6M8 6V4a2 2 0 012-2h4a2 2 0 012 2v2"
             "M10 11v6M14 11v6",
    "link": "M10 13a5 5 0 007.5.5l3-3a5 5 0 00-7-7l-1.7 1.7M14 11a5 5 0 00-7.5-.5l-3 3a5 5 0 007 7l1.7-1.7",
    "unlink": "M18.8 12.3l1.7-1.7a5 5 0 00-7-7l-1.7 1.7M5.2 11.7l-1.7 1.7a5 5 0 007 7l1.7-1.7"
              "M8 2v3M2 8h3M16 22v-3M22 16h-3",
    "download": "M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4M7 10l5 5 5-5M12 15V3",
    "folder": "M22 19a2 2 0 01-2 2H4a2 2 0 01-2-2V5a2 2 0 012-2h5l2 3h9a2 2 0 012 2z",
    "refresh": "M23 4v6h-6M1 20v-6h6M3.5 9a9 9 0 0114.9-3.4L23 10M1 14l4.6 4.4A9 9 0 0020.5 15",
    "clock": "M12 22a10 10 0 100-20 10 10 0 000 20M12 6v6l4 2",
    "play": "M6 3l14 9-14 9z",
    "stop": "M6 6h12v12H6z",
    "shield": "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z",
    "moon": "M21 12.8A9 9 0 1111.2 3 7 7 0 0021 12.8z",
    "sun": "M12 17a5 5 0 100-10 5 5 0 000 10M12 1v2M12 21v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4"
           "M1 12h2M21 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4",
    "volume": "M11 5L6 9H2v6h4l5 4zM19.1 4.9a10 10 0 010 14.2M15.5 8.5a5 5 0 010 7",
    "volume-off": "M11 5L6 9H2v6h4l5 4zM23 9l-6 6M17 9l6 6",
    "plug": "M12 22v-5M9 8V2M15 8V2M18 8v5a4 4 0 01-4 4h-4a4 4 0 01-4-4V8z",
    "trend": "M23 6l-9.5 9.5-5-5L1 18M17 6h6v6",
    "list": "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
    "database": "M12 8c5 0 9-1.3 9-3s-4-3-9-3-9 1.3-9 3 4 3 9 3zM21 12c0 1.7-4 3-9 3s-9-1.3-9-3"
                "M3 5v14c0 1.7 4 3 9 3s9-1.3 9-3V5",
    "archive": "M21 8v13H3V8M1 3h22v5H1zM10 12h4",
    "activity": "M22 12h-4l-3 9L9 3l-3 9H2",
    "chevron": "M6 9l6 6 6-6",
    "user-check": "M16 21v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2M8.5 11a4 4 0 100-8 4 4 0 000 8M17 11l2 2 4-4",
    "user-x": "M16 21v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2M8.5 11a4 4 0 100-8 4 4 0 000 8M18 8l5 5M23 8l-5 5",
    "layers": "M12 2L2 7l10 5 10-5zM2 17l10 5 10-5M2 12l10 5 10-5",
    "wifi": "M5 12.6a11 11 0 0114.1 0M1.4 9a16 16 0 0121.2 0M8.5 16.1a6 6 0 016.9 0M12 20h.01",
    "keyboard": "M2 6h20v12H2zM6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10",
}


@lru_cache(maxsize=1024)
def pixmap(name: str, color: str, size: int = 20, ratio: float = 1.0, width: float = 1.9) -> QPixmap:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="{width}" stroke-linecap="round" '
        f'stroke-linejoin="round"><path d="{PATHS[name]}"/></svg>'
    )
    side = max(1, round(size * ratio))
    result = QPixmap(side, side)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(0, 0, side, side))
    painter.end()
    result.setDevicePixelRatio(ratio)
    return result


def draw(painter: QPainter, name: str, color: str, rect: QRectF, width: float = 1.9) -> None:
    """Paint an icon into ``rect`` at the device's own resolution."""
    ratio = painter.device().devicePixelRatioF() or 1.0
    size = round(rect.width())
    painter.drawPixmap(rect.topLeft(), pixmap(name, color, size, ratio, width))


BRAND_COLOR = "#0D6B52"


def brand_pixmap(size: int = 64) -> QPixmap:
    """The application mark: a white card on a pine-green tile."""
    from PySide6.QtGui import QColor

    result = QPixmap(size, size)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(BRAND_COLOR))
    painter.drawRoundedRect(QRectF(0, 0, size, size), size * 0.24, size * 0.24)
    inset = size * 0.2
    painter.drawPixmap(int(inset), int(inset),
                       pixmap("card", "#FFFFFF", int(size - 2 * inset), 1.0, 2.0))
    painter.end()
    return result


def brand_icon(size: int = 64) -> QIcon:
    return QIcon(brand_pixmap(size))


def icon(name: str, color: str = "#4F5C55", checked_color: str = BRAND_COLOR) -> QIcon:
    result = QIcon()
    for state, stroke in ((QIcon.State.Off, color), (QIcon.State.On, checked_color)):
        result.addPixmap(pixmap(name, stroke, 64), QIcon.Mode.Normal, state)
    return result

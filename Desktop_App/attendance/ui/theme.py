"""Design tokens, the light and dark palettes and the application style sheet.

The look borrows from the hardware it drives: a quiet register on cool paper, one
pine-green accent, and figures set in Bahnschrift like an instrument readout. Every
colour comes from the active ``Tokens``; custom-painted widgets read ``theme.T``
while painting, so switching the mode only swaps the style sheet and the palette.
"""

from __future__ import annotations

from dataclasses import dataclass
from string import Template

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

TEXT_FAMILIES = ["Segoe UI", "Tahoma"]
FIGURE_FAMILIES = ["Bahnschrift", "Segoe UI"]


@dataclass(frozen=True)
class Tone:
    soft: str    # tinted background
    ink: str     # readable text on the tint
    solid: str   # dots, stripes and strong accents


@dataclass(frozen=True)
class Tokens:
    name: str
    bg: str
    surface: str
    surface_alt: str
    border: str
    border_strong: str
    text: str
    muted: str
    faint: str
    primary: str
    primary_hover: str
    primary_soft: str
    primary_ink: str
    on_primary: str
    tones: dict[str, Tone]


LIGHT = Tokens(
    name="light",
    bg="#EDF0EC", surface="#FFFFFF", surface_alt="#F4F6F3",
    border="#DCE1DB", border_strong="#C3CBC4",
    text="#16201B", muted="#56645C", faint="#8B978F",
    primary="#0D6B52", primary_hover="#0A5A45", primary_soft="#DDEEE6", primary_ink="#0A5541", on_primary="#FFFFFF",
    tones={
        "success": Tone("#DDEEE6", "#0A5541", "#178A68"),
        "warning": Tone("#F8ECD3", "#7E4D00", "#C98410"),
        "danger": Tone("#F7E0DC", "#9C2A1E", "#C9442F"),
        "info": Tone("#E0E9F1", "#1F4A70", "#3B73A6"),
        "primary": Tone("#DDEEE6", "#0A5541", "#0D6B52"),
        "neutral": Tone("#E8ECE8", "#4F5C55", "#97A29B"),
    },
)

DARK = Tokens(
    name="dark",
    bg="#0E1311", surface="#151C19", surface_alt="#1B2420",
    border="#25302B", border_strong="#35423C",
    text="#E2E9E4", muted="#9AA8A0", faint="#67756D",
    primary="#3BB58D", primary_hover="#52C9A1", primary_soft="#16332A", primary_ink="#86DDBF", on_primary="#07120D",
    tones={
        "success": Tone("#16332A", "#86DDBF", "#3BB58D"),
        "warning": Tone("#372A10", "#F2C76E", "#D69A2A"),
        "danger": Tone("#3D1C17", "#F4A597", "#DE5B45"),
        "info": Tone("#162A3B", "#9CC5EA", "#5C93C6"),
        "primary": Tone("#16332A", "#86DDBF", "#3BB58D"),
        "neutral": Tone("#1F2925", "#AAB6AF", "#5E6B64"),
    },
)

# The LCD replica keeps the colours of the real 1602 module in both modes.
LCD_BEZEL = "#1B2A22"
LCD_GLASS = "#A9C23F"
LCD_GLASS_EDGE = "#8FA92F"
LCD_DOT_OFF = "#9DB637"
LCD_DOT_ON = "#1E2A0C"

T: Tokens = LIGHT


def tone(name: str) -> Tone:
    return T.tones[name]


def color(value: str, alpha: float = 1.0) -> QColor:
    result = QColor(value)
    result.setAlphaF(alpha)
    return result


def mix(first: str, second: str, amount: float) -> QColor:
    """Blend two colours; amount 0 gives the first, 1 the second."""
    a, b = QColor(first), QColor(second)
    return QColor.fromRgbF(
        a.redF() + (b.redF() - a.redF()) * amount,
        a.greenF() + (b.greenF() - a.greenF()) * amount,
        a.blueF() + (b.blueF() - a.blueF()) * amount,
    )


def figure_font(pixel_size: int, weight: QFont.Weight = QFont.Weight.DemiBold) -> QFont:
    """Bahnschrift for counts, times and card numbers."""
    font = QFont()
    font.setFamilies(FIGURE_FAMILIES)
    font.setPixelSize(pixel_size)
    font.setWeight(weight)
    return font


STYLE_TEMPLATE = Template("""
QMainWindow, QDialog { background: $bg; }
#page, #pageHolder { background: $bg; }
QWidget { color: $text; }
QLabel { background: transparent; }
QScrollArea { border: none; background: transparent; }
QToolTip {
    background: $text; color: $bg; border: none; border-radius: 6px; padding: 5px 9px;
}

#sidebar { background: $surface; border-left: 1px solid $border; }
#brand { font-size: 12.5pt; font-weight: 700; }
#brandSub { color: $muted; font-size: 8.5pt; }
#sideLabel { color: $faint; font-size: 8.5pt; font-weight: 600; }
#navIndicator {
    background: $primary_soft; border-radius: 8px; border-right: 3px solid $primary;
}
#sideStatus { border-top: 1px solid $border; }
#sideVersion { color: $faint; font-size: 8.5pt; }
#demoBadge {
    background: ${warning_soft}; color: ${warning_ink}; border-radius: 8px;
    padding: 8px 10px; font-size: 9pt;
}

#card { background: $surface; border: 1px solid $border; border-radius: 12px; }
#card QLabel { background: transparent; }
$card_tones
#rule { background: $border; }
#pageTitle { font-size: 19pt; font-weight: 700; }
#pageDate { color: $muted; font-size: 10pt; }
#sectionTitle { font-size: 12.5pt; font-weight: 700; }
#cardTitle { font-size: 11pt; font-weight: 700; }
#muted { color: $muted; }
#faint { color: $faint; font-size: 9pt; }
#heroName { font-size: 19pt; font-weight: 700; }
#heroStatus { font-size: 11.5pt; font-weight: 600; }
#figureLabel { color: $muted; font-size: 9.5pt; }
#fieldLabel { color: $muted; font-size: 9.5pt; font-weight: 600; }
#error { color: ${danger_ink}; font-weight: 600; }
$label_tones

#toast { background: $text; border-radius: 10px; }
#toast QLabel { color: $bg; }
#banner { border-radius: 10px; }
#banner QLabel { font-weight: 600; }
$banner_tones

QLineEdit, QComboBox, QDateEdit, QSpinBox {
    background: $surface; border: 1px solid $border_strong; border-radius: 8px;
    padding: 7px 11px; min-height: 22px; selection-background-color: $primary;
    selection-color: $on_primary;
}
QLineEdit:hover, QComboBox:hover, QDateEdit:hover { border-color: $faint; }
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QComboBox:on {
    border: 2px solid $primary; padding: 6px 10px;
}
QLineEdit:disabled, QComboBox:disabled { color: $faint; background: $surface_alt; }
QComboBox::drop-down, QDateEdit::drop-down { border: none; width: 30px; }
QComboBox::down-arrow, QDateEdit::down-arrow { image: none; width: 0; height: 0; }
QComboBox QAbstractItemView {
    background: $surface; border: 1px solid $border; border-radius: 8px; padding: 4px;
    selection-background-color: $primary_soft; selection-color: $text; outline: none;
}
QComboBox QAbstractItemView::item { min-height: 30px; padding: 0 10px; border-radius: 6px; }
QCalendarWidget QWidget { background: $surface; }
QCalendarWidget QAbstractItemView:enabled {
    background: $surface; color: $text; selection-background-color: $primary;
    selection-color: $on_primary; outline: none;
}
QCalendarWidget QAbstractItemView:disabled { color: $faint; }
QCalendarWidget QToolButton { color: $text; background: transparent; border-radius: 6px; padding: 4px 8px; }
QCalendarWidget QToolButton:hover { background: $primary_soft; }
QCalendarWidget QMenu { background: $surface; }

QTableWidget {
    background: $surface; border: 1px solid $border; border-radius: 12px; padding: 2px 6px;
    gridline-color: transparent; outline: none;
}
QTableWidget::item { border: none; }
QHeaderView { background: transparent; border: none; }
QHeaderView::section {
    background: transparent; color: $muted; border: none; border-bottom: 1px solid $border_strong;
    padding: 10px 12px; font-size: 9.5pt; font-weight: 600;
}
QTableCornerButton::section { background: transparent; border: none; }

QPlainTextEdit {
    background: $surface; border: 1px solid $border; border-radius: 10px; padding: 10px;
    selection-background-color: $primary; selection-color: $on_primary;
}

QPushButton {
    background: $surface; border: 1px solid $border_strong; border-radius: 8px;
    padding: 8px 16px; min-height: 22px;
}
QPushButton:hover { background: $surface_alt; }

QMenu { background: $surface; border: 1px solid $border; border-radius: 8px; padding: 6px; }
QMenu::item { padding: 8px 18px; border-radius: 6px; }
QMenu::item:selected { background: $primary_soft; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 6px 2px; }
QScrollBar::handle:vertical { background: $border_strong; border-radius: 3px; min-height: 36px; }
QScrollBar::handle:vertical:hover { background: $faint; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px 6px; }
QScrollBar::handle:horizontal { background: $border_strong; border-radius: 3px; min-width: 36px; }
QScrollBar::handle:horizontal:hover { background: $faint; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QSplitter::handle { background: transparent; }
""")


def _card_tones(t: Tokens) -> str:
    # The result panel marks its state with a stripe on the reading-start edge.
    return "\n".join(
        f'#card[tone="{name}"] {{ border: 1px solid {v.solid}; border-right: 5px solid {v.solid}; }}'
        for name, v in t.tones.items()
    )


def _label_tones(t: Tokens) -> str:
    return "\n".join(
        f'QLabel[tone="{name}"] {{ color: {v.ink}; }}' for name, v in t.tones.items()
    )


def _banner_tones(t: Tokens) -> str:
    return "\n".join(
        f'#banner[tone="{name}"] {{ background: {v.soft}; border: 1px solid {v.solid}; }}\n'
        f'#banner[tone="{name}"] QLabel {{ color: {v.ink}; }}'
        for name, v in t.tones.items()
    )


def build_style(t: Tokens) -> str:
    return STYLE_TEMPLATE.safe_substitute(
        bg=t.bg, surface=t.surface, surface_alt=t.surface_alt, border=t.border,
        border_strong=t.border_strong, text=t.text, muted=t.muted, faint=t.faint,
        primary=t.primary, primary_soft=t.primary_soft, on_primary=t.on_primary,
        danger_ink=t.tones["danger"].ink, warning_soft=t.tones["warning"].soft,
        warning_ink=t.tones["warning"].ink,
        card_tones=_card_tones(t), label_tones=_label_tones(t), banner_tones=_banner_tones(t),
    )


def build_palette(t: Tokens) -> QPalette:
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: t.bg, QPalette.ColorRole.WindowText: t.text,
        QPalette.ColorRole.Base: t.surface, QPalette.ColorRole.AlternateBase: t.surface_alt,
        QPalette.ColorRole.Text: t.text, QPalette.ColorRole.Button: t.surface,
        QPalette.ColorRole.ButtonText: t.text, QPalette.ColorRole.Highlight: t.primary,
        QPalette.ColorRole.HighlightedText: t.on_primary, QPalette.ColorRole.ToolTipBase: t.text,
        QPalette.ColorRole.ToolTipText: t.bg, QPalette.ColorRole.PlaceholderText: t.faint,
        QPalette.ColorRole.Link: t.primary, QPalette.ColorRole.Mid: t.border,
        QPalette.ColorRole.Light: t.surface, QPalette.ColorRole.Dark: t.border_strong,
    }
    for role, value in roles.items():
        palette.setColor(role, QColor(value))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText,
                 QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(t.faint))
    return palette


def base_font() -> QFont:
    font = QFont()
    font.setFamilies(TEXT_FAMILIES)
    font.setPointSizeF(10)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return font


def set_mode(app: QApplication, mode: str) -> None:
    """Switch between "light" and "dark"; unknown values fall back to light."""
    global T
    T = DARK if mode == "dark" else LIGHT
    app.setFont(base_font())
    app.setPalette(build_palette(T))
    app.setStyleSheet(build_style(T))

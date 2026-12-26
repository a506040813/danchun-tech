"""Aurora Glass palette, fonts and Qt stylesheet."""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont

FONT_UI = "Microsoft YaHei UI"
FONT_LATIN = "Bahnschrift"
FONT_MONO = "Cascadia Mono"

TEXT = "#f1f0ff"
TEXT_STRONG = "#f7f5ff"
TEXT_SOFT = "#dcdcff"
MUTED = "rgba(206, 208, 255, 160)"
DIM = "rgba(198, 201, 255, 130)"
FAINT = "rgba(190, 193, 255, 98)"
CYAN = "#8fe8ff"
CYAN_SOFT = "#a6e7ff"
PURPLE = "#a79cff"
GREEN = "#8ef0d1"
DANGER = "#ffb1ba"
WARN = "#ffd08a"

_WEIGHT = {
    400: QFont.Weight.Normal,
    500: QFont.Weight.Medium,
    600: QFont.Weight.DemiBold,
    700: QFont.Weight.Bold,
    800: QFont.Weight.ExtraBold,
    900: QFont.Weight.Black,
}


def font(size: int, weight: int = 500, family: str = FONT_UI, *, spacing: float | None = None, italic: bool = False) -> QFont:
    f = QFont(family)
    f.setPixelSize(size)
    f.setWeight(_WEIGHT.get(int(weight), QFont.Weight.Normal))
    f.setItalic(italic)
    if spacing is not None:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


def color(value: str, alpha: int | None = None) -> QColor:
    c = QColor(value)
    if alpha is not None:
        c.setAlpha(alpha)
    return c


QSS = r"""
* { outline: 0; }
QWidget { color: #f1f0ff; }
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 2px 2px 2px 0; }
QScrollBar::handle:vertical { background: rgba(160, 154, 255, 95); border-radius: 4px; min-height: 28px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QLineEdit { background: transparent; border: none; color: #f2f1ff; selection-background-color: rgba(123, 112, 255, 205); selection-color: #ffffff; }
QPushButton { outline: 0; }
QToolTip { background-color: #17163b; color: #e9e7ff; border: 1px solid rgba(190, 193, 255, 90); padding: 6px 9px; font-size: 12px; }

QFrame#TabsContainer { background: rgba(255, 255, 255, 13); border: 1px solid rgba(255, 255, 255, 27); border-radius: 14px; }
QFrame#TabActive { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(138, 120, 255, 135), stop:1 rgba(76, 69, 190, 120)); border: 1px solid rgba(205, 199, 255, 46); border-radius: 10px; }
QFrame#LocalPill { background: rgba(255, 255, 255, 13); border: 1px solid rgba(255, 255, 255, 30); border-radius: 15px; }
QFrame#StatusBadge { background: rgba(107, 93, 255, 43); border: 1px solid rgba(151, 135, 255, 92); border-radius: 17px; }
QFrame#StepChip { background: rgba(255, 255, 255, 14); border: 1px solid rgba(255, 255, 255, 34); border-radius: 14px; }
QFrame#CatalogPanel { background: rgba(8, 9, 35, 86); border: 1px solid rgba(255, 255, 255, 22); border-radius: 15px; }
QFrame#NoteBar { background: rgba(9, 10, 38, 82); border: 1px solid rgba(255, 255, 255, 20); border-radius: 12px; }
QFrame#InputFrame { background: rgba(8, 10, 38, 110); border: 1px solid rgba(255, 255, 255, 31); border-radius: 14px; }
QFrame#InputFrame[focused="true"] { border: 1px solid rgba(160, 147, 255, 175); background: rgba(13, 14, 52, 155); }
QFrame#InputFrame[accent="true"] { border: 1px solid rgba(125, 231, 255, 132); background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(19, 35, 76, 134), stop:1 rgba(20, 18, 62, 98)); }
QFrame#InputFrame[accent="true"][focused="true"] { border: 1px solid rgba(143, 232, 255, 220); }
QFrame#OkPill { background: rgba(255, 255, 255, 15); border: 1px solid rgba(255, 255, 255, 33); border-radius: 14px; }
QFrame#OkPill[bad="true"] { background: rgba(255, 128, 142, 20); border: 1px solid rgba(255, 148, 160, 70); }
QFrame#LatencyPill { background: rgba(255, 255, 255, 25); border: 1px solid rgba(255, 255, 255, 38); border-radius: 8px; }
QFrame#ProbeSep { background: rgba(255, 255, 255, 35); border: none; max-height: 1px; min-height: 1px; }
QFrame#EnvRow { background: transparent; border: none; border-top: 1px solid rgba(255, 255, 255, 18); }
QFrame#EnvRow[first="true"] { border-top: none; }
QFrame#EnvBadge { border-radius: 11px; border: 1px solid rgba(255, 255, 255, 26); }
QFrame#EnvBadge[role="node"] { background: rgba(108, 228, 161, 26); border-color: rgba(108, 228, 161, 36); }
QFrame#EnvBadge[role="npm"] { background: rgba(255, 111, 120, 26); border-color: rgba(255, 131, 140, 40); }
QFrame#EnvBadge[role="git"] { background: rgba(248, 169, 106, 26); border-color: rgba(248, 169, 106, 36); }
QFrame#EnvBadge[role="codex"] { background: rgba(92, 202, 255, 26); border-color: rgba(92, 202, 255, 36); }
QFrame#EnvBadge[role="missing"] { background: rgba(255, 128, 142, 18); border-color: rgba(255, 148, 160, 50); }

QPushButton[role="primary"] { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #917cff, stop:1 #5ed3ff); color: #0a0b29; border: none; border-radius: 14px; padding: 0 18px; }
QPushButton[role="primary"]:hover { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #a28eff, stop:1 #7addff); }
QPushButton[role="primary"]:pressed { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #7e6cee, stop:1 #4bc0ea); }
QPushButton[role="primary"]:disabled { background-color: rgba(120, 126, 180, 80); color: rgba(225, 225, 250, 120); }
QPushButton[role="secondary"] { background: rgba(255, 255, 255, 15); border: 1px solid rgba(255, 255, 255, 41); border-radius: 14px; color: #eae8ff; padding: 0 18px; }
QPushButton[role="secondary"]:hover { background: rgba(255, 255, 255, 27); border-color: rgba(255, 255, 255, 60); }
QPushButton[role="secondary"]:pressed { background: rgba(255, 255, 255, 9); }
QPushButton[role="secondary"]:disabled { color: rgba(220, 220, 250, 110); border-color: rgba(255, 255, 255, 22); background: rgba(255, 255, 255, 7); }
QPushButton[role="reset"] { background: rgba(255, 128, 142, 18); border: 1px solid rgba(255, 148, 160, 64); border-radius: 13px; color: #ffc3c9; padding: 0 14px; }
QPushButton[role="reset"]:hover { background: rgba(255, 128, 142, 35); border-color: rgba(255, 158, 170, 108); color: #ffe3e6; }
QPushButton[role="reset"]:pressed { background: rgba(255, 128, 142, 10); }
QPushButton[role="reset"]:disabled { color: rgba(255, 195, 201, 100); border-color: rgba(255, 148, 160, 30); }
QPushButton[role="link"] { background: transparent; border: none; color: #a6e7ff; padding: 0 2px; }
QPushButton[role="link"]:hover { color: #d9f6ff; }
QPushButton[role="link"]:disabled { color: rgba(166, 231, 255, 80); }
QPushButton[role="icon"] { background: transparent; border: none; border-radius: 8px; }
QPushButton[role="icon"]:hover { background: rgba(255, 255, 255, 22); }
QPushButton[role="chip"] { background: rgba(255, 255, 255, 13); border: 1px solid rgba(255, 255, 255, 28); border-radius: 9px; color: rgba(222, 223, 255, 192); padding: 0 10px; }
QPushButton[role="chip"]:hover { background: rgba(255, 255, 255, 25); border-color: rgba(255, 255, 255, 50); color: #f3f2ff; }
QPushButton[role="chip"][active="true"] { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #917cff, stop:1 #5ed3ff); border-color: transparent; color: #0d0c2c; }
QPushButton[role="chip"][active="true"]:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #a18dff, stop:1 #79ddff); }
QPushButton[role="chip"][more="true"] { background: rgba(255, 255, 255, 8); color: rgba(206, 208, 255, 148); }
QMenu { background-color: #16153c; border: 1px solid rgba(186, 182, 255, 100); border-radius: 10px; padding: 6px; color: #e9e7ff; }
QMenu::item { background: transparent; padding: 7px 14px; border-radius: 6px; }
QMenu::item:selected { background: rgba(124, 111, 255, 100); }
QMenu::item:disabled { color: rgba(220, 220, 255, 90); }
QMenu::separator { height: 1px; background: rgba(255, 255, 255, 25); margin: 5px 8px; }

QListView { background-color: #16153c; border: 1px solid rgba(186, 182, 255, 100); border-radius: 8px; color: #e9e7ff; outline: 0; padding: 4px; }
QListView::item { padding: 6px 10px; border-radius: 5px; }
QListView::item:selected { background: rgba(124, 111, 255, 100); }
QListView::item:hover { background: rgba(124, 111, 255, 55); }
"""

DIALOG_QSS = r"""
QDialog { background: transparent; }
QFrame#DialogCard { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #2a2364, stop:0.55 #1b1946, stop:1 #13122f); border: 1px solid rgba(196, 190, 255, 100); border-radius: 20px; }
QPushButton[role="dialogPrimary"] { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #917cff, stop:1 #5ed3ff); color: #0a0b29; border: none; border-radius: 10px; padding: 0 16px; }
QPushButton[role="dialogPrimary"]:hover { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #a28eff, stop:1 #7addff); }
QPushButton[role="dialogSecondary"] { background: rgba(255, 255, 255, 15); border: 1px solid rgba(255, 255, 255, 45); border-radius: 10px; color: #eae8ff; padding: 0 16px; }
QPushButton[role="dialogSecondary"]:hover { background: rgba(255, 255, 255, 27); }
QPushButton[role="dialogDanger"] { background: rgba(255, 112, 128, 200); border: 1px solid rgba(255, 172, 182, 130); border-radius: 10px; color: #270810; padding: 0 16px; }
QPushButton[role="dialogDanger"]:hover { background: rgba(255, 130, 145, 235); }
"""


def primary_button_style(radius: int = 14, padding: int = 18) -> str:
    """Qt ignores gradient backgrounds in some property-selector cascades, so the
    primary action gets its own complete button stylesheet."""
    return f"""
QPushButton {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #917cff, stop:1 #5ed3ff);
    color: #0a0b29; border: none; border-radius: {radius}px; padding: 0 {padding}px;
}}
QPushButton:hover {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #a28eff, stop:1 #7addff);
}}
QPushButton:pressed {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #7e6cee, stop:1 #4bc0ea);
}}
QPushButton:disabled {{
    background-color: rgba(120, 126, 180, 80); color: rgba(225, 225, 250, 120);
}}
"""


def active_chip_style() -> str:
    return """
QPushButton {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #917cff, stop:1 #5ed3ff);
    border: none; border-radius: 9px; color: #0d0c2c; padding: 0 10px;
}
QPushButton:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #a18dff, stop:1 #79ddff);
}
"""

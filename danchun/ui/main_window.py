"""Main window of the compact Aurora Glass 单纯科技 configurator."""
from __future__ import annotations

import logging
import math
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFontMetrics,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .. import paths
from ..api_client import fetch_models, normalize_base_url
from ..codex_config import (
    models_for_current_base,
    read_effective_config,
    reset_factory_settings,
    save_codex_config,
)
from ..env_check import EnvReport, detect_environment
from ..installer import ensure_dependencies
from ..state_store import default_state, load_state
from . import icons
from .dialogs import ask_confirm, show_notice
from .theme import FONT_LATIN, FONT_MONO, FONT_UI, font
from .widgets import ApiKeyEdit, GradientHeading, logo_pixmap

LOGGER = logging.getLogger(__name__)

FOOTER_DEFAULT = "配置完成后，请完全退出并重新打开 Codex，在会话中选择模型。"


def _safe_norm(text: str) -> str:
    try:
        return normalize_base_url(text)
    except ValueError:
        return (text or "").strip()


def _label(
    text: str, size: int = 11, weight: int = 500, color: str = "#f3f0ff",
    *, family: str = FONT_UI, spacing: float | None = None, wrap: bool = False,
) -> QLabel:
    label = QLabel(text)
    label.setFont(font(size, weight, family, spacing=spacing))
    label.setStyleSheet(f"color: {color}; background: transparent; border: none;")
    label.setWordWrap(wrap)
    return label


def _make_pill(
    parent: QWidget, text: str, *, height: int = 28, radius: int = 14,
    fg: str = "#d0c5ff", bg: str = "rgba(132,112,255,38)",
    border: str = "rgba(168,144,255,84)", padding: int = 10,
    icon_name: str | None = None, icon_color: str | None = None, icon_size: int = 11,
    dot_color: str | None = None, font_px: int = 10, weight: int = 600,
) -> QFrame:
    """Small translucent badge/pill used in the header and step chip."""
    pill = QFrame(parent)
    pill.setFixedHeight(height)
    pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    pill.setStyleSheet(
        f"QFrame {{ background: {bg}; border: 1px solid {border}; border-radius: {radius}px; }}"
    )
    row = QHBoxLayout(pill)
    row.setContentsMargins(padding, 0, padding, 0)
    row.setSpacing(5)
    row.setAlignment(Qt.AlignmentFlag.AlignCenter)
    if dot_color:
        dot = QFrame(pill)
        dot.setFixedSize(5, 5)
        dot.setStyleSheet(f"QFrame {{ background: {dot_color}; border: none; border-radius: 2px; }}")
        row.addWidget(dot)
    if icon_name:
        icon_label = QLabel(pill)
        icon_label.setPixmap(icons.pixmap(icon_name, icon_color or fg, icon_size, 1.5))
        icon_label.setFixedSize(icon_size, icon_size)
        icon_label.setStyleSheet("background: transparent; border: none;")
        row.addWidget(icon_label)
    label = QLabel(text, pill)
    label.setFont(font(font_px, weight))
    label.setStyleSheet(f"color: {fg}; background: transparent; border: none;")
    row.addWidget(label)
    return pill


def _primary_button_css() -> str:
    return """
QPushButton {
    color: #09112a;
    border: 1px solid rgba(255, 255, 255, 95);
    border-radius: 11px;
    padding: 0 16px;
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #b293ff, stop:0.42 #7f89ff, stop:0.76 #5cc7ff, stop:1 #63e4f1);
}
QPushButton:hover {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #c3a7ff, stop:0.42 #94a0ff, stop:0.76 #7ad9ff, stop:1 #81f0fa);
}
QPushButton:pressed {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #9f7df1, stop:0.55 #6c91ef, stop:1 #4fd2e2);
}
QPushButton:disabled {
    color: rgba(225, 230, 250, 150);
    border-color: rgba(255, 255, 255, 45);
    background-color: rgba(96, 105, 166, 110);
}
"""


def _reset_button_css() -> str:
    return """
QPushButton {
    color: #ffc9d2;
    font-weight: 600;
    border: 1px solid rgba(255, 122, 145, 160);
    border-radius: 8px;
    padding: 0 12px;
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 rgba(170, 46, 78, 112), stop:1 rgba(97, 35, 74, 82));
}
QPushButton:hover {
    color: #ffe3e8;
    border-color: rgba(255, 147, 165, 220);
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 rgba(206, 63, 98, 150), stop:1 rgba(119, 48, 89, 115));
}
QPushButton:pressed {
    background-color: rgba(108, 32, 63, 130);
}
QPushButton:disabled {
    color: rgba(255, 201, 210, 105);
    border-color: rgba(255, 122, 145, 72);
    background-color: rgba(95, 45, 70, 70);
}
"""


class WorkerSignals(QObject):
    finished = Signal(object)
    failed = Signal(str)
    progress = Signal(str)


class Worker(QRunnable):
    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.signals = WorkerSignals()
        self.setAutoDelete(True)

    def run(self):
        try:
            result = self.fn(self.signals.progress.emit)
        except Exception as exc:  # noqa: BLE001 - report any worker error honestly
            LOGGER.exception("Background task failed")
            self.signals.failed.emit(str(exc) or type(exc).__name__)
        else:
            self.signals.finished.emit(result)


class TechBackground(QWidget):
    """Full-window backdrop: the rendered aurora/HUD artwork from the approved preview."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._pix = QPixmap(str(paths.asset_path("aurora_tech_bg.png")))

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        if not self._pix.isNull():
            p.drawPixmap(self.rect(), self._pix)
        else:
            grad = QLinearGradient(0, 0, self.width(), self.height())
            grad.setColorAt(0.0, QColor("#07091e"))
            grad.setColorAt(0.5, QColor("#0e1033"))
            grad.setColorAt(1.0, QColor("#0a102c"))
            p.fillRect(self.rect(), grad)
        p.end()


class GlassPanel(QFrame):
    """Translucent rounded card with a hairline border and HUD corner ticks."""

    def __init__(self, parent: QWidget | None = None, *, radius: float = 20.0, corners: bool = True):
        super().__init__(parent)
        self.radius = radius
        self.show_corners = corners
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFrameShape(QFrame.Shape.NoFrame)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, self.radius, self.radius)
        grad = QLinearGradient(r.topLeft(), r.bottomRight())
        grad.setColorAt(0.0, QColor(29, 30, 77, 190))
        grad.setColorAt(1.0, QColor(15, 17, 47, 180))
        p.fillPath(path, grad)
        p.setPen(QPen(QColor(163, 158, 255, 64), 1.0))
        p.drawPath(path)

        # violet-to-cyan hairline across the top, like lit glass edges
        line = QLinearGradient(r.left() + 24, 0, r.right() - 24, 0)
        line.setColorAt(0.0, QColor(192, 174, 255, 0))
        line.setColorAt(0.30, QColor(192, 174, 255, 190))
        line.setColorAt(0.70, QColor(106, 227, 255, 100))
        line.setColorAt(1.0, QColor(106, 227, 255, 0))
        edge = QPen(QBrush(line), 1.0)
        edge.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(edge)
        p.drawLine(QPointF(r.left() + 24, r.top() + 0.7), QPointF(r.right() - 24, r.top() + 0.7))

        if self.show_corners:
            p.setPen(QPen(QColor(118, 233, 255, 190), 1.0))
            x0, y0, ln = r.left() + 9, r.top() + 9, 12
            p.drawLine(QPointF(x0, y0), QPointF(x0 + ln, y0))
            p.drawLine(QPointF(x0, y0), QPointF(x0, y0 + ln))
            p.setPen(QPen(QColor(174, 147, 255, 160), 1.0))
            x1, y1 = r.right() - 9, r.bottom() - 9
            p.drawLine(QPointF(x1 - ln, y1), QPointF(x1, y1))
            p.drawLine(QPointF(x1, y1 - ln), QPointF(x1, y1))
        p.end()


class LogoMark(QWidget):
    """Gradient robot tile with a subtle orbital HUD ring."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(56, 56)
        self._logo = logo_pixmap(44)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = self.width() / 2, self.height() / 2
        rng = 26.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(151, 190, 255, 120))
        for i in range(58):
            angle = 2 * math.pi * i / 58
            p.drawEllipse(QPointF(cx + math.cos(angle) * rng, cy + math.sin(angle) * rng), 0.55, 0.55)
        p.setPen(QPen(QColor(131, 234, 255, 190), 0.8))
        p.drawLine(QPointF(cx, 0.5), QPointF(cx, 4.0))
        p.drawLine(QPointF(cx, self.height() - 4), QPointF(cx, self.height() - 0.5))
        p.drawLine(QPointF(0.5, cy), QPointF(4.0, cy))
        p.drawLine(QPointF(self.width() - 4, cy), QPointF(self.width() - 0.5, cy))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#96f0ff"))
        p.drawEllipse(QPointF(cx + 15.0, cy - 20.0), 1.4, 1.4)
        p.setBrush(QColor(174, 154, 255, 210))
        p.drawEllipse(QPointF(cx - 19.0, cy + 8.0), 1.0, 1.0)
        p.drawPixmap(QRectF(6, 6, 44, 44), self._logo, QRectF(self._logo.rect()))
        p.end()


class SignalBars(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(14, 10)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for i, (height, alpha) in enumerate(((4, 140), (6, 175), (8, 205), (10, 255))):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(131, 223, 255, alpha))
            p.drawRoundedRect(QRectF(i * 4, 10 - height, 2, height), 1, 1)
        p.end()


class GlassField(QFrame):
    """Rounded dark input shell with a small glowing accent bar."""

    def __init__(self, edit: QLineEdit, parent: QWidget | None = None):
        super().__init__(parent)
        self.edit = edit
        self.setFixedHeight(46)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(13, 0, 11, 0)
        self._layout.setSpacing(9)
        bar = QFrame(self)
        bar.setFixedSize(2, 20)
        bar.setStyleSheet(
            "background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, "
            "stop:0 rgba(190, 157, 255, 235), stop:1 rgba(104, 226, 255, 205)); "
            "border: none; border-radius: 1px;"
        )
        self._layout.addWidget(bar, 0, Qt.AlignmentFlag.AlignVCenter)
        edit.setParent(self)
        edit.setFrame(False)
        edit.setStyleSheet(
            "QLineEdit { background: transparent; border: none; padding: 0; margin: 0; color: #f3f1ff; }"
            "QLineEdit:disabled { color: rgba(222, 224, 255, 165); }"
        )
        pal = edit.palette()
        pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(176, 180, 232, 115))
        edit.setPalette(pal)
        self._layout.addWidget(edit, 1)
        edit.installEventFilter(self)

    def add_trailing(self, widget: QWidget) -> None:
        self._layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)

    def eventFilter(self, watched, event):  # noqa: N802
        if watched is self.edit and event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self.update()
        return super().eventFilter(watched, event)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, 11, 11)
        grad = QLinearGradient(r.topLeft(), r.bottomLeft())
        if self.edit.hasFocus():
            grad.setColorAt(0.0, QColor(15, 18, 50, 225))
            grad.setColorAt(1.0, QColor(17, 20, 54, 175))
            border = QColor(143, 232, 255, 170)
        else:
            grad.setColorAt(0.0, QColor(9, 12, 37, 195))
            grad.setColorAt(1.0, QColor(12, 14, 40, 135))
            border = QColor(144, 145, 255, 66)
        p.fillPath(path, grad)
        p.setPen(QPen(border, 1.0))
        p.drawPath(path)
        p.end()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"单纯科技 v{paths.APP_VERSION}")
        self.resize(778, 605)
        self.setMinimumSize(778, 605)
        icon_path = paths.asset_path("icon.icns" if sys.platform == "darwin" else "icon.ico")
        if not icon_path.exists():
            icon_path = paths.asset_path("icon.png")
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self._state: dict = load_state()
        self._cfg = read_effective_config()
        self._workers: set[Worker] = set()
        self._op_busy = False
        self._env_loading = False
        self._env_report: EnvReport | None = None
        self._suppress_events = False
        self._loading = False
        self.models: list[str] = []
        base = (self._cfg.base_url or "").strip()
        key = (self._cfg.api_key or "").strip()
        if base:
            self.models = models_for_current_base(self._state, base)

        self._build_ui()
        self._set_initial_values(base, key)
        self._connect_signals()
        self._refresh_url_state()
        self._set_env_loading_ui()
        QTimer.singleShot(100, self._refresh_environment)

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        self._root_bg = TechBackground(self)
        self.setCentralWidget(self._root_bg)
        root = QVBoxLayout(self._root_bg)
        root.setContentsMargins(34, 6, 34, 0)
        root.setSpacing(0)

        root.addWidget(self._build_topbar())
        root.addWidget(self._build_hero())

        self.main_card = GlassPanel(radius=20.0, corners=True)
        self._build_main_card(self.main_card)
        root.addWidget(self.main_card)
        root.addSpacing(12)

        self.env_card = GlassPanel(radius=18.0, corners=False)
        self._build_env_card(self.env_card)
        root.addWidget(self.env_card)
        root.addSpacing(16)
        root.addWidget(self._build_footer())
        root.addStretch(1)

    def _build_topbar(self) -> QWidget:
        bar = QWidget()
        bar.setFixedHeight(56)
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(9)

        logo = LogoMark(bar)
        row.addWidget(logo, 0, Qt.AlignmentFlag.AlignVCenter)

        brand = QVBoxLayout()
        brand.setContentsMargins(0, 0, 0, 0)
        brand.setSpacing(0)
        self.brand_name_label = _label("单纯科技", 20, 800, "#fbfaff")
        self.brand_tag_label = _label(
            "DANCHUN TECH · AI 配置中心", 8, 500, "rgba(187,191,255,140)",
            family=FONT_LATIN, spacing=1.65,
        )
        brand.addWidget(self.brand_name_label)
        brand.addSpacing(4)
        brand.addWidget(self.brand_tag_label)
        row.addLayout(brand)

        row.addSpacing(2)
        self.codex_pill = _make_pill(
            bar, "Codex 配置", height=28, radius=14, fg="#d0c5ff",
            bg="rgba(132,112,255,38)", border="rgba(168,144,255,84)",
            dot_color="#7be7ff", padding=11, font_px=10, weight=600,
        )
        row.addWidget(self.codex_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)

        self.save_pill = _make_pill(
            bar, "仅本机保存", height=28, radius=14, fg="#b5e9ff",
            bg="rgba(46,124,204,31)", border="rgba(121,222,255,46)",
            icon_name="lock", icon_color="#9ce8ff", icon_size=10, padding=10,
            font_px=10, weight=500,
        )
        row.addWidget(self.save_pill, 0, Qt.AlignmentFlag.AlignVCenter)

        self.reset_btn = QPushButton("恢复出厂设置")
        self.reset_btn.setProperty("role", "reset")
        self.reset_btn.setFixedHeight(30)
        self.reset_btn.setFont(font(11, 600))
        self.reset_btn.setIcon(icons.icon("rotate", "#ffb0bf", 12, 1.6))
        self.reset_btn.setIconSize(QSize(12, 12))
        self.reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_btn.setStyleSheet(_reset_button_css())
        row.addWidget(self.reset_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        return bar

    def _build_hero(self) -> QWidget:
        hero = QWidget()
        hero.setFixedHeight(62)
        row = QHBoxLayout(hero)
        row.setContentsMargins(0, 0, 0, 9)
        row.setSpacing(0)

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(0)
        eyebrow = _label(
            "CODEX / CUSTOM ENDPOINT", 8, 700, "rgba(177,164,255,220)",
            family=FONT_LATIN, spacing=2.2,
        )
        self.heading = GradientHeading("连接你自己的模型服务", pixel_size=29)
        left.addWidget(eyebrow)
        left.addSpacing(5)
        left.addWidget(self.heading)
        row.addLayout(left, 0)
        row.addStretch(1)

        signal_box = QWidget(hero)
        sl = QHBoxLayout(signal_box)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(6)
        sl.addWidget(SignalBars(signal_box), 0, Qt.AlignmentFlag.AlignVCenter)
        signal_label = _label(
            "AURORA LINK · LOCAL", 9, 500, "rgba(154,220,255,176)",
            family=FONT_MONO,
        )
        sl.addWidget(signal_label)
        row.addWidget(signal_box, 0, Qt.AlignmentFlag.AlignBottom)
        return hero

    def _build_main_card(self, card: GlassPanel) -> None:
        card.setFixedHeight(284)
        col = QVBoxLayout(card)
        col.setContentsMargins(20, 17, 20, 16)
        col.setSpacing(0)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(0)
        head.addWidget(_label("连接配置", 14, 700, "#f3f0ff"))
        head.addStretch(1)
        self.step_chip = _make_pill(
            card, "01 / 自定义接入", height=23, radius=12, fg="#c8c0ff",
            bg="rgba(145,118,255,31)", border="rgba(156,146,255,72)",
            dot_color="#77ecff", padding=9, font_px=8, weight=500,
        )
        head.addWidget(self.step_chip, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addLayout(head)
        col.addSpacing(11)

        # Base URL --------------------------------------------------------
        url_head = QHBoxLayout()
        url_head.setContentsMargins(0, 0, 0, 0)
        url_head.setSpacing(0)
        url_head.addWidget(_label("Base URL", 11, 600, "#e9e6ff"))
        url_head.addStretch(1)
        self.url_state = _label("等待填写", 10, 500, "rgba(181,186,234,190)")
        url_head.addWidget(self.url_state)
        col.addLayout(url_head)
        col.addSpacing(6)
        self.base_edit = QLineEdit(card)
        self.base_edit.setPlaceholderText("https://你的中转站/v1")
        self.base_edit.setFont(font(12, 500, FONT_LATIN, spacing=0.15))
        self.base_edit.setClearButtonEnabled(False)
        self.base_edit.setMinimumHeight(30)
        self.base_edit.setAccessibleName("Base URL")
        self.base_field = GlassField(self.base_edit, card)
        col.addWidget(self.base_field)
        col.addSpacing(16)

        # API Key ---------------------------------------------------------
        key_head = QHBoxLayout()
        key_head.setContentsMargins(0, 0, 0, 0)
        key_head.setSpacing(0)
        key_head.addWidget(_label("API Key", 11, 600, "#e9e6ff"))
        key_head.addStretch(1)
        self.key_note = _label("仅显示前 3 位与最后 3 位  MASKED", 9, 400, "rgba(181,186,234,189)")
        key_head.addWidget(self.key_note)
        col.addLayout(key_head)
        col.addSpacing(6)
        self.api_edit = ApiKeyEdit(card)
        self.api_edit.setPlaceholderText("sk-…")
        self.api_edit.setFont(font(12, 500, FONT_MONO))
        self.api_edit.setMinimumHeight(30)
        self.api_edit.setAccessibleName("API Key")
        self.api_edit.setToolTip("默认只显示前 3 位与最后 3 位；点击眼睛按钮才显示完整 Key")
        self.api_field = GlassField(self.api_edit, card)
        self.eye_btn = QPushButton(self.api_field)
        self.eye_btn.setProperty("role", "icon")
        self.eye_btn.setFixedSize(28, 28)
        self.eye_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.eye_btn.setIcon(icons.icon("eye", "rgba(159,166,223,255)", 16))
        self.eye_btn.setIconSize(QSize(16, 16))
        self.eye_btn.setToolTip("显示 / 隐藏完整 API Key")
        self.api_field.add_trailing(self.eye_btn)
        col.addWidget(self.api_field)
        col.addSpacing(16)

        actions = QHBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(0)
        actions.addStretch(1)
        self.install_btn = QPushButton("一键安装并配置")
        self.install_btn.setFont(font(12, 700))
        self.install_btn.setIcon(icons.icon("arrow_down", "#0a1434", 13, 1.9))
        self.install_btn.setIconSize(QSize(13, 13))
        self.install_btn.setFixedHeight(39)
        self.install_btn.setMinimumWidth(158)
        self.install_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.install_btn.setStyleSheet(_primary_button_css())
        self.install_btn.setDefault(True)
        actions.addWidget(self.install_btn)
        col.addLayout(actions)

    def _build_env_tile(self, parent: QWidget, key: str, title: str, icon_name: str) -> QFrame:
        tile = QFrame(parent)
        tile.setObjectName("EnvTile")
        tile.setFixedHeight(71)
        tile.setStyleSheet(
            "QFrame#EnvTile { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, "
            "stop:0 rgba(122,106,255,38), stop:1 rgba(51,126,204,20)); "
            "border: 1px solid rgba(159,153,255,46); "
            "border-left: 2px solid rgba(159,153,255,150); border-radius: 12px; }"
        )
        col = QVBoxLayout(tile)
        col.setContentsMargins(13, 9, 11, 10)
        col.setSpacing(0)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)
        icon = QLabel(tile)
        icon.setPixmap(icons.pixmap(icon_name, "rgba(155,179,255,178)", 12, 1.3))
        icon.setFixedSize(12, 12)
        icon.setStyleSheet("background: transparent; border: none;")
        top.addWidget(icon)
        top.addWidget(_label(title, 10, 400, "rgba(194,198,240,190)"))
        top.addStretch(1)
        col.addLayout(top)
        col.addStretch(1)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(5)
        check = _label("", 11, 700, "#93f0d2")
        state = _label("检测中…", 12, 700, "#ebf9ff")
        bottom.addWidget(check)
        bottom.addWidget(state)
        bottom.addStretch(1)
        col.addLayout(bottom)
        self.env_rows[key] = {"tile": tile, "check": check, "state": state}
        return tile

    def _build_env_card(self, card: GlassPanel) -> None:
        self.env_rows: dict[str, dict] = {}
        col = QVBoxLayout(card)
        col.setContentsMargins(20, 13, 20, 14)
        col.setSpacing(0)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(0)
        head.addWidget(_label("运行环境", 13, 700, "#f4f1ff"))
        head.addSpacing(7)
        head.addWidget(_label("LOCAL RUNTIME", 8, 500, "rgba(166,175,233,128)", family=FONT_MONO, spacing=0.8))
        head.addStretch(1)
        self.env_ready_label = _label("● 检测中…", 10, 500, "rgba(181,186,234,190)")
        head.addWidget(self.env_ready_label)
        head.addSpacing(11)
        self.env_refresh_btn = QPushButton("重新检测")
        self.env_refresh_btn.setFixedHeight(25)
        self.env_refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.env_refresh_btn.setFont(font(10, 500))
        self.env_refresh_btn.setIcon(icons.icon("refresh", "#8fe3ff", 11, 1.5))
        self.env_refresh_btn.setIconSize(QSize(11, 11))
        self.env_refresh_btn.setStyleSheet(
            "QPushButton { color: #a6e5ff; background: transparent; border: none; padding: 0 2px; }"
            "QPushButton:hover { color: #d7f5ff; }"
            "QPushButton:disabled { color: rgba(166,229,255,86); }"
        )
        head.addWidget(self.env_refresh_btn)
        col.addLayout(head)
        col.addSpacing(10)

        grid = QHBoxLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(7)
        for key, title, icon_name in (
            ("node", "Node.js", "node"),
            ("git", "Git", "branch"),
            ("npm", "npm", "npm"),
            ("codex", "Codex CLI", "terminal"),
        ):
            tile = self._build_env_tile(card, key, title, icon_name)
            grid.addWidget(tile, 1)
        col.addLayout(grid)

    def _build_footer(self) -> QWidget:
        footer = QWidget()
        row = QHBoxLayout(footer)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.footer_status = _label(FOOTER_DEFAULT, 10, 400, "rgba(177,184,237,146)")
        self.footer_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(self.footer_status, 1)

        lock = QLabel(footer)
        lock.setPixmap(icons.pixmap("lock", "rgba(143,228,255,178)", 10, 1.4))
        lock.setFixedSize(11, 11)
        lock.setStyleSheet("background: transparent; border: none;")
        row.addWidget(lock)
        row.addWidget(_label("配置与密钥仅保存在本机", 10, 400, "rgba(177,184,237,146)"))
        row.addWidget(_label("· config.toml 自动备份", 8, 400, "rgba(160,170,229,122)", family=FONT_MONO))
        return footer

    # ----------------------------------------------------------- signals
    def _connect_signals(self) -> None:
        self.base_edit.textChanged.connect(self._on_fields_changed)
        self.base_edit.returnPressed.connect(self._on_install_clicked)
        self.api_edit.returnPressed.connect(self._on_install_clicked)
        self.eye_btn.clicked.connect(self._toggle_key_visibility)
        self.install_btn.clicked.connect(self._on_install_clicked)
        self.reset_btn.clicked.connect(self._on_reset_clicked)
        self.env_refresh_btn.clicked.connect(self._refresh_environment)

    def _set_initial_values(self, base: str, key: str) -> None:
        self._suppress_events = True
        self.base_edit.setText(base)
        self.api_edit.setText(key)
        self._suppress_events = False
        self.api_edit.set_revealed(False)
        self.eye_btn.setIcon(icons.icon("eye", "rgba(159,166,223,255)", 16))

    # -------------------------------------------------------- field state
    def _refresh_url_state(self) -> None:
        raw = self.base_edit.text().strip()
        if not raw:
            self.url_state.setText("等待填写")
            self.url_state.setStyleSheet("color: rgba(181,186,234,190); background: transparent; border: none;")
            return
        try:
            normalize_base_url(raw)
        except ValueError:
            self.url_state.setText("格式有误")
            self.url_state.setStyleSheet("color: #ffb1ba; background: transparent; border: none;")
        else:
            self.url_state.setText("● 地址格式正确")
            self.url_state.setStyleSheet("color: #a6efd8; background: transparent; border: none;")

    def _on_fields_changed(self, *_: object) -> None:
        if self._suppress_events or self._loading:
            return
        self._refresh_url_state()

    def _toggle_key_visibility(self) -> None:
        revealed = not self.api_edit.is_revealed()
        self.api_edit.set_revealed(revealed)
        self.eye_btn.setIcon(icons.icon("eye_off" if revealed else "eye", "rgba(159,166,223,255)", 16))

    # ----------------------------------------------------------- feedback
    def _set_footer_default(self) -> None:
        self.footer_status.setText(FOOTER_DEFAULT)
        self.footer_status.setStyleSheet("color: rgba(177,184,237,146); background: transparent; border: none;")

    def _set_footer_status(self, text: str, *, color: str = "rgba(190,224,255,190)") -> None:
        display = (text or "").replace("\r", " ").replace("\n", " ").strip()
        fm = QFontMetrics(self.footer_status.font())
        width = max(100, self.footer_status.width() - 4)
        if fm.horizontalAdvance(display) > width:
            display = fm.elidedText(display, Qt.TextElideMode.ElideRight, width)
        self.footer_status.setText(display)
        self.footer_status.setStyleSheet(f"color: {color}; background: transparent; border: none;")

    # ----------------------------------------------------------- workers
    def _start_worker(self, fn, on_done, on_error=None, on_progress=None) -> None:
        if self._op_busy:
            return
        self._op_busy = True
        self._set_busy_ui(True)
        worker = Worker(fn)
        self._workers.add(worker)
        if on_progress is not None:
            worker.signals.progress.connect(on_progress)

        def done(result):
            self._workers.discard(worker)
            self._op_busy = False
            self._set_busy_ui(False)
            try:
                on_done(result)
            except Exception:
                LOGGER.exception("Finishing background task failed")
                self._set_footer_default()
                show_notice(self, "操作未完全完成", "处理结果时出现错误，请查看日志或重试。", kind="error")

        def failed(message):
            self._workers.discard(worker)
            self._op_busy = False
            self._set_busy_ui(False)
            try:
                if on_error is not None:
                    on_error(message)
                else:
                    show_notice(self, "操作失败", "后台操作未能完成。", kind="error", detail=str(message))
            except Exception:
                LOGGER.exception("Reporting background error failed")

        worker.signals.finished.connect(done)
        worker.signals.failed.connect(failed)
        QThreadPool.globalInstance().start(worker)

    def _set_busy_ui(self, busy: bool) -> None:
        widgets = [
            self.base_edit, self.api_edit, self.install_btn, self.reset_btn,
            self.eye_btn, self.env_refresh_btn,
        ]
        for widget in widgets:
            widget.setEnabled(not busy)
        if not busy:
            self.env_refresh_btn.setEnabled(not self._env_loading)
        self._op_busy = busy
        if busy:
            QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        else:
            QApplication.restoreOverrideCursor()

    def _validation_error(self) -> str | None:
        raw = self.base_edit.text().strip()
        if not raw:
            return "请先填写 Base URL。"
        try:
            normalize_base_url(raw)
        except ValueError as exc:
            return str(exc)
        if not self.api_edit.text().strip():
            return "请先填写 API Key。"
        return None

    # ------------------------------------------------------------ actions
    def _on_install_clicked(self) -> None:
        if self._op_busy:
            return
        error = self._validation_error()
        if error:
            show_notice(self, "无法开始安装与配置", error, kind="warn")
            return
        base_raw = self.base_edit.text().strip()
        key = self.api_edit.text().strip()
        self.install_btn.setText("安装中…")
        self._set_footer_status("正在检查运行环境…")

        def job(progress):
            report = ensure_dependencies(progress=progress)
            if not report.ok:
                return {"env": report, "fetch": None}
            progress("正在读取中转站模型列表…")
            fetch = fetch_models(base_raw, key, timeout=25.0)
            return {"env": report, "fetch": fetch}

        self._start_worker(job, self._on_install_done, on_error=self._on_install_error, on_progress=self._set_footer_status)

    def _on_install_error(self, message: str) -> None:
        self.install_btn.setText("一键安装并配置")
        self._set_footer_default()
        show_notice(self, "安装并配置失败", message, kind="error")

    def _on_install_done(self, payload: dict) -> None:
        self.install_btn.setText("一键安装并配置")
        self._set_footer_default()
        report = payload["env"]
        self._apply_env_report(report.env)
        if not report.ok:
            show_notice(
                self, "运行环境尚未就绪", report.message, kind="error",
                detail="请检查网络，或手动安装缺少的组件后点击「重新检测」。",
            )
            return
        fetch = payload.get("fetch")
        if fetch is None or not fetch.ok:
            err = getattr(fetch, "error", "获取模型失败") if fetch is not None else "未能读取模型"
            self._set_footer_status(err, color="#ffb1ba")
            show_notice(
                self, "环境已就绪，但读取模型列表失败", err, kind="error",
                detail="环境已配置好；请修正 Base URL / API Key 后重新点击「一键安装并配置」。",
            )
            return
        models = list(fetch.models)
        key = self.api_edit.text().strip()
        save = save_codex_config(
            fetch.base_url, key, "", models,
            state_updates={
                "last_test_ok": None, "last_test_message": "", "last_test_model": "",
                "last_test_base_url": "", "last_test_at": None, "last_test_latency_ms": None,
                "verified_at": None, "verification_total": 0, "excluded_models": [], "verified_key_hash": "",
            },
        )
        if not save.ok:
            self._set_footer_status(save.message, color="#ffb1ba")
            show_notice(self, "一键安装并配置未完成", save.message, kind="error")
            return
        self._suppress_events = True
        self.base_edit.setText(save.normalized_base_url)
        self._suppress_events = False
        self.models = models
        self._state = load_state()
        self._refresh_url_state()
        detail_lines = [
            f"运行环境：{report.env.ready} / {report.env.total} 就绪",
            f"已读取并导入 {len(models)} 个模型",
            "默认模型：不设置（沿用 Codex 当前选择）",
            f"配置：{save.config_path}",
            f"模型目录：{save.catalog_path}",
        ]
        if save.backup_dir:
            detail_lines.append(f"备份：{save.backup_dir}")
        detail_lines += [f"提示：{warning}" for warning in save.warnings]
        show_notice(
            self, "一键安装成功",
            "请完全退出 ChatGPT 并重新打开桌面应用。\n可选择 ChatGPT 新建聊天进行验证。",
            kind="success", detail="\n".join(detail_lines).strip(),
        )

    def _on_reset_clicked(self) -> None:
        if self._op_busy:
            return
        if not ask_confirm(
            self, "恢复 Codex 出厂设置",
            "将清空 Codex 用户配置，恢复客户端默认设置，并清除 API 密钥、地址和模型环境变量。\n"
            "当前配置会自动备份，登录凭据和聊天记录保留。\n\n"
            "请先完全退出 Codex 和 CC Switch。确定恢复？",
            confirm_text="确定", cancel_text="取消", danger=True, kind="question",
        ):
            return
        result = reset_factory_settings()
        if not result.ok:
            show_notice(self, "恢复出厂设置失败", result.message, kind="error")
            return
        self._loading = True
        self._suppress_events = True
        self.base_edit.clear()
        self.api_edit.clear()
        self._suppress_events = False
        self._loading = False
        self.models = []
        self._state = default_state()
        self._set_initial_values("", "")
        self._refresh_url_state()
        self._set_footer_default()
        self._set_env_loading_ui()
        if not self._env_loading:
            self._refresh_environment()
        backup_file = ""
        if result.backup_dir:
            candidate = Path(result.backup_dir) / "config.toml"
            backup_file = str(candidate) if candidate.exists() else result.backup_dir
        message = "已恢复 Codex 默认配置，并清除用户级 API 环境变量。"
        if backup_file:
            message += f"\n\n恢复前配置备份：\n{backup_file}"
        message += "\n\n请完全退出并重新打开 Codex。"
        show_notice(self, "恢复完成", message, kind="success", confirm_text="确定")

    # ------------------------------------------------------- environment
    def _apply_env_report(self, report: EnvReport) -> None:
        self._env_report = report
        self._env_loading = False
        self.env_refresh_btn.setEnabled(not self._op_busy)
        by_key = {item.key: item for item in report.items}
        ok_text = {"node": "已安装", "git": "已安装", "npm": "正常", "codex": "已就绪"}
        for key, widgets in self.env_rows.items():
            item = by_key.get(key)
            if item is None:
                continue
            if item.found:
                widgets["check"].setText("✓")
                widgets["check"].setStyleSheet("color: #93f0d2; background: transparent; border: none;")
                widgets["state"].setText(ok_text.get(key, "已就绪"))
                widgets["state"].setStyleSheet("color: #ebf9ff; background: transparent; border: none;")
                widgets["tile"].setToolTip(f"{item.label} {item.version or ''}\n{item.path}".strip())
            else:
                widgets["check"].setText("✕")
                widgets["check"].setStyleSheet("color: #ffb1ba; background: transparent; border: none;")
                widgets["state"].setText("未安装")
                widgets["state"].setStyleSheet("color: #ffb1ba; background: transparent; border: none;")
                widgets["tile"].setToolTip(item.error or "未检测到")
        ready = report.ready == report.total
        self.env_ready_label.setText(f"●  {report.ready} / {report.total} 就绪")
        self.env_ready_label.setStyleSheet(
            f"color: {'#a4efd6' if ready else '#ffb1ba'}; background: transparent; border: none;"
        )

    def _set_env_loading_ui(self) -> None:
        self.env_ready_label.setText("● 检测中…")
        self.env_ready_label.setStyleSheet("color: rgba(181,186,234,190); background: transparent; border: none;")
        for widgets in self.env_rows.values():
            widgets["check"].setText("")
            widgets["state"].setText("检测中…")
            widgets["state"].setStyleSheet("color: rgba(220,220,255,150); background: transparent; border: none;")
            widgets["tile"].setToolTip("正在检测本机运行环境")

    def _refresh_environment(self) -> None:
        if self._env_loading or self._op_busy:
            return
        self._env_loading = True
        self.env_refresh_btn.setEnabled(False)
        self._set_env_loading_ui()

        def done(report):
            self._apply_env_report(report)

        def failed(message):
            self._env_loading = False
            self.env_refresh_btn.setEnabled(not self._op_busy)
            self.env_ready_label.setText("● 检测失败")
            self.env_ready_label.setStyleSheet("color: #ffb1ba; background: transparent; border: none;")
            for widgets in self.env_rows.values():
                widgets["state"].setText("检测失败")
                widgets["state"].setStyleSheet("color: #ffb1ba; background: transparent; border: none;")
            LOGGER.warning("Environment check failed: %s", message)

        worker = Worker(lambda progress: detect_environment())
        self._workers.add(worker)
        worker.signals.finished.connect(lambda result: (self._workers.discard(worker), done(result)))
        worker.signals.failed.connect(lambda message: (self._workers.discard(worker), failed(message)))
        QThreadPool.globalInstance().start(worker)

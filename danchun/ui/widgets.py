"""Custom painted widgets for the Aurora Glass interface."""
from __future__ import annotations

import random

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QIcon,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from . import icons
from .theme import CYAN, DANGER, DIM, FAINT, FONT_UI, MUTED, PURPLE, TEXT, TEXT_SOFT, WARN, font, primary_button_style


def repolish(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


def make_label(text: str = "", *, size: int = 13, weight: int = 500, color: str = TEXT,
               family: str = FONT_UI, spacing: float | None = None, word_wrap: bool = False) -> QLabel:
    label = QLabel(text)
    label.setFont(font(size, weight, family, spacing=spacing))
    label.setStyleSheet(f"color: {color}; background: transparent;")
    label.setWordWrap(word_wrap)
    return label


def make_button(text: str, role: str, *, size: int = 13, weight: int = 700, height: int = 40,
                icon_name: str | None = None, icon_color: str = TEXT) -> QPushButton:
    button = QPushButton(text)
    button.setProperty("role", role)
    if role == "primary":
        button.setStyleSheet(primary_button_style())
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFont(font(size, weight))
    if icon_name:
        button.setIcon(icons.icon(icon_name, icon_color, 18))
        button.setIconSize(QSize(17, 17))
    if height:
        button.setFixedHeight(height)
    return button


def draw_robot(painter: QPainter, rect: QRectF, color: str = "#ffffff", size: int = 27) -> None:
    pix = icons.pixmap("robot", color, size, 1.75, dpr=2.0)
    x = rect.center().x() - pix.width() / pix.devicePixelRatio() / 2
    y = rect.center().y() - pix.height() / pix.devicePixelRatio() / 2
    painter.drawPixmap(QPointF(x, y), pix)


def logo_pixmap(size: int) -> QPixmap:
    """The 单纯科技 gradient tile + robot mark, at 2x for crisp drawing."""
    dpr = 2.0
    pix = QPixmap(int(size * dpr), int(size * dpr))
    pix.fill(Qt.GlobalColor.transparent)
    pix.setDevicePixelRatio(dpr)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    rect = QRectF(0.5, 0.5, size - 1, size - 1)
    path = QPainterPath()
    path.addRoundedRect(rect, size * 0.31, size * 0.31)
    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor("#9a82ff"))
    grad.setColorAt(0.45, QColor("#6b6cff"))
    grad.setColorAt(1.0, QColor("#3cd3f5"))
    p.fillPath(path, grad)
    # Subtle top highlight edge
    p.setPen(QPen(QColor(255, 255, 255, 48), max(1.0, size * 0.02)))
    p.drawPath(path)
    robot_color = "#ffffff"
    robot = icons.pixmap("robot", robot_color, int(round(size * 0.90)), 1.75, dpr=2.0)
    # The robot glyph sits slightly above the centre of its SVG viewBox; nudge
    # it down so a large, full-width mark still looks optically centred.
    robot_w = robot.width() / robot.devicePixelRatio()
    robot_h = robot.height() / robot.devicePixelRatio()
    nudge_y = robot_h * (0.5 - 10.45 / 24)
    p.drawPixmap(
        QPointF((size - robot_w) / 2, (size - robot_h) / 2 + nudge_y),
        robot,
    )
    p.end()
    return pix


class GlassCard(QFrame):
    def __init__(self, parent: QWidget | None = None, *, radius: float = 25.0, accent: bool = False):
        super().__init__(parent)
        self.radius = radius
        self.accent = accent
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFrameShape(QFrame.Shape.NoFrame)

    def paintEvent(self, event):  # noqa: N802 (Qt API)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, self.radius, self.radius)
        grad = QLinearGradient(r.topLeft(), r.bottomRight())
        grad.setColorAt(0.0, QColor(255, 255, 255, 27))
        grad.setColorAt(0.40, QColor(255, 255, 255, 14))
        grad.setColorAt(1.0, QColor(16, 14, 54, 94))
        p.fillPath(path, grad)
        p.setPen(QPen(QColor(255, 255, 255, 35), 1.0))
        p.drawPath(path)
        if self.accent:
            left = 35.0
            width = 230.0
            glow = QLinearGradient(left, 0, left + width, 0)
            glow.setColorAt(0.0, QColor("#8fe8ff"))
            glow.setColorAt(0.55, QColor("#9a87ff"))
            glow.setColorAt(1.0, QColor(154, 135, 255, 0))
            pen = QPen(glow, 2.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLine(QPointF(left, 1.4), QPointF(left + width, 1.4))
        p.end()


class ProbeCard(GlassCard):
    """Bottom-right status card; its tint reflects connection test state."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent, radius=24.0)
        self.tone = "idle"
        self.setMinimumHeight(154)

    def set_tone(self, tone: str) -> None:
        if tone != self.tone:
            self.tone = tone
            self.update()

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, self.radius, self.radius)
        grad = QLinearGradient(r.topLeft(), r.bottomRight())
        if self.tone == "error":
            grad.setColorAt(0.0, QColor(116, 47, 82, 172))
            grad.setColorAt(0.55, QColor(69, 35, 78, 145))
            grad.setColorAt(1.0, QColor(38, 20, 57, 160))
            border = QColor(255, 160, 174, 88)
        elif self.tone == "success":
            grad.setColorAt(0.0, QColor(120, 100, 255, 96))
            grad.setColorAt(0.52, QColor(47, 155, 255, 53))
            grad.setColorAt(1.0, QColor(255, 112, 204, 45))
            border = QColor(172, 165, 255, 92)
        elif self.tone == "busy":
            grad.setColorAt(0.0, QColor(120, 100, 255, 76))
            grad.setColorAt(1.0, QColor(47, 155, 255, 46))
            border = QColor(172, 165, 255, 70)
        else:
            grad.setColorAt(0.0, QColor(120, 100, 255, 58))
            grad.setColorAt(0.52, QColor(47, 155, 255, 34))
            grad.setColorAt(1.0, QColor(255, 112, 204, 30))
            border = QColor(172, 165, 255, 55)
        p.fillPath(path, grad)
        p.setPen(QPen(border, 1.0))
        p.drawPath(path)
        # soft light in the top-right corner
        glow = QRadialGradient(QPointF(r.right() - 55, r.top() - 25), 150)
        glow.setColorAt(0.0, QColor(137, 231, 255, 55 if self.tone == "success" else 34))
        glow.setColorAt(1.0, QColor(137, 231, 255, 0))
        p.fillPath(path, glow)
        p.end()


class AuroraBackground(QWidget):
    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = max(1, self.width()), max(1, self.height())
        rect = QRectF(0, 0, w, h)
        base = QLinearGradient(0, 0, w, h)
        base.setColorAt(0.0, QColor("#08091d"))
        base.setColorAt(0.55, QColor("#0d0c2c"))
        base.setColorAt(1.0, QColor("#09091e"))
        p.fillRect(rect, base)

        def glow(cx: float, cy: float, rx: float, ry: float, col: str, alpha: int) -> None:
            g = QRadialGradient(QPointF(cx, cy), max(rx, ry))
            c = QColor(col)
            c.setAlpha(alpha)
            g.setColorAt(0.0, c)
            end = QColor(col)
            end.setAlpha(0)
            g.setColorAt(1.0, end)
            p.save()
            p.translate(cx, cy)
            p.scale(1.0, ry / max(rx, ry))
            p.translate(-cx, -cy)
            p.fillRect(rect, g)
            p.restore()

        glow(w * 0.06, -h * 0.04, w * 0.50, h * 0.60, "#6b56ff", 125)
        glow(w * 0.99, -h * 0.03, w * 0.45, h * 0.58, "#28c6ff", 54)
        glow(w * 0.68, h * 1.05, w * 0.47, h * 0.58, "#ff58c9", 64)
        glow(w * 0.08, h * 0.10, w * 0.28, h * 0.36, "#7d6dff", 40)
        glow(w * 0.95, h * 0.18, w * 0.30, h * 0.34, "#45dcff", 23)

        # thin orbital rings at the top-right, echoing the aurora-glass mockup
        for offset, alpha in ((0, 20), (62, 11), (124, 7)):
            p.setPen(QPen(QColor(210, 205, 255, alpha), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(w - 190, -160), 340 + offset, 340 + offset)

        # a sparse field of tiny stars for depth
        rng = random.Random(1707)
        p.setPen(Qt.PenStyle.NoPen)
        for _ in range(38):
            x = rng.random() * w
            y = rng.random() * h * 0.72
            r = 0.5 + rng.random() * 0.8
            c = QColor(225, 225, 255, 22 + rng.randint(0, 25))
            p.setBrush(c)
            p.drawEllipse(QPointF(x, y), r, r)
        p.end()


class GradientHeading(QWidget):
    def __init__(self, text: str, parent: QWidget | None = None, *, pixel_size: int = 40):
        super().__init__(parent)
        self.text = text
        self._font = font(pixel_size, 800)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        fm = QFontMetrics(self._font)
        self.setMinimumHeight(fm.height() + 4)
        self.setMaximumHeight(fm.height() + 6)

    def sizeHint(self) -> QSize:  # noqa: N802
        fm = QFontMetrics(self._font)
        return QSize(fm.horizontalAdvance(self.text) + 4, fm.height() + 4)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        fm = QFontMetrics(self._font)
        path = QPainterPath()
        path.addText(0, fm.ascent() + 2, self._font, self.text)
        grad = QLinearGradient(0, 0, max(1, fm.horizontalAdvance(self.text)), 0)
        grad.setColorAt(0.0, QColor("#ffffff"))
        grad.setColorAt(0.45, QColor("#f1edff"))
        grad.setColorAt(0.72, QColor("#cfc8ff"))
        grad.setColorAt(1.0, QColor("#92e5ff"))
        p.fillPath(path, grad)
        p.end()


class FlowLayout(QLayout):
    """A wrapping layout used for the model chips (Qt's FlowLayout example)."""

    def __init__(self, parent: QWidget | None = None, h_spacing: int = 7, v_spacing: int = 7):
        super().__init__(parent)
        self._items = []
        self._h = h_spacing
        self._v = v_spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):  # noqa: N802
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):  # noqa: N802
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self):  # noqa: N802
        return True

    def heightForWidth(self, width):  # noqa: N802
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):  # noqa: N802
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self):  # noqa: N802
        return self.minimumSize()

    def minimumSize(self):  # noqa: N802
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        margins = self.contentsMargins()
        effective = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x = effective.x()
        y = effective.y()
        line_height = 0
        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + self._h
            if next_x - self._h > effective.right() and line_height > 0:
                x = effective.x()
                y += line_height + self._v
                line_height = 0
                next_x = x + hint.width() + self._h
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())
        return y + line_height - effective.y()


class ChipFlow(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.flow = FlowLayout(self, 7, 7)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(29)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._update_height()

    def _update_height(self) -> None:
        h = self.flow.heightForWidth(max(1, self.width()))
        h = max(29, h)
        if self.minimumHeight() != h:
            self.setMinimumHeight(h)
            self.setMaximumHeight(h)

    def clear(self) -> None:
        while self.flow.count():
            item = self.flow.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._update_height()


class SegmentedProgress(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.values: list[bool] = []
        self.setFixedHeight(4)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_values(self, values: list[bool]) -> None:
        self.values = list(values)
        self.update()

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        n = max(1, len(self.values))
        gap = 5.0
        w = (self.width() - gap * (n - 1)) / n
        for i, ok in enumerate(self.values):
            rect = QRectF(i * (w + gap), 0, w, 4)
            if ok:
                grad = QLinearGradient(rect.topLeft(), rect.topRight())
                grad.setColorAt(0.0, QColor("#8a7bff"))
                grad.setColorAt(1.0, QColor("#63dcff"))
                p.setBrush(grad)
            else:
                p.setBrush(QColor(255, 255, 255, 28))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(rect, 2, 2)
        p.end()


class InputFrame(QFrame):
    """Rounded glass field frame with an icon, line edit and optional trailing widget."""

    def __init__(
        self, parent: QWidget | None = None, *, leading: str = "",
        leading_color: str = "rgba(198, 201, 255, 168)", height: int = 57,
        line_edit_cls: type[QLineEdit] = QLineEdit,
    ):
        super().__init__(parent)
        self.setObjectName("InputFrame")
        self.setFixedHeight(height)
        self.setProperty("focused", False)
        self.setProperty("accent", False)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(15, 0, 15, 0)
        self._layout.setSpacing(9)
        self.leading_icon: QLabel | None = None
        if leading:
            self.leading_icon = QLabel()
            self.leading_icon.setFixedSize(19, 19)
            self.leading_icon.setStyleSheet("background: transparent;")
            self.leading_icon.setPixmap(icons.pixmap(leading, leading_color, 18))
            self._layout.addWidget(self.leading_icon)
        self.line_edit = line_edit_cls()
        self.line_edit.setFrame(False)
        self.line_edit.installEventFilter(self)
        self.line_edit.setMinimumHeight(height - 2)
        self.line_edit.setStyleSheet("background: transparent; border: none; padding: 0; margin: 0;")
        pal = self.line_edit.palette()
        pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(190, 194, 255, 95))
        self.line_edit.setPalette(pal)
        self._layout.addWidget(self.line_edit, 1)
        self.setFocusProxy(self.line_edit)

    def eventFilter(self, watched, event):  # noqa: N802
        if watched is self.line_edit and event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self.setProperty("focused", event.type() == QEvent.Type.FocusIn)
            repolish(self)
        return super().eventFilter(watched, event)

    def set_accent(self, accent: bool) -> None:
        if bool(self.property("accent")) != bool(accent):
            self.setProperty("accent", bool(accent))
            repolish(self)

    def add_trailing(self, widget: QWidget) -> None:
        self._layout.addWidget(widget)


def mask_api_key(value: str) -> str:
    """Show only the first and last three characters of an API key."""
    text = (value or "").strip()
    if not text:
        return ""
    if len(text) <= 6:
        if len(text) <= 2:
            return "•" * len(text)
        return text[0] + "•" * (len(text) - 2) + text[-1]
    return text[:3] + "•" * 10 + text[-3:]


class ApiKeyEdit(QLineEdit):
    """A line edit that displays a partially masked key while not being edited.

    The real value stays in the QLineEdit; a transparent-for-mouse label paints
    only the first/last three characters at rest. Focusing the field (or using
    the eye toggle) reveals the full key for editing.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._revealed = False
        self._mask_label = QLabel(self)
        self._mask_label.setObjectName("MaskedApiKey")
        self._mask_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._mask_label.setTextFormat(Qt.TextFormat.PlainText)
        self._mask_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self._mask_label.setStyleSheet("background: transparent; color: #f2f1ff; border: none;")
        self._mask_label.setFont(self.font())
        self._mask_label.hide()
        self.textChanged.connect(self._refresh_display)
        self._apply_visibility()

    def masked_display(self) -> str:
        return mask_api_key(self.text())

    def is_revealed(self) -> bool:
        return self._revealed

    def set_revealed(self, revealed: bool) -> None:
        self._revealed = bool(revealed)
        self._apply_visibility()

    def _can_show_full(self) -> bool:
        # Focusing, selecting or copying must never reveal the middle of the
        # key. Only the explicit eye toggle may show the complete value.
        return self._revealed

    def _apply_visibility(self) -> None:
        if self._can_show_full():
            if self.echoMode() != QLineEdit.EchoMode.Normal:
                self.setEchoMode(QLineEdit.EchoMode.Normal)
            self._mask_label.hide()
            return
        if self.echoMode() != QLineEdit.EchoMode.NoEcho:
            self.setEchoMode(QLineEdit.EchoMode.NoEcho)
        self._refresh_display()

    def _refresh_display(self, *_: object) -> None:
        if self._can_show_full():
            self._mask_label.hide()
            return
        masked = self.masked_display()
        self._mask_label.setText(masked)
        self._mask_label.setGeometry(self.rect())
        self._mask_label.setVisible(bool(masked))
        if masked:
            self._mask_label.raise_()

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        self._apply_visibility()

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self._apply_visibility()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._mask_label.setGeometry(self.rect())

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._mask_label.setFont(self.font())
            self._mask_label.setGeometry(self.rect())

    def copy(self) -> None:
        """Copy the masked form unless the full key is deliberately revealed."""
        if self._revealed:
            super().copy()
            return
        masked = self.masked_display()
        if masked:
            clipboard = QGuiApplication.clipboard()
            if clipboard is not None:
                clipboard.setText(masked)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.matches(QKeySequence.StandardKey.Copy):
            self.copy()
            event.accept()
            return
        if not self._revealed and event.matches(QKeySequence.StandardKey.Cut):
            event.accept()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = QMenu(self)
        paste_action = menu.addAction("粘贴")
        paste_action.triggered.connect(self.paste)
        copy_action = menu.addAction("复制完整 Key" if self._revealed else "复制脱敏 Key")
        if self._revealed:
            copy_action.triggered.connect(self._copy_full)
        else:
            copy_action.triggered.connect(self.copy)
        menu.addSeparator()
        select_action = menu.addAction("全选")
        select_action.triggered.connect(self.selectAll)
        menu.exec(event.globalPos())

    def _copy_full(self) -> None:
        self.selectAll()
        super().copy()


class ClickableValueLabel(QLabel):
    """Small label that opens the full model list when clicked."""

    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

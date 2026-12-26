"""Glass-style modal dialogs."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import icons
from .theme import DANGER, DIM, GREEN, MUTED, TEXT, TEXT_SOFT, WARN, font, primary_button_style
from .widgets import GlassCard, make_label


class GlassDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        message: str,
        *,
        kind: str = "info",
        detail: str = "",
        confirm_text: str = "好的",
        cancel_text: str | None = None,
        danger: bool = False,
    ):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        self.card = QFrame()
        self.card.setObjectName("DialogCard")
        outer.addWidget(self.card)
        layout = QVBoxLayout(self.card)
        layout.setContentsMargins(28, 25, 28, 23)
        layout.setSpacing(0)

        head = QHBoxLayout()
        head.setSpacing(10)
        accent = {"error": DANGER, "warn": WARN, "success": GREEN, "question": "#8fc7ff"}.get(kind, "#b2a8ff")
        mark = QLabel()
        mark.setFixedSize(20, 20)
        icon_name = "alert" if kind in ("error", "warn") else ("check" if kind == "success" else ("question" if kind == "question" else "info"))
        mark.setPixmap(icons.pixmap(icon_name, accent, 19, 2.0))
        mark.setStyleSheet("background: transparent;")
        head.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
        title_label = QLabel(title)
        title_label.setFont(font(19, 800))
        title_label.setStyleSheet(f"color: {TEXT}; background: transparent;")
        title_label.setWordWrap(True)
        head.addWidget(title_label, 1)
        layout.addLayout(head)
        layout.addSpacing(14)

        msg = QLabel(message)
        msg.setFont(font(13, 500))
        msg.setStyleSheet("color: rgba(232, 231, 255, 220); background: transparent;")
        msg.setWordWrap(True)
        msg.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(msg)
        if detail:
            layout.addSpacing(11)
            det = QLabel(detail)
            det.setFont(font(11.5, 400))
            det.setStyleSheet("color: rgba(198, 201, 255, 140); background: transparent;")
            det.setWordWrap(True)
            det.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(det)
        layout.addSpacing(22)

        row = QHBoxLayout()
        row.addStretch(1)
        if cancel_text is not None:
            cancel = QPushButton(cancel_text)
            cancel.setProperty("role", "dialogSecondary")
            cancel.setFont(font(13, 600))
            cancel.setFixedHeight(40)
            cancel.setCursor(Qt.CursorShape.PointingHandCursor)
            cancel.clicked.connect(self.reject)
            row.addWidget(cancel)
            row.addSpacing(9)
        confirm = QPushButton(confirm_text)
        confirm.setProperty("role", "dialogDanger" if danger else "dialogPrimary")
        if not danger:
            confirm.setStyleSheet(primary_button_style(radius=10, padding=16))
        confirm.setFont(font(13, 700))
        confirm.setFixedHeight(40)
        confirm.setCursor(Qt.CursorShape.PointingHandCursor)
        confirm.setDefault(True)
        confirm.clicked.connect(self.accept)
        row.addWidget(confirm)
        layout.addLayout(row)
        self.setMinimumWidth(440)
        self.setMaximumWidth(590)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.adjustSize()
        parent = self.parentWidget()
        if parent is not None:
            center = parent.window().frameGeometry().center()
            self.move(center.x() - self.width() // 2, center.y() - self.height() // 2)


def show_notice(parent: QWidget | None, title: str, message: str, *, kind: str = "info", detail: str = "", confirm_text: str = "确定") -> None:
    GlassDialog(parent, title, message, kind=kind, detail=detail, confirm_text=confirm_text).exec()


def ask_confirm(parent: QWidget | None, title: str, message: str, *, detail: str = "", confirm_text: str = "确认", cancel_text: str = "取消", danger: bool = False, kind: str | None = None) -> bool:
    dialog = GlassDialog(parent, title, message, kind=kind or ("warn" if danger else "info"), detail=detail, confirm_text=confirm_text, cancel_text=cancel_text, danger=danger)
    return dialog.exec() == QDialog.DialogCode.Accepted

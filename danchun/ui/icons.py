"""Small line icons rendered from SVG so they stay crisp on high-DPI screens."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

ICONS: dict[str, str] = {
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.7 2.9 4.1 5.9 4.1 9s-1.4 6.1-4.1 9M12 3C9.3 5.9 7.9 8.9 7.9 12s1.4 6.1 4.1 9"/>',
    "key": '<circle cx="7.5" cy="15.5" r="4.5"/><path d="M10.8 12.2 20.5 2.5M17 6l2.4 2.4M14.2 8.8l2.2 2.2"/>',
    "cube": '<path d="M12 2.8 20.5 7.5v9L12 21.2 3.5 16.5v-9L12 2.8Z"/><path d="M3.5 7.5 12 12.2l8.5-4.7M12 12.2v9"/>',
    "eye": '<path d="M2.2 12S5.8 5.7 12 5.7 21.8 12 21.8 12 18.2 18.3 12 18.3 2.2 12 2.2 12Z"/><circle cx="12" cy="12" r="3"/>',
    "eye_off": '<path d="M3 3l18 18"/><path d="M10.6 5.8c.5-.1.9-.1 1.4-.1 6.2 0 9.8 6.3 9.8 6.3a16.4 16.4 0 0 1-2.5 3.4M6.4 6.7C3.8 8.6 2.2 12 2.2 12s3.6 6.3 9.8 6.3c1.6 0 3.1-.4 4.4-1.1"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7"/>',
    "refresh": '<path d="M20 11.2a8 8 0 0 0-14.5-3.4L4 10"/><path d="M4 5.2V10h4.8"/><path d="M4 12.8a8 8 0 0 0 14.5 3.4L20 14"/><path d="M20 18.8V14h-4.8"/>',
    "arrow_down": '<path d="M12 3.5v12.2"/><path d="m7 11 5 5 5-5"/><path d="M5 20.5h14"/>',
    "lock": '<rect x="4.5" y="10.5" width="15" height="10.5" rx="2.5"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/>',
    "shield": '<path d="M12 2.8 20 6v5.1c0 4.8-3.1 8.3-8 10.1-4.9-1.8-8-5.3-8-10.1V6l8-3.2Z"/><path d="m8.5 12 2.3 2.3 4.7-4.8"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.2"/><path d="M12 7.5h.01"/>',
    "chevron": '<path d="m6.5 9.5 5.5 5.5 5.5-5.5"/>',
    "rotate": '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
    "robot": '<path d="M12 2.8v3.4"/><circle cx="12" cy="2.8" r="1.2" fill="currentColor" stroke="none"/><rect x="4.2" y="6.2" width="15.6" height="13.1" rx="4.2"/><path d="M2.2 11.3v3.6M21.8 11.3v3.6"/><circle cx="9.2" cy="11.8" r="1.25" fill="currentColor" stroke="none"/><circle cx="14.8" cy="11.8" r="1.25" fill="currentColor" stroke="none"/><path d="M9.2 15.4c1.6 1.25 4 1.25 5.6 0"/>',
    "alert": '<path d="M12 3.2 22 20H2L12 3.2Z"/><path d="M12 9.2v4.7"/><path d="M12 16.8h.01"/>',
    "question": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.2a2.6 2.6 0 1 1 4.1 2.1c-.9.6-1.6 1.1-1.6 2.3"/><path d="M12 16.7h.01"/>',
    "sparkles": '<path d="m12 3 1.5 4.1L18 8.6l-4.5 1.5L12 14.2l-1.5-4.1L6 8.6l4.5-1.5L12 3Z"/><path d="m19 14 .8 2.2L22 17l-2.2.8L19 20l-.8-2.2L16 17l2.2-.8L19 14Z"/>',
    "node": '<path d="M12 2.8l7.8 4.5v9.4L12 21.2l-7.8-4.5V7.3L12 2.8Z"/><path d="M8.8 15V9.3l6.4 5.7V9.3"/>',
    "branch": '<circle cx="7" cy="7" r="2.2"/><circle cx="7" cy="17" r="2.2"/><circle cx="17" cy="7" r="2.2"/><path d="M7 9.2v5.6M17 9.2a5 5 0 0 1-5 5H9.2"/>',
    "npm": '<path d="M3.5 6.5h17v11h-17z"/><path d="M8.5 10v4M12 10v4M15.5 10v4"/>',
    "terminal": '<path d="M3.5 5.5h17v13h-17z"/><path d="M7 10l3 2.5L7 15M12.5 15H17"/>',
}


def _svg_markup(name: str, color: str, size: int, stroke_width: float) -> str:
    inner = ICONS[name].replace("currentColor", color)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="{stroke_width}" stroke-linecap="round" stroke-linejoin="round">'
        f"{inner}</svg>"
    )


def pixmap(name: str, color: str, size: int = 18, stroke_width: float = 1.8, dpr: float = 2.0) -> QPixmap:
    renderer = QSvgRenderer(QByteArray(_svg_markup(name, color, size, stroke_width).encode("utf-8")))
    pix = QPixmap(int(round(size * dpr)), int(round(size * dpr)))
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter)
    painter.end()
    pix.setDevicePixelRatio(dpr)
    return pix


def icon(name: str, color: str, size: int = 18, stroke_width: float = 1.8) -> QIcon:
    return QIcon(pixmap(name, color, size, stroke_width))

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPalette
from PySide6.QtWidgets import QApplication

from . import paths
from .ui.main_window import MainWindow
from .ui.theme import DIALOG_QSS, QSS


def setup_logging() -> None:
    try:
        log_dir = paths.log_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            filename=str(log_dir / "app.log"),
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
            encoding="utf-8",
        )
    except OSError:
        logging.basicConfig(level=logging.INFO)


def _set_windows_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DanchunTech.DanchunTech.1")
    except Exception:
        pass


def _set_dark_titlebar(window) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        hwnd = int(window.winId())
        enabled = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(enabled), ctypes.sizeof(enabled))
    except Exception:
        pass


def _install_palette(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = app.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#0d0c2c"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#f1f0ff"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#121233"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#19183f"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#f1f0ff"))
    palette.setColor(QPalette.ColorRole.Button, QColor("#22214d"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor("#f1f0ff"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#7d70ff"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#17163b"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#e9e7ff"))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(190, 194, 255, 95))
    app.setPalette(palette)
    app.setFont(QFont("Microsoft YaHei UI", 10))


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--screenshot", default=None)
    parser.add_argument("--screenshot-delay", type=int, default=1800)
    parser.add_argument("--version", action="store_true")
    args, _unknown = parser.parse_known_args(argv[1:])
    if args.version:
        print(f"单纯科技 {paths.APP_VERSION}")
        return 0

    setup_logging()
    _set_windows_app_id()
    app = QApplication([argv[0]])
    app.setApplicationName("单纯科技")
    app.setOrganizationName(paths.APP_ID)
    _install_palette(app)
    app.setStyleSheet(QSS + "\n" + DIALOG_QSS)
    icon = paths.asset_path("icon.icns" if sys.platform == "darwin" else "icon.ico")
    if not icon.exists():
        icon = paths.asset_path("icon.png")
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    window = MainWindow()
    window.show()
    if args.screenshot:
        QTimer.singleShot(args.screenshot_delay, lambda: (window.grab().save(args.screenshot), app.quit()))
        return app.exec()
    _set_dark_titlebar(window)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

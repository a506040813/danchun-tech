"""Generate robot app icon files (icon.png / icon.ico) for the UI and PyInstaller."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image
from PySide6.QtWidgets import QApplication

from danchun.ui.widgets import logo_pixmap

ASSETS = ROOT / "danchun" / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)

app = QApplication([])
pix = logo_pixmap(256)
png_path = ASSETS / "icon.png"
pix.save(str(png_path))
img = Image.open(png_path).convert("RGBA")
# Ensure a square, crisp master for Windows' multi-size ICO container.
img = img.resize((512, 512), Image.Resampling.LANCZOS)
img.save(png_path)
img.save(ASSETS / "icon.ico", format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.save(ASSETS / "icon.icns", format="ICNS")
print("wrote", png_path, ASSETS / "icon.ico", ASSETS / "icon.icns")

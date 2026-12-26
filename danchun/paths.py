"""Filesystem locations used by the app.

Every location can be redirected with an environment variable; this is what the
automated tests use so that they never touch a real Codex installation.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "单纯科技"
APP_ID = "DanchunTech"
APP_VERSION = "1.0.0"
PROVIDER_ID = "danchun"
CATALOG_FILENAME = "danchun-model-catalog.json"
STATE_FILENAME = "state.json"


def codex_dir() -> Path:
    override = os.environ.get("CODEX_HOME") or os.environ.get("DANCHUN_CODEX_HOME")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".codex"


def data_dir() -> Path:
    override = os.environ.get("DANCHUN_DATA_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_ID
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / APP_ID
    return Path.home() / f".{APP_ID.lower()}"


def local_dir() -> Path:
    override = os.environ.get("DANCHUN_LOCAL_DIR")
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_ID
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / APP_ID
    return data_dir()


def runtime_dir() -> Path:
    override = os.environ.get("DANCHUN_RUNTIME_DIR")
    if override:
        return Path(override).expanduser()
    return local_dir() / "runtime"


def config_path() -> Path:
    return codex_dir() / "config.toml"


def catalog_path() -> Path:
    return codex_dir() / CATALOG_FILENAME


def state_path() -> Path:
    return data_dir() / STATE_FILENAME


def backups_dir() -> Path:
    return codex_dir() / "backups" / "danchun"


def log_dir() -> Path:
    return data_dir() / "logs"


def asset_path(name: str) -> Path:
    """Locate a bundled asset in source runs and PyInstaller one-file runs."""
    here = Path(__file__).resolve().parent
    candidates = [here / "assets" / name]
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        candidates += [Path(bundle) / "danchun" / "assets" / name, Path(bundle) / "assets" / name]
    exe_parent = Path(sys.executable).resolve().parent
    candidates += [
        exe_parent / "assets" / name,
        # macOS .app: Contents/MacOS/<exe> -> Contents/Resources
        exe_parent.parent / "Resources" / "danchun" / "assets" / name,
        exe_parent.parent / "Resources" / "assets" / name,
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path

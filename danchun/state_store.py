"""Small local state store (never stores the API key)."""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from . import paths


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp_name, path)
    finally:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass


def default_state() -> dict[str, Any]:
    return {
        "base_url": "",
        "default_model": "",
        "models": [],
        "models_updated_at": None,
        "last_sync_base_url": "",
        "last_test_ok": None,
        "last_test_message": "",
        "last_test_model": "",
        "last_test_base_url": "",
        "last_test_at": None,
        "last_test_latency_ms": None,
        "verified_at": None,
        "verification_total": 0,
        "excluded_models": [],
        "verified_key_hash": "",
    }


def load_state(path: Path | None = None) -> dict[str, Any]:
    target = path or paths.state_path()
    result = default_state()
    try:
        raw = json.loads(target.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return result
    if not isinstance(raw, dict):
        return result
    for key, value in raw.items():
        if key in result:
            result[key] = value
    if not isinstance(result.get("models"), list):
        result["models"] = []
    result["models"] = [str(x).strip() for x in result["models"] if isinstance(x, str) and x.strip()]
    if not isinstance(result.get("excluded_models"), list):
        result["excluded_models"] = []
    excluded = []
    for item in result["excluded_models"]:
        if isinstance(item, dict) and isinstance(item.get("model"), str):
            excluded.append({"model": item["model"], "error": str(item.get("error") or "")[:300]})
    result["excluded_models"] = excluded
    return result


def save_state(state: dict[str, Any], path: Path | None = None) -> None:
    target = path or paths.state_path()
    cleaned = default_state()
    for key in cleaned:
        if key in state:
            cleaned[key] = state[key]
    atomic_write_text(target, json.dumps(cleaned, ensure_ascii=False, indent=2))

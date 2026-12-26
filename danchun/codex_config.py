"""Read and update Codex's config.toml / model catalog safely."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import sys
import tomllib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import tomlkit

from . import paths
from .api_client import normalize_base_url
from .model_catalog import catalog_json, catalog_models, dedupe_models
from .state_store import atomic_write_text, load_state, now_iso, save_state

DEFAULT_CONFIG_TEXT = (
    "# 已由「单纯科技」恢复为 Codex 默认配置。\n"
    "# Codex 将使用自己的默认设置；恢复前的配置已自动备份。\n"
)

RESET_ENV_KEYS = ("OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_API_BASE", "OPENAI_MODEL")
_MACOS_PROFILE_NAMES = (".zshenv", ".zprofile", ".zshrc", ".bash_profile", ".bashrc")


@dataclass
class EffectiveConfig:
    base_url: str = ""
    api_key: str = ""
    model: str = ""
    provider_id: str = ""
    managed: bool = False
    config_exists: bool = False
    config_error: str = ""


@dataclass
class SaveResult:
    ok: bool
    message: str = ""
    normalized_base_url: str = ""
    backup_dir: str = ""
    config_path: str = ""
    catalog_path: str = ""
    catalog_count: int = 0
    warnings: list[str] = field(default_factory=list)


@dataclass
class ResetResult:
    ok: bool
    message: str = ""
    backup_dir: str = ""
    removed: list[str] = field(default_factory=list)


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]


def _user_env_value(name: str) -> str:
    if not name:
        return ""
    value = os.environ.get(name)
    if value:
        return value
    if sys.platform == "darwin":
        pattern = re.compile(r"^\s*(?:export\s+)?" + re.escape(name) + r"\s*=\s*(.*?)\s*$")
        for profile in reversed(_macos_profile_files()):
            try:
                lines = profile.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for line in reversed(lines):
                match = pattern.match(line)
                if match:
                    try:
                        parsed = shlex.split(match.group(1), posix=True)
                        return parsed[0] if parsed else ""
                    except ValueError:
                        return match.group(1).strip().strip("\"'")
    try:
        import winreg  # type: ignore
    except ImportError:
        return ""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            val, _ = winreg.QueryValueEx(key, name)
            return str(val) if val else ""
    except OSError:
        return ""


def _macos_profile_files() -> list[Path]:
    home = Path.home()
    return [home / name for name in _MACOS_PROFILE_NAMES if (home / name).exists()]


def _clear_macos_shell_env() -> list[str]:
    """Remove our OpenAI/Codex exports from common zsh and bash profiles."""
    patterns = {
        name: re.compile(r"^\s*(?:export\s+)?" + re.escape(name) + r"\s*=")
        for name in RESET_ENV_KEYS
    }
    removed: set[str] = set()
    for profile in _macos_profile_files():
        try:
            lines = profile.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
        except OSError:
            continue
        kept: list[str] = []
        changed = False
        for line in lines:
            match_name = next((name for name, pattern in patterns.items() if pattern.match(line)), "")
            if match_name:
                removed.add(match_name)
                changed = True
                continue
            kept.append(line)
        if changed:
            try:
                atomic_write_text(profile, "".join(kept))
            except OSError:
                continue
    return sorted(removed)


def _provider_api_key(provider: dict[str, Any]) -> str:
    for key in ("experimental_bearer_token", "api_key", "bearer_token", "token"):
        value = provider.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    env_key = provider.get("env_key")
    if isinstance(env_key, str) and env_key.strip():
        return _user_env_value(env_key.strip()).strip()
    return ""


def read_effective_config() -> EffectiveConfig:
    """Best-effort view of the currently selected provider in Codex config."""
    result = EffectiveConfig()
    cfg_path = paths.config_path()
    result.config_exists = cfg_path.exists()
    state = load_state()
    data: dict[str, Any] | None = None
    if result.config_exists:
        try:
            data = tomllib.loads(cfg_path.read_text(encoding="utf-8-sig"))
        except Exception as exc:  # malformed TOML should not crash the app
            result.config_error = f"Codex 配置读取失败：{exc}"
    if isinstance(data, dict):
        providers = data.get("model_providers")
        provider_id = data.get("model_provider")
        provider: dict[str, Any] | None = None
        if isinstance(provider_id, str) and isinstance(providers, dict):
            candidate = providers.get(provider_id)
            if isinstance(candidate, dict):
                provider = candidate
        if provider is None and isinstance(providers, dict):
            candidate = providers.get(paths.PROVIDER_ID)
            if isinstance(candidate, dict):
                provider_id = paths.PROVIDER_ID
                provider = candidate
        if isinstance(provider, dict):
            result.provider_id = str(provider_id or "")
            result.managed = result.provider_id == paths.PROVIDER_ID
            base = provider.get("base_url")
            if isinstance(base, str):
                result.base_url = base.strip()
            result.api_key = _provider_api_key(provider)
        openai_base = data.get("openai_base_url")
        if not result.base_url and isinstance(openai_base, str):
            result.base_url = openai_base.strip()
        model = data.get("model")
        if isinstance(model, str):
            result.model = model.strip()
    if not result.base_url:
        result.base_url = str(state.get("base_url") or "")
    if not result.model:
        result.model = str(state.get("default_model") or "")
    return result


def models_for_current_base(state: dict[str, Any], base_url: str) -> list[str]:
    """State models belong to a base URL; do not show stale lists after an edit."""
    stored = [str(x) for x in state.get("models", []) if isinstance(x, str)]
    if not stored:
        return []
    state_base = str(state.get("last_sync_base_url") or state.get("base_url") or "")
    try:
        if state_base and normalize_base_url(state_base) != normalize_base_url(base_url):
            return []
    except ValueError:
        return []
    return dedupe_models(stored)


def _backup(tag: str) -> tuple[Path | None, list[str]]:
    """Copy files we may change into a timestamped backup directory."""
    sources = [
        (paths.config_path(), "config.toml"),
        (paths.catalog_path(), paths.CATALOG_FILENAME),
        (paths.state_path(), "state.json"),
    ]
    stamp = _timestamp()
    backup_dir = paths.backups_dir() / f"{tag}-{stamp}"
    copied: list[str] = []
    for source, name in sources:
        if source.exists():
            try:
                backup_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, backup_dir / name)
                copied.append(name)
            except OSError:
                # A backup failure must never be silently turned into success.
                raise
    return (backup_dir if copied else None), copied


def _write_config_document(doc: tomlkit.TOMLDocument, catalog: Path, base_url: str, api_key: str, model: str) -> str:
    # An empty model means: do not choose/overwrite the model here.  Codex (or
    # the user's own previous selection) owns that value.  Only our own model
    # catalog and provider settings are managed by this tool.
    if model:
        doc["model"] = model
    doc["model_provider"] = paths.PROVIDER_ID
    doc["model_catalog_json"] = str(catalog)
    # Codex's legacy top-level option should point at the same endpoint as
    # the provider table so a stale relay address cannot linger in the file.
    doc["openai_base_url"] = base_url
    if "model_providers" not in doc or not isinstance(doc.get("model_providers"), dict):
        doc["model_providers"] = tomlkit.table()
    providers = doc["model_providers"]
    provider = providers.get(paths.PROVIDER_ID)
    if not isinstance(provider, dict):
        provider = tomlkit.table()
        providers[paths.PROVIDER_ID] = provider
    provider["name"] = "单纯科技"
    provider["base_url"] = base_url
    provider["wire_api"] = "responses"
    provider["requires_openai_auth"] = False
    provider["experimental_bearer_token"] = api_key
    if "env_key" in provider:
        del provider["env_key"]
    return tomlkit.dumps(doc)


def save_codex_config(
    base_url: str,
    api_key: str,
    model: str = "",
    models: list[str] | None = None,
    *,
    state_updates: dict[str, Any] | None = None,
) -> SaveResult:
    """Write the provider and model catalog for Codex.

    ``model`` is optional.  When it is empty, any existing top-level ``model``
    value is left exactly as Codex wrote it; no new default model is selected.
    The returned catalog still keeps that existing model first if it has one.
    """
    raw_base = (base_url or "").strip()
    key = (api_key or "").strip()
    model_id = (model or "").strip()
    if not key:
        return SaveResult(False, "请先填写 API Key。")
    try:
        normalized = normalize_base_url(raw_base)
    except ValueError as exc:
        return SaveResult(False, str(exc))

    synced = dedupe_models(models or [])
    cfg_path = paths.config_path()
    catalog = paths.catalog_path()
    warnings: list[str] = []
    try:
        backup_dir, _ = _backup("save")
    except OSError as exc:
        return SaveResult(False, f"备份原配置失败，未写入：{exc}")

    raw_text = ""
    if cfg_path.exists():
        try:
            raw_text = cfg_path.read_text(encoding="utf-8-sig")
        except OSError as exc:
            return SaveResult(False, f"读取 config.toml 失败：{exc}")
    try:
        doc = tomlkit.parse(raw_text) if raw_text.strip() else tomlkit.document()
    except Exception as exc:
        warnings.append(f"原 config.toml 无法解析，已备份后重建配置：{exc}")
        doc = tomlkit.document()
    existing_model = ""
    existing = doc.get("model") if isinstance(doc, dict) else None
    if isinstance(existing, str):
        existing_model = existing.strip()
    effective_model = model_id or existing_model
    all_models = catalog_models(synced, effective_model)

    try:
        catalog.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(catalog, catalog_json(all_models))
    except OSError as exc:
        return SaveResult(False, f"写入模型目录失败：{exc}")

    try:
        new_text = _write_config_document(doc, catalog, normalized, key, model_id)
        assert tomlkit.parse(new_text) is not None
        atomic_write_text(cfg_path, new_text)
    except Exception as exc:
        return SaveResult(False, f"写入 Codex 配置失败：{exc}")

    state = load_state()
    previous_base = state.get("last_sync_base_url") or state.get("base_url") or ""
    previous_model = state.get("default_model") or ""
    state["base_url"] = normalized
    state["default_model"] = effective_model
    state["models"] = synced
    if synced:
        state["last_sync_base_url"] = normalized
        state["models_updated_at"] = now_iso()
    else:
        state["last_sync_base_url"] = ""
        state["verified_at"] = None
        state["verification_total"] = 0
        state["excluded_models"] = []
    # A previous connection-test result is only valid for the same base + model.
    if previous_base != normalized or previous_model != effective_model:
        state["last_test_ok"] = None
        state["last_test_message"] = ""
        state["last_test_model"] = ""
        state["last_test_base_url"] = ""
        state["last_test_at"] = None
        state["last_test_latency_ms"] = None
    if state_updates:
        state.update(state_updates)
    try:
        save_state(state)
    except OSError:
        warnings.append("Codex 配置已保存，但应用状态记录写入失败。")
    return SaveResult(
        True,
        "配置已保存。",
        normalized_base_url=normalized,
        backup_dir=str(backup_dir) if backup_dir else "",
        config_path=str(cfg_path),
        catalog_path=str(catalog),
        catalog_count=len(all_models),
        warnings=warnings,
    )


def _clear_user_env_vars() -> tuple[list[str], dict[str, str]]:
    """Clear Codex/OpenAI user-level env vars and return a backup snapshot."""
    snapshot: dict[str, str] = {}
    cleared: list[str] = []
    try:
        import winreg  # type: ignore
    except ImportError:
        winreg = None  # type: ignore
    for name in RESET_ENV_KEYS:
        value = _user_env_value(name)
        if value:
            snapshot[name] = value
    if winreg is not None:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
                for name in RESET_ENV_KEYS:
                    try:
                        winreg.QueryValueEx(key, name)
                    except FileNotFoundError:
                        continue
                    try:
                        winreg.DeleteValue(key, name)
                        cleared.append(name)
                    except OSError:
                        pass
        except OSError:
            pass
    for name in RESET_ENV_KEYS:
        if name in os.environ:
            os.environ.pop(name, None)
    if sys.platform == "darwin":
        for name in _clear_macos_shell_env():
            if name not in cleared:
                cleared.append(name)
    if cleared:
        try:
            import ctypes
            result = ctypes.c_ulong()
            ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 5000, ctypes.byref(result))
        except Exception:
            pass
    return cleared, snapshot


def reset_factory_settings(*, clear_user_env: bool = True) -> ResetResult:
    """Back up and clear everything this tool wrote to Codex, then reset state.

    Chat history, login credentials and installed dependencies are never touched.
    """
    removed: list[str] = []
    try:
        backup_dir, _ = _backup("reset")
    except OSError as exc:
        return ResetResult(False, f"备份当前配置失败，未执行恢复：{exc}")
    try:
        env_cleared: list[str] = []
        env_snapshot: dict[str, str] = {}
        if clear_user_env:
            env_cleared, env_snapshot = _clear_user_env_vars()
            if env_snapshot:
                if backup_dir is None:
                    backup_dir = paths.backups_dir() / f"reset-{_timestamp()}-env"
                backup_dir.mkdir(parents=True, exist_ok=True)
                (backup_dir / "environment.json").write_text(json.dumps(env_snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
            removed.extend(f"环境变量 {name}" for name in env_cleared)
        cfg_path = paths.config_path()
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(cfg_path, DEFAULT_CONFIG_TEXT)
        removed.append("config.toml")
        catalog = paths.catalog_path()
        if catalog.exists():
            catalog.unlink()
            removed.append(catalog.name)
        state_file = paths.state_path()
        if state_file.exists():
            state_file.unlink()
            removed.append(state_file.name)
    except OSError as exc:
        return ResetResult(False, f"恢复出厂设置未完全成功：{exc}", str(backup_dir) if backup_dir else "", removed)
    return ResetResult(
        True,
        "已恢复出厂设置。",
        backup_dir=str(backup_dir) if backup_dir else "",
        removed=removed,
    )

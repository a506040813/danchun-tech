"""Best-effort automatic installation of missing Codex dependencies."""
from __future__ import annotations

import json
import os
import platform
import shlex
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import paths
from .env_check import EnvReport, _npm_cli_for_node, detect_environment

NODE_INDEX_URLS = [
    "https://registry.npmmirror.com/-/binary/node/index.json",
    "https://nodejs.org/dist/index.json",
]
GITHUB_LATEST_GIT = "https://api.github.com/repos/git-for-windows/git/releases/latest"
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
Progress = Callable[[str], None]


@dataclass
class InstallReport:
    ok: bool
    message: str = ""
    env: EnvReport = field(default_factory=EnvReport)
    details: list[str] = field(default_factory=list)


def _log(progress: Progress | None, text: str) -> None:
    if progress:
        progress(text)


def _download(url: str, target: Path, progress: Progress | None = None, timeout: float = 30.0) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "DanchunTech/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        last_reported = -1
        with target.open("wb") as fh:
            while True:
                chunk = response.read(512 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
                done += len(chunk)
                if progress and total:
                    pct = int(done * 100 / total)
                    if pct >= last_reported + 10:
                        last_reported = pct
                        progress(f"正在下载 {target.name} · {pct}%")
    if progress:
        progress(f"下载完成：{target.name}")


def _safe_extract(zip_path: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    root = destination.resolve()
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.infolist():
            target = (destination / member.filename).resolve()
            if root != target and root not in target.parents:
                raise RuntimeError("安装包包含不安全的路径")
        zf.extractall(destination)


def _append_macos_shell_path(directory: str) -> None:
    """Persist a PATH entry for new zsh terminals on macOS."""
    line = f'export PATH={shlex.quote(directory)}:"$PATH"'
    for profile in (Path.home() / ".zprofile", Path.home() / ".zshrc"):
        try:
            existing = profile.read_text(encoding="utf-8") if profile.exists() else ""
            if line in existing:
                continue
            profile.parent.mkdir(parents=True, exist_ok=True)
            with profile.open("a", encoding="utf-8") as fh:
                if existing and not existing.endswith("\n"):
                    fh.write("\n")
                fh.write("\n# >>> DanchunTech runtime >>>\n")
                fh.write(line + "\n")
                fh.write("# <<< DanchunTech runtime <<<\n")
        except OSError:
            continue


def add_to_user_path(directory: str | Path) -> bool:
    """Append a directory to the current user's PATH (new terminals only)."""
    directory = str(Path(directory).resolve())
    if not Path(directory).is_dir():
        return False
    current_path = os.environ.get("PATH", "")
    parts = [p for p in current_path.split(os.pathsep) if p]
    if os.path.normcase(directory) not in {os.path.normcase(p) for p in parts}:
        os.environ["PATH"] = directory + os.pathsep + current_path
    if sys.platform == "darwin":
        _append_macos_shell_path(directory)
        return True
    if os.name != "nt":
        return True
    try:
        import ctypes
        import winreg  # type: ignore
    except ImportError:
        return True
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            try:
                old, value_type = winreg.QueryValueEx(key, "Path")
            except FileNotFoundError:
                old, value_type = "", winreg.REG_EXPAND_SZ
            existing = [p for p in str(old).split(";") if p.strip()]
            wanted = {os.path.normcase(os.path.expandvars(p.strip())) for p in existing}
            if os.path.normcase(directory) not in wanted and os.path.normcase(os.path.expandvars(directory)) not in wanted:
                new_value = (str(old).rstrip(";") + ";" if old else "") + directory
                winreg.SetValueEx(key, "Path", 0, value_type or winreg.REG_EXPAND_SZ, new_value)
        # Tell Explorer and new terminals that the environment changed.
        HWND_BROADCAST = 0xFFFF
        WM_SETTINGCHANGE = 0x001A
        SMTO_ABORTIFHUNG = 0x0002
        result = ctypes.c_ulong()
        ctypes.windll.user32.SendMessageTimeoutW(HWND_BROADCAST, WM_SETTINGCHANGE, 0, "Environment", SMTO_ABORTIFHUNG, 5000, ctypes.byref(result))
    except OSError:
        # Directory scanning in env_check still finds the managed runtime even
        # without registry PATH changes.
        return False
    return True


def _node_lts() -> tuple[str, str]:
    errors: list[str] = []
    for index_url in NODE_INDEX_URLS:
        try:
            req = urllib.request.Request(index_url, headers={"User-Agent": "DanchunTech/1.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            for entry in data:
                version = entry.get("version", "")
                files = entry.get("files") or []
                if entry.get("lts") and "win-x64-zip" in files and isinstance(version, str) and version.startswith("v"):
                    base = index_url.rsplit("/index.json", 1)[0]
                    return version, f"{base}/{version}/node-{version}-win-x64.zip"
            errors.append("没有找到 Windows LTS 版本")
        except Exception as exc:
            errors.append(str(exc))
    raise RuntimeError("获取 Node.js 版本信息失败：" + "；".join(errors[-2:]))


def install_node(progress: Progress | None = None) -> str:
    _log(progress, "正在查询 Node.js LTS 版本…")
    version, url = _node_lts()
    archive = paths.runtime_dir() / "downloads" / f"node-{version}-win-x64.zip"
    _log(progress, f"正在下载 Node.js {version}…")
    try:
        _download(url, archive, progress, timeout=25)
    except Exception:
        official = f"https://nodejs.org/dist/{version}/node-{version}-win-x64.zip"
        _download(official, archive, progress, timeout=25)
    dest = paths.runtime_dir() / "node"
    _log(progress, "正在解压 Node.js…")
    _safe_extract(archive, dest)
    exe = dest / f"node-{version}-win-x64" / "node.exe"
    if not exe.exists():
        matches = list(dest.glob("*/node.exe"))
        exe = matches[0] if matches else exe
    if not exe.exists():
        raise RuntimeError("Node.js 解压后未找到 node.exe")
    add_to_user_path(exe.parent)
    return str(exe)


def _macos_node_arch() -> str:
    machine = platform.machine().lower()
    return "arm64" if machine in ("arm64", "aarch64") else "x64"


def _node_lts_for_macos() -> tuple[str, str]:
    arch = _macos_node_arch()
    marker = f"osx-{arch}-tar"
    errors: list[str] = []
    for index_url in NODE_INDEX_URLS:
        try:
            req = urllib.request.Request(index_url, headers={"User-Agent": "DanchunTech/1.0"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            for entry in data:
                version = entry.get("version", "")
                files = entry.get("files") or []
                if entry.get("lts") and marker in files and isinstance(version, str) and version.startswith("v"):
                    base = index_url.rsplit("/index.json", 1)[0]
                    return version, f"{base}/{version}/node-{version}-darwin-{arch}.tar.gz"
            errors.append("没有找到 macOS 版 Node.js LTS")
        except Exception as exc:
            errors.append(str(exc))
    raise RuntimeError("获取 macOS Node.js 版本信息失败：" + "；".join(errors[-2:]))


def _safe_extract_tar(tar_path: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    root = destination.resolve()
    with tarfile.open(tar_path, "r:*") as tf:
        for member in tf.getmembers():
            target = (destination / member.name).resolve()
            if root != target and root not in target.parents:
                raise RuntimeError("安装包包含不安全的路径")
        try:
            tf.extractall(destination, filter="data")
        except TypeError:  # older Python without extraction filters
            tf.extractall(destination)


def install_node_macos(progress: Progress | None = None) -> str:
    """Download the official macOS Node.js build (matching this Mac's chip)."""
    arch = _macos_node_arch()
    _log(progress, "正在查询 macOS 版 Node.js LTS 版本…")
    version, url = _node_lts_for_macos()
    archive = paths.runtime_dir() / "downloads" / f"node-{version}-darwin-{arch}.tar.gz"
    _log(progress, f"正在下载 Node.js {version}（macOS {arch}）…")
    try:
        _download(url, archive, progress, timeout=30)
    except Exception:
        official = f"https://nodejs.org/dist/{version}/node-{version}-darwin-{arch}.tar.gz"
        _download(official, archive, progress, timeout=30)
    dest = paths.runtime_dir() / "node"
    _log(progress, "正在解压 Node.js…")
    _safe_extract_tar(archive, dest)
    matches = sorted(dest.glob("*/bin/node"))
    if not matches:
        matches = sorted(dest.glob("**/bin/node"))
    if not matches:
        raise RuntimeError("Node.js 解压后未找到 bin/node")
    exe = matches[0]
    for name in ("node", "npm", "npx"):
        candidate = exe.parent / name
        if candidate.exists() and not candidate.is_symlink():
            try:
                candidate.chmod(candidate.stat().st_mode | 0o111)
            except OSError:
                pass
    add_to_user_path(exe.parent)
    return str(exe)


def _git_asset() -> tuple[str, str]:
    req = urllib.request.Request(GITHUB_LATEST_GIT, headers={"User-Agent": "DanchunTech/1.0", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    for asset in data.get("assets", []):
        name = asset.get("name", "")
        if name.startswith("MinGit-") and name.endswith("-64-bit.zip") and "busybox" not in name:
            return name, asset["browser_download_url"]
    raise RuntimeError("没有在 Git for Windows 最新发布中找到 MinGit 安装包")


def install_git(progress: Progress | None = None) -> str:
    _log(progress, "正在查询 Git for Windows 最新版本…")
    name, url = _git_asset()
    archive = paths.runtime_dir() / "downloads" / name
    _log(progress, f"正在下载 {name}（约 50 MB）…")
    _download(url, archive, progress, timeout=30)
    dest = paths.runtime_dir() / "git"
    _log(progress, "正在解压 Git…")
    _safe_extract(archive, dest)
    exe = dest / "cmd" / "git.exe"
    if not exe.exists():
        matches = list(dest.glob("**/cmd/git.exe"))
        exe = matches[0] if matches else exe
    if not exe.exists():
        raise RuntimeError("Git 解压后未找到 cmd/git.exe")
    add_to_user_path(exe.parent)
    return str(exe)


def _find_npm_js(report: EnvReport) -> tuple[str, str]:
    node = report.by_key("node")
    if not node or not node.found:
        return "", ""
    npm_js = _npm_cli_for_node(node.path)
    if npm_js is not None:
        return node.path, str(npm_js)
    return "", ""


def install_codex(progress: Progress | None = None, report: EnvReport | None = None) -> str:
    report = report or detect_environment()
    node_path, npm_js = _find_npm_js(report)
    if not node_path or not npm_js:
        raise RuntimeError("缺少 Node.js / npm，无法安装 Codex CLI。")
    prefix = paths.runtime_dir() / "npm-global"
    prefix.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    path_parts = [str(Path(node_path).parent)]
    if sys.platform != "nt":
        path_parts.append(str(prefix / "bin"))
    env["PATH"] = os.pathsep.join(path_parts + [env.get("PATH", "")])
    _log(progress, "正在通过 npm 安装 Codex CLI（可能需要 1–3 分钟）…")
    args = [node_path, npm_js, "install", "-g", "@openai/codex", "--prefix", str(prefix), "--no-audit", "--no-fund", "--loglevel=error"]
    kwargs: dict = {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", "timeout": 600, "env": env, "cwd": str(Path.home())}
    if os.name == "nt":
        kwargs["creationflags"] = CREATE_NO_WINDOW
    proc = subprocess.run(args, **kwargs)
    if proc.returncode != 0:
        message = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError("npm 安装 Codex CLI 失败：" + (message[-500:] if message else f"退出码 {proc.returncode}"))
    exe = prefix / "codex.cmd" if sys.platform == "nt" else prefix / "bin" / "codex"
    if not exe.exists():
        # npm may place the shim directly in the prefix; otherwise let the
        # caller re-run detection and fail honestly.
        pattern = "codex.*" if sys.platform == "nt" else "bin/codex*"
        candidates = list(prefix.glob(pattern))
        if candidates:
            exe = candidates[0]
        else:
            raise RuntimeError("npm 安装结束，但未找到 codex 启动文件")
    add_to_user_path(prefix if sys.platform == "nt" else prefix / "bin")
    _log(progress, "Codex CLI 安装完成。")
    return str(exe)


def _ensure_dependencies_macos(report: EnvReport, progress: Progress | None = None) -> InstallReport:
    """macOS variant: portable Node.js is automatic; Git uses Xcode CLT."""
    details: list[str] = []
    try:
        node = report.by_key("node")
        npm = report.by_key("npm")
        git = report.by_key("git")
        codex = report.by_key("codex")
        if (node and not node.found) or (npm and not npm.found):
            try:
                _log(progress, "未检测到 Node.js / npm，开始下载 macOS 版 Node.js…")
                install_node_macos(progress)
                report = detect_environment()
            except Exception as exc:
                details.append(f"Node.js 安装失败：{exc}")
        if git and not git.found:
            details.append(
                "未检测到 Git。请先在终端运行 xcode-select --install 安装 Apple 命令行工具，"
                "或安装 Git 后再点击「一键安装并配置」。"
            )
        codex = report.by_key("codex")
        if codex and not codex.found:
            try:
                install_codex(progress, report)
                report = detect_environment()
            except Exception as exc:
                details.append(f"Codex CLI 安装失败：{exc}")
    except Exception as exc:
        details.append(f"安装过程出现异常：{exc}")
    report = detect_environment()
    if report.ready == report.total:
        return InstallReport(True, "运行环境已就绪。", report, details)
    missing = "、".join(item.label for item in report.items if not item.found)
    message = f"仍缺少：{missing}。"
    if details:
        message += " " + details[-1]
    return InstallReport(False, message, report, details)


def ensure_dependencies(report: EnvReport | None = None, progress: Progress | None = None) -> InstallReport:
    """Try to fill missing dependencies, then re-detect and report honestly."""
    report = report or detect_environment()
    if sys.platform == "darwin":
        return _ensure_dependencies_macos(report, progress)
    details: list[str] = []
    errors: list[str] = []
    try:
        node = report.by_key("node")
        npm = report.by_key("npm")
        git = report.by_key("git")
        codex = report.by_key("codex")
        if (node and not node.found) or (npm and not npm.found):
            try:
                _log(progress, "未检测到 Node.js / npm，开始自动安装…")
                install_node(progress)
                report = detect_environment()
            except Exception as exc:
                errors.append(f"Node.js 安装失败：{exc}")
        if git and not git.found:
            try:
                _log(progress, "未检测到 Git，开始自动安装…")
                install_git(progress)
                report = detect_environment()
            except Exception as exc:
                errors.append(f"Git 安装失败：{exc}")
        if codex and not codex.found:
            try:
                install_codex(progress, detect_environment())
                report = detect_environment()
            except Exception as exc:
                errors.append(f"Codex CLI 安装失败：{exc}")
    except Exception as exc:
        errors.append(f"安装过程出现异常：{exc}")
    report = detect_environment()
    details.extend(errors)
    if report.ready == report.total:
        return InstallReport(True, "运行环境已就绪。", report, details)
    missing = "、".join(item.label for item in report.items if not item.found)
    message = f"仍缺少：{missing}。"
    if details:
        message += " " + details[-1]
    return InstallReport(False, message, report, details)

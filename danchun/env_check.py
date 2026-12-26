"""Detect Node.js, npm, Git and Codex CLI on Windows and macOS."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import paths

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


@dataclass
class EnvItem:
    key: str
    label: str
    found: bool = False
    version: str = ""
    path: str = ""
    error: str = ""


@dataclass
class EnvReport:
    items: list[EnvItem] = field(default_factory=list)

    @property
    def ready(self) -> int:
        return sum(1 for item in self.items if item.found)

    @property
    def total(self) -> int:
        return len(self.items)

    def by_key(self, key: str) -> EnvItem | None:
        return next((i for i in self.items if i.key == key), None)


def _env_paths(*parts: str) -> list[Path]:
    envs: list[str] = []
    for key in ("LOCALAPPDATA", "APPDATA", "ProgramFiles", "ProgramFiles(x86)"):
        value = os.environ.get(key)
        if value:
            envs.append(value)
    return [Path(value).joinpath(*parts) for value in envs]


def _which(*names: str) -> str:
    for name in names:
        try:
            found = shutil.which(name)
        except OSError:
            found = None
        if found and Path(found).exists():
            return found
    return ""


def _run(args: list[str], timeout: float = 8.0, env: dict | None = None) -> tuple[bool, str, str]:
    kwargs: dict = {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": timeout,
        "env": env,
        "cwd": str(Path.home()),
    }
    if os.name == "nt":
        kwargs["creationflags"] = CREATE_NO_WINDOW
    try:
        proc = subprocess.run(args, **kwargs)
        return proc.returncode == 0, (proc.stdout or "").strip(), (proc.stderr or "").strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, "", str(exc)


def _first_line(text: str) -> str:
    return next((line.strip() for line in (text or "").splitlines() if line.strip()), "")


def _node_version(node_path: str) -> tuple[bool, str, str]:
    ok, out, err = _run([node_path, "--version"])
    if ok:
        return True, _first_line(out), ""
    return False, "", err or "无法运行 node --version"


def _npx_npm_cli(node_path: str) -> Path:
    return Path(node_path).parent / "node_modules" / "npm" / "bin" / "npm-cli.js"


def _npm_cli_for_node(node_path: str) -> Path | None:
    """Locate npm-cli.js for both Windows zip and Unix/Homebrew Node layouts."""
    node = Path(node_path)
    for candidate in (
        _npx_npm_cli(node_path),
        node.parent.parent / "lib" / "node_modules" / "npm" / "bin" / "npm-cli.js",
    ):
        if candidate.exists():
            return candidate
    return None


def _npm_version(npm_path: str, node_path: str) -> tuple[bool, str, str]:
    cli = _npm_cli_for_node(node_path) if node_path else None
    if node_path and cli is not None:
        ok, out, err = _run([node_path, str(cli), "--version"])
    elif os.name == "nt":
        # npm.cmd is a batch shim; cmd.exe handles it without relying on the
        # user's PowerShell execution policy (which often blocks npm.ps1).
        comspec = os.environ.get("COMSPEC", "cmd.exe")
        ok, out, err = _run([comspec, "/d", "/s", "/c", f'"{npm_path}" --version'])
    else:
        ok, out, err = _run([npm_path, "--version"])
    if ok:
        return True, _first_line(out), ""
    return False, "", err or "无法读取 npm 版本"


def _git_version(git_path: str) -> tuple[bool, str, str]:
    ok, out, err = _run([git_path, "--version"])
    if ok:
        line = _first_line(out)
        match = re.search(r"git version\s+(\S+)", line)
        return True, (match.group(1) if match else line), ""
    return False, "", err or "无法运行 git --version"


def _codex_version(codex_path: str) -> tuple[bool, str, str]:
    for pkg in (
        Path(codex_path).parent / "node_modules" / "@openai" / "codex" / "package.json",
        Path(codex_path).parent.parent / "node_modules" / "@openai" / "codex" / "package.json",
    ):
        if pkg.exists():
            try:
                version = json.loads(pkg.read_text(encoding="utf-8")).get("version")
                if isinstance(version, str) and version.strip():
                    return True, version.strip(), ""
            except (OSError, ValueError):
                pass
    if codex_path.lower().endswith(".cmd"):
        comspec = os.environ.get("COMSPEC", "cmd.exe")
        ok, out, err = _run([comspec, "/d", "/s", "/c", f'"{codex_path}" --version'], timeout=15)
    else:
        ok, out, err = _run([codex_path, "--version"], timeout=15)
    if ok:
        line = _first_line(out)
        return True, re.sub(r"^codex-cli\s+", "", line), ""
    return False, "", err or "无法运行 codex --version"


def _node_candidates() -> list[str]:
    out: list[str] = []
    found = _which("node.exe", "node")
    if found:
        out.append(found)
    if sys.platform == "darwin":
        for candidate in ("/opt/homebrew/bin/node", "/usr/local/bin/node"):
            if Path(candidate).exists():
                out.append(candidate)
        nvm_root = Path.home() / ".nvm" / "versions" / "node"
        if nvm_root.exists():
            out.extend(str(p) for p in nvm_root.glob("*/bin/node"))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        for pattern in (
            "OpenClawPlanTool/runtime/node/*/node.exe",
            "DanchunTech/runtime/node/*/node.exe",
            "Programs/nodejs/node.exe",
        ):
            out.extend(str(p) for p in Path(local).glob(pattern))
    for prog in _env_paths("nodejs", "node.exe"):
        if prog.exists():
            out.append(str(prog))
    runtime_node = paths.runtime_dir() / "node"
    out.append(str(runtime_node / "node.exe"))
    out.extend(str(p) for p in runtime_node.glob("*/node.exe"))
    out.extend(str(p) for p in runtime_node.glob("*/bin/node"))
    return _dedupe_paths(out)


def _npm_candidates(node_paths: list[str]) -> list[str]:
    out: list[str] = []
    found = _which("npm.cmd", "npm")
    if found:
        out.append(found)
    for node_path in node_paths:
        node_bin = Path(node_path).parent
        out.append(str(node_bin / "npm.cmd"))
        out.append(str(node_bin / "npm"))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        out.append(str(Path(local) / "DanchunTech" / "runtime" / "node" / "npm.cmd"))
    return _dedupe_paths([p for p in out if Path(p).exists()])


def _git_candidates() -> list[str]:
    out: list[str] = []
    found = _which("git.exe", "git")
    if found:
        out.append(found)
    if sys.platform == "darwin":
        for candidate in (
            "/opt/homebrew/bin/git",
            "/usr/local/bin/git",
            "/Library/Developer/CommandLineTools/usr/bin/git",
        ):
            if Path(candidate).exists():
                out.append(candidate)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        for pattern in (
            "OpenClawPlanTool/runtime/git/cmd/git.exe",
            "OpenClawPlanTool/runtime/git/bin/git.exe",
            "Programs/Git/cmd/git.exe",
            "DanchunTech/runtime/git/cmd/git.exe",
        ):
            out.extend(str(p) for p in Path(local).glob(pattern))
    for root in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if root:
            out.append(str(Path(root) / "Git" / "cmd" / "git.exe"))
    return _dedupe_paths([p for p in out if Path(p).exists()])


def _codex_candidates() -> list[str]:
    out: list[str] = []
    found = _which("codex.exe", "codex.cmd", "codex")
    if found:
        out.append(found)
    if sys.platform == "darwin":
        for prefix in (
            paths.runtime_dir() / "npm-global",
            Path.home() / ".npm-global",
            Path("/opt/homebrew"),
            Path("/usr/local"),
        ):
            candidate = prefix / "bin" / "codex"
            if candidate.exists():
                out.append(str(candidate))
    local = os.environ.get("LOCALAPPDATA")
    roaming = os.environ.get("APPDATA")
    if local:
        out += [
            str(Path(local) / "OpenClawPlanTool" / "runtime" / "npm" / "global" / "codex.cmd"),
            str(Path(local) / "OpenClawPlanTool" / "runtime" / "npm" / "global" / "codex.exe"),
            str(Path(local) / "DanchunTech" / "runtime" / "npm-global" / "codex.cmd"),
            str(Path(local) / "DanchunTech" / "runtime" / "npm-global" / "codex.exe"),
        ]
    if roaming:
        out += [str(Path(roaming) / "npm" / "codex.cmd"), str(Path(roaming) / "npm" / "codex.exe")]
    return _dedupe_paths([p for p in out if Path(p).exists()])


def _dedupe_paths(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if not item:
            continue
        normalized = os.path.normcase(os.path.abspath(item))
        if normalized in seen:
            continue
        seen.add(normalized)
        out.append(item)
    return out


def detect_environment() -> EnvReport:
    """Run fast local checks; safe to call from a worker thread."""
    report = EnvReport()
    node_item = EnvItem("node", "Node.js")
    node_path = ""
    for candidate in _node_candidates():
        ok, version, err = _node_version(candidate)
        if ok:
            node_item.found = True
            node_item.version = version
            node_item.path = candidate
            node_path = candidate
            break
        node_item.error = err
    if not node_item.found and not node_item.error:
        node_item.error = "未检测到 Node.js"
    report.items.append(node_item)

    npm_item = EnvItem("npm", "npm")
    npm_found = False
    for candidate in _npm_candidates(_node_candidates()):
        ok, version, err = _npm_version(candidate, node_path)
        if ok:
            npm_item.found = True
            npm_item.version = version
            npm_item.path = candidate
            npm_found = True
            break
        npm_item.error = err
    if not npm_item.found and not npm_item.error:
        npm_item.error = "未检测到 npm"
    report.items.append(npm_item)

    git_item = EnvItem("git", "Git")
    for candidate in _git_candidates():
        ok, version, err = _git_version(candidate)
        if ok:
            git_item.found = True
            git_item.version = version
            git_item.path = candidate
            break
        git_item.error = err
    if not git_item.found and not git_item.error:
        git_item.error = "未检测到 Git"
    report.items.append(git_item)

    codex_item = EnvItem("codex", "Codex CLI")
    for candidate in _codex_candidates():
        ok, version, err = _codex_version(candidate)
        if ok:
            codex_item.found = True
            codex_item.version = version
            codex_item.path = candidate
            break
        codex_item.error = err
    if not codex_item.found and not codex_item.error:
        codex_item.error = "未检测到 Codex CLI"
    report.items.append(codex_item)
    return report

"""Optional integration check: the real Codex CLI consumes the config we write."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tests.mock_relay import MockRelay  # noqa: E402
from danchun import codex_config, paths  # noqa: E402


def find_codex_cmd() -> str | None:
    candidates = []
    for name in ("codex.cmd", "codex.exe"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    candidates += [
        os.path.expandvars(r"%LOCALAPPDATA%\OpenClawPlanTool\runtime\npm\global\codex.cmd"),
        os.path.expandvars(r"%APPDATA%\npm\codex.cmd"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def run_codex(codex_cmd: str, args: list[str], env: dict[str, str], cwd: Path, timeout: float = 90):
    # Prefer calling the JS entry directly with node: cmd.exe quoting would
    # otherwise mangle prompts containing spaces.
    js_entry = Path(codex_cmd).parent / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
    node_exe = shutil.which("node") or shutil.which("node.exe")
    if js_entry.exists() and node_exe:
        return subprocess.run(
            [node_exe, str(js_entry), *args], cwd=str(cwd), env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
    if codex_cmd.lower().endswith((".cmd", ".bat")):
        return subprocess.run(
            [codex_cmd, *args], shell=True,
            cwd=str(cwd), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
        )
    return subprocess.run([codex_cmd, *args], cwd=str(cwd), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)


@unittest.skipUnless(find_codex_cmd(), "Codex CLI is not installed in this test environment")
class CodexCliIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.codex_cmd = find_codex_cmd()
        self.tmp = Path(tempfile.mkdtemp(prefix="danchun-cli-test-", dir=str(ROOT / "scratch")))
        self.codex_home = self.tmp / "codex"
        self.work = self.tmp / "work"
        self.codex_home.mkdir()
        self.work.mkdir()
        self.relay = MockRelay()
        self._old = {k: os.environ.get(k) for k in ("CODEX_HOME", "DANCHUN_DATA_DIR", "DANCHUN_LOCAL_DIR")}
        os.environ["CODEX_HOME"] = str(self.codex_home)
        os.environ["DANCHUN_DATA_DIR"] = str(self.tmp / "data")
        os.environ["DANCHUN_LOCAL_DIR"] = str(self.tmp / "local")

    def tearDown(self):
        self.relay.close()
        for k, v in self._old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_codex_debug_models_reads_our_catalog(self):
        result = codex_config.save_codex_config(self.relay.base_url, "sk-test-key", "gpt-5.2-codex", self.relay.models)
        self.assertTrue(result.ok, result.message)
        env = os.environ.copy()
        env["CODEX_HOME"] = str(self.codex_home)
        proc = run_codex(self.codex_cmd, ["debug", "models"], env, self.work)
        self.assertEqual(proc.returncode, 0, proc.stderr[-1000:])
        data = json.loads(proc.stdout)
        slugs = [m["slug"] for m in data["models"]]
        self.assertEqual(slugs, ["gpt-5.2-codex", "claude-sonnet-4-5", "deepseek-v3.1"])

    def test_codex_exec_calls_our_provider_and_authorizes(self):
        result = codex_config.save_codex_config(self.relay.base_url, "sk-test-key", "gpt-5.2-codex", self.relay.models)
        self.assertTrue(result.ok, result.message)
        env = os.environ.copy()
        env["CODEX_HOME"] = str(self.codex_home)
        proc = run_codex(
            self.codex_cmd,
            ["exec", "--skip-git-repo-check", "--ephemeral", "--sandbox", "read-only", "Reply with OK."],
            env, self.work, timeout=90,
        )
        self.assertEqual(proc.returncode, 0, f"STDOUT:\n{proc.stdout[-1500:]}\nSTDERR:\n{proc.stderr[-2500:]}")
        posts = [r for r in self.relay.requests if r["method"] == "POST" and r["path"] == "/v1/responses"]
        self.assertTrue(posts, "Codex never called our mock /v1/responses")
        self.assertEqual(posts[0]["auth"], "Bearer sk-test-key")
        self.assertEqual(posts[0]["body"].get("model"), "gpt-5.2-codex")

    def test_codex_exec_works_without_a_default_model(self):
        result = codex_config.save_codex_config(self.relay.base_url, "sk-test-key", "", self.relay.models)
        self.assertTrue(result.ok, result.message)
        data = json.loads(paths.catalog_path().read_text(encoding="utf-8"))
        self.assertEqual([m["slug"] for m in data["models"]], self.relay.models)
        env = os.environ.copy()
        env["CODEX_HOME"] = str(self.codex_home)
        proc = run_codex(
            self.codex_cmd,
            ["exec", "--skip-git-repo-check", "--ephemeral", "--sandbox", "read-only", "Reply with OK."],
            env, self.work, timeout=90,
        )
        self.assertEqual(proc.returncode, 0, f"STDOUT:\n{proc.stdout[-1500:]}\nSTDERR:\n{proc.stderr[-2500:]}")
        posts = [r for r in self.relay.requests if r["method"] == "POST" and r["path"] == "/v1/responses"]
        self.assertTrue(posts, "Codex never called our mock /v1/responses")
        self.assertEqual(posts[0]["auth"], "Bearer sk-test-key")


if __name__ == "__main__":
    unittest.main(verbosity=2)

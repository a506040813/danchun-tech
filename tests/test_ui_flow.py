"""Exercise the compact Aurora Glass UI with a mock relay."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtWidgets import QApplication, QLineEdit  # noqa: E402

from tests.mock_relay import MockRelay  # noqa: E402
from danchun import paths  # noqa: E402
from danchun.main import _install_palette  # noqa: E402
from danchun.ui import main_window as mw  # noqa: E402
from danchun.ui.theme import DIALOG_QSS, QSS  # noqa: E402


def wait_until(app: QApplication, condition, timeout: float = 15.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        app.processEvents()
        if condition():
            # let queued layout/style requests settle before callers inspect or grab
            time.sleep(0.08)
            app.processEvents()
            return True
        time.sleep(0.02)
    app.processEvents()
    return bool(condition())


class UiFlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        _install_palette(cls.app)
        cls.app.setStyleSheet(QSS + "\n" + DIALOG_QSS)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="danchun-ui-", dir=str(ROOT / "scratch")))
        self.codex_home = self.tmp / "codex"
        self.data_dir = self.tmp / "data"
        self.local_dir = self.tmp / "local"
        self.codex_home.mkdir()
        self.data_dir.mkdir()
        self.local_dir.mkdir()
        self.old_env = {k: os.environ.get(k) for k in ("CODEX_HOME", "DANCHUN_DATA_DIR", "DANCHUN_LOCAL_DIR")}
        os.environ["CODEX_HOME"] = str(self.codex_home)
        os.environ["DANCHUN_DATA_DIR"] = str(self.data_dir)
        os.environ["DANCHUN_LOCAL_DIR"] = str(self.local_dir)
        self.relay = MockRelay()
        self.notices: list[tuple] = []
        self.confirm_calls: list[tuple] = []
        self.confirm_answer = True
        self.patch_notice = patch.object(mw, "show_notice", lambda parent, title, message, **kw: self.notices.append((title, message, kw)))
        def _confirm(*args, **kwargs):
            self.confirm_calls.append((args, kwargs))
            return self.confirm_answer
        self.patch_confirm = patch.object(mw, "ask_confirm", _confirm)
        self.patch_env = patch("danchun.codex_config._clear_user_env_vars", return_value=([], {}))
        self.patch_notice.start()
        self.patch_confirm.start()
        self.patch_env.start()

    def tearDown(self):
        self.patch_notice.stop()
        self.patch_confirm.stop()
        self.patch_env.stop()
        self.relay.close()
        for k, v in self.old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _wait_env(self, win):
        self.assertTrue(wait_until(self.app, lambda: not win._env_loading and win._env_report is not None, 20))

    def test_install_and_reset_flow(self):
        win = mw.MainWindow()
        win.show()
        self._wait_env(win)
        self.assertEqual(win.size(), QSize(778, 605))
        # Removed per the approved compact design.
        for removed in ("sync_btn", "test_btn", "save_btn", "model_edit", "probe_card"):
            self.assertFalse(hasattr(win, removed), removed)

        # Complete /models list is imported, even a model that would fail if called:
        # this build must not make any model-inference request.
        self.relay.models = ["gpt-5.2-codex", "broken-model", "deepseek-v3.1"]
        self.relay.model_failures = {"broken-model": "not_found"}
        win.base_edit.setText(self.relay.base_url)
        win.api_edit.setText(self.relay.expected_key)
        win.install_btn.click()
        self.assertTrue(wait_until(self.app, lambda: (not win._op_busy) and bool(self.notices), 30), "install flow did not finish")
        self.assertEqual(self.notices[-1][0], "一键安装成功")
        self.assertIn("请完全退出 ChatGPT 并重新打开桌面应用。", self.notices[-1][1])
        self.assertIn("可选择 ChatGPT 新建聊天进行验证。", self.notices[-1][1])
        self.assertIn("已读取并导入 3 个模型", self.notices[-1][2].get("detail", ""))
        cfg = tomllib.loads(paths.config_path().read_text(encoding="utf-8"))
        self.assertEqual(cfg["model_provider"], "danchun")
        self.assertNotIn("model", cfg)  # no default model is chosen or written
        self.assertEqual(cfg["model_providers"]["danchun"]["base_url"], self.relay.base_url)
        self.assertEqual(cfg["model_providers"]["danchun"]["experimental_bearer_token"], self.relay.expected_key)
        catalog = json.loads(paths.catalog_path().read_text(encoding="utf-8"))
        self.assertEqual([m["slug"] for m in catalog["models"]], ["gpt-5.2-codex", "broken-model", "deepseek-v3.1"])
        self.assertEqual(win.models, self.relay.models)
        self.assertEqual(win.base_edit.text(), self.relay.base_url)
        self.assertEqual(win.api_edit.text(), self.relay.expected_key)
        self.assertEqual([r for r in self.relay.requests if r["method"] == "POST"], [])
        self.assertIn("4 / 4", win.env_ready_label.text())
        self.assertEqual(win.env_rows["node"]["state"].text(), "已安装")
        self.assertEqual(win.env_rows["codex"]["state"].text(), "已就绪")
        self.app.processEvents()
        win.grab().save(str(self.tmp / "installed.png"))
        win.grab().save(str(ROOT / "scratch" / "ui-installed.png"))

        # Reset is guarded by a confirmation dialog; cancel changes nothing.
        before = paths.config_path().read_text(encoding="utf-8")
        self.confirm_answer = False
        win.reset_btn.click()
        self.app.processEvents()
        self.assertEqual(paths.config_path().read_text(encoding="utf-8"), before)
        self.assertTrue(paths.catalog_path().exists())
        self.assertTrue(self.confirm_calls)
        args, kwargs = self.confirm_calls[-1]
        self.assertEqual(args[1], "恢复 Codex 出厂设置")
        self.assertIn("将清空 Codex 用户配置，恢复客户端默认设置，并清除 API 密钥、地址和模型环境变量。", args[2])
        self.assertIn("当前配置会自动备份，登录凭据和聊天记录保留。", args[2])
        self.assertIn("请先完全退出 Codex 和 CC Switch。确定恢复？", args[2])
        self.assertEqual(kwargs.get("confirm_text"), "确定")

        # Confirm reset: our config is cleared, history is preserved, success copy is intact.
        chat = self.codex_home / "sessions" / "history.jsonl"
        chat.parent.mkdir()
        chat.write_text("keep", encoding="utf-8")
        self.confirm_answer = True
        win.reset_btn.click()
        self.assertTrue(wait_until(self.app, lambda: (not win._op_busy) and win.base_edit.text() == "", 5))
        self.assertTrue(wait_until(self.app, lambda: not win._env_loading and win._env_report is not None, 20))
        self.assertEqual(tomllib.loads(paths.config_path().read_text(encoding="utf-8")), {})
        self.assertFalse(paths.catalog_path().exists())
        self.assertTrue(chat.exists())
        self.assertEqual(win.models, [])
        self.assertEqual(win.api_edit.text(), "")
        self.assertEqual(win.url_state.text(), "等待填写")
        self.assertEqual(self.notices[-1][0], "恢复完成")
        reset_message = self.notices[-1][1]
        self.assertIn("已恢复 Codex 默认配置，并清除用户级 API 环境变量。", reset_message)
        self.assertIn("恢复前配置备份：", reset_message)
        backup_config = next(paths.backups_dir().glob("reset-*/config.toml"))
        self.assertIn(str(backup_config), reset_message)
        self.assertTrue(reset_message.endswith("请完全退出并重新打开 Codex。"))
        win.close()
        self.app.processEvents()

    def test_api_key_masks_middle_and_keeps_real_value(self):
        win = mw.MainWindow()
        win.show()
        self._wait_env(win)
        key = "sk-1234567890abcdef"
        win.base_edit.setFocus()
        win.api_edit.setText(key)
        self.app.processEvents()
        self.assertTrue(win.api_edit._mask_label.isVisible())
        self.assertEqual(win.api_edit._mask_label.text(), "sk-••••••••••def")
        self.assertNotIn("1234567890", win.api_edit._mask_label.text())
        self.assertEqual(win.api_edit.text(), key)

        # Focusing/selecting is not allowed to reveal the middle of the key.
        win.api_edit.setFocus()
        self.app.processEvents()
        self.assertEqual(win.api_edit.echoMode(), QLineEdit.EchoMode.NoEcho)
        self.assertTrue(win.api_edit._mask_label.isVisible())
        self.assertEqual(win.api_edit.text(), key)

        # Copying while masked only copies the first-3/last-3 form.
        QApplication.clipboard().clear()
        win.api_edit.copy()
        self.assertEqual(QApplication.clipboard().text(), "sk-••••••••••def")

        # Only the eye toggle reveals the full key and allows a full copy.
        win.eye_btn.click()
        self.app.processEvents()
        self.assertTrue(win.api_edit.is_revealed())
        self.assertFalse(win.api_edit._mask_label.isVisible())
        self.assertEqual(win.api_edit.echoMode(), QLineEdit.EchoMode.Normal)
        win.api_edit.selectAll()
        win.api_edit.copy()
        self.assertEqual(QApplication.clipboard().text(), key)
        win.eye_btn.click()
        self.app.processEvents()
        self.assertFalse(win.api_edit.is_revealed())
        self.assertTrue(win.api_edit._mask_label.isVisible())

        # Saving through the install flow still writes the real key.
        win.base_edit.setText(self.relay.base_url)
        self.relay.expected_key = key
        win.install_btn.click()
        self.assertTrue(wait_until(self.app, lambda: (not win._op_busy) and bool(self.notices), 30))
        self.assertEqual(self.notices[-1][0], "一键安装成功")
        cfg = tomllib.loads(paths.config_path().read_text(encoding="utf-8"))
        self.assertEqual(cfg["model_providers"]["danchun"]["experimental_bearer_token"], key)
        small = json.loads(paths.catalog_path().read_text(encoding="utf-8"))
        self.assertEqual([m["slug"] for m in small["models"]], self.relay.models)
        win.close()
        self.app.processEvents()

    def test_install_read_failure_does_not_write_config(self):
        win = mw.MainWindow()
        win.show()
        self._wait_env(win)
        self.relay.models = []
        win.base_edit.setText(self.relay.base_url)
        win.api_edit.setText(self.relay.expected_key)
        win.install_btn.click()
        self.assertTrue(wait_until(self.app, lambda: (not win._op_busy) and bool(self.notices), 30))
        self.assertEqual(self.notices[-1][0], "环境已就绪，但读取模型列表失败")
        self.assertFalse(paths.config_path().exists())
        self.assertFalse(paths.catalog_path().exists())
        self.assertEqual(win.install_btn.text(), "一键安装并配置")
        self.assertEqual([r for r in self.relay.requests if r["method"] == "POST"], [])
        win.close()
        self.app.processEvents()

    def test_large_window_has_no_default_model_controls(self):
        win = mw.MainWindow()
        win.show()
        self._wait_env(win)
        # The approved layout is compact but still allows the window to be enlarged.
        win.resize(900, 700)
        self.app.processEvents()
        self.assertEqual(win.width(), 900)
        # The only primary action is the one-click install/configure button.
        self.assertEqual(win.install_btn.text(), "一键安装并配置")
        self.assertFalse(hasattr(win, "save_btn"))
        win.close()
        self.app.processEvents()


if __name__ == "__main__":
    unittest.main(verbosity=2)

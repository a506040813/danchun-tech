from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tests.mock_relay import MockRelay  # noqa: E402
from danchun import codex_config, paths  # noqa: E402
from danchun.api_client import (  # noqa: E402
    candidate_bases,
    extract_model_ids,
    fetch_models,
    normalize_base_url,
    test_connection,
    verify_models,
)
from danchun.state_store import load_state  # noqa: E402


class UrlAndParsingTests(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(normalize_base_url("https://relay.example.com"), "https://relay.example.com/v1")
        self.assertEqual(normalize_base_url(" https://relay.example.com/v1/ "), "https://relay.example.com/v1")
        self.assertEqual(normalize_base_url("https://relay.example.com/v1/chat/completions"), "https://relay.example.com/v1")
        self.assertEqual(normalize_base_url("https://relay.example.com/v1/responses?x=1"), "https://relay.example.com/v1")
        self.assertEqual(normalize_base_url("https://relay.example.com/v1/models/"), "https://relay.example.com/v1")
        self.assertEqual(normalize_base_url("https://relay.example.com/api/v1"), "https://relay.example.com/api/v1")
        self.assertEqual(normalize_base_url("HTTP://127.0.0.1:9000"), "http://127.0.0.1:9000/v1")

    def test_normalize_rejects_bad_input(self):
        for bad in ["", "relay.example.com/v1", "ftp://relay.example.com", "https://", "https://relay.example.com/v 1"]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    normalize_base_url(bad)

    def test_candidate_bases(self):
        self.assertEqual(candidate_bases("https://x.example/api"), ["https://x.example/api", "https://x.example/api/v1"])
        self.assertEqual(candidate_bases("https://x.example/v1"), ["https://x.example/v1"])

    def test_extract_model_ids_shapes(self):
        self.assertEqual(extract_model_ids({"data": [{"id": "a"}, {"id": "b"}, {"id": "a"}]}), ["a", "b"])
        self.assertEqual(extract_model_ids({"models": ["c", "d"]}), ["c", "d"])
        self.assertEqual(extract_model_ids({"models": [{"name": "e"}]}), ["e"])
        self.assertEqual(extract_model_ids([]), [])
        self.assertEqual(extract_model_ids({"data": [{"foo": "bar"}, {"id": " f "}]}), ["f"])


class ApiClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.relay = MockRelay()

    @classmethod
    def tearDownClass(cls):
        cls.relay.close()

    def setUp(self):
        self.relay.requests.clear()
        self.relay.models = ["gpt-5.2-codex", "claude-sonnet-4-5", "deepseek-v3.1"]
        self.relay.models_body = None
        self.relay.models_status = 200
        self.relay.response_mode = "sse_success"
        self.relay.model_failures = {}
        self.relay.expected_key = "sk-test-key"
        self.relay.require_auth = True

    def test_fetch_models_success(self):
        result = fetch_models(self.relay.base_url, "sk-test-key")
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.models, self.relay.models)
        self.assertEqual(result.base_url, self.relay.base_url)
        self.assertEqual(self.relay.requests[-1]["path"], "/v1/models")
        self.assertEqual(self.relay.requests[-1]["auth"], "Bearer sk-test-key")

    def test_fetch_models_root_and_full_endpoint_are_normalized(self):
        for raw in (self.relay.root, self.relay.base_url + "/chat/completions"):
            with self.subTest(raw=raw):
                result = fetch_models(raw, "sk-test-key")
                self.assertTrue(result.ok, result.error)
                self.assertEqual(result.base_url, self.relay.base_url)

    def test_fetch_models_wrong_key(self):
        result = fetch_models(self.relay.base_url, "wrong-key")
        self.assertFalse(result.ok)
        self.assertIn("401", result.error)
        self.assertIn("Invalid API key", result.error)

    def test_fetch_models_other_envelope(self):
        self.relay.models_body = {"models": ["qwen-coder", "kimi-k2"]}
        result = fetch_models(self.relay.base_url, "sk-test-key")
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.models, ["qwen-coder", "kimi-k2"])

    def test_fetch_models_empty_and_invalid(self):
        self.relay.models_body = {"data": []}
        result = fetch_models(self.relay.base_url, "sk-test-key")
        self.assertFalse(result.ok)
        self.assertIn("为空", result.error)

    def test_connection_success_sse(self):
        result = test_connection(self.relay.base_url, "sk-test-key", "gpt-5.2-codex", timeout=10)
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.output.strip(), "OK")
        req = self.relay.requests[-1]
        self.assertEqual(req["path"], "/v1/responses")
        self.assertEqual(req["body"]["model"], "gpt-5.2-codex")
        self.assertEqual(req["body"]["input"], "OK")
        self.assertEqual(req["body"]["max_output_tokens"], 8)
        self.assertEqual(req["auth"], "Bearer sk-test-key")

    def test_connection_plain_json_success(self):
        self.relay.response_mode = "json_success"
        result = test_connection(self.relay.base_url, "sk-test-key", "gpt-5.2-codex", timeout=10)
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.output, "OK")

    def test_connection_stream_error(self):
        self.relay.response_mode = "sse_error"
        result = test_connection(self.relay.base_url, "sk-test-key", "gpt-5.2-codex", timeout=10)
        self.assertFalse(result.ok)
        self.assertIn("model not available", result.message)

    def test_connection_http_error_and_wrong_key(self):
        self.relay.response_mode = "http_error"
        result = test_connection(self.relay.base_url, "sk-test-key", "gpt-5.2-codex", timeout=10)
        self.assertFalse(result.ok)
        self.assertIn("Responses", result.message)
        result = test_connection(self.relay.base_url, "wrong", "gpt-5.2-codex", timeout=10)
        self.assertFalse(result.ok)
        self.assertIn("401", result.message)

    def test_connection_validation(self):
        self.assertFalse(test_connection("", "k", "m").ok)
        self.assertFalse(test_connection(self.relay.base_url, "", "m").ok)
        self.assertFalse(test_connection(self.relay.base_url, "k", "").ok)

    def test_verify_models_only_returns_models_that_really_answer(self):
        self.relay.models = ["good-a", "bad-b", "good-c", "bad-c"]
        self.relay.model_failures = {"bad-b": "not_found", "bad-c": "sse_error"}
        progress = []
        result = verify_models(
            self.relay.base_url, "sk-test-key", self.relay.models,
            timeout=10, max_workers=2, progress=lambda *a: progress.append(a),
        )
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.total, 4)
        self.assertEqual(result.usable, ["good-a", "good-c"])
        self.assertEqual([c.model for c in result.excluded], ["bad-b", "bad-c"])
        self.assertIn("404", result.excluded[0].message)
        self.assertIn("model_not_available", result.excluded[1].message)
        self.assertEqual(len(progress), 4)
        posts = [r for r in self.relay.requests if r["method"] == "POST" and r["path"] == "/v1/responses"]
        self.assertEqual(sorted(r["body"]["model"] for r in posts), sorted(self.relay.models))

    def test_verify_models_all_fail(self):
        self.relay.model_failures = {"x": "not_found", "y": "not_found"}
        result = verify_models(self.relay.base_url, "sk-test-key", ["x", "y"], timeout=10, max_workers=1)
        self.assertTrue(result.ok)
        self.assertEqual(result.usable, [])
        self.assertEqual(len(result.excluded), 2)
        self.assertFalse(verify_models(self.relay.base_url, "", ["x"]).ok)


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="danchun-test-", dir=str(ROOT / "scratch")))
        self.codex_home = self.tmp / "codex"
        self.data_dir = self.tmp / "data"
        self.codex_home.mkdir(parents=True)
        self.data_dir.mkdir(parents=True)
        self.env_patch = patch.dict(
            os.environ,
            {"CODEX_HOME": str(self.codex_home), "DANCHUN_DATA_DIR": str(self.data_dir), "DANCHUN_LOCAL_DIR": str(self.tmp / "local")},
            clear=False,
        )
        self.env_patch.start()

    def tearDown(self):
        self.env_patch.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_existing_config(self):
        text = '''# keep my comment
notify = ["hello", "world"]
model = "old-model"
model_provider = "other"

[model_providers.other]
name = "other"
base_url = "https://old.example/v1"
wire_api = "responses"

[mcp_servers.demo]
command = "echo"
args = ["hi"]

[features]
browser_use = false
'''
        paths.config_path().write_text(text, encoding="utf-8")

    def test_save_updates_config_and_catalog(self):
        self._write_existing_config()
        result = codex_config.save_codex_config(
            "https://relay.example.com/v1/chat/completions",
            "sk-secret",
            "gpt-5.2-codex",
            ["claude-sonnet-4-5", "gpt-5.2-codex", "deepseek-v3.1"],
        )
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.normalized_base_url, "https://relay.example.com/v1")
        self.assertEqual(result.catalog_count, 3)
        self.assertTrue(Path(result.backup_dir, "config.toml").exists())
        data = tomllib.loads(paths.config_path().read_text(encoding="utf-8"))
        self.assertEqual(data["model"], "gpt-5.2-codex")
        self.assertEqual(data["model_provider"], "danchun")
        provider = data["model_providers"]["danchun"]
        self.assertEqual(provider["base_url"], "https://relay.example.com/v1")
        self.assertEqual(provider["wire_api"], "responses")
        self.assertFalse(provider["requires_openai_auth"])
        self.assertEqual(provider["experimental_bearer_token"], "sk-secret")
        self.assertNotIn("env_key", provider)
        self.assertEqual(data["mcp_servers"]["demo"]["command"], "echo")
        self.assertEqual(data["notify"], ["hello", "world"])
        self.assertEqual(data["model_providers"]["other"]["base_url"], "https://old.example/v1")
        self.assertEqual(data["model_catalog_json"], str(paths.catalog_path()))
        catalog = json.loads(paths.catalog_path().read_text(encoding="utf-8"))
        sl = [m["slug"] for m in catalog["models"]]
        self.assertEqual(sl, ["gpt-5.2-codex", "claude-sonnet-4-5", "deepseek-v3.1"])
        self.assertTrue(all(m["visibility"] == "list" for m in catalog["models"]))
        state = load_state()
        self.assertEqual(state["base_url"], "https://relay.example.com/v1")
        self.assertEqual(state["models"], ["claude-sonnet-4-5", "gpt-5.2-codex", "deepseek-v3.1"])
        self.assertNotIn("sk-secret", json.dumps(state))
        effective = codex_config.read_effective_config()
        self.assertTrue(effective.managed)
        self.assertEqual(effective.base_url, "https://relay.example.com/v1")
        self.assertEqual(effective.api_key, "sk-secret")
        self.assertEqual(effective.model, "gpt-5.2-codex")
        self.assertEqual(
            codex_config.models_for_current_base(state, effective.base_url),
            ["claude-sonnet-4-5", "gpt-5.2-codex", "deepseek-v3.1"],
        )

    def test_default_model_added_to_catalog_even_if_not_in_synced_list(self):
        result = codex_config.save_codex_config("https://relay.example.com", "k", "manual-model", ["a", "b"])
        self.assertTrue(result.ok, result.message)
        catalog = json.loads(paths.catalog_path().read_text(encoding="utf-8"))
        self.assertEqual([m["slug"] for m in catalog["models"]], ["manual-model", "a", "b"])
        state = load_state()
        self.assertEqual(state["models"], ["a", "b"])

    def test_save_without_models(self):
        result = codex_config.save_codex_config("https://relay.example.com", "k", "manual-model", [])
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.catalog_count, 1)
        state = load_state()
        self.assertEqual(state["last_sync_base_url"], "")

    def test_save_without_model_leaves_codex_model_absent(self):
        result = codex_config.save_codex_config("https://relay.example.com", "k", "", ["a", "b"])
        self.assertTrue(result.ok, result.message)
        data = tomllib.loads(paths.config_path().read_text(encoding="utf-8"))
        self.assertNotIn("model", data)
        catalog = json.loads(paths.catalog_path().read_text(encoding="utf-8"))
        self.assertEqual([m["slug"] for m in catalog["models"]], ["a", "b"])
        self.assertEqual(load_state()["default_model"], "")

    def test_save_without_model_preserves_existing_codex_model(self):
        paths.config_path().write_text('model = "existing-choice"\n', encoding="utf-8")
        result = codex_config.save_codex_config("https://relay.example.com", "k", "", ["a", "b"])
        self.assertTrue(result.ok, result.message)
        data = tomllib.loads(paths.config_path().read_text(encoding="utf-8"))
        self.assertEqual(data["model"], "existing-choice")
        catalog = json.loads(paths.catalog_path().read_text(encoding="utf-8"))
        self.assertEqual([m["slug"] for m in catalog["models"]], ["existing-choice", "a", "b"])
        self.assertEqual(load_state()["default_model"], "existing-choice")

    def test_invalid_existing_toml_is_backed_up_and_rebuilt(self):
        paths.config_path().write_text("model = [unterminated", encoding="utf-8")
        result = codex_config.save_codex_config("https://relay.example.com", "k", "m", ["m"])
        self.assertTrue(result.ok, result.message)
        self.assertTrue(result.warnings)
        backup_text = Path(result.backup_dir, "config.toml").read_text(encoding="utf-8")
        self.assertIn("unterminated", backup_text)
        self.assertEqual(tomllib.loads(paths.config_path().read_text(encoding="utf-8"))["model"], "m")

    def test_reset_clears_our_config_and_preserves_credentials_and_chats(self):
        self._write_existing_config()
        codex_config.save_codex_config("https://relay.example.com", "sk-secret", "m", ["m", "n"])
        auth = self.codex_home / "auth.json"
        auth.write_text('{"token":"keep-me"}', encoding="utf-8")
        session = self.codex_home / "sessions" / "chat.jsonl"
        session.parent.mkdir()
        session.write_text("chat history", encoding="utf-8")
        result = codex_config.reset_factory_settings(clear_user_env=False)
        self.assertTrue(result.ok, result.message)
        self.assertTrue(Path(result.backup_dir, "config.toml").exists())
        self.assertIn("danchun", (Path(result.backup_dir, "config.toml")).read_text(encoding="utf-8"))
        self.assertFalse(paths.catalog_path().exists())
        self.assertFalse(paths.state_path().exists())
        self.assertTrue(auth.exists())
        self.assertTrue(session.exists())
        self.assertEqual(tomllib.loads(paths.config_path().read_text(encoding="utf-8")), {})
        self.assertIn("默认", paths.config_path().read_text(encoding="utf-8"))
        self.assertEqual(codex_config.read_effective_config().base_url, "")

    def test_reset_without_files(self):
        result = codex_config.reset_factory_settings(clear_user_env=False)
        self.assertTrue(result.ok)
        self.assertEqual(tomllib.loads(paths.config_path().read_text(encoding="utf-8")), {})

    def test_read_effective_from_env_key(self):
        paths.config_path().write_text('''model = "m"
model_provider = "openclawplan"
[model_providers.openclawplan]
base_url = "https://relay.example.com/v1"
env_key = "DANCHUN_TEST_KEY_XYZ"
wire_api = "responses"
''', encoding="utf-8")
        with patch.dict(os.environ, {"DANCHUN_TEST_KEY_XYZ": "from-env"}):
            effective = codex_config.read_effective_config()
        self.assertEqual(effective.api_key, "from-env")
        self.assertEqual(effective.base_url, "https://relay.example.com/v1")
        self.assertEqual(effective.model, "m")


if __name__ == "__main__":
    unittest.main(verbosity=2)

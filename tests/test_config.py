"""环境变量配置测试。"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.config import (
    Settings,
    load_dotenv_into,
    load_settings,
    user_config_file,
    user_env_file,
    user_home_dir,
    user_sessions_dir,
)
from app.model import DeepSeekClient, ModelError


class SettingsTests(unittest.TestCase):
    def test_independent_auxiliary_models_support_explicit_env_values(self):
        settings = load_settings(
            {
                "DEEPSEEK_API_KEY": "key-value",
                "DEEPSEEK_BASE_URL": "https://api.deepseek.com/v1",
                "DEEPSEEK_MODEL": "deepseek-chat",
                "COMPACTION_MODEL": "auto/step-5",
                "TITLE_MODEL": "kimi/k3.1-pro",
                "THINKING_SUMMARY_MODEL": "legacy-summary",
            }
        )
        self.assertEqual(settings.compaction_model, "auto/step-5")
        self.assertEqual(settings.title_model, "kimi/k3.1-pro")
        self.assertIsNone(settings.summary_model)

    def test_legacy_summary_model_only_falls_back_to_compaction(self):
        settings = load_settings(
            {
                "DEEPSEEK_API_KEY": "key-value",
                "DEEPSEEK_BASE_URL": "https://api.deepseek.com/v1",
                "DEEPSEEK_MODEL": "deepseek-chat",
                "THINKING_SUMMARY_MODEL": " legacy-summary ",
            }
        )
        self.assertEqual(settings.compaction_model, "legacy-summary")
        self.assertIsNone(settings.title_model)

    def test_auxiliary_models_default_to_none(self):
        settings = load_settings({})
        self.assertIsNone(settings.compaction_model)
        self.assertIsNone(settings.title_model)

    def test_defaults_and_env_values(self):
        settings = load_settings(
            {
                "DEEPSEEK_API_KEY": "key-value",
                "DEEPSEEK_BASE_URL": "https://api.deepseek.com/v1",
                "DEEPSEEK_MODEL": "deepseek-chat",
            }
        )
        self.assertTrue(settings.model_ready)
        self.assertEqual(settings.host, "127.0.0.1")
        self.assertEqual(settings.port, 8000)
        self.assertIsNone(settings.config_error)

    def test_missing_key_reports_readable_error_without_secret(self):
        settings = load_settings({"DEEPSEEK_MODEL": "deepseek-chat"})
        self.assertFalse(settings.model_ready)
        self.assertIn("DEEPSEEK_API_KEY", settings.config_error)
        self.assertIn("DEEPSEEK_BASE_URL", settings.config_error)
        self.assertNotIn("deepseek-chat", settings.config_error)

    def test_invalid_port_is_rejected(self):
        with self.assertRaises(ValueError):
            load_settings({"MYAGENT_PORT": "not-a-port"})
        with self.assertRaises(ValueError):
            load_settings({"MYAGENT_PORT": "70000"})

    def test_thinking_defaults(self):
        settings = load_settings({})
        self.assertEqual(settings.reasoning_effort, "high")
        self.assertTrue(settings.thinking_summary_enabled)
        self.assertEqual(settings.thinking_summary_threshold, 100)
        self.assertEqual(settings.thinking_summary_chunk_chars, 600)
        self.assertEqual(settings.thinking_summary_max_chars, 40)
        self.assertEqual(settings.thinking_summary_timeout_seconds, 30.0)
        self.assertEqual(settings.thinking_summary_concurrency, 3)

    def test_thinking_env_values(self):
        settings = load_settings(
            {
                "DEEPSEEK_REASONING_EFFORT": "max",
                "THINKING_SUMMARY_ENABLED": "false",
                "THINKING_SUMMARY_THRESHOLD": "80",
                "THINKING_SUMMARY_CHUNK_CHARS": "800",
                "THINKING_SUMMARY_MAX_CHARS": "60",
                "THINKING_SUMMARY_TIMEOUT_SECONDS": "12.5",
                "THINKING_SUMMARY_CONCURRENCY": "2",
            }
        )
        self.assertEqual(settings.reasoning_effort, "max")
        self.assertFalse(settings.thinking_summary_enabled)
        self.assertEqual(settings.thinking_summary_threshold, 80)
        self.assertEqual(settings.thinking_summary_chunk_chars, 800)
        self.assertEqual(settings.thinking_summary_max_chars, 60)
        self.assertEqual(settings.thinking_summary_timeout_seconds, 12.5)
        self.assertEqual(settings.thinking_summary_concurrency, 2)

    def test_invalid_thinking_config_is_rejected(self):
        for env in (
            {"THINKING_SUMMARY_CHUNK_CHARS": "100"},
            {"THINKING_SUMMARY_THRESHOLD": "0"},
            {"THINKING_SUMMARY_ENABLED": "maybe"},
            {"THINKING_SUMMARY_TIMEOUT_SECONDS": "0"},
            {"THINKING_SUMMARY_CONCURRENCY": "0"},
            {"DEEPSEEK_REASONING_EFFORT": "ultra"},
        ):
            with self.assertRaises(ValueError):
                load_settings(env)

    def test_deepseek_client_requires_complete_config(self):
        with self.assertRaises(ModelError):
            DeepSeekClient(Settings())

    def test_model_label_hides_missing_config(self):
        self.assertEqual(Settings().model_label, "未配置")

    def test_dotenv_file_supplies_missing_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "\n".join(
                    [
                        "# 注释行会被忽略",
                        "DEEPSEEK_API_KEY=from-file",
                        'DEEPSEEK_BASE_URL="https://example.com/v1"',
                        "export DEEPSEEK_MODEL='deepseek-chat'",
                        "NOT_A_VALID_LINE",
                    ]
                ),
                encoding="utf-8-sig",
            )
            target = {"DEEPSEEK_MODEL": "from-environment", "DEEPSEEK_API_KEY": ""}
            load_dotenv_into(target, env_file)

            self.assertEqual(target["DEEPSEEK_API_KEY"], "from-file")
            self.assertEqual(target["DEEPSEEK_BASE_URL"], "https://example.com/v1")
            # 已存在的非空环境变量优先于 .env
            self.assertEqual(target["DEEPSEEK_MODEL"], "from-environment")

    def test_missing_dotenv_file_is_ignored(self):
        target = {"DEEPSEEK_API_KEY": "keep-me"}
        load_dotenv_into(target, Path(tempfile.gettempdir()) / "myagent-no-such.env")
        self.assertEqual(target, {"DEEPSEEK_API_KEY": "keep-me"})

    def test_user_home_dir_defaults_to_dot_myagent_and_supports_override(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MYAGENT_HOME", None)
            self.assertEqual(user_home_dir(), (Path.home() / ".myagent").resolve())
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "custom_home"
            with mock.patch.dict(os.environ, {"MYAGENT_HOME": str(custom)}, clear=False):
                self.assertEqual(user_home_dir(), custom.resolve())
                self.assertEqual(user_env_file(), custom.resolve() / ".env")
                self.assertEqual(user_config_file(), custom.resolve() / "config.json")
                self.assertEqual(user_sessions_dir(), custom.resolve() / "sessions")


if __name__ == "__main__":
    unittest.main()

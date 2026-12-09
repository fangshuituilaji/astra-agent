"""环境变量配置测试。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.config import Settings, load_dotenv_into, load_settings
from app.model import DeepSeekClient, ModelError


class SettingsTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()

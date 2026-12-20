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
    user_attachments_dir,
    user_config_file,
    user_env_file,
    user_global_skills_dir,
    user_home_dir,
    user_jobs_dir,
    user_logs_dir,
    user_mcp_config_file,
    user_sessions_dir,
    user_webview_dir,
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

    def test_user_home_dir_defaults_to_dot_astra(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("app.config.Path.home", return_value=Path(tmp)), mock.patch.dict(
                os.environ, {}, clear=True
            ):
                expected = (Path(tmp) / ".astra").resolve()
                self.assertEqual(user_home_dir(), expected)
                self.assertEqual(user_env_file(), expected / ".env")
                self.assertEqual(user_config_file(), expected / "config.json")
                self.assertEqual(user_mcp_config_file(), expected / "mcp.json")
                self.assertEqual(user_sessions_dir(), expected / "sessions")
                self.assertEqual(user_attachments_dir(), expected / "attachments")
                self.assertEqual(user_jobs_dir(), expected / "jobs")
                self.assertEqual(user_logs_dir(), expected / "logs")
                self.assertEqual(user_webview_dir(), expected / "webview")

    def test_legacy_user_home_is_copied_completely_and_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            legacy = home / ".myagent"
            payloads = {
                ".env": b"DEEPSEEK_MODEL=legacy-model\n",
                "config.json": b'{"workspace": "/legacy/project", "model_selection": "keep"}',
                "mcp.json": b'{"mcpServers": {"legacy": {"command": "legacy-server"}}}',
                "sessions/nested/session.json": b'{"messages": ["keep"]}',
                "attachments/nested/report.pdf": b"legacy attachment",
                "jobs/nested/job.log": b"legacy job",
                "logs/nested/astra.log": b"legacy log",
                "webview/nested/cache.bin": b"legacy cache",
            }
            for relative, payload in payloads.items():
                target = legacy / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
            (legacy / "empty-directory").mkdir()
            legacy_directories = {
                path.relative_to(legacy) for path in legacy.rglob("*") if path.is_dir()
            }

            with mock.patch("app.config.Path.home", return_value=home), mock.patch.dict(
                os.environ, {}, clear=True
            ):
                target = user_home_dir()

            expected = (home / ".astra").resolve()
            self.assertEqual(target, expected)
            for relative, payload in payloads.items():
                self.assertEqual((target / relative).read_bytes(), payload)
                self.assertEqual((legacy / relative).read_bytes(), payload)
            self.assertTrue((target / "empty-directory").is_dir())
            target_directories = {
                path.relative_to(target) for path in target.rglob("*") if path.is_dir()
            }
            self.assertEqual(target_directories, legacy_directories)
            (target / "sessions" / "new-only.txt").write_text("new", encoding="utf-8")
            self.assertFalse((legacy / "sessions" / "new-only.txt").exists())

    def test_existing_astra_home_is_never_overwritten_by_legacy_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            legacy = home / ".myagent"
            target = home / ".astra"
            legacy.mkdir()
            target.mkdir()
            (legacy / "config.json").write_text('{"workspace": "/legacy"}', encoding="utf-8")
            (legacy / "sessions").mkdir()
            (legacy / "sessions" / "legacy.json").write_text("legacy", encoding="utf-8")
            (target / "config.json").write_text('{"workspace": "/astra"}', encoding="utf-8")
            (target / "sessions").mkdir()
            (target / "sessions" / "current.json").write_text("current", encoding="utf-8")

            with mock.patch("app.config.Path.home", return_value=home), mock.patch.dict(
                os.environ, {}, clear=True
            ):
                resolved = user_home_dir()

            self.assertEqual(resolved, target.resolve())
            self.assertEqual(
                (target / "config.json").read_text(encoding="utf-8"),
                '{"workspace": "/astra"}',
            )
            self.assertEqual(
                (target / "sessions" / "current.json").read_text(encoding="utf-8"),
                "current",
            )
            self.assertFalse((target / "sessions" / "legacy.json").exists())
            self.assertEqual(
                (legacy / "sessions" / "legacy.json").read_text(encoding="utf-8"),
                "legacy",
            )

    def test_astra_home_override_wins_and_legacy_home_override_remains_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            astra_home = root / "isolated-astra"
            legacy_home = root / "isolated-legacy"
            environments = (
                ({"ASTRA_HOME": str(astra_home), "MYAGENT_HOME": str(legacy_home)}, astra_home),
                ({"MYAGENT_HOME": str(legacy_home)}, legacy_home),
                ({"ASTRA_HOME": str(astra_home)}, astra_home),
            )
            for environment, expected in environments:
                with self.subTest(environment=environment), mock.patch.dict(
                    os.environ, environment, clear=True
                ):
                    self.assertEqual(user_home_dir(), expected.resolve())
                    self.assertEqual(user_config_file(), expected.resolve() / "config.json")

    def test_custom_home_does_not_copy_real_legacy_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            real_home = root / "real-home"
            legacy = real_home / ".myagent"
            custom = root / "isolated"
            legacy.mkdir(parents=True)
            (legacy / "config.json").write_text('{"workspace": "/real"}', encoding="utf-8")

            environments = (
                {"ASTRA_HOME": str(custom)},
                {"MYAGENT_HOME": str(custom)},
            )
            for environment in environments:
                with self.subTest(environment=environment), mock.patch(
                    "app.config.Path.home", return_value=real_home
                ), mock.patch.dict(os.environ, environment, clear=True):
                    self.assertEqual(user_home_dir(), custom.resolve())
                    self.assertFalse(custom.exists())
                    self.assertEqual(
                        (legacy / "config.json").read_text(encoding="utf-8"),
                        '{"workspace": "/real"}',
                    )

    def test_astra_host_and_port_win_while_legacy_names_remain_supported(self):
        environments = (
            (
                {
                    "ASTRA_HOST": "0.0.0.0",
                    "ASTRA_PORT": "9100",
                    "MYAGENT_HOST": "127.0.0.2",
                    "MYAGENT_PORT": "9200",
                },
                "0.0.0.0",
                9100,
            ),
            ({"MYAGENT_HOST": "127.0.0.2", "MYAGENT_PORT": "9200"}, "127.0.0.2", 9200),
            ({"ASTRA_HOST": "0.0.0.0", "ASTRA_PORT": "9100"}, "0.0.0.0", 9100),
        )
        for environment, host, port in environments:
                with self.subTest(environment=environment):
                    settings = load_settings(environment)
                    self.assertEqual(settings.host, host)
                    self.assertEqual(settings.port, port)

    def test_invalid_astra_port_is_rejected_even_with_valid_legacy_port(self):
        for raw_port in ("not-a-port", "70000"):
            with self.subTest(raw_port=raw_port), self.assertRaises(ValueError):
                load_settings({"ASTRA_PORT": raw_port, "MYAGENT_PORT": "8000"})

    def test_shared_skills_default_and_new_override_priority(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            astra_skills = home / "astra-skills"
            legacy_skills = home / "legacy-skills"
            environments = (
                ({}, home / ".agents" / "skills"),
                ({"MYAGENT_SKILLS_DIR": str(legacy_skills)}, legacy_skills),
                ({"ASTRA_SKILLS_DIR": str(astra_skills)}, astra_skills),
                (
                    {
                        "ASTRA_SKILLS_DIR": str(astra_skills),
                        "MYAGENT_SKILLS_DIR": str(legacy_skills),
                    },
                    astra_skills,
                ),
            )
            for environment, expected in environments:
                with self.subTest(environment=environment), mock.patch(
                    "app.config.Path.home", return_value=home
                ), mock.patch.dict(os.environ, environment, clear=True):
                    self.assertEqual(user_global_skills_dir(), expected.resolve())

    def test_env_example_documents_astra_variable_names(self):
        content = (Path(__file__).resolve().parents[1] / ".env.example").read_text(
            encoding="utf-8"
        )
        active_lines = [
            line.strip()
            for line in content.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        keys = {line.split("=", 1)[0] for line in active_lines}
        self.assertIn("ASTRA_HOST", keys)
        self.assertIn("ASTRA_PORT", keys)
        self.assertNotIn("MYAGENT_HOST", keys)
        self.assertNotIn("MYAGENT_PORT", keys)


if __name__ == "__main__":
    unittest.main()

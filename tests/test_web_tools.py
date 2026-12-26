from __future__ import annotations

import asyncio
import copy
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from unittest.mock import AsyncMock

import httpx
from fastapi.testclient import TestClient

from app.config import (
    Settings,
    clear_deepseek_api_key,
    get_deepseek_api_key,
    mask_api_key,
    normalize_deepseek_api_key,
    read_user_env_value,
    remove_user_env_value,
    save_deepseek_api_key,
    update_user_env_value,
    web_tools_config_status,
)
from app.main import create_app
from app.model import ModelReply
from app.tools import web as web_module
from app.tools.base import ToolContext
from app.tools.registry import build_default_registry, build_subagent_registry
from app.tools.web import (
    FETCH_URL_SPEC,
    MAX_OUTPUT_BYTES,
    MAX_RETRIES,
    REQUEST_TIMEOUT_SECONDS,
    RETRY_AFTER_MAX_SECONDS,
    RETRY_BACKOFF_BASE_SECONDS,
    TOTAL_TIMEOUT_SECONDS,
    WEB_SEARCH_SPEC,
    truncate_utf8_bytes,
)


SEARCH_RESULT_FIELDS = {
    "title",
    "url",
    "snippet",
    "summary",
    "content",
    "site_name",
    "date",
    "authority",
    "rerank_score",
}

SEARCH_RESULT_FULL = {
    "title": "DeepSeek V4 模型发布",
    "url": "https://example.com/deepseek-v4",
    "snippet": "DeepSeek V4 已上线，支持工具调用与长上下文。",
    "summary": "DeepSeek 发布了 V4 模型，改进了工具调用与长上下文能力……",
    "content": "",
    "site_name": "Example News",
    "date": "2026-06-01T08:00:00+08:00",
    "authority": 3,
    "rerank_score": 2.4,
    "site_icon": "https://example.com/favicon.ico",
    "extra_field": "must be dropped",
}

SEARCH_ENDPOINT = "https://api.deepseek.com/v1/tools/search"
FETCH_ENDPOINT = "https://api.deepseek.com/v1/tools/fetch"


class ScriptedModel:
    def __init__(self, replies=None):
        self.replies = list(replies or [])

    async def stream(self, messages, tools, on_reasoning_delta=None):
        if not self.replies:
            return ModelReply(content="默认回复。")
        return self.replies.pop(0)

    async def summarize(self, text, max_chars):
        return "思考摘要。"


class WebToolsTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.astra_home = self.root / "astra-home"
        self._env_patch = mock.patch.dict(os.environ, {}, clear=False)
        self._env_patch.start()
        os.environ.pop("DEEPSEEK_API_KEY", None)
        os.environ["ASTRA_HOME"] = str(self.astra_home)
        self._sleep_patch = mock.patch.object(web_module, "_sleep", new=AsyncMock())
        self.sleep_mock = self._sleep_patch.start()
        web_module._HTTP_TRANSPORT = None
        self.requests: list[dict] = []
        self.registry = build_default_registry()
        self.ctx = ToolContext(workspace=str(self.workspace))

    def tearDown(self):
        web_module._HTTP_TRANSPORT = None
        self._sleep_patch.stop()
        self._env_patch.stop()
        self._tmp.cleanup()

    def mock_upstream(self, responder):
        def handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8")) if request.content else None
            record = {
                "method": request.method,
                "url": str(request.url),
                "headers": {k.lower(): v for k, v in request.headers.items()},
                "body": body,
                "timeout": request.extensions.get("timeout"),
            }
            self.requests.append(record)
            result = responder(len(self.requests), record)
            if isinstance(result, BaseException):
                raise result
            return result

        web_module._HTTP_TRANSPORT = httpx.MockTransport(handler)

    def ok_search_response(self, results=None, count=None, query=None):
        items = [copy.deepcopy(SEARCH_RESULT_FULL)] if results is None else results
        payload = {
            "query": "DeepSeek V4 模型 发布" if query is None else query,
            "count": len(items) if count is None else count,
            "results": items,
        }
        self.mock_upstream(lambda _n, _req: httpx.Response(200, json=payload))
        return payload

    def configure_key(self, key="sk-web-key-12345678"):
        os.environ["DEEPSEEK_API_KEY"] = key
        return key

    def set_env_file_key(self, key):
        env_file = self.astra_home / ".env"
        env_file.parent.mkdir(parents=True, exist_ok=True)
        env_file.write_text(f"DEEPSEEK_API_KEY={key}\n", encoding="utf-8")
        return env_file

    def execute(self, name, arguments, ctx=None):
        return asyncio.run(self.registry.execute(name, arguments, ctx or self.ctx))

    def make_client(self, model=None, settings=None) -> TestClient:
        app = create_app(
            settings=settings or Settings(magpie_enabled=False),
            model=model,
            default_workspace=self.workspace,
            sessions_dir=self.root / "sessions",
            config_file=self.root / "config.json",
            attachments_dir=self.root / "attachments",
            jobs_dir=self.root / "jobs",
            global_skills_dir=self.root / "skills",
            projects_file=self.root / "projects.json",
            mcp_config_file=self.root / "mcp.json",
        )
        return TestClient(app)

    def wait_for_terminal(self, client: TestClient, task_id: str, timeout: float = 6.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            state = client.get("/api/state").json()
            task = state.get("task")
            if task and task["task_id"] == task_id and task["status"] in {
                "completed",
                "failed",
                "stopped",
            }:
                return state
            time.sleep(0.02)
        self.fail("任务未在预期时间内进入终态")


class WebToolRegistryTests(WebToolsTestBase):
    def test_specs_and_both_registries_register_web_tools(self):
        self.assertEqual(WEB_SEARCH_SPEC.name, "web_search")
        self.assertEqual(FETCH_URL_SPEC.name, "fetch_url")

        default_registry = build_default_registry()
        for name in ("web_search", "fetch_url"):
            self.assertIn(name, default_registry.names)
        for legacy in (
            "read_file",
            "write_file",
            "list_files",
            "run_command",
            "command_status",
            "stop_command",
            "run_subagent",
            "subagent_status",
            "stop_subagent",
            "load_skill",
            "read_skill_resource",
        ):
            self.assertIn(legacy, default_registry.names)

        sub_registry = build_subagent_registry()
        for name in ("web_search", "fetch_url", "read_file", "run_command"):
            self.assertIn(name, sub_registry.names)

        search_schema = default_registry.definitions()
        names = [item["function"]["name"] for item in search_schema]
        self.assertEqual(names.count("web_search"), 1)
        self.assertEqual(names.count("fetch_url"), 1)

    def test_state_endpoint_lists_web_tools_without_leaking_key(self):
        secret = "sk-state-secret-1234abcd"
        with self.make_client() as client:
            put = client.put("/api/web-tools/config", json={"api_key": secret})
            self.assertEqual(put.status_code, 200)
            state = client.get("/api/state")
            self.assertEqual(state.status_code, 200)
            payload = state.json()
            tool_names = [tool["name"] for tool in payload["tools"]]
            self.assertEqual(len(tool_names), 16)
            self.assertIn("web_search", tool_names)
            self.assertIn("fetch_url", tool_names)
            self.assertIn("grep", tool_names)
            self.assertIn("glob", tool_names)
            self.assertIn("patch_file", tool_names)
            self.assertNotIn(secret, state.text)
            page = client.get("/")
            self.assertNotIn(secret, page.text)

    def test_web_tools_available_in_auto_and_bypass_permission_modes(self):
        self.set_env_file_key("sk-mode-key-12345678")
        os.environ.pop("DEEPSEEK_API_KEY", None)
        self.ok_search_response()

        for mode in ("auto", "bypass"):
            ctx = ToolContext(workspace=str(self.workspace), permission_mode=mode)
            result = asyncio.run(
                self.registry.execute("web_search", {"query": f"mode {mode}"}, ctx)
            )
            self.assertTrue(result.ok, (mode, result.error))
            self.assertEqual(result.data["results"][0]["title"], "DeepSeek V4 模型发布")

        self.assertEqual(len(self.requests), 2)
        for record in self.requests:
            self.assertEqual(
                record["headers"]["authorization"], "Bearer sk-mode-key-12345678"
            )


class WebToolsConfigTests(WebToolsTestBase):
    def test_mask_api_key_never_reveals_full_key(self):
        key = "sk-1234567890abcd"
        masked = mask_api_key(key)
        self.assertEqual(masked, "sk-****abcd")
        self.assertNotIn(key, masked)
        self.assertEqual(mask_api_key(""), "")
        self.assertEqual(mask_api_key(None), "")
        for short in ("abcd", "abcde", "test-secret-key-value"):
            masked_short = mask_api_key(short)
            self.assertIn("****", masked_short)
            self.assertNotIn(short, masked_short)

    def test_normalize_api_key_rejects_empty_and_unsafe_values(self):
        for bad in ("", "   ", "\n\t", "sk-a b", "sk-a\nOTHER=1", "x" * 513, "sk-中文", 123, None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                normalize_deepseek_api_key(bad)
        self.assertEqual(
            normalize_deepseek_api_key("  sk-ok-12345678  "), "sk-ok-12345678"
        )

    def test_env_file_update_replaces_only_target_line_and_keeps_other_lines(self):
        self.astra_home.mkdir(parents=True)
        env_file = self.astra_home / ".env"
        original = (
            "# 顶部注释\n"
            "DEEPSEEK_BASE_URL=https://api.deepseek.com/v1\n"
            "DEEPSEEK_MODEL=deepseek-chat\n"
            "\n"
            "OTHER_SECRET=keep-me\n"
            "DEEPSEEK_API_KEY=sk-old-key-00000000\n"
            "TAIL=last-line-no-newline"
        )
        env_file.write_text(original, encoding="utf-8")

        save_deepseek_api_key("sk-new-key-12345678")

        expected = original.replace(
            "DEEPSEEK_API_KEY=sk-old-key-00000000",
            "DEEPSEEK_API_KEY=sk-new-key-12345678",
        )
        self.assertEqual(env_file.read_text(encoding="utf-8"), expected)
        self.assertEqual(
            [p.name for p in self.astra_home.iterdir()], [".env"], "不得残留临时文件"
        )
        self.assertEqual(
            read_user_env_value("DEEPSEEK_BASE_URL"), "https://api.deepseek.com/v1"
        )
        self.assertEqual(os.environ.get("DEEPSEEK_API_KEY"), "sk-new-key-12345678")

    def test_env_file_update_handles_duplicates_export_append_bom_and_crlf(self):
        self.astra_home.mkdir(parents=True)
        env_file = self.astra_home / ".env"
        env_file.write_text(
            'DEEPSEEK_API_KEY=one\nKEEP=1\nexport DEEPSEEK_API_KEY="two"\n',
            encoding="utf-8",
        )
        update_user_env_value("DEEPSEEK_API_KEY", "three")
        self.assertEqual(
            env_file.read_text(encoding="utf-8"),
            "DEEPSEEK_API_KEY=three\nKEEP=1\n",
        )

        no_newline = self.root / "append.env"
        no_newline.write_text("FOO=1", encoding="utf-8")
        update_user_env_value("DEEPSEEK_API_KEY", "appended", env_file=no_newline)
        self.assertEqual(
            no_newline.read_text(encoding="utf-8"),
            "FOO=1\nDEEPSEEK_API_KEY=appended\n",
        )

        created = self.root / "missing-dir" / ".env"
        update_user_env_value("DEEPSEEK_API_KEY", "created", env_file=created)
        self.assertEqual(
            created.read_text(encoding="utf-8"), "DEEPSEEK_API_KEY=created\n"
        )

        bom_crlf = self.root / "bom.env"
        bom_crlf.write_bytes(
            b"\xef\xbb\xbfA=1\r\nDEEPSEEK_API_KEY=old\r\nB=2\r\n"
        )
        update_user_env_value("DEEPSEEK_API_KEY", "new", env_file=bom_crlf)
        self.assertEqual(
            bom_crlf.read_bytes(),
            b"\xef\xbb\xbfA=1\r\nDEEPSEEK_API_KEY=new\r\nB=2\r\n",
        )

    def test_env_file_remove_only_deletes_target_key(self):
        self.astra_home.mkdir(parents=True)
        env_file = self.astra_home / ".env"
        env_file.write_text(
            "# keep comment\n"
            "FOO=1\n"
            "DEEPSEEK_API_KEY=sk-remove-me-12345678\n"
            " export DEEPSEEK_API_KEY='dup'\n"
            "BAR=2\n",
            encoding="utf-8",
        )
        os.environ["DEEPSEEK_API_KEY"] = "sk-remove-me-12345678"

        self.assertTrue(remove_user_env_value("DEEPSEEK_API_KEY"))
        self.assertEqual(
            env_file.read_text(encoding="utf-8"),
            "# keep comment\nFOO=1\nBAR=2\n",
        )
        self.assertFalse(remove_user_env_value("DEEPSEEK_API_KEY"))

        clear_deepseek_api_key()
        self.assertNotIn("DEEPSEEK_API_KEY", os.environ)
        self.assertEqual(
            env_file.read_text(encoding="utf-8"),
            "# keep comment\nFOO=1\nBAR=2\n",
        )

        missing = self.root / "no-such-home"
        with mock.patch.dict(os.environ, {"ASTRA_HOME": str(missing)}):
            clear_deepseek_api_key()
        self.assertFalse(missing.exists())

    def test_api_key_resolution_prefers_latest_saved_value_and_env_fallback(self):
        self.assertIsNone(get_deepseek_api_key())
        self.assertEqual(
            web_tools_config_status(),
            {"configured": False, "key_preview": "", "effective": False},
        )

        os.environ["DEEPSEEK_API_KEY"] = "sk-env-only-12345678"
        self.assertEqual(get_deepseek_api_key(), "sk-env-only-12345678")

        self.set_env_file_key("sk-file-saved-12345678")
        self.assertEqual(
            get_deepseek_api_key(), "sk-file-saved-12345678", "最新保存的文件配置优先于环境变量"
        )

        save_deepseek_api_key("sk-newest-saved-87654321")
        self.assertEqual(get_deepseek_api_key(), "sk-newest-saved-87654321")
        self.assertEqual(os.environ["DEEPSEEK_API_KEY"], "sk-newest-saved-87654321")
        status = web_tools_config_status()
        self.assertEqual(
            status,
            {
                "configured": True,
                "key_preview": "sk-****4321",
                "effective": True,
            },
        )
        self.assertNotIn("sk-newest-saved-87654321", json.dumps(status))

        clear_deepseek_api_key()
        self.assertIsNone(get_deepseek_api_key())
        self.assertFalse(web_tools_config_status()["configured"])

    def test_non_ascii_placeholder_key_is_invalid_and_never_sent(self):
        self.mock_upstream(lambda _n, _req: httpx.Response(200, json={}))
        self.set_env_file_key("sk-请替换为你的API密钥")
        self.assertEqual(
            web_tools_config_status(),
            {"configured": False, "key_preview": "", "effective": False},
        )
        with self.make_client() as client:
            status = client.get("/api/web-tools/config")
            self.assertEqual(status.status_code, 200)
            self.assertEqual(
                status.json(),
                {"configured": False, "key_preview": "", "effective": False},
            )
        for name, args in (
            ("web_search", {"query": "test"}),
            ("fetch_url", {"url": "https://example.com/a"}),
        ):
            with self.subTest(tool=name):
                result = self.execute(name, args)
                self.assertFalse(result.ok)
                self.assertEqual(result.error.code, "web_tools_invalid_api_key")
                self.assertIn("设置 → 联网工具", result.error.message)
        self.assertEqual(self.requests, [], "格式无效的 Key 不得发起上游请求")

        (self.astra_home / ".env").unlink()
        os.environ["DEEPSEEK_API_KEY"] = "sk-has space"
        result = self.execute("web_search", {"query": "env invalid"})
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "web_tools_invalid_api_key")
        self.assertEqual(self.requests, [])

    def test_config_endpoints_lifecycle_validation_and_no_key_leak(self):
        secret_one = "sk-first-secret-1234abcd"
        secret_two = "sk-second-secret-wxyz9876"
        self.astra_home.mkdir(parents=True)
        env_file = self.astra_home / ".env"
        env_file.write_text(
            "DEEPSEEK_BASE_URL=https://api.deepseek.com/v1\nKEEP=1\n",
            encoding="utf-8",
        )

        with self.make_client() as client:
            initial = client.get("/api/web-tools/config")
            self.assertEqual(initial.status_code, 200)
            self.assertEqual(
                initial.json(),
                {"configured": False, "key_preview": "", "effective": False},
            )

            saved = client.put("/api/web-tools/config", json={"api_key": f"  {secret_one}  "})
            self.assertEqual(saved.status_code, 200)
            self.assertEqual(
                saved.json(),
                {
                    "configured": True,
                    "key_preview": "sk-****abcd",
                    "effective": True,
                },
            )
            self.assertNotIn(secret_one, saved.text)
            self.assertEqual(
                env_file.read_text(encoding="utf-8"),
                f"DEEPSEEK_BASE_URL=https://api.deepseek.com/v1\nKEEP=1\n"
                f"DEEPSEEK_API_KEY={secret_one}\n",
            )

            got = client.get("/api/web-tools/config")
            self.assertEqual(got.json(), saved.json())
            self.assertNotIn(secret_one, got.text)

            replaced = client.put("/api/web-tools/config", json={"api_key": secret_two})
            self.assertEqual(replaced.status_code, 200)
            self.assertEqual(replaced.json()["key_preview"], "sk-****9876")
            self.assertNotIn(secret_two, replaced.text)
            content = env_file.read_text(encoding="utf-8")
            self.assertIn("DEEPSEEK_BASE_URL=https://api.deepseek.com/v1\n", content)
            self.assertIn("KEEP=1\n", content)
            self.assertNotIn(secret_one, content)
            self.assertNotIn("DEEPSEEK_API_KEY=" + secret_one, content)
            self.assertIn("DEEPSEEK_API_KEY=" + secret_two, content)

            for bad_payload in (
                {"api_key": ""},
                {"api_key": "   "},
                {"api_key": "sk-bad\nINJECT=1"},
                {"api_key": "sk-bad key"},
                {"api_key": "x" * 513},
                {},
                {"api_key": 123},
            ):
                with self.subTest(payload=bad_payload):
                    bad = client.put("/api/web-tools/config", json=bad_payload)
                    self.assertEqual(bad.status_code, 422)
                    self.assertIn("detail", bad.json())
                    self.assertNotIn(secret_two, bad.text)
                    self.assertNotIn("INJECT=1", env_file.read_text(encoding="utf-8"))

            # 模拟重启：清除进程环境后仍可从 ~/.astra/.env 读取已保存 Key
            os.environ.pop("DEEPSEEK_API_KEY", None)
            restarted = client.get("/api/web-tools/config")
            self.assertEqual(
                restarted.json(),
                {
                    "configured": True,
                    "key_preview": "sk-****9876",
                    "effective": True,
                },
            )

            cleared = client.delete("/api/web-tools/config")
            self.assertEqual(cleared.status_code, 200)
            self.assertEqual(
                cleared.json(),
                {"configured": False, "key_preview": "", "effective": False},
            )
            self.assertNotIn(secret_two, cleared.text)
            self.assertEqual(
                env_file.read_text(encoding="utf-8"),
                "DEEPSEEK_BASE_URL=https://api.deepseek.com/v1\nKEEP=1\n",
            )

            page = client.get("/")
            js = client.get("/static/app.js")
            for text in (page.text, js.text):
                self.assertNotIn(secret_one, text)
                self.assertNotIn(secret_two, text)

    def test_save_and_clear_affect_next_tool_call_immediately(self):
        self.ok_search_response()
        first = self.execute("web_search", {"query": "before config"})
        self.assertFalse(first.ok)
        self.assertEqual(first.error.code, "web_tools_not_configured")
        self.assertEqual(self.requests, [])

        save_deepseek_api_key("sk-first-key-12345678")
        second = self.execute("web_search", {"query": "after first save"})
        self.assertTrue(second.ok, second.error)
        self.assertEqual(
            self.requests[-1]["headers"]["authorization"],
            "Bearer sk-first-key-12345678",
        )

        save_deepseek_api_key("sk-second-key-87654321")
        third = self.execute("web_search", {"query": "after second save"})
        self.assertTrue(third.ok, third.error)
        self.assertEqual(
            self.requests[-1]["headers"]["authorization"],
            "Bearer sk-second-key-87654321",
        )

        clear_deepseek_api_key()
        fourth = self.execute("web_search", {"query": "after clear"})
        self.assertFalse(fourth.ok)
        self.assertEqual(fourth.error.code, "web_tools_not_configured")
        self.assertEqual(len(self.requests), 2)

    def test_saved_key_does_not_break_existing_model_conversation(self):
        secret = "sk-saved-while-chat-123456"
        settings = Settings(
            api_key="test-model-key-value",
            base_url="http://127.0.0.1:9/v1",
            model="deepseek-chat",
            magpie_enabled=False,
        )
        model = ScriptedModel([ModelReply(content="对话正常完成。")])
        with self.make_client(model=model, settings=settings) as client:
            saved = client.put("/api/web-tools/config", json={"api_key": secret})
            self.assertEqual(saved.status_code, 200)
            response = client.post(
                "/api/tasks",
                json={"prompt": "你好", "workspace": str(self.workspace)},
            )
            self.assertEqual(response.status_code, 202)
            state = self.wait_for_terminal(client, response.json()["task_id"])
            self.assertEqual(state["task"]["status"], "completed")
            self.assertEqual(state["session"]["transcript"][-1]["content"], "对话正常完成。")
            self.assertEqual(state["model"], "deepseek-chat")
            self.assertNotIn(secret, json.dumps(state, ensure_ascii=False))


class WebSearchToolTests(WebToolsTestBase):
    def test_web_search_success_request_and_whitelist(self):
        self.set_env_file_key("sk-search-key-12345678")
        os.environ.pop("DEEPSEEK_API_KEY", None)
        self.mock_upstream(
            lambda _n, _req: httpx.Response(
                200,
                json={
                    "query": "DeepSeek V4 模型 发布",
                    "count": 5,
                    "results": [copy.deepcopy(SEARCH_RESULT_FULL)],
                },
            )
        )

        result = self.execute(
            "web_search",
            {"query": "DeepSeek V4 模型 发布", "count": 5, "need_content": False},
        )

        self.assertTrue(result.ok, result.error)
        self.assertIsNone(result.error)
        self.assertEqual(len(self.requests), 1)
        record = self.requests[0]
        self.assertEqual(record["method"], "POST")
        self.assertEqual(record["url"], SEARCH_ENDPOINT)
        self.assertEqual(
            record["headers"]["authorization"], "Bearer sk-search-key-12345678"
        )
        self.assertTrue(
            record["headers"]["content-type"].startswith("application/json")
        )
        self.assertEqual(
            record["body"],
            {
                "type": "text",
                "query": "DeepSeek V4 模型 发布",
                "count": 5,
                "need_content": False,
            },
        )
        self.assertEqual(record["timeout"]["read"], REQUEST_TIMEOUT_SECONDS)
        self.assertEqual(REQUEST_TIMEOUT_SECONDS, 30.0)

        data = result.data
        self.assertEqual(data["query"], "DeepSeek V4 模型 发布")
        self.assertEqual(data["count"], 5)
        self.assertFalse(data["truncated"])
        self.assertEqual(len(data["results"]), 1)
        item = data["results"][0]
        self.assertEqual(set(item), SEARCH_RESULT_FIELDS)
        self.assertNotIn("site_icon", item)
        for field in SEARCH_RESULT_FIELDS:
            self.assertEqual(item[field], SEARCH_RESULT_FULL[field], field)
        serialized = json.dumps(result.model_dump(mode="json"), ensure_ascii=False)
        self.assertNotIn("site_icon", serialized)
        self.assertNotIn("extra_field", serialized)

    def test_web_search_preserves_query_syntax_and_optional_fields(self):
        self.configure_key()
        query = '  site:example.com "DeepSeek V4" lang:zh -site:ads.example after:2026-01-01 before:2026-12-31  '
        ori = "DeepSeek V4 什么时候发布？"
        result_item = copy.deepcopy(SEARCH_RESULT_FULL)
        result_item["content"] = "正文内容"
        self.mock_upstream(
            lambda _n, _req: httpx.Response(
                200,
                json={"query": query, "count": 1, "results": [result_item]},
            )
        )

        result = self.execute(
            "web_search",
            {
                "query": query,
                "count": 7,
                "need_content": True,
                "ori_question": ori,
            },
        )

        self.assertTrue(result.ok, result.error)
        body = self.requests[0]["body"]
        self.assertEqual(body["query"], query, "query 必须原样传递，不得裁剪或改写搜索语法")
        self.assertEqual(body["type"], "text")
        self.assertEqual(body["count"], 7)
        self.assertIs(body["need_content"], True)
        self.assertEqual(body["ori_question"], ori)
        self.assertEqual(result.data["results"][0]["content"], "正文内容")

    def test_web_search_defaults_count_and_need_content(self):
        self.configure_key()
        self.ok_search_response(results=[], count=0)
        result = self.execute("web_search", {"query": "deepseek"})
        self.assertTrue(result.ok, result.error)
        self.assertEqual(
            self.requests[0]["body"],
            {
                "type": "text",
                "query": "deepseek",
                "count": 10,
                "need_content": False,
            },
        )
        self.assertNotIn("ori_question", self.requests[0]["body"])

    def test_web_search_accepts_boundary_lengths_and_counts(self):
        self.configure_key()
        self.ok_search_response(results=[], count=0)
        for payload in (
            {"query": "a" * 10000},
            {"query": "b" * 10000, "count": 1, "need_content": True},
            {"query": "ok", "count": 50, "ori_question": "c" * 10000},
        ):
            with self.subTest(count=payload.get("count")):
                result = self.execute("web_search", payload)
                self.assertTrue(result.ok, result.error)
        self.assertEqual([r["body"]["count"] for r in self.requests], [10, 1, 50])
        self.assertEqual(self.requests[1]["body"]["need_content"], True)
        self.assertEqual(len(self.requests[2]["body"]["ori_question"]), 10000)

    def test_web_search_validation_rejects_bad_arguments_without_upstream_request(self):
        self.configure_key()
        self.mock_upstream(lambda _n, _req: httpx.Response(200, json={"results": []}))
        invalid_cases = [
            {},
            {"query": ""},
            {"query": "   "},
            {"query": "\n\t "},
            {"query": 123},
            {"query": "x" * 10001},
            {"query": "ok", "count": 0},
            {"query": "ok", "count": 51},
            {"query": "ok", "count": -1},
            {"query": "ok", "count": "abc"},
            {"query": "ok", "need_content": "not-a-bool"},
            {"query": "ok", "ori_question": ""},
            {"query": "ok", "ori_question": "   "},
            {"query": "ok", "ori_question": "x" * 10001},
            {"query": "ok", "ori_question": 123},
        ]
        for args in invalid_cases:
            with self.subTest(args=str(args)[:60]):
                result = self.execute("web_search", args)
                self.assertFalse(result.ok, args)
                self.assertEqual(result.error.code, "invalid_arguments", args)
        self.assertEqual(self.requests, [], "参数非法时不得向上游发起请求")

        clear_deepseek_api_key()
        unconfigured_invalid = self.execute("web_search", {"query": "   "})
        self.assertFalse(unconfigured_invalid.ok)
        self.assertEqual(unconfigured_invalid.error.code, "invalid_arguments")

    def test_not_configured_returns_structured_error_without_request(self):
        self.mock_upstream(lambda _n, _req: httpx.Response(200, json={}))
        for name, args in (
            ("web_search", {"query": "test"}),
            ("fetch_url", {"url": "https://example.com/a"}),
        ):
            with self.subTest(tool=name):
                result = self.execute(name, args)
                self.assertFalse(result.ok)
                self.assertEqual(result.error.code, "web_tools_not_configured")
                self.assertIn("设置 → 联网工具", result.error.message)
                self.assertIn("DeepSeek API Key", result.error.message)
        self.assertEqual(self.requests, [])

    def test_env_var_key_is_used_when_env_file_absent(self):
        self.configure_key("sk-env-var-key-12345678")
        self.ok_search_response()
        result = self.execute("web_search", {"query": "env key"})
        self.assertTrue(result.ok, result.error)
        self.assertEqual(
            self.requests[0]["headers"]["authorization"],
            "Bearer sk-env-var-key-12345678",
        )


class FetchUrlToolTests(WebToolsTestBase):
    def test_fetch_url_success_request_and_whitelist(self):
        self.set_env_file_key("sk-fetch-key-12345678")
        os.environ.pop("DEEPSEEK_API_KEY", None)
        self.mock_upstream(
            lambda _n, _req: httpx.Response(
                200,
                json={
                    "url": "https://example.com/a",
                    "title": "Example article",
                    "content": "# Example article\n\nArticle content.",
                    "site_icon": "https://example.com/icon.png",
                    "images": ["https://example.com/a.png"],
                },
            )
        )

        result = self.execute("fetch_url", {"url": "https://example.com/a"})

        self.assertTrue(result.ok, result.error)
        self.assertEqual(
            result.data,
            {
                "url": "https://example.com/a",
                "title": "Example article",
                "content": "# Example article\n\nArticle content.",
                "truncated": False,
            },
        )
        record = self.requests[0]
        self.assertEqual(record["method"], "POST")
        self.assertEqual(record["url"], FETCH_ENDPOINT)
        self.assertEqual(record["body"], {"url": "https://example.com/a"})
        self.assertEqual(
            record["headers"]["authorization"], "Bearer sk-fetch-key-12345678"
        )
        self.assertEqual(record["timeout"]["read"], 30.0)

    def test_fetch_url_validation_rejects_bad_urls_without_upstream_request(self):
        self.configure_key()
        self.mock_upstream(lambda _n, _req: httpx.Response(200, json={}))
        invalid_urls = [
            {},
            {"url": ""},
            {"url": "   "},
            {"url": 123},
            {"url": "file:///etc/passwd"},
            {"url": "ftp://example.com/a"},
            {"url": "javascript:alert(1)"},
            {"url": "data:text/plain,hi"},
            {"url": "https:///path"},
            {"url": "http://"},
            {"url": "http:example.com"},
            {"url": "https://user:pass@example.com/a"},
            {"url": "https://user@example.com/a"},
            {"url": " https://example.com/a"},
            {"url": "https://example.com/a b"},
            {"url": "https://example.com:99999/a"},
            {"url": "https://example.com/" + "a" * 8200},
            {"url": "https://example.com/" + "a" * (8192 - len("https://example.com/") + 1)},
        ]
        for args in invalid_urls:
            with self.subTest(url=str(args)[:80]):
                result = self.execute("fetch_url", args)
                self.assertFalse(result.ok, args)
                self.assertEqual(result.error.code, "invalid_arguments", args)
        self.assertEqual(self.requests, [], "非法 URL 不得透传给上游")

    def test_fetch_url_accepts_valid_url_forms_and_8192_boundary(self):
        self.configure_key()
        self.mock_upstream(
            lambda _n, _req: httpx.Response(
                200, json={"title": "OK", "content": "正文"}
            )
        )
        exact_max = "https://example.com/" + "a" * (8192 - len("https://example.com/"))
        self.assertEqual(len(exact_max), 8192)
        valid_urls = [
            "http://example.com",
            "https://example.com/a?x=1#frag",
            "http://127.0.0.1:8080/path",
            "HTTPS://Example.COM/Path",
            exact_max,
        ]
        for url in valid_urls:
            with self.subTest(url=url[:40]):
                result = self.execute("fetch_url", {"url": url})
                self.assertTrue(result.ok, result.error)
                self.assertEqual(self.requests[-1]["body"], {"url": url})
        self.assertEqual(len(self.requests), len(valid_urls))


class WebToolsOutputLimitTests(WebToolsTestBase):
    def test_truncate_utf8_bytes_respects_multibyte_boundaries(self):
        self.assertEqual(truncate_utf8_bytes("abcdef", 4), "abcd")
        self.assertEqual(truncate_utf8_bytes("汉字", 5), "汉")
        self.assertEqual(truncate_utf8_bytes("汉字", 6), "汉字")
        self.assertEqual(truncate_utf8_bytes("汉a", 3), "汉")
        self.assertEqual(truncate_utf8_bytes("汉a", 4), "汉a")
        self.assertEqual(truncate_utf8_bytes("汉a", 2), "")
        self.assertEqual(truncate_utf8_bytes("abc", 0), "")
        self.assertEqual(truncate_utf8_bytes("abc", 100), "abc")

    def test_fetch_output_over_64kb_is_truncated_on_utf8_boundary(self):
        self.configure_key()
        huge = "a" + "汉" * 30000
        self.mock_upstream(
            lambda _n, _req: httpx.Response(
                200,
                json={
                    "url": "https://example.com/long",
                    "title": "超长文章",
                    "content": huge,
                },
            )
        )

        result = self.execute("fetch_url", {"url": "https://example.com/long"})

        self.assertTrue(result.ok, result.error)
        data = result.data
        self.assertIs(data["truncated"], True)
        self.assertEqual(data["url"], "https://example.com/long")
        self.assertEqual(data["title"], "超长文章")
        content = data["content"]
        self.assertGreater(len(content), 1000)
        self.assertLess(len(content), len(huge))
        self.assertTrue(huge.startswith(content))
        self.assertEqual(content[0], "a")
        self.assertLessEqual(set(content[1:]), {"汉"}, "截断不得切坏多字节字符")
        content.encode("utf-8").decode("utf-8")
        serialized = json.dumps(result.model_dump(mode="json"), ensure_ascii=False).encode(
            "utf-8"
        )
        self.assertLessEqual(len(serialized), MAX_OUTPUT_BYTES)
        self.assertGreater(len(serialized), MAX_OUTPUT_BYTES - 512)
        parsed = json.loads(serialized.decode("utf-8"))
        self.assertIs(parsed["data"]["truncated"], True)

    def test_fetch_output_under_64kb_is_not_truncated(self):
        self.configure_key()
        small = "x" * 60000
        self.mock_upstream(
            lambda _n, _req: httpx.Response(
                200,
                json={"url": "https://example.com/small", "title": "短文", "content": small},
            )
        )
        result = self.execute("fetch_url", {"url": "https://example.com/small"})
        self.assertTrue(result.ok, result.error)
        self.assertFalse(result.data["truncated"])
        self.assertEqual(result.data["content"], small)
        serialized = json.dumps(result.model_dump(mode="json"), ensure_ascii=False).encode(
            "utf-8"
        )
        self.assertLessEqual(len(serialized), MAX_OUTPUT_BYTES)

    def test_search_output_over_64kb_is_truncated_and_keeps_structure(self):
        self.configure_key()
        items = []
        for idx in range(3):
            item = copy.deepcopy(SEARCH_RESULT_FULL)
            item["title"] = f"结果 {idx + 1}"
            item["url"] = f"https://example.com/{idx + 1}"
            item["content"] = f"第{idx + 1}篇" + "汉" * 24000
            item["summary"] = "摘" * 8000
            items.append(item)
        self.mock_upstream(
            lambda _n, _req: httpx.Response(
                200,
                json={"query": "长内容检索", "count": 3, "results": items},
            )
        )

        result = self.execute(
            "web_search", {"query": "长内容检索", "count": 3, "need_content": True}
        )

        self.assertTrue(result.ok, result.error)
        data = result.data
        self.assertIs(data["truncated"], True)
        self.assertEqual(data["query"], "长内容检索")
        self.assertEqual(len(data["results"]), 3)
        for idx, item in enumerate(data["results"]):
            self.assertEqual(set(item), SEARCH_RESULT_FIELDS)
            self.assertEqual(item["title"], f"结果 {idx + 1}")
            self.assertEqual(item["url"], f"https://example.com/{idx + 1}")
        self.assertTrue(data["results"][0]["content"].startswith("第1篇"))
        self.assertIn("汉", data["results"][0]["content"])
        serialized = json.dumps(result.model_dump(mode="json"), ensure_ascii=False).encode(
            "utf-8"
        )
        self.assertLessEqual(len(serialized), MAX_OUTPUT_BYTES)
        parsed = json.loads(serialized.decode("utf-8"))
        self.assertIs(parsed["data"]["truncated"], True)
        self.assertNotIn("\ufffd", serialized.decode("utf-8"))


class WebToolsErrorAndRetryTests(WebToolsTestBase):
    def _assert_no_secret(self, result, secret):
        dumped = json.dumps(result.model_dump(mode="json"), ensure_ascii=False)
        self.assertNotIn(secret, dumped)

    def test_client_error_mapping_does_not_retry(self):
        secret = self.configure_key()
        cases = [
            ("web_search", {"query": "x"}, 401, "web_tools_auth_failed"),
            ("web_search", {"query": "x"}, 402, "web_tools_insufficient_balance"),
            ("web_search", {"query": "x"}, 403, "web_tools_forbidden"),
            ("web_search", {"query": "x"}, 404, "web_tools_request_failed"),
            ("web_search", {"query": "x"}, 400, "web_tools_request_failed"),
            ("web_search", {"query": "x"}, 422, "web_tools_request_failed"),
            ("fetch_url", {"url": "https://example.com/x"}, 404, "web_tools_fetch_empty"),
            ("fetch_url", {"url": "https://example.com/x"}, 403, "web_tools_forbidden"),
            ("fetch_url", {"url": "https://example.com/x"}, 401, "web_tools_auth_failed"),
        ]
        for tool, args, status, expected_code in cases:
            with self.subTest(tool=tool, status=status):
                self.requests.clear()
                self.sleep_mock.reset_mock()
                server_message = f"server says {status} for {tool}"
                self.mock_upstream(
                    lambda _n, _req, s=status, m=server_message: httpx.Response(
                        s, json={"error": {"message": m, "type": "api_error"}}
                    )
                )
                result = self.execute(tool, args)
                self.assertFalse(result.ok)
                self.assertEqual(result.error.code, expected_code)
                self.assertIn(f"HTTP {status}", result.error.message)
                self.assertIn(server_message, result.error.message)
                self.assertEqual(len(self.requests), 1, "4xx 不得重试")
                self.assertEqual(self.sleep_mock.await_count, 0)
                self._assert_no_secret(result, secret)

    def test_429_retries_twice_with_exponential_backoff_then_rate_limited(self):
        secret = self.configure_key()
        self.mock_upstream(
            lambda _n, _req: httpx.Response(
                429, json={"error": {"message": "Too Many Requests"}}
            )
        )
        result = self.execute("web_search", {"query": "rate"})
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "web_tools_rate_limited")
        self.assertIn("HTTP 429", result.error.message)
        self.assertIn("Too Many Requests", result.error.message)
        self.assertEqual(len(self.requests), 3)
        self.assertEqual(MAX_RETRIES, 2)
        delays = [call.args[0] for call in self.sleep_mock.await_args_list]
        self.assertEqual(
            delays,
            [RETRY_BACKOFF_BASE_SECONDS, RETRY_BACKOFF_BASE_SECONDS * 2],
        )
        self._assert_no_secret(result, secret)

    def test_5xx_retries_and_recovers_or_maps_unavailable(self):
        self.configure_key()
        responses = [
            httpx.Response(500, json={"error": {"message": "boom 500"}}),
            httpx.Response(503, json={"error": {"message": "busy 503"}}),
            httpx.Response(
                200,
                json={"query": "recover", "count": 1, "results": [SEARCH_RESULT_FULL]},
            ),
        ]
        self.mock_upstream(lambda n, _req: responses[n - 1])
        recovered = self.execute("web_search", {"query": "recover"})
        self.assertTrue(recovered.ok, recovered.error)
        self.assertEqual(len(self.requests), 3)
        self.assertEqual(
            [call.args[0] for call in self.sleep_mock.await_args_list],
            [RETRY_BACKOFF_BASE_SECONDS, RETRY_BACKOFF_BASE_SECONDS * 2],
        )

        self.requests.clear()
        self.sleep_mock.reset_mock()
        self.mock_upstream(
            lambda _n, _req: httpx.Response(
                502, json={"error": {"message": "bad gateway 502"}}
            )
        )
        exhausted = self.execute("fetch_url", {"url": "https://example.com/x"})
        self.assertFalse(exhausted.ok)
        self.assertEqual(exhausted.error.code, "web_tools_unavailable")
        self.assertIn("HTTP 502", exhausted.error.message)
        self.assertIn("bad gateway 502", exhausted.error.message)
        self.assertEqual(len(self.requests), 3)
        self.assertEqual(self.sleep_mock.await_count, 2)

    def test_408_is_retried_then_maps_request_failed(self):
        self.configure_key()
        self.mock_upstream(
            lambda _n, _req: httpx.Response(
                408, json={"error": {"message": "Request Timeout"}}
            )
        )
        result = self.execute("web_search", {"query": "timeout-408"})
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "web_tools_request_failed")
        self.assertIn("HTTP 408", result.error.message)
        self.assertIn("Request Timeout", result.error.message)
        self.assertEqual(len(self.requests), 3)
        self.assertEqual(self.sleep_mock.await_count, 2)

    def test_retry_after_header_is_honored_and_bounded(self):
        self.configure_key()
        responses = [
            httpx.Response(
                429,
                headers={"Retry-After": "3"},
                json={"error": {"message": "slow down"}},
            ),
            httpx.Response(
                429,
                headers={"Retry-After": "4"},
                json={"error": {"message": "slow down again"}},
            ),
            httpx.Response(
                200, json={"query": "ra", "count": 0, "results": []}
            ),
        ]
        self.mock_upstream(lambda n, _req: responses[n - 1])
        result = self.execute("web_search", {"query": "ra"})
        self.assertTrue(result.ok, result.error)
        self.assertEqual(
            [call.args[0] for call in self.sleep_mock.await_args_list], [3.0, 4.0]
        )

        self.requests.clear()
        self.sleep_mock.reset_mock()
        bounded = [
            httpx.Response(
                429,
                headers={"Retry-After": "3600"},
                json={"error": {"message": "very slow"}},
            ),
            httpx.Response(200, json={"query": "cap", "count": 0, "results": []}),
        ]
        self.mock_upstream(lambda n, _req: bounded[n - 1])
        capped = self.execute("web_search", {"query": "cap"})
        self.assertTrue(capped.ok, capped.error)
        delays = [call.args[0] for call in self.sleep_mock.await_args_list]
        self.assertEqual(delays, [RETRY_AFTER_MAX_SECONDS])

        self.requests.clear()
        self.sleep_mock.reset_mock()
        invalid_header = [
            httpx.Response(
                429,
                headers={"Retry-After": "not-a-date"},
                json={"error": {"message": "slow"}},
            ),
            httpx.Response(200, json={"query": "fallback", "count": 0, "results": []}),
        ]
        self.mock_upstream(lambda n, _req: invalid_header[n - 1])
        fallback = self.execute("web_search", {"query": "fallback"})
        self.assertTrue(fallback.ok, fallback.error)
        self.assertEqual(
            [call.args[0] for call in self.sleep_mock.await_args_list],
            [RETRY_BACKOFF_BASE_SECONDS],
        )

    def test_timeout_and_connection_error_map_to_unavailable_without_retry(self):
        secret = self.configure_key()
        self.mock_upstream(lambda _n, _req: httpx.ReadTimeout("timed out"))
        timed_out = self.execute("web_search", {"query": "slow upstream"})
        self.assertFalse(timed_out.ok)
        self.assertEqual(timed_out.error.code, "web_tools_unavailable")
        self.assertIn("超时", timed_out.error.message)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.sleep_mock.await_count, 0)
        self._assert_no_secret(timed_out, secret)

        self.requests.clear()
        self.mock_upstream(lambda _n, _req: httpx.ConnectError("connection refused"))
        failed = self.execute("fetch_url", {"url": "https://example.com/x"})
        self.assertFalse(failed.ok)
        self.assertEqual(failed.error.code, "web_tools_unavailable")
        self.assertIn("无法连接", failed.error.message)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.sleep_mock.await_count, 0)
        self._assert_no_secret(failed, secret)

    def test_total_time_budget_stops_retry_before_waiting(self):
        self.configure_key()
        self.mock_upstream(
            lambda _n, _req: httpx.Response(
                429, json={"error": {"message": "slow down"}}
            )
        )
        self.assertGreaterEqual(TOTAL_TIMEOUT_SECONDS, REQUEST_TIMEOUT_SECONDS)
        with mock.patch.object(
            web_module, "_now", side_effect=[0.0, 0.0, TOTAL_TIMEOUT_SECONDS + 10.0]
        ):
            result = self.execute("web_search", {"query": "budget"})
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "web_tools_rate_limited")
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.sleep_mock.await_count, 0)

    def test_error_messages_are_sanitized_and_logs_never_contain_key(self):
        secret = "sk-live-supersecret-9876543210"
        self.configure_key(secret)
        self.mock_upstream(
            lambda _n, _req: httpx.Response(
                401,
                json={
                    "error": {
                        "message": f"Invalid API key provided: {secret} (Bearer {secret})",
                        "type": "authentication_error",
                    }
                },
            )
        )
        with self.assertLogs("myagent.tools", level="INFO") as captured:
            result = self.execute("web_search", {"query": "secret leak"})
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "web_tools_auth_failed")
        self.assertIn("HTTP 401", result.error.message)
        self.assertNotIn(secret, result.error.message)
        self.assertIn("sk-***", result.error.message)
        self._assert_no_secret(result, secret)
        log_text = "\n".join(captured.output)
        self.assertNotIn(secret, log_text)

    def test_non_json_upstream_responses_do_not_crash_or_leak(self):
        secret = self.configure_key()
        self.mock_upstream(
            lambda _n, _req: httpx.Response(200, text="not-json", headers={"content-type": "text/plain"})
        )
        bad_ok = self.execute("web_search", {"query": "bad body"})
        self.assertFalse(bad_ok.ok)
        self.assertEqual(bad_ok.error.code, "web_tools_unavailable")
        self.assertIn("无法解析", bad_ok.error.message)
        self._assert_no_secret(bad_ok, secret)

        self.requests.clear()
        self.sleep_mock.reset_mock()
        self.mock_upstream(
            lambda _n, _req: httpx.Response(
                502, text="<html>bad gateway</html>", headers={"content-type": "text/html"}
            )
        )
        html_error = self.execute("fetch_url", {"url": "https://example.com/x"})
        self.assertFalse(html_error.ok)
        self.assertEqual(html_error.error.code, "web_tools_unavailable")
        self.assertIn("HTTP 502", html_error.error.message)
        self.assertEqual(len(self.requests), 3)
        self._assert_no_secret(html_error, secret)


class SubAgentWebToolsTests(WebToolsTestBase):
    def test_subagent_registry_override_and_runtime_share_web_tools_rules(self):
        from app.subagents import SubAgentManager

        manager = SubAgentManager()
        sub_registry = manager.build_registry()
        for name in ("web_search", "fetch_url", "read_file", "run_command"):
            self.assertIn(name, sub_registry.names)
        for forbidden in (
            "run_subagent",
            "subagent_status",
            "stop_subagent",
            "load_skill",
            "read_skill_resource",
        ):
            self.assertNotIn(forbidden, sub_registry.names)

        override_registry = manager.build_registry(
            registry_override=build_default_registry()
        )
        self.assertIn("web_search", override_registry.names)
        self.assertIn("fetch_url", override_registry.names)
        self.assertNotIn("run_subagent", override_registry.names)
        self.assertNotIn("load_skill", override_registry.names)

        sub_ctx = ToolContext(workspace=str(self.workspace), permission_mode="bypass")
        self.ok_search_response()

        unconfigured = asyncio.run(
            sub_registry.execute("web_search", {"query": "sub search"}, sub_ctx)
        )
        self.assertFalse(unconfigured.ok)
        self.assertEqual(unconfigured.error.code, "web_tools_not_configured")
        self.assertEqual(self.requests, [])

        self.configure_key("sk-subagent-key-12345678")
        search = asyncio.run(
            sub_registry.execute("web_search", {"query": "sub search"}, sub_ctx)
        )
        self.assertTrue(search.ok, search.error)
        self.assertEqual(
            self.requests[-1]["headers"]["authorization"],
            "Bearer sk-subagent-key-12345678",
        )
        self.assertEqual(search.data["results"][0]["title"], "DeepSeek V4 模型发布")

        self.mock_upstream(
            lambda _n, _req: httpx.Response(
                200,
                json={
                    "url": "https://example.com/sub",
                    "title": "Sub article",
                    "content": "# Sub",
                },
            )
        )
        fetched = asyncio.run(
            sub_registry.execute(
                "fetch_url", {"url": "https://example.com/sub"}, sub_ctx
            )
        )
        self.assertTrue(fetched.ok, fetched.error)
        self.assertEqual(fetched.data["title"], "Sub article")
        self.assertEqual(self.requests[-1]["url"], FETCH_ENDPOINT)

        self.sleep_mock.reset_mock()
        self.mock_upstream(
            lambda _n, _req: httpx.Response(
                429, json={"error": {"message": "Too Many Requests"}}
            )
        )
        rate_limited = asyncio.run(
            sub_registry.execute("web_search", {"query": "rate"}, sub_ctx)
        )
        self.assertFalse(rate_limited.ok)
        self.assertEqual(rate_limited.error.code, "web_tools_rate_limited")
        self.assertEqual(self.sleep_mock.await_count, 2)

        invalid = asyncio.run(
            sub_registry.execute("web_search", {"query": "   "}, sub_ctx)
        )
        self.assertFalse(invalid.ok)
        self.assertEqual(invalid.error.code, "invalid_arguments")


if __name__ == "__main__":
    unittest.main()

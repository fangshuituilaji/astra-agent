"""上下文自动压缩、阈值弹窗配置、/compact 与直调摘要失败即停测试。"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.agent import AgentRunner
from app.compaction import (
    COMPACTION_SYSTEM_PROMPT,
    DEFAULT_COMPACTION_CONFIG,
    calculate_compaction_threshold,
    normalize_compaction_config,
    serialize_history_for_compaction,
)
from app.config import Settings, user_config_file
from app.main import create_app
from app.model import (
    COMPACTION_MAX_OUTPUT_TOKENS,
    COMPACTION_TIMEOUT_SECONDS,
    EndpointConfig,
    ModelError,
    ModelReply,
    OpenAICompatClient,
)
from app.model_manager import ModelManager, ModelSelection
from app.schemas import ToolCallRequest
from app.sessions import SessionStore
from app.tasks import Session, TaskManager
from app.tools.registry import build_default_registry


STATIC_APP_JS = Path(__file__).resolve().parents[1] / "static" / "app.js"
NODE_BIN = shutil.which("node")


def _build_local_openai_server(
    handler_fn,
) -> tuple[ThreadingHTTPServer, threading.Thread, str]:
    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or "0")
            raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
            body = json.loads(raw)
            status, payload = handler_fn(self.path, body, self.headers)
            encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self) -> None:
            status, payload = handler_fn(self.path, None, self.headers)
            encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, f"http://127.0.0.1:{port}/v1"


class CompactionConfigAndSerializerTests(unittest.TestCase):
    """规则 1 & 2：阈值计算、默认半窗、序列化去系统提示词/tools/Base64 与凸显用户原话。"""

    def test_threshold_calculation_and_config_normalization(self) -> None:
        cfg = normalize_compaction_config(None)
        self.assertEqual(cfg["enabled"], True)
        self.assertEqual(cfg["mode"], "ratio")
        self.assertEqual(cfg["ratio_percent"], 50)
        self.assertEqual(cfg["max_tokens"], 512000)
        self.assertEqual(calculate_compaction_threshold(1_048_576, cfg), 524288)
        self.assertEqual(calculate_compaction_threshold(128_000, cfg), 64000)

        fixed_cfg = normalize_compaction_config(
            {"enabled": True, "mode": "tokens", "ratio_percent": 60, "max_tokens": 512000}
        )
        self.assertEqual(fixed_cfg["mode"], "tokens")
        self.assertEqual(calculate_compaction_threshold(1_048_576, fixed_cfg), 512000)

    def test_serialize_strips_system_tools_base64_and_highlights_user_intent(self) -> None:
        messages = [
            {"role": "system", "content": "SECRET_SYSTEM_PROMPT_DO_NOT_LEAK"},
            {"role": "user", "content": "请务必保留原有数据库表结构，只重构导出模块。"},
            {
                "role": "assistant",
                "content": "我先读取导出模块文件。",
                "reasoning_content": "这是冗长的内部推理草稿",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": '{"path": "app/export.py"}'},
                    }
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "call_1",
                "content": '{"ok": true, "data": {"content": "def export(): pass"}}',
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "刚才通过工具读了一张截图"},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA_HUGE_BASE64_BLOB"}},
                ],
                "attachments": [{"id": "att_1", "filename": "ui_bug.png"}],
            },
        ]
        serialized = serialize_history_for_compaction(
            messages, extra_instructions="特别记住导出 CSV 编码要求"
        )
        self.assertNotIn("SECRET_SYSTEM_PROMPT_DO_NOT_LEAK", serialized)
        self.assertNotIn("AAAA_HUGE_BASE64_BLOB", serialized)
        self.assertIn("用户原话", serialized)
        self.assertIn("请务必保留原有数据库表结构，只重构导出模块。", serialized)
        self.assertIn("read_file", serialized)
        self.assertIn("app/export.py", serialized)
        self.assertIn("def export(): pass", serialized)
        self.assertIn("ui_bug.png", serialized)
        self.assertIn("特别记住导出 CSV 编码要求", serialized)


class CompactionAgentLoopTests(unittest.TestCase):
    """规则 3 & 4：低于阈值保缓存；工具结束后触发；新消息前触发；中断/失败安全。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.home = self.root / "home"
        self.workspace = self.root / "ws"
        self.home.mkdir()
        self.workspace.mkdir()
        (self.workspace / "demo.txt").write_text("hello compaction\n" * 50, encoding="utf-8")
        self._old_home = os.environ.get("MYAGENT_HOME")
        os.environ["MYAGENT_HOME"] = str(self.home)

    def tearDown(self) -> None:
        if self._old_home is None:
            os.environ.pop("MYAGENT_HOME", None)
        else:
            os.environ["MYAGENT_HOME"] = self._old_home
        self._tmp.cleanup()

    def test_below_threshold_never_compacts_and_preserves_cache_key(self) -> None:
        class _NormalModel:
            def __init__(self) -> None:
                self.cache_keys: list[str | None] = []
                self.compact_calls = 0

            async def stream(self, messages, tools, on_r=None, on_c=None, *, cache_key=None):
                self.cache_keys.append(cache_key)
                return ModelReply(
                    content="正常短回复。",
                    usage={"prompt_tokens": 2000, "completion_tokens": 20, "total_tokens": 2020},
                )

            async def summarize(self, text: str, max_chars: int) -> str:
                return "摘要"

            async def compact_history(self, text: str, *, extra_instructions: str | None = None) -> str:
                self.compact_calls += 1
                return "不应调用"

        store = SessionStore(self.home / "sessions")
        tm = TaskManager(store=store)
        model = _NormalModel()
        registry = build_default_registry()
        for idx in range(2):
            task = tm.create_task(f"短问题 {idx}", str(self.workspace))
            runner = AgentRunner(
                task,
                tm.session,
                model,
                registry,
                context_window=128000,
                compaction_config={"enabled": True, "mode": "ratio", "ratio_percent": 50, "max_tokens": 64000},
            )
            asyncio.run(runner.run())

        self.assertEqual(model.compact_calls, 0)
        self.assertEqual(tm.session.compaction_epoch, 0)
        self.assertEqual(model.cache_keys, [f"myagent-{tm.session.id}", f"myagent-{tm.session.id}"])
        self.assertFalse(any(item.get("kind") == "compaction" for item in tm.session.transcript))

    def test_compacts_cleanly_after_tools_finish_and_resets_same_session(self) -> None:
        class _ToolCrossThresholdModel:
            def __init__(self) -> None:
                self.stream_calls: list[dict[str, Any]] = []
                self.compact_inputs: list[str] = []

            async def stream(self, messages, tools, on_r=None, on_c=None, *, cache_key=None):
                self.stream_calls.append(
                    {
                        "messages": json.loads(json.dumps(messages, ensure_ascii=False)),
                        "cache_key": cache_key,
                    }
                )
                if len(self.stream_calls) == 1:
                    return ModelReply(
                        content="准备读取文件。",
                        reasoning_content="",
                        tool_calls=[
                            ToolCallRequest(
                                id="call_t1",
                                name="read_file",
                                arguments='{"path": "demo.txt"}',
                            )
                        ],
                        # 工具调用前仅约 15%（4050），未达 10K 阈值
                        usage={"prompt_tokens": 4000, "completion_tokens": 50, "total_tokens": 4050},
                    )
                # 第二次请求主模型：此时已做完工具且触发了全量压缩接力！
                if on_c is not None:
                    await on_c("已根据接力背景完成任务。")
                return ModelReply(
                    content="已根据接力背景完成任务。",
                    reasoning_content="",
                    usage={"prompt_tokens": 1200, "completion_tokens": 30, "total_tokens": 1230},
                )

            async def summarize(self, text: str, max_chars: int) -> str:
                return "摘要"

            async def compact_history(self, text: str, *, extra_instructions: str | None = None) -> str:
                self.compact_inputs.append(text)
                return "## 一、用户想要什么\n检查 demo.txt 并完成任务\n## 二、已完成\n已读 demo.txt"

        # 构造足够长的大文件使工具返回后上下文跨过 10000 tokens 阈值（远大于系统提示词约 2K）
        (self.workspace / "demo.txt").write_text("hello compaction baseline line\n" * 1600, encoding="utf-8")
        store = SessionStore(self.home / "sessions")
        tm = TaskManager(store=store)
        orig_sid = tm.session.id
        model = _ToolCrossThresholdModel()
        registry = build_default_registry()
        task = tm.create_task("帮我详细检查 demo.txt 并总结结论。", str(self.workspace))
        runner = AgentRunner(
            task,
            tm.session,
            model,
            registry,
            context_window=128000,
            compaction_config={"enabled": True, "mode": "tokens", "ratio_percent": 50, "max_tokens": 10000},
        )
        asyncio.run(runner.run())

        # 1) 同会话 ID 未变、compaction_epoch 递增、发生了 1 次压缩且摘要输入不含系统提示词
        self.assertEqual(tm.session.id, orig_sid)
        self.assertEqual(len(model.compact_inputs), 1)
        compact_payload = model.compact_inputs[0]
        self.assertNotIn("工作目录安全边界", compact_payload)
        self.assertIn("帮我详细检查 demo.txt 并总结结论。", compact_payload)
        self.assertIn("read_file", compact_payload)
        self.assertIn("hello compaction", compact_payload)

        # 2) 第二次发给主模型时：同一会话 cache_key 已更新 epoch，messages 已重设为干净接力起点
        self.assertEqual(len(model.stream_calls), 2)
        self.assertEqual(model.stream_calls[0]["cache_key"], f"myagent-{orig_sid}")
        self.assertEqual(model.stream_calls[1]["cache_key"], f"myagent-{orig_sid}-c1")
        second_msgs = model.stream_calls[1]["messages"]
        self.assertEqual(second_msgs[0]["role"], "system")
        self.assertEqual(second_msgs[1]["role"], "user")
        self.assertIn("检查 demo.txt 并完成任务", second_msgs[1]["content"])
        self.assertEqual(len(second_msgs), 2)  # [system, handover_continue_user]

        # 3) 界面 transcript 完整保留旧 user、tool 与新增的折叠 compaction 卡片
        kinds = [item.get("kind") for item in tm.session.transcript]
        self.assertIn("user", kinds)
        self.assertIn("tool", kinds)
        self.assertIn("compaction", kinds)
        self.assertIn("assistant", kinds)
        event_types = [ev.type for ev in task.events]
        self.assertIn("context.compacted", event_types)
        # last_usage 对应第二轮真实低值 1200（压缩瞬间曾重置为 None 再推送低水位 usage）
        self.assertEqual(tm.session.last_usage["prompt_tokens"], 1200)

    def test_compacts_prior_history_before_new_user_message_chronologically(self) -> None:
        class _TwoTurnModel:
            def __init__(self) -> None:
                self.stream_calls: list[list[dict[str, Any]]] = []
                self.compact_calls = 0

            async def stream(self, messages, tools, on_r=None, on_c=None, *, cache_key=None):
                self.stream_calls.append(json.loads(json.dumps(messages, ensure_ascii=False)))
                return ModelReply(
                    content="第一/二轮完成。",
                    usage={"prompt_tokens": 14000, "completion_tokens": 20, "total_tokens": 14020},
                )

            async def summarize(self, text: str, max_chars: int) -> str:
                return "摘要"

            async def compact_history(self, text: str, *, extra_instructions: str | None = None) -> str:
                self.compact_calls += 1
                return "旧历史精炼接力摘要"

        store = SessionStore(self.home / "sessions")
        tm = TaskManager(store=store)
        model = _TwoTurnModel()
        registry = build_default_registry()

        # 第一轮完成后，模型返回 prompt_tokens=14000（> 10000）
        t1 = tm.create_task("第一轮需求：保留全部配置。", str(self.workspace))
        asyncio.run(
            AgentRunner(
                t1,
                tm.session,
                model,
                registry,
                context_window=128000,
                compaction_config={"enabled": True, "mode": "tokens", "ratio_percent": 50, "max_tokens": 10000},
            ).run()
        )
        self.assertEqual(model.compact_calls, 0)

        # 第二轮提交新问题：已有历史已 14020 >= 10000，应在发送第二轮前压缩全部旧历史、保留新提问！
        t2 = tm.create_task("第二轮新提问：请开始改动。", str(self.workspace))
        asyncio.run(
            AgentRunner(
                t2,
                tm.session,
                model,
                registry,
                context_window=128000,
                compaction_config={"enabled": True, "mode": "tokens", "ratio_percent": 50, "max_tokens": 10000},
            ).run()
        )

        self.assertEqual(model.compact_calls, 1)
        second_msgs = model.stream_calls[1]
        roles = [m["role"] for m in second_msgs]
        self.assertEqual(roles, ["system", "user", "assistant", "user"])
        self.assertIn("旧历史精炼接力摘要", second_msgs[1]["content"])
        self.assertEqual(second_msgs[3]["content"], "第二轮新提问：请开始改动。")

        # 确认时间线中 compaction 卡片排在 t2 的 user 气泡之前（时间顺序正确）
        comp_idx = next(i for i, x in enumerate(tm.session.transcript) if x.get("kind") == "compaction")
        t2_user_idx = next(
            i for i, x in enumerate(tm.session.transcript) if x.get("kind") == "user" and x.get("task_id") == t2.id
        )
        self.assertLess(comp_idx, t2_user_idx)

    def test_stop_during_compaction_preserves_original_messages(self) -> None:
        entered = asyncio.Event()

        class _SlowCompactModel:
            async def stream(self, messages, tools, on_r=None, on_c=None, *, cache_key=None):
                return ModelReply(
                    content="答复",
                    usage={"prompt_tokens": 6000, "completion_tokens": 20, "total_tokens": 6020},
                )

            async def summarize(self, text: str, max_chars: int) -> str:
                return "摘要"

            async def compact_history(self, text: str, *, extra_instructions: str | None = None) -> str:
                entered.set()
                await asyncio.sleep(5)
                return "不应写入"

        store = SessionStore(self.home / "sessions")
        tm = TaskManager(store=store)
        tm.session.messages = [
            {"role": "user", "content": "旧提问"},
            {"role": "assistant", "content": "旧回答"},
        ]
        tm.session.last_usage = {"prompt_tokens": 14000, "completion_tokens": 20, "total_tokens": 14020, "message_count": 2}
        orig_msgs = json.loads(json.dumps(tm.session.messages))

        task = tm.create_task("新问题触发压缩后立刻点停止", str(self.workspace))
        runner = AgentRunner(
            task,
            tm.session,
            _SlowCompactModel(),
            build_default_registry(),
            context_window=128000,
            compaction_config={"enabled": True, "mode": "tokens", "ratio_percent": 50, "max_tokens": 10000},
        )

        async def _drive() -> None:
            run_task = asyncio.create_task(runner.run())
            await entered.wait()
            task.request_stop()
            await run_task

        asyncio.run(_drive())
        self.assertEqual(task.state.value, "stopped")
        self.assertEqual(tm.session.messages, orig_msgs)


class StrictSummaryFailureAndHttpApiTests(unittest.TestCase):
    """规则 5 & 6：直调真实压缩模型、失败即停、弹窗配置接口与 /compact API。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.home = self.root / "home"
        self.workspace = self.root / "ws"
        self.home.mkdir()
        self.workspace.mkdir()
        self._old_home = os.environ.get("MYAGENT_HOME")
        os.environ["MYAGENT_HOME"] = str(self.home)

    def tearDown(self) -> None:
        if self._old_home is None:
            os.environ.pop("MYAGENT_HOME", None)
        else:
            os.environ["MYAGENT_HOME"] = self._old_home
        self._tmp.cleanup()

    def test_compaction_model_routing_and_q3_strict_failure_stops_session(self) -> None:
        recorded_requests: list[dict[str, Any]] = []
        fail_summary = {"flag": False}

        def _handler(path: str, body: dict[str, Any] | None, headers: Any):
            if path == "/v1/models":
                return 200, {
                    "data": [
                        {"id": "big/main-1m", "context_window": 1000000, "reasoning": False},
                        {"id": "small/summary-32k", "context_window": 32000, "reasoning": False},
                    ]
                }
            if path == "/v1/chat/completions" and isinstance(body, dict):
                recorded_requests.append(body)
                if body.get("model") == "small/compaction-32k":
                    if fail_summary["flag"]:
                        return 400, {
                            "error": {
                                "message": "This model's maximum context length is 32000 tokens.",
                                "type": "invalid_request_error",
                            }
                        }
                    return 200, {
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": "## 一、用户想要什么\n保持主干不动\n## 二、进展\n一切就绪",
                                }
                            }
                        ]
                    }
            return 404, {"error": {"message": "not found"}}

        server, _th, base_url = _build_local_openai_server(_handler)
            # 使用真实 EndpointConfig 构建带独立压缩端点与标题端点的 OpenAICompatClient
        try:
            from app.model import EndpointConfig

            main_ep = EndpointConfig(source="direct", api_key="k", base_url=base_url, model="big/main-1m")
            compaction_ep = EndpointConfig(
                source="direct", api_key="k", base_url=base_url, model="small/compaction-32k"
            )
            title_ep = EndpointConfig(
                source="direct", api_key="k", base_url="http://127.0.0.1:9/v1", model="small/title-32k"
            )
            real_client = OpenAICompatClient(
                main_ep, compaction_endpoint=compaction_ep, title_endpoint=title_ep
            )

            async def _run_cases():
                # 1) 成功直调压缩模型，不带 tools，仅传序列化历史
                res = await real_client.compact_history("[用户原话]：保留接口契约")
                self.assertIn("保持主干不动", res)

                # 2) Q3=B：当摘要模型报超出上限 400 时，绝不回退主模型，直接抛 ModelError
                fail_summary["flag"] = True
                with self.assertRaises(ModelError) as ctx:
                    await real_client.compact_history("[用户原话]：超长历史")
                self.assertIn("上下文压缩失败", ctx.exception.message)
                await real_client.aclose()

            asyncio.run(_run_cases())
            # 两次都只发往压缩端点，不读取标题端点，且请求符合交接约束
            self.assertEqual(
                [r["model"] for r in recorded_requests],
                ["small/compaction-32k", "small/compaction-32k"],
            )
            for r in recorded_requests:
                self.assertNotIn("tools", r)
                self.assertEqual(r["messages"][0], {"role": "system", "content": COMPACTION_SYSTEM_PROMPT})
                self.assertEqual(r["messages"][1]["role"], "user")
                self.assertEqual(r["max_tokens"], COMPACTION_MAX_OUTPUT_TOKENS)
        finally:
            server.shutdown()
            server.server_close()

        # 3) 验证在 AgentRunner 中摘要模型抛错时直接任务失败并保住原 session.messages 完整
        class _FailSummaryRunnerModel:
            def __init__(self) -> None:
                self.stream_calls = 0

            async def stream(self, messages, tools, on_r=None, on_c=None, *, cache_key=None):
                self.stream_calls += 1
                return ModelReply(content="不应该再调用主模型")

            async def summarize(self, text: str, max_chars: int) -> str:
                return "摘要"

            async def compact_history(self, text: str, *, extra_instructions: str | None = None) -> str:
                raise ModelError("上下文压缩失败：摘要模型超出上下文上限。")

        store = SessionStore(self.home / "sessions")
        tm = TaskManager(store=store)
        tm.session.messages = [
            {"role": "user", "content": "原始诉求不能丢"},
            {"role": "assistant", "content": "原始进度"},
        ]
        tm.session.last_usage = {"prompt_tokens": 16000, "completion_tokens": 50, "total_tokens": 16050, "message_count": 2}
        orig_msgs = json.loads(json.dumps(tm.session.messages))

        task = tm.create_task("再问一句", str(self.workspace))
        runner_model = _FailSummaryRunnerModel()
        runner = AgentRunner(
            task,
            tm.session,
            runner_model,
            build_default_registry(),
            context_window=128000,
            compaction_config={"enabled": True, "mode": "tokens", "ratio_percent": 50, "max_tokens": 10000},
        )
        asyncio.run(runner.run())

        self.assertEqual(runner_model.stream_calls, 0)
        self.assertEqual(task.state.value, "failed")
        self.assertIn("超出上下文上限", task.error or "")
        self.assertEqual(tm.session.messages, orig_msgs)

    def test_compaction_config_and_manual_compact_http_apis_and_ui_presence(self) -> None:
        settings = Settings(
            api_key="test-key",
            base_url="http://127.0.0.1:9/v1",
            model="deepseek-chat",
            host="127.0.0.1",
            port=8000,
        )
        summary_calls: list[str] = []

        class _FakeAppModel:
            def __init__(self) -> None:
                self.fail_compact = False

            async def stream(self, messages, tools, on_r=None, on_c=None, *, cache_key=None):
                return ModelReply(
                    content="第一轮回答完毕。",
                    usage={"prompt_tokens": 3000, "completion_tokens": 30, "total_tokens": 3030},
                )

            async def summarize(self, text: str, max_chars: int) -> str:
                return "摘要"

            async def compact_history(self, text: str, *, extra_instructions: str | None = None) -> str:
                if self.fail_compact:
                    raise ModelError("上下文压缩失败：摘要模型超出上下文上限。")
                summary_calls.append(text)
                return "## 一、用户想要什么\n完成手工 compact\n## 二、状态\n已接力"

        fake_model = _FakeAppModel()
        app = create_app(
            settings=settings,
            default_workspace=self.workspace,
            model=fake_model,
        )
        with TestClient(app) as client:
            # 1) 弹窗配置查询与保存（比例 & 固定 512K 持久化）
            state0 = client.get("/api/state").json()
            self.assertIn("compaction_config", state0)
            self.assertEqual(state0["compaction_config"]["ratio_percent"], 50)

            bad = client.put(
                "/api/compaction/config",
                json={"enabled": True, "mode": "ratio", "ratio_percent": 3, "max_tokens": 512000},
            )
            self.assertEqual(bad.status_code, 422)

            too_small_tokens = client.put(
                "/api/compaction/config",
                json={"enabled": True, "mode": "tokens", "ratio_percent": 50, "max_tokens": 1500},
            )
            self.assertEqual(too_small_tokens.status_code, 422)

            still_below_baseline = client.put(
                "/api/compaction/config",
                json={"enabled": True, "mode": "tokens", "ratio_percent": 50, "max_tokens": 4500},
            )
            self.assertEqual(still_below_baseline.status_code, 422)
            self.assertIn("系统提示词", still_below_baseline.json().get("detail", ""))

            saved = client.put(
                "/api/compaction/config",
                json={"enabled": True, "mode": "tokens", "ratio_percent": 65, "max_tokens": 512000},
            )
            self.assertEqual(saved.status_code, 200)
            self.assertEqual(saved.json()["compaction_config"]["max_tokens"], 512000)

            # 2) 空会话点 /compact 返回 422
            empty_sid = client.get("/api/state").json()["session"]["id"]
            empty_compact = client.post(f"/api/sessions/{empty_sid}/compact", json={})
            self.assertEqual(empty_compact.status_code, 422)

            # 3) 先运行一轮产生真实会话历史，然后执行手动 /compact API
            submitted = client.post(
                "/api/tasks",
                json={"prompt": "请帮我初始化配置", "workspace": str(self.workspace), "session_id": empty_sid},
            )
            self.assertEqual(submitted.status_code, 202)
            for _ in range(50):
                st = client.get(f"/api/state?session_id={empty_sid}").json()
                if not st["running"]:
                    break
                time.sleep(0.05)

            comp_resp = client.post(
                f"/api/sessions/{empty_sid}/compact",
                json={"instructions": "重点记住测试开关"},
            )
            self.assertEqual(comp_resp.status_code, 200, comp_resp.text)
            comp_data = comp_resp.json()
            self.assertEqual(comp_data["compaction"]["trigger"], "manual")
            self.assertEqual(comp_data["session"]["id"], empty_sid)
            self.assertEqual(
                comp_data["compaction"]["summary_model"],
                "跟随主模型（deepseek-chat · 直连配置）",
            )
            self.assertIn("context_usage", comp_data)
            self.assertEqual(len(summary_calls), 1)
            self.assertIn("重点记住测试开关", summary_calls[0])

            # 3b) 手动 /compact 时若摘要模型失败则返回 422 且不改写会话上下文
            fake_model.fail_compact = True
            fail_comp = client.post(f"/api/sessions/{empty_sid}/compact", json={})
            self.assertEqual(fail_comp.status_code, 422)
            self.assertIn("超出上下文上限", fail_comp.json().get("detail", ""))
            fake_model.fail_compact = False

            # 4) 检查静态 HTML/JS 集成：第 4 标签页 + /compact 快捷指令 + context.compacted
            index_html = client.get("/").text
            app_js_resp = client.get("/static/app.js")
            self.assertEqual(app_js_resp.status_code, 200)
            app_js = app_js_resp.text
            self.assertIn("toolsTabBtnCompaction", index_html)
            self.assertIn("toolsTabCompaction", index_html)
            self.assertIn("/api/compaction/config", app_js)
            self.assertIn("/compact", app_js)
            self.assertIn("context.compacted", app_js)
            if NODE_BIN:
                proc = subprocess.run(
                    [NODE_BIN, "--check", str(STATIC_APP_JS)],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)

        # 5) 验证服务重启后 config 与 session compaction 卡片持久化恢复
        self.assertTrue(user_config_file().is_file())
        app2 = create_app(
            settings=settings,
            default_workspace=self.workspace,
            model=_FakeAppModel(),
        )
        with TestClient(app2) as client2:
            state2 = client2.get(f"/api/state?session_id={empty_sid}").json()
            self.assertEqual(state2["compaction_config"]["mode"], "tokens")
            self.assertEqual(state2["compaction_config"]["max_tokens"], 512000)
            transcript = state2["session"]["transcript"]
            self.assertTrue(any(item.get("kind") == "compaction" for item in transcript))

            # 6) 开关关闭（enabled=False）后即使调低阈值也不自动触发压缩
            disabled_resp = client2.put(
                "/api/compaction/config",
                json={"enabled": False, "mode": "tokens", "ratio_percent": 50, "max_tokens": 16000},
            )
            self.assertEqual(disabled_resp.status_code, 200)
            calls_before = len(summary_calls)
            t_no_comp = client2.post(
                "/api/tasks",
                json={"prompt": "关闭自动压缩后继续提问", "workspace": str(self.workspace), "session_id": empty_sid},
            )
            self.assertEqual(t_no_comp.status_code, 202)
            for _ in range(50):
                st_done = client2.get(f"/api/state?session_id={empty_sid}").json()
                if not st_done["running"]:
                    break
                time.sleep(0.05)
            self.assertEqual(len(summary_calls), calls_before)


class CompactionModelRoutingTests(unittest.TestCase):
    """真实双网关路由：压缩与标题各自独立，自动/手动压缩均不读取标题端点。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.home = self.root / "home"
        self.workspace = self.root / "ws"
        self.home.mkdir()
        self.workspace.mkdir()
        self._old_home = os.environ.get("MYAGENT_HOME")
        os.environ["MYAGENT_HOME"] = str(self.home)
        self.main_requests: list[dict[str, Any]] = []
        self.compaction_requests: list[dict[str, Any]] = []
        self.title_requests: list[dict[str, Any]] = []
        self.fail_compaction = False
        self.compaction_delay = 0.0
        self.main_server = self._start_gateway(self._main_handler)
        self.compaction_server = self._start_gateway(self._compaction_handler)
        self.title_server = self._start_gateway(self._title_handler)

    def tearDown(self) -> None:
        for server in (self.main_server, self.compaction_server, self.title_server):
            server.shutdown()
            server.server_close()
        if self._old_home is None:
            os.environ.pop("MYAGENT_HOME", None)
        else:
            os.environ["MYAGENT_HOME"] = self._old_home
        self._tmp.cleanup()

    @staticmethod
    def _gateway_url(server: ThreadingHTTPServer) -> str:
        return f"http://127.0.0.1:{server.server_address[1]}/v1"

    def _start_gateway(self, handler_fn) -> ThreadingHTTPServer:
        owner = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def do_GET(self) -> None:
                if self.path.rstrip("/").endswith("/models"):
                    self._send_json(
                        {
                            "object": "list",
                            "data": [
                                {
                                    "id": f"{owner._server_label(self.server)}/model",
                                    "type": "model",
                                    "owned_by": owner._server_label(self.server),
                                    "reasoning": False,
                                    "tool_call": True,
                                }
                            ],
                        }
                    )
                    return
                self.send_error(404)

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or "0")
                body = json.loads(self.rfile.read(length) or b"{}")
                response = handler_fn(self, body)
                if response is not None:
                    status, payload = response
                    self._send_json(payload, status)

            def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
                encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        server.server_label = "gateway"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server

    @staticmethod
    def _server_label(server: ThreadingHTTPServer) -> str:
        return getattr(server, "server_label")

    def _main_handler(self, handler: BaseHTTPRequestHandler, body: dict[str, Any]):
        self.main_requests.append(body)
        if self.fail_compaction:
            return 400, {
                "error": {
                    "message": "This model's maximum context length is 32000 tokens.",
                    "type": "invalid_request_error",
                }
            }
        if body.get("stream"):
            handler.send_response(200)
            handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
            handler.end_headers()
            chunks = [
                {
                    "id": "main-1",
                    "object": "chat.completion.chunk",
                    "created": 0,
                    "model": body.get("model"),
                    "choices": [{"index": 0, "delta": {"role": "assistant", "content": "主模型回答"}, "finish_reason": None}],
                },
                {
                    "id": "main-1",
                    "object": "chat.completion.chunk",
                    "created": 0,
                    "model": body.get("model"),
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 14000, "completion_tokens": 20, "total_tokens": 14020},
                },
            ]
            for chunk in chunks:
                raw = f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8")
                handler.wfile.write(raw)
            handler.wfile.write(b"data: [DONE]\n\n")
            handler.wfile.flush()
            return None
        return 200, {
            "choices": [{"message": {"role": "assistant", "content": "主模型回答"}, "finish_reason": "stop"}]
        }

    def _compaction_handler(self, handler: BaseHTTPRequestHandler, body: dict[str, Any]):
        self.compaction_requests.append(body)
        if self.compaction_delay:
            time.sleep(self.compaction_delay)
        if self.fail_compaction:
            return 400, {
                "error": {
                    "message": "This model's maximum context length is 32000 tokens.",
                    "type": "invalid_request_error",
                }
            }
        return 200, {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "## 一、用户想要什么\n保留用户原话并继续推进当前任务\n## 二、已完成\n已确认全部约束",
                    },
                    "finish_reason": "stop",
                }
            ]
        }

    def _title_handler(self, handler: BaseHTTPRequestHandler, body: dict[str, Any]):
        self.title_requests.append(body)
        return 200, {
            "choices": [{"message": {"role": "assistant", "content": "标题端点应答"}, "finish_reason": "stop"}]
        }

    def _settings(self) -> Settings:
        return Settings(
            api_key="direct-key",
            base_url=self._gateway_url(self.main_server),
            model="direct/main-model",
            magpie_enabled=True,
            magpie_base_url=self._gateway_url(self.compaction_server),
            magpie_api_key="compaction-key",
            magpie_gateway_file=str(self.root / "missing-gateway.json"),
        )

    def _patch_selection(self, client: TestClient, *, follow: bool = False) -> None:
        response = client.patch(
            "/api/models/selection",
            json={
                "main_source": "direct",
                "main_model": "direct/main-model",
                "compaction_mode": "follow" if follow else "custom",
                "compaction_source": None if follow else "magpie",
                "compaction_model": None if follow else "compaction/model",
                "title_mode": "custom",
                "title_source": "direct",
                "title_model": "direct/main-model",
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["compaction_follows_main"], follow)
        self.assertEqual(payload["compaction_model"], "direct/main-model" if follow else "compaction/model")
        self.assertEqual(payload["title_model"], "direct/main-model")
        saved = client.put(
            "/api/compaction/config",
            json={"enabled": True, "mode": "tokens", "ratio_percent": 50, "max_tokens": 10000},
        )
        self.assertEqual(saved.status_code, 200, saved.text)

    def _create_and_wait(self, client: TestClient, *, new_session: bool = True):
        created = client.post(
            "/api/tasks",
            json={
                "prompt": "请完整保留这条用户原话，并继续完成当前任务。",
                "workspace": str(self.workspace),
                "new_session": new_session,
            },
        )
        self.assertEqual(created.status_code, 202, created.text)
        task_id = created.json()["task_id"]
        session_id = created.json()["session"]["id"]
        for _ in range(100):
            state = client.get(f"/api/state?session_id={session_id}").json()
            if not state["running"]:
                break
            time.sleep(0.02)
        self.assertFalse(state["running"])
        self.assertIsNotNone(state["task"])
        self.assertNotEqual(state["task"]["status"], "failed", state["task"])
        return task_id, session_id

    def _assert_compaction_request(self, request: dict[str, Any], model: str) -> None:
        self.assertEqual(request["model"], model)
        self.assertEqual(
            request["messages"][0],
            {"role": "system", "content": COMPACTION_SYSTEM_PROMPT},
        )
        self.assertEqual(request["messages"][1]["role"], "user")
        self.assertIn("请完整保留这条用户原话，并继续完成当前任务。", request["messages"][1]["content"])
        self.assertNotIn("你是 MyAgent", json.dumps(request["messages"], ensure_ascii=False))
        self.assertNotIn("tools", request)
        self.assertEqual(request["max_tokens"], COMPACTION_MAX_OUTPUT_TOKENS)

    def test_auto_and_manual_compaction_use_compaction_endpoint_only(self) -> None:
        self.main_server.server_label = "main"
        self.compaction_server.server_label = "compaction"
        self.title_server.server_label = "title"
        app = create_app(
            settings=self._settings(),
            default_workspace=self.workspace,
            config_file=self.root / "config.json",
        )
        with TestClient(app) as client:
            self._patch_selection(client)
            self._create_and_wait(client)
            self.assertEqual(self.compaction_requests, [])
            self.assertEqual(self.title_requests, [])
            self.assertTrue(
                any(request.get("stream") is True for request in self.main_requests),
                self.main_requests,
            )

            task_id, session_id = self._create_and_wait(client, new_session=False)
            self.assertEqual(len(self.compaction_requests), 1)
            self._assert_compaction_request(self.compaction_requests[0], "compaction/model")
            self.assertEqual(self.title_requests, [])
            main_models = [request.get("model") for request in self.main_requests]
            self.assertNotIn("compaction/model", main_models)
            self.assertNotIn("title/model", main_models)

            manual = client.post(f"/api/sessions/{session_id}/compact", json={"instructions": "保留压缩模型约束"})
            self.assertEqual(manual.status_code, 200, manual.text)
            self.assertEqual(len(self.compaction_requests), 2)
            self._assert_compaction_request(self.compaction_requests[1], "compaction/model")
            self.assertIn("保留压缩模型约束", self.compaction_requests[1]["messages"][1]["content"])
            self.assertEqual(manual.json()["compaction"]["summary_model"], "compaction/model")
            self.assertEqual(self.title_requests, [])
            stored = SessionStore(self.home / "sessions").load_record(session_id)
            self.assertIsNotNone(stored)
            auto_records = [
                item
                for item in stored["transcript"]
                if item.get("kind") == "compaction" and item.get("trigger") == "auto"
            ]
            self.assertEqual(len(auto_records), 1)
            self.assertEqual(auto_records[0]["summary_model"], "compaction/model")

            self.fail_compaction = True
            prior_messages = json.loads(json.dumps(stored["messages"]))
            failed = client.post(f"/api/sessions/{session_id}/compact", json={})
            self.assertEqual(failed.status_code, 422)
            self.assertIn("上下文压缩失败", failed.json()["detail"])
            after = SessionStore(self.home / "sessions").load_record(session_id)
            self.assertEqual(after["messages"], prior_messages)
            self.assertEqual(self.title_requests, [])

    def test_follow_compaction_uses_main_gateway_and_not_title_gateway(self) -> None:
        self.main_server.server_label = "main"
        self.compaction_server.server_label = "unused-compaction"
        self.title_server.server_label = "title"
        app = create_app(
            settings=self._settings(),
            default_workspace=self.workspace,
            config_file=self.root / "config.json",
        )
        with TestClient(app) as client:
            self._patch_selection(client, follow=True)
            self._create_and_wait(client)
            _, session_id = self._create_and_wait(client, new_session=False)
            follow_compactions = [
                request
                for request in self.main_requests
                if not request.get("stream")
                and request.get("messages", [{}])[0].get("content") == COMPACTION_SYSTEM_PROMPT
            ]
            self.assertEqual(len(follow_compactions), 1)
            self.assertEqual(follow_compactions[0]["messages"][0]["content"], COMPACTION_SYSTEM_PROMPT)
            self._assert_compaction_request(follow_compactions[0], "direct/main-model")
            self.assertEqual(follow_compactions[0]["max_tokens"], COMPACTION_MAX_OUTPUT_TOKENS)
            self.assertEqual(len(self.compaction_requests), 0)
            self.assertEqual(self.title_requests, [])

            prior_messages = json.loads(
                json.dumps(SessionStore(self.home / "sessions").load_record(session_id)["messages"])
            )
            self.fail_compaction = True
            failed = client.post(f"/api/sessions/{session_id}/compact", json={})
            self.assertEqual(failed.status_code, 422)
            self.assertIn("上下文压缩失败", failed.json()["detail"])
            self.assertEqual(
                SessionStore(self.home / "sessions").load_record(session_id)["messages"],
                prior_messages,
            )
            self.fail_compaction = False

            manual = client.post(f"/api/sessions/{session_id}/compact", json={})
            self.assertEqual(manual.status_code, 200, manual.text)
            self.assertEqual(len(follow_compactions), 1)
            manual_compaction = self.main_requests[-1]
            self._assert_compaction_request(manual_compaction, "direct/main-model")
            self.assertEqual(manual.json()["compaction"]["summary_model"], "跟随主模型（direct/main-model · 直连配置）")
            self.assertEqual(self.title_requests, [])

    def test_compaction_timeout_raises_model_error_without_title_fallback(self) -> None:
        from unittest.mock import patch

        self.main_server.server_label = "main"
        self.compaction_server.server_label = "compaction"
        self.title_server.server_label = "title"
        self.compaction_delay = 0.08
        app = create_app(
            settings=self._settings(),
            default_workspace=self.workspace,
            config_file=self.root / "config.json",
        )
        with TestClient(app) as client:
            self._patch_selection(client)
            self._create_and_wait(client)
            session_id = client.get("/api/state").json()["session"]["id"]
            prior_messages = json.loads(
                json.dumps(SessionStore(self.home / "sessions").load_record(session_id)["messages"])
            )
            client_model = app.state.model_manager.build_client()
            self.assertIs(client_model, app.state.model_manager.build_client())
            real_client = OpenAICompatClient(
                main_endpoint=client_model._main_endpoint,
                compaction_endpoint=client_model._compaction_endpoint,
                title_endpoint=client_model._title_endpoint,
            )
            self.addCleanup(lambda: asyncio.run(real_client.aclose()))
            original_create = client_model._create_auxiliary_completion

            def _short_timeout_create(endpoint, model_client, messages, compact_max_tokens, timeout=None):
                return original_create(
                    endpoint,
                    model_client,
                    messages,
                    compact_max_tokens,
                    timeout=0.01,
                )

            with patch.object(real_client, "_create_auxiliary_completion", _short_timeout_create):
                with self.assertRaises(ModelError) as caught:
                    asyncio.run(real_client.compact_history("[用户原话]：触发压缩超时"))
            self.assertIn("上下文压缩失败", caught.exception.message)
            self.assertIn("超时", caught.exception.message)
            self.assertEqual(
                SessionStore(self.home / "sessions").load_record(session_id)["messages"],
                prior_messages,
            )
            self.assertGreaterEqual(len(self.compaction_requests), 1)
            self.assertEqual(self.title_requests, [])


if __name__ == "__main__":
    unittest.main()

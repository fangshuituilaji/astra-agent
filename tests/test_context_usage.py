"""实时上下文窗口上限解析、本地估算与校准、会话持久化及 SSE 推送测试。"""

from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.agent import AgentRunner
from app.config import Settings
from app.context_usage import (
    DEFAULT_CONTEXT_WINDOW,
    IMAGE_ESTIMATED_TOKENS,
    build_context_usage_snapshot,
    estimate_message_tokens,
    estimate_text_tokens,
    extract_context_window,
    resolve_context_window,
)
from app.magpie import parse_magpie_models
from app.main import create_app
from app.model import ModelReply
from app.model_manager import ModelManager
from app.schemas import ToolCallRequest
from app.sessions import SessionStore
from app.tasks import Session, TaskManager
from app.tools.registry import build_default_registry


class _DummyToolAndReplyModel:
    """第一轮请求工具，第二轮返回带 usage 的最终文本。"""

    def __init__(self) -> None:
        self.calls = 0

    async def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        on_reasoning_delta=None,
        on_content_delta=None,
        *,
        cache_key: str | None = None,
    ) -> ModelReply:
        self.calls += 1
        if self.calls == 1:
            return ModelReply(
                content=None,
                reasoning_content="先列出工作目录。",
                tool_calls=[
                    ToolCallRequest(
                        id="call_ctx_1",
                        name="list_files",
                        arguments='{"path": "."}',
                    )
                ],
                usage={
                    "prompt_tokens": 5200,
                    "completion_tokens": 120,
                    "total_tokens": 5320,
                    "cached_tokens": 3900,
                    "cache_hit_rate": 0.75,
                },
            )
        if on_content_delta is not None:
            await on_content_delta("巡检完成。")
        return ModelReply(
            content="巡检完成。",
            reasoning_content="",
            usage={
                "prompt_tokens": 8400,
                "completion_tokens": 400,
                "total_tokens": 8800,
                "cached_tokens": 6720,
                "cache_hit_rate": 0.8,
            },
        )

    async def summarize(self, text: str, max_chars: int) -> str:
        return "摘要"


class ContextWindowResolutionTests(unittest.TestCase):
    def test_extract_context_window_supports_flat_and_nested_keys(self) -> None:
        self.assertEqual(extract_context_window({"context_window": 200000}), 200000)
        self.assertEqual(extract_context_window({"context_length": "128k"}), 128000)
        self.assertEqual(extract_context_window({"max_input_tokens": "1m"}), 1_000_000)
        self.assertEqual(extract_context_window({"limit": {"context": 256000}}), 256000)
        self.assertEqual(
            extract_context_window({"architecture": {"context_length": 131072}}), 131072
        )
        self.assertIsNone(extract_context_window({"context_window": 128}))
        self.assertIsNone(extract_context_window({}))

    def test_resolve_context_window_priority_and_family_inference(self) -> None:
        self.assertEqual(
            resolve_context_window("deepseek/deepseek-flash", metadata_limit=65536),
            (65536, "metadata"),
        )
        self.assertEqual(resolve_context_window("google/gemini-2.5-pro"), (1_000_000, "inferred"))
        self.assertEqual(resolve_context_window("claude-sonnet-4.5"), (200_000, "inferred"))
        self.assertEqual(resolve_context_window("kimi/k3.1-pro"), (256_000, "inferred"))
        self.assertEqual(resolve_context_window("auto/step-5"), (256_000, "inferred"))
        self.assertEqual(resolve_context_window("deepseek/deepseek-flash"), (128_000, "inferred"))
        self.assertEqual(
            resolve_context_window("custom-local-model"),
            (DEFAULT_CONTEXT_WINDOW, "default"),
        )


class ContextSnapshotCalculationTests(unittest.TestCase):
    def test_empty_session_snapshot_is_zero(self) -> None:
        snap = build_context_usage_snapshot(messages=[], context_window=200000)
        self.assertEqual(snap["used_tokens"], 0)
        self.assertEqual(snap["remaining_tokens"], 200000)
        self.assertEqual(snap["usage_percent"], 0.0)
        self.assertEqual(snap["level"], "safe")
        self.assertEqual(snap["used_source"], "empty")
        self.assertEqual(snap["breakdown"], {"system": 0, "history": 0, "tools": 0})

    def test_estimate_message_tokens_covers_text_and_images(self) -> None:
        tok_text = estimate_text_tokens("中文测试 hello world")
        self.assertGreater(tok_text, 4)
        msg_with_img = {
            "role": "user",
            "content": "看图",
            "attachments": [{"id": "att1"}],
        }
        self.assertGreaterEqual(estimate_message_tokens(msg_with_img), IMAGE_ESTIMATED_TOKENS)

    def test_calibrated_snapshot_and_level_thresholds(self) -> None:
        messages = [
            {"role": "user", "content": "查看目录"},
            {"role": "assistant", "content": "好的", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "list_files", "arguments": "{}"}}]},
        ]
        # exact：message_count 与 len(messages) 一致
        exact = build_context_usage_snapshot(
            messages=messages,
            system_prompt="系统提示词",
            last_usage={
                "prompt_tokens": 75000,
                "completion_tokens": 5000,
                "total_tokens": 80000,
                "cached_tokens": 60000,
                "cache_hit_rate": 0.8,
                "message_count": 2,
            },
            context_window=128000,
        )
        self.assertEqual(exact["used_tokens"], 80000)
        self.assertEqual(exact["used_source"], "exact")
        self.assertEqual(exact["level"], "warn")
        self.assertEqual(
            sum(exact["breakdown"].values()),
            exact["used_tokens"],
        )
        self.assertTrue(exact["has_cache_metrics"])
        self.assertEqual(exact["cached_tokens"], 60000)

        # calibrated：追加新 tool 结果后在 80000 基础上叠加估算，进入 danger 区间
        messages.append(
            {"role": "tool", "tool_call_id": "c1", "content": "结果内容 " * 12000}
        )
        calibrated = build_context_usage_snapshot(
            messages=messages,
            system_prompt="系统提示词",
            last_usage={
                "prompt_tokens": 75000,
                "completion_tokens": 5000,
                "total_tokens": 80000,
                "cached_tokens": 60000,
                "cache_hit_rate": 0.8,
                "message_count": 2,
            },
            context_window=128000,
        )
        self.assertGreater(calibrated["used_tokens"], 108800)
        self.assertEqual(calibrated["used_source"], "calibrated")
        self.assertEqual(calibrated["level"], "danger")
        self.assertEqual(sum(calibrated["breakdown"].values()), calibrated["used_tokens"])


class MagpieAndPersistenceTests(unittest.TestCase):
    def test_parse_magpie_models_and_model_manager_expose_context_window(self) -> None:
        models = parse_magpie_models(
            {
                "data": [
                    {
                        "id": "custom/foo",
                        "owned_by": "custom",
                        "context_window": 160000,
                    },
                    {
                        "id": "google/gemini-2.5-pro",
                        "owned_by": "google",
                    },
                ]
            }
        )
        self.assertEqual(models[0].context_window, 160000)
        self.assertEqual(models[0].context_window_source, "metadata")
        self.assertEqual(models[1].context_window, 1_000_000)
        self.assertEqual(models[1].context_window_source, "inferred")

        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(
                api_key="test-key",
                base_url="http://127.0.0.1:9999/v1",
                model="deepseek-reasoner",
                magpie_enabled=False,
            )
            mm = ModelManager(settings=settings, config_file=Path(tmp) / "config.json")
            payload = mm.models_payload()
            self.assertEqual(payload["context_window"], 128000)
            self.assertEqual(payload["context_window_source"], "inferred")

    def test_session_last_usage_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = SessionStore(Path(tmp) / "sessions")
            session = Session(workspace=tmp)
            session.messages.append({"role": "user", "content": "hi"})
            session.messages.append({"role": "assistant", "content": "hello"})
            session.record_usage(
                {
                    "prompt_tokens": 1200,
                    "completion_tokens": 300,
                    "total_tokens": 1500,
                    "cached_tokens": 900,
                    "cache_hit_rate": 0.75,
                },
                model="deepseek-flash",
            )
            store.save_record(session.to_dict())

            loaded = Session.from_dict(store.load_record(session.id))
            self.assertIsNotNone(loaded.last_usage)
            self.assertEqual(loaded.last_usage["total_tokens"], 1500)
            self.assertEqual(loaded.last_usage["cached_tokens"], 900)
            self.assertEqual(loaded.last_usage["message_count"], 2)


class AgentAndApiContextUsageTests(unittest.TestCase):
    def test_agent_runner_emits_context_usage_events(self) -> None:
        async def _run() -> list[dict[str, Any]]:
            with tempfile.TemporaryDirectory() as tmp:
                tm = TaskManager(store=SessionStore(Path(tmp) / "sessions"))
                task = tm.create_task("列出目录", tmp)
                runner = AgentRunner(
                    task=task,
                    session=tm.session,
                    model=_DummyToolAndReplyModel(),
                    registry=build_default_registry(),
                    context_window=128000,
                    context_window_source="metadata",
                    model_label="deepseek/deepseek-flash",
                    model_display="DeepSeek-V4.1-Flash",
                )
                await runner.run()
                return [
                    event.data
                    for event in task.events
                    if event.type == "context.usage"
                ]

        snapshots = asyncio.run(_run())
        self.assertGreaterEqual(len(snapshots), 4)
        self.assertTrue(snapshots[0]["streaming"])
        self.assertFalse(snapshots[-1]["streaming"])
        self.assertEqual(snapshots[-1]["used_tokens"], 8800)
        self.assertEqual(snapshots[-1]["cached_tokens"], 6720)
        self.assertEqual(snapshots[-1]["used_source"], "exact")
        self.assertEqual(snapshots[-1]["context_window"], 128000)

    def test_http_state_and_session_new_include_context_usage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = create_app(
                settings=Settings(
                    api_key="test-key",
                    base_url="http://127.0.0.1:9999/v1",
                    model="deepseek-reasoner",
                    magpie_enabled=False,
                ),
                default_workspace=root,
                sessions_dir=root / "sessions",
                config_file=root / "config.json",
                attachments_dir=root / "attachments",
                jobs_dir=root / "jobs",
            )
            with TestClient(app) as client:
                state = client.get("/api/state").json()
                self.assertIn("context_usage", state)
                self.assertEqual(state["context_usage"]["used_tokens"], 0)
                self.assertEqual(state["context_usage"]["context_window"], 128000)

                reset = client.post("/api/session/new").json()
                self.assertIn("context_usage", reset)
                self.assertEqual(reset["context_usage"]["used_tokens"], 0)


if __name__ == "__main__":
    unittest.main()

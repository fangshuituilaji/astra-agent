"""任务运行中用户中途发消息（Steer）测试：中断请求、只增不改保缓存、工具闭合与 API。"""

from __future__ import annotations

import asyncio
import copy
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from app.agent import AgentRunner
from app.config import Settings
from app.main import create_app
from app.model import EndpointConfig, ModelReply, OpenAICompatClient
from app.schemas import TaskState, ToolCallRequest
from app.sessions import SessionStore
from app.subagents import SubAgentManager
from app.tasks import TaskManager
from app.thinking import ThinkingConfig
from app.tools.registry import build_default_registry


class SteerableFakeModel:
    """支持在指定轮次阻塞流式生成以便测试中途打断，并记录每次完整请求与 cache_key。"""

    def __init__(self, handlers) -> None:
        self._handlers = list(handlers)
        self.calls: list[dict] = []
        self.cancelled_turns: list[int] = []

    async def stream(
        self,
        messages,
        tools,
        on_reasoning_delta=None,
        on_content_delta=None,
        *,
        cache_key=None,
    ) -> ModelReply:
        turn_index = len(self.calls)
        self.calls.append(
            {
                "messages": copy.deepcopy(messages),
                "tools": copy.deepcopy(tools),
                "cache_key": cache_key,
            }
        )
        handler = self._handlers.pop(0)
        try:
            return await handler(on_reasoning_delta, on_content_delta)
        except asyncio.CancelledError:
            self.cancelled_turns.append(turn_index)
            raise

    async def summarize(self, text: str, max_chars: int) -> str:
        return "思考摘要"


class SteerExecutionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp_dir.name) / "ws"
        self.workspace.mkdir(parents=True)
        (self.workspace / "notes.txt").write_text("hello notes", encoding="utf-8")
        self.sessions_dir = Path(self.temp_dir.name) / "sessions"
        self.manager = TaskManager(store=SessionStore(self.sessions_dir))
        self.registry = build_default_registry()
        self.subagent_manager = SubAgentManager()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    async def test_steer_during_model_stream_cancels_request_and_preserves_prefix_cache(self) -> None:
        # 第 1 轮正常对话（建立已有上下文缓存前缀）
        async def turn1_reply(_on_r, on_c):
            if on_c:
                await on_c("第一轮已完成。")
            return ModelReply(content="第一轮已完成。", reasoning_content="第一轮思考")

        task1 = self.manager.create_task("第一轮问题", str(self.workspace))
        model1 = SteerableFakeModel([turn1_reply])
        await AgentRunner(
            task=task1,
            session=self.manager.session,
            model=model1,
            registry=self.registry,
            thinking_config=ThinkingConfig(enabled=False),
        ).run()
        self.assertEqual(task1.state, TaskState.COMPLETED)

        # 第 2 轮：流式输出一半时被用户新消息打断
        started_streaming = asyncio.Event()

        async def slow_stream(on_r, on_c):
            if on_r:
                await on_r("正在按旧方案推演细节")
            if on_c:
                await on_c("正在按旧方案分析")
            started_streaming.set()
            await asyncio.sleep(10)
            return ModelReply(content="不该到达", reasoning_content="")

        async def after_steer_reply(_on_r, on_c):
            if on_c:
                await on_c("已切换至方案 B 并完成。")
            return ModelReply(content="已切换至方案 B 并完成。", reasoning_content="按新消息思考")

        model2 = SteerableFakeModel([slow_stream, after_steer_reply])
        task2 = self.manager.create_task("请按旧方案执行", str(self.workspace))
        runner2 = AgentRunner(
            task=task2,
            session=self.manager.session,
            model=model2,
            registry=self.registry,
            thinking_config=ThinkingConfig(threshold=500),
        )
        run_coro = asyncio.create_task(runner2.run())
        await asyncio.wait_for(started_streaming.wait(), timeout=2.0)

        await self.manager.steer_task(task2.id, "停下，改用方案 B")
        await asyncio.wait_for(run_coro, timeout=5.0)

        self.assertEqual(task2.state, TaskState.COMPLETED)
        # 确认被中断的旧流请求确实被取消
        self.assertEqual(model2.cancelled_turns, [0])
        self.assertEqual(len(model2.calls), 2)

        before = model2.calls[0]
        after = model2.calls[1]
        # Prompt 缓存核心校验：cache_key、tools 与所有既有消息前缀必须字节级 100% 一致
        self.assertEqual(before["cache_key"], f"myagent-{self.manager.session.id}")
        self.assertEqual(before["cache_key"], after["cache_key"])
        self.assertEqual(
            json.dumps(before["tools"], ensure_ascii=False),
            json.dumps(after["tools"], ensure_ascii=False),
        )
        self.assertEqual(
            json.dumps(before["messages"], ensure_ascii=False),
            json.dumps(after["messages"][: len(before["messages"])], ensure_ascii=False),
        )

        # 追加的新消息保持严格交替且保留已输出片段与 reasoning_content
        appended = after["messages"][len(before["messages"]) :]
        self.assertEqual(len(appended), 2)
        self.assertEqual(appended[0]["role"], "assistant")
        self.assertEqual(appended[0]["content"], "正在按旧方案分析")
        self.assertEqual(appended[0]["reasoning_content"], "正在按旧方案推演细节")
        self.assertEqual(appended[1]["role"], "user")
        self.assertEqual(appended[1]["content"], "停下，改用方案 B")

        # SSE 事件包含 task.steered 且终态为 task.completed
        event_types = [e.type for e in task2.events]
        self.assertIn("task.steered", event_types)
        self.assertEqual(event_types[-1], "task.completed")

    async def test_steer_before_first_token_preserves_role_alternation_and_cache(self) -> None:
        entered = asyncio.Event()

        async def silent_block(_on_r, _on_c):
            entered.set()
            await asyncio.sleep(10)
            return ModelReply(content="不该到达")

        async def resumed(_on_r, on_c):
            if on_c:
                await on_c("直接回答问题 2。")
            return ModelReply(content="直接回答问题 2。", reasoning_content="")

        model = SteerableFakeModel([silent_block, resumed])
        task = self.manager.create_task("问题 1", str(self.workspace))
        runner = AgentRunner(
            task=task,
            session=self.manager.session,
            model=model,
            registry=self.registry,
            thinking_config=ThinkingConfig(enabled=False),
        )
        run_coro = asyncio.create_task(runner.run())
        await asyncio.wait_for(entered.wait(), timeout=2.0)

        await self.manager.steer_task(task.id, "改问问题 2")
        await asyncio.wait_for(run_coro, timeout=5.0)

        self.assertEqual(task.state, TaskState.COMPLETED)
        before_msgs = model.calls[0]["messages"]
        after_msgs = model.calls[1]["messages"]
        self.assertEqual(
            json.dumps(before_msgs, ensure_ascii=False),
            json.dumps(after_msgs[: len(before_msgs)], ensure_ascii=False),
        )
        appended = after_msgs[len(before_msgs) :]
        # 严格交替：assistant 占位（含 reasoning_content）后再追加 user，防止 DeepSeek 400
        self.assertEqual([m["role"] for m in appended], ["assistant", "user"])
        self.assertIn("reasoning_content", appended[0])
        self.assertEqual(appended[1]["content"], "改问问题 2")

    async def test_steer_during_multi_tool_execution_closes_all_tool_call_ids(self) -> None:
        slow_cmd = "ping -n 30 127.0.0.1" if os.name == "nt" else "sleep 30"

        async def emit_two_tools(_on_r, _on_c):
            return ModelReply(
                reasoning_content="先跑命令再读文件",
                tool_calls=[
                    ToolCallRequest(
                        id="call_slow_1",
                        name="run_command",
                        arguments=json.dumps({"command": slow_cmd, "timeout_seconds": 60}),
                    ),
                    ToolCallRequest(
                        id="call_skip_2",
                        name="read_file",
                        arguments=json.dumps({"path": "notes.txt"}),
                    ),
                ],
            )

        async def reply_after_steer(_on_r, on_c):
            if on_c:
                await on_c("好的，直接回答 42。")
            return ModelReply(content="好的，直接回答 42。", reasoning_content="")

        model = SteerableFakeModel([emit_two_tools, reply_after_steer])
        task = self.manager.create_task("跑一个慢命令再读文件", str(self.workspace))
        runner = AgentRunner(
            task=task,
            session=self.manager.session,
            model=model,
            registry=self.registry,
            thinking_config=ThinkingConfig(enabled=False),
        )
        run_coro = asyncio.create_task(runner.run())
        # 等待慢命令启动
        deadline = time.monotonic() + 3.0
        while task.current_process is None and time.monotonic() < deadline:
            await asyncio.sleep(0.02)
        self.assertIsNotNone(task.current_process)

        await self.manager.steer_task(task.id, "取消命令，直接回答 42")
        await asyncio.wait_for(run_coro, timeout=5.0)

        self.assertEqual(task.state, TaskState.COMPLETED)
        self.assertIsNone(task.current_process)

        before_msgs = model.calls[0]["messages"]
        after_msgs = model.calls[1]["messages"]
        # 原前缀字节一致
        self.assertEqual(
            json.dumps(before_msgs, ensure_ascii=False),
            json.dumps(after_msgs[: len(before_msgs)], ensure_ascii=False),
        )
        tail = after_msgs[len(before_msgs) :]
        # assistant(tool_calls) -> tool(call_slow_1) -> tool(call_skip_2) -> user(steer)
        self.assertEqual(
            [m["role"] for m in tail],
            ["assistant", "tool", "tool", "user"],
        )
        self.assertEqual(tail[1]["tool_call_id"], "call_slow_1")
        self.assertEqual(tail[2]["tool_call_id"], "call_skip_2")
        self.assertEqual(json.loads(tail[1]["content"])["error"]["code"], "interrupted_by_user")
        self.assertEqual(json.loads(tail[2]["content"])["error"]["code"], "interrupted_by_user")
        self.assertEqual(tail[3]["content"], "取消命令，直接回答 42")

    async def test_steer_during_subagent_stops_subagent_and_continues(self) -> None:
        sub_started = asyncio.Event()

        class SlowSubModel:
            async def stream(self, messages, tools, on_reasoning_delta=None, on_content_delta=None, *, cache_key=None):
                sub_started.set()
                await asyncio.sleep(10)
                return ModelReply(content="不该完成")

            async def summarize(self, text: str, max_chars: int) -> str:
                return ""

        async def emit_subagent(_on_r, _on_c):
            return ModelReply(
                reasoning_content="派发子 Agent",
                tool_calls=[
                    ToolCallRequest(
                        id="call_sub_steer",
                        name="run_subagent",
                        arguments=json.dumps({"name": "慢子Agent", "task": "耗时调研"}),
                    )
                ],
            )

        async def after_steer(_on_r, on_c):
            if on_c:
                await on_c("已取消子 Agent，直接给结论。")
            return ModelReply(content="已取消子 Agent，直接给结论。", reasoning_content="")

        model = SteerableFakeModel([emit_subagent, after_steer])
        task = self.manager.create_task("派发子 Agent", str(self.workspace))
        runner = AgentRunner(
            task=task,
            session=self.manager.session,
            model=model,
            registry=self.registry,
            thinking_config=ThinkingConfig(enabled=False),
            subagent_manager=self.subagent_manager,
            subagent_model_factory=lambda m, e: (
                SlowSubModel(),
                {"model": m or "kimi/k3.1-pro", "model_display": "Kimi", "model_source": "magpie", "reasoning_effort": e},
            ),
        )
        run_coro = asyncio.create_task(runner.run())
        await asyncio.wait_for(sub_started.wait(), timeout=2.0)

        await self.manager.steer_task(task.id, "不用子 Agent 了，直接给结论")
        await asyncio.wait_for(run_coro, timeout=5.0)

        self.assertEqual(task.state, TaskState.COMPLETED)
        subs = self.subagent_manager.list_for_session(self.manager.session)
        self.assertEqual(len(subs), 1)
        self.assertEqual(subs[0]["status"], "stopped")
        tail = model.calls[1]["messages"][len(model.calls[0]["messages"]) :]
        self.assertEqual([m["role"] for m in tail], ["assistant", "tool", "user"])
        self.assertEqual(tail[1]["tool_call_id"], "call_sub_steer")


class SteerApiAndCacheHeadersTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp_dir.name) / "ws"
        self.workspace.mkdir(parents=True)
        self.settings = Settings(
            api_key="test-key",
            base_url="http://127.0.0.1:9999/v1",
            model="deepseek-flash",
            magpie_enabled=False,
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_steer_api_endpoint_and_finished_task_fallback_code(self) -> None:
        entered = asyncio.Event()

        async def blocking_turn(_on_r, on_c):
            if on_c:
                await on_c("旧回复一半")
            entered.set()
            await asyncio.sleep(10)
            return ModelReply(content="不该到达")

        async def final_turn(_on_r, on_c):
            if on_c:
                await on_c("已按新消息完成。")
            return ModelReply(content="已按新消息完成。", reasoning_content="")

        model = SteerableFakeModel([blocking_turn, final_turn])
        app = create_app(
            settings=self.settings,
            model=model,
            default_workspace=self.workspace,
            sessions_dir=Path(self.temp_dir.name) / "sessions",
            config_file=Path(self.temp_dir.name) / "config.json",
            attachments_dir=Path(self.temp_dir.name) / "attachments",
            jobs_dir=Path(self.temp_dir.name) / "jobs",
        )
        with TestClient(app) as client:
            r = client.post(
                "/api/tasks",
                json={"prompt": "开始任务", "workspace": str(self.workspace)},
            )
            self.assertEqual(r.status_code, 202)
            task_id = r.json()["task_id"]

            # 等待进入流式生成
            deadline = time.time() + 3.0
            while not model.calls and time.time() < deadline:
                time.sleep(0.02)
            time.sleep(0.05)

            steer_resp = client.post(
                f"/api/tasks/{task_id}/steer",
                json={"prompt": "中途改需求"},
            )
            self.assertEqual(steer_resp.status_code, 202)
            self.assertTrue(steer_resp.json().get("steer_id"))

            deadline = time.time() + 5.0
            while time.time() < deadline:
                st = client.get("/api/state").json()
                if st["task"] and st["task"]["status"] in ("completed", "failed", "stopped"):
                    break
                time.sleep(0.02)

            state = client.get("/api/state").json()
            self.assertEqual(state["task"]["status"], "completed")
            user_items = [
                item for item in state["session"]["transcript"] if item.get("kind") == "user"
            ]
            self.assertEqual([u["content"] for u in user_items], ["开始任务", "中途改需求"])
            self.assertTrue(user_items[1].get("steer_id"))

            # 已结束任务再次调用 /steer 应返回 409 + code=task_finished，供前端平滑降级
            late = client.post(
                f"/api/tasks/{task_id}/steer",
                json={"prompt": "结束后消息"},
            )
            self.assertEqual(late.status_code, 409)
            self.assertEqual(late.json().get("code"), "task_finished")

            # 不存在的任务返回 404
            missing = client.post(
                "/api/tasks/nonexistent/steer",
                json={"prompt": "hello"},
            )
            self.assertEqual(missing.status_code, 404)

    def test_real_openai_compat_client_keeps_identical_cache_key_and_headers_across_steer(self) -> None:
        captured_kwargs: list[dict] = []
        entered = asyncio.Event()

        class FakeChunk:
            def __init__(self, delta_content="", delta_reasoning=""):
                self.usage = None
                delta = mock.Mock(
                    content=delta_content or None,
                    reasoning_content=delta_reasoning or None,
                    reasoning=None,
                    tool_calls=None,
                )
                self.choices = [mock.Mock(delta=delta)]

        class BlockingStream:
            def __init__(self, block: bool):
                self._block = block
                self._yielded = False
                self.closed = False

            def __aiter__(self):
                return self

            async def __anext__(self):
                if self._block:
                    if not self._yielded:
                        self._yielded = True
                        entered.set()
                        return FakeChunk(delta_content="旧片段")
                    await asyncio.sleep(10)
                    raise StopAsyncIteration
                if not self._yielded:
                    self._yielded = True
                    return FakeChunk(delta_content="新结果")
                raise StopAsyncIteration

            async def close(self):
                self.closed = True

        streams: list[BlockingStream] = []

        async def fake_create(**kwargs):
            if not kwargs.get("stream"):
                msg = mock.Mock(content="测试标题")
                return mock.Mock(choices=[mock.Mock(message=msg)])
            captured_kwargs.append(copy.deepcopy(kwargs))
            stream = BlockingStream(block=len(captured_kwargs) == 1)
            streams.append(stream)
            return stream

        endpoint = EndpointConfig(
            base_url="http://127.0.0.1:8787/v1",
            api_key="magpie-key",
            model="deepseek/deepseek-flash",
            source="magpie",
            owned_by="deepseek",
            reasoning=True,
            reasoning_levels=("none", "low", "high", "max"),
        )
        client = OpenAICompatClient(main_endpoint=endpoint, reasoning_effort="high")

        async def run_scenario():
            manager = TaskManager()
            task = manager.create_task("初始问题", str(self.workspace))
            runner = AgentRunner(
                task=task,
                session=manager.session,
                model=client,
                registry=build_default_registry(),
                thinking_config=ThinkingConfig(enabled=False),
            )
            with mock.patch.object(
                client._client.chat.completions, "create", side_effect=fake_create
            ):
                t = asyncio.create_task(runner.run())
                await asyncio.wait_for(entered.wait(), timeout=2.0)
                await manager.steer_task(task.id, "中途新指令")
                await asyncio.wait_for(t, timeout=5.0)
            return task, manager.session

        task, session = asyncio.run(run_scenario())
        self.assertEqual(task.state, TaskState.COMPLETED)
        self.assertEqual(len(captured_kwargs), 2)
        self.assertTrue(streams[0].closed)
        # prompt_cache_key、粘性头、tools 与前缀 messages 必须完全一致
        self.assertEqual(captured_kwargs[0]["prompt_cache_key"], f"myagent-{session.id}")
        self.assertEqual(
            captured_kwargs[0]["prompt_cache_key"],
            captured_kwargs[1]["prompt_cache_key"],
        )
        self.assertEqual(
            captured_kwargs[0]["extra_headers"],
            captured_kwargs[1]["extra_headers"],
        )
        self.assertEqual(
            json.dumps(captured_kwargs[0]["tools"], ensure_ascii=False),
            json.dumps(captured_kwargs[1]["tools"], ensure_ascii=False),
        )
        self.assertEqual(
            json.dumps(captured_kwargs[0]["messages"], ensure_ascii=False),
            json.dumps(
                captured_kwargs[1]["messages"][: len(captured_kwargs[0]["messages"])],
                ensure_ascii=False,
            ),
        )


if __name__ == "__main__":
    unittest.main()

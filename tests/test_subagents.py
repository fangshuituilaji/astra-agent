"""子 Agent 能力测试：主模型自主定义模型、复用工具、零摘要模型调用、只读不可修改与持久化。"""

from __future__ import annotations

import asyncio
import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import time
import unittest

from fastapi.testclient import TestClient

from app.agent import AgentRunner
from app.attachments import AttachmentStore
from app.background_jobs import BackgroundJobManager
from app.config import Settings
from app.magpie import MagpieCatalog, ModelInfo
from app.main import create_app
from app.model import ModelError, ModelReply
from app.model_manager import ModelManager
from app.schemas import TaskState, ToolCallRequest
from app.sessions import SessionStore
from app.subagents import SubAgentManager
from app.tasks import TaskManager
from app.thinking import ThinkingConfig
from app.tools.registry import build_default_registry


class ScriptedSubAgentModel:
    """记录请求参数、思考原文与摘要/标题调用次数的假模型。"""

    def __init__(self, model_id: str, replies: list[ModelReply], delay: float = 0.0) -> None:
        self.model_id = model_id
        self._replies = list(replies)
        self._delay = delay
        self.calls: list[dict] = []
        self.summarize_calls: int = 0
        self.title_calls: int = 0

    async def stream(
        self,
        messages,
        tools,
        on_reasoning_delta=None,
        on_content_delta=None,
        *,
        cache_key=None,
    ) -> ModelReply:
        self.calls.append(
            {
                "model_id": self.model_id,
                "messages": copy.deepcopy(messages),
                "tools": copy.deepcopy(tools),
                "cache_key": cache_key,
            }
        )
        if self._delay:
            await asyncio.sleep(self._delay)
        reply = self._replies.pop(0) if self._replies else ModelReply(content="完成")
        if reply.reasoning_content and on_reasoning_delta is not None:
            for idx in range(0, len(reply.reasoning_content), 60):
                await on_reasoning_delta(reply.reasoning_content[idx : idx + 60])
        if reply.content and on_content_delta is not None:
            await on_content_delta(reply.content)
        return reply

    async def summarize(self, text: str, max_chars: int) -> str:
        self.summarize_calls += 1
        return f"不应该被调用的摘要({self.model_id})"

    async def generate_title(self, first_prompt: str, max_chars: int = 20) -> str:
        self.title_calls += 1
        return "子Agent标题"


class ModelManagerSubAgentResolutionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.config_file = Path(self.temp_dir.name) / "config.json"
        self.settings = Settings(
            api_key="test-key",
            base_url="http://127.0.0.1:9999/v1",
            model="deepseek-flash",
            reasoning_effort="high",
            magpie_enabled=True,
        )
        self.manager = ModelManager(self.settings, config_file=self.config_file)
        self.manager.catalog = MagpieCatalog(
            enabled=True,
            connected=True,
            base_url="http://127.0.0.1:8787/v1",
            addr="127.0.0.1:8787",
            models=(
                ModelInfo(
                    id="deepseek/deepseek-flash",
                    source="magpie",
                    display_name="DeepSeek-V4.1-Flash",
                    label="DeepSeek-V4.1-Flash · DeepSeek",
                    owned_by="deepseek",
                    reasoning=True,
                    reasoning_levels=("none", "low", "high", "max"),
                ),
                ModelInfo(
                    id="kimi/k3.1-pro",
                    source="magpie",
                    display_name="Kimi K3.1 Pro",
                    label="Kimi K3.1 Pro · Kimi Code",
                    owned_by="kimi",
                    reasoning=True,
                    reasoning_levels=("low", "high", "max"),
                ),
                ModelInfo(
                    id="auto/step-5",
                    source="magpie",
                    display_name="Step 5",
                    label="Step 5 · routing group",
                    owned_by="science",
                    reasoning=True,
                    reasoning_levels=("low", "medium", "high", "xhigh", "max"),
                ),
            ),
        )
        from app.model_manager import ModelSelection

        self.manager.selection = self.manager._resolve_selection(ModelSelection())

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_build_subagent_client_resolves_id_display_suffix_and_default(self) -> None:
        client_kimi, meta_kimi = self.manager.build_subagent_client(
            "kimi/k3.1-pro", "max"
        )
        self.assertEqual(meta_kimi["model"], "kimi/k3.1-pro")
        self.assertEqual(meta_kimi["model_source"], "magpie")
        self.assertEqual(meta_kimi["reasoning_effort"], "max")
        self.assertEqual(client_kimi._model, "kimi/k3.1-pro")
        self.assertEqual(client_kimi._reasoning_effort, "max")

        _, meta_display = self.manager.build_subagent_client("Step 5", "xhigh")
        self.assertEqual(meta_display["model"], "auto/step-5")
        self.assertEqual(meta_display["reasoning_effort"], "xhigh")

        _, meta_suffix = self.manager.build_subagent_client("k3.1-pro")
        self.assertEqual(meta_suffix["model"], "kimi/k3.1-pro")

        _, meta_default = self.manager.build_subagent_client()
        self.assertEqual(meta_default["model"], "deepseek/deepseek-flash")

    def test_build_subagent_client_rejects_unknown_model_or_invalid_effort(self) -> None:
        with self.assertRaises(ValueError) as ctx_model:
            self.manager.build_subagent_client("unknown/model-x")
        self.assertIn("kimi/k3.1-pro", str(ctx_model.exception))

        with self.assertRaises(ValueError) as ctx_effort:
            self.manager.build_subagent_client("kimi/k3.1-pro", "none")
        self.assertIn("low / high / max", str(ctx_effort.exception))


class SubAgentExecutionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp_dir.name) / "ws"
        self.workspace.mkdir(parents=True)
        (self.workspace / "notes.txt").write_text("hello subagent workspace", encoding="utf-8")
        self.sessions_dir = Path(self.temp_dir.name) / "sessions"
        self.jobs_dir = Path(self.temp_dir.name) / "jobs"
        self.attachments_dir = Path(self.temp_dir.name) / "attachments"
        self.store = SessionStore(self.sessions_dir)
        self.task_manager = TaskManager(store=self.store)
        self.job_manager = BackgroundJobManager(self.jobs_dir)
        self.attachment_store = AttachmentStore(self.attachments_dir)
        self.subagent_manager = SubAgentManager(
            job_manager=self.job_manager,
            attachment_store=self.attachment_store,
        )
        self.registry = build_default_registry()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    async def test_main_defines_subagent_model_uses_tools_and_skips_summary_model(self) -> None:
        long_reasoning = "子 Agent 正在深入分析本地目录结构与文件内容，确保每一步都准确无误。" * 35
        sub_kimi = ScriptedSubAgentModel(
            "kimi/k3.1-pro",
            [
                ModelReply(
                    reasoning_content=long_reasoning,
                    tool_calls=[
                        ToolCallRequest(
                            id="sub_call_1",
                            name="read_file",
                            arguments=json.dumps({"path": "notes.txt"}),
                        )
                    ],
                ),
                ModelReply(
                    reasoning_content="文件已读取，开始写入结果文件。",
                    tool_calls=[
                        ToolCallRequest(
                            id="sub_call_2",
                            name="write_file",
                            arguments=json.dumps(
                                {"path": "out/summary.txt", "content": "checked: hello subagent workspace"}
                            ),
                        )
                    ],
                ),
                ModelReply(
                    reasoning_content="全部完成。",
                    content="已读取 `notes.txt` 并写入 `out/summary.txt`。",
                ),
            ],
        )
        main_model = ScriptedSubAgentModel(
            "deepseek/deepseek-flash",
            [
                ModelReply(
                    reasoning_content="需要派发 kimi 模型子 Agent 读取并生成摘要。",
                    tool_calls=[
                        ToolCallRequest(
                            id="main_call_1",
                            name="run_subagent",
                            arguments=json.dumps(
                                {
                                    "name": "文档分析员",
                                    "model": "kimi/k3.1-pro",
                                    "reasoning_effort": "high",
                                    "task": "读取 notes.txt 并写出 out/summary.txt",
                                },
                                ensure_ascii=False,
                            ),
                        )
                    ],
                ),
                ModelReply(content="子 Agent 已完成任务并生成 `out/summary.txt`。"),
            ],
        )

        requested_models: list[tuple[str | None, str | None]] = []

        def factory(model: str | None, effort: str | None):
            requested_models.append((model, effort))
            return sub_kimi, {
                "model": model or "deepseek/deepseek-flash",
                "model_display": "Kimi K3.1 Pro · Kimi Code",
                "model_source": "magpie",
                "reasoning_effort": effort or "high",
            }

        task = self.task_manager.create_task("派发子 Agent 分析文档", str(self.workspace))
        runner = AgentRunner(
            task=task,
            session=self.task_manager.session,
            model=main_model,
            registry=self.registry,
            thinking_config=ThinkingConfig(threshold=100, chunk_chars=300),
            job_manager=self.job_manager,
            attachment_store=self.attachment_store,
            subagent_manager=self.subagent_manager,
            subagent_model_factory=factory,
            available_models=[
                {
                    "id": "deepseek/deepseek-flash",
                    "display_name": "DeepSeek-V4.1-Flash",
                    "reasoning_levels": ["none", "low", "high", "max"],
                },
                {
                    "id": "kimi/k3.1-pro",
                    "display_name": "Kimi K3.1 Pro",
                    "reasoning_levels": ["low", "high", "max"],
                },
            ],
        )
        await runner.run()

        self.assertEqual(task.state, TaskState.COMPLETED)
        # 主模型系统提示词包含可用模型列表，且主模型成功为子 Agent 定义了 kimi/k3.1-pro
        self.assertIn("kimi/k3.1-pro", main_model.calls[0]["messages"][0]["content"])
        self.assertEqual(requested_models, [("kimi/k3.1-pro", "high")])
        # 同步调用时，子 Agent 最终输出作为工具返回值进入主 Agent 下一轮上下文
        tool_messages = [
            message
            for message in main_model.calls[1]["messages"]
            if message.get("role") == "tool"
        ]
        self.assertEqual(len(tool_messages), 1)
        tool_payload = json.loads(tool_messages[0]["content"])
        self.assertTrue(tool_payload["ok"])
        self.assertEqual(
            tool_payload["data"]["result"],
            "已读取 `notes.txt` 并写入 `out/summary.txt`。",
        )

        # 子 Agent 拥有与主 Agent 一致的 6 个基础工具，不含 run_subagent 防止递归
        sub_tool_names = [t["function"]["name"] for t in sub_kimi.calls[0]["tools"]]
        self.assertEqual(
            sub_tool_names,
            [
                "read_file",
                "write_file",
                "list_files",
                "run_command",
                "command_status",
                "stop_command",
            ],
        )
        # 子 Agent 工具真正生效且保留了多轮 reasoning_content
        self.assertEqual(
            (self.workspace / "out" / "summary.txt").read_text(encoding="utf-8"),
            "checked: hello subagent workspace",
        )
        assistant_with_tool = [
            m for m in sub_kimi.calls[1]["messages"] if m.get("role") == "assistant"
        ][0]
        self.assertEqual(assistant_with_tool.get("reasoning_content"), long_reasoning)

        # 关键约束：即使子 Agent 思考超过 1000 字，也绝不调用摘要模型或标题模型！
        self.assertEqual(sub_kimi.summarize_calls, 0)
        self.assertEqual(sub_kimi.title_calls, 0)

        # SSE 事件推送了子 Agent 启动、更新与完成
        event_types = [e.type for e in task.events]
        self.assertIn("subagent.started", event_types)
        self.assertIn("subagent.updated", event_types)
        self.assertIn("subagent.finished", event_types)

        # 进展记录持久化且标记为只读、不使用摘要模型，保留完整思考原文
        items = self.subagent_manager.list_for_session(self.task_manager.session)
        self.assertEqual(len(items), 1)
        sub_id = items[0]["subagent_id"]
        detail = self.subagent_manager.get_detail(sub_id, session=self.task_manager.session)
        assert detail is not None
        self.assertFalse(detail["user_modifiable"])
        self.assertFalse(detail["uses_summary_model"])
        self.assertEqual(detail["model"], "kimi/k3.1-pro")
        self.assertEqual(detail["tool_count"], 2)
        thinking_entries = [e for e in detail["transcript"] if e.get("kind") == "thinking"]
        self.assertGreaterEqual(len(thinking_entries), 1)
        self.assertEqual(thinking_entries[0]["content"], long_reasoning)

        # 重新从磁盘加载会话可完整回看子 Agent 进展
        reloaded_manager = TaskManager(store=SessionStore(self.sessions_dir))
        loaded_session = reloaded_manager.select_session(self.task_manager.session.id)
        self.assertEqual(len(loaded_session.subagents), 1)
        self.assertEqual(loaded_session.subagents[0]["subagent_id"], sub_id)

    async def test_parallel_subagents_and_background_status(self) -> None:
        sub_a = ScriptedSubAgentModel(
            "kimi/k3.1-pro",
            [ModelReply(content="子 Agent A 结论")],
            delay=0.05,
        )
        sub_b = ScriptedSubAgentModel(
            "auto/step-5",
            [ModelReply(content="子 Agent B 结论")],
            delay=0.05,
        )
        sub_bg = ScriptedSubAgentModel(
            "kimi/k3.1-pro",
            [ModelReply(content="后台子 Agent 完成")],
            delay=0.05,
        )
        main_model = ScriptedSubAgentModel(
            "deepseek/deepseek-flash",
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="par_1",
                            name="run_subagent",
                            arguments=json.dumps({"name": "并行A", "model": "kimi/k3.1-pro", "task": "任务A"}),
                        ),
                        ToolCallRequest(
                            id="par_2",
                            name="run_subagent",
                            arguments=json.dumps({"name": "并行B", "model": "auto/step-5", "task": "任务B"}),
                        ),
                    ]
                ),
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="bg_1",
                            name="run_subagent",
                            arguments=json.dumps(
                                {
                                    "name": "后台C",
                                    "model": "kimi/k3.1-pro",
                                    "task": "后台任务C",
                                    "background": True,
                                }
                            ),
                        )
                    ]
                ),
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="status_1",
                            name="subagent_status",
                            arguments=json.dumps({}),
                        )
                    ]
                ),
                ModelReply(content="并行与后台子 Agent 均已协调完毕。"),
            ],
        )

        clients = [sub_a, sub_b, sub_bg]

        def factory(model: str | None, effort: str | None):
            client = clients.pop(0)
            return client, {
                "model": model or "deepseek/deepseek-flash",
                "model_display": model or "deepseek/deepseek-flash",
                "model_source": "magpie",
                "reasoning_effort": effort,
            }

        task = self.task_manager.create_task("并行派发测试", str(self.workspace))
        runner = AgentRunner(
            task=task,
            session=self.task_manager.session,
            model=main_model,
            registry=self.registry,
            subagent_manager=self.subagent_manager,
            subagent_model_factory=factory,
        )
        await runner.run()
        await self.subagent_manager.stop_all()

        self.assertEqual(task.state, TaskState.COMPLETED)
        items = self.subagent_manager.list_for_session(self.task_manager.session)
        self.assertEqual(len(items), 3)
        names = {item["name"] for item in items}
        self.assertEqual(names, {"并行A", "并行B", "后台C"})

    async def test_stopping_main_task_stops_running_subagent(self) -> None:
        slow_sub = ScriptedSubAgentModel(
            "kimi/k3.1-pro",
            [ModelReply(content="永远不该到达")],
            delay=5.0,
        )
        main_model = ScriptedSubAgentModel(
            "deepseek/deepseek-flash",
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="stop_sub_1",
                            name="run_subagent",
                            arguments=json.dumps({"name": "长耗时子Agent", "model": "kimi/k3.1-pro", "task": "耗时任务"}),
                        )
                    ]
                )
            ],
        )

        def factory(model: str | None, effort: str | None):
            return slow_sub, {
                "model": model or "kimi/k3.1-pro",
                "model_display": "Kimi K3.1 Pro",
                "model_source": "magpie",
                "reasoning_effort": effort,
            }

        task = self.task_manager.create_task("停止联动测试", str(self.workspace))
        runner = AgentRunner(
            task=task,
            session=self.task_manager.session,
            model=main_model,
            registry=self.registry,
            subagent_manager=self.subagent_manager,
            subagent_model_factory=factory,
        )
        run_task = asyncio.create_task(runner.run())
        await asyncio.sleep(0.08)
        await self.task_manager.stop_task(task.id)
        await self.subagent_manager.stop_for_task(task.id)
        await run_task

        self.assertEqual(task.state, TaskState.STOPPED)
        items = self.subagent_manager.list_for_session(self.task_manager.session)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["status"], "stopped")

    async def test_background_finished_callback_reports_failure_and_skips_stopped(self) -> None:
        events: list[tuple[str, str | None, str]] = []

        async def handler(record, parent_task, session) -> None:
            events.append((record.status, record.error, record.result))

        self.subagent_manager.background_finished_handler = handler
        task = self.task_manager.create_task("后台回调边界测试", str(self.workspace))

        class FailingModel(ScriptedSubAgentModel):
            async def stream(self, *args, **kwargs):
                raise ModelError("模拟子 Agent 失败")

        failing_model = FailingModel("kimi/k3.1-pro", [])

        def failing_factory(model, effort):
            return failing_model, {
                "model": model or "kimi/k3.1-pro",
                "model_display": "Kimi K3.1 Pro",
                "model_source": "magpie",
                "reasoning_effort": effort,
            }

        failed = self.subagent_manager.spawn(
            parent_task=task,
            session=self.task_manager.session,
            tool_call_id="bg_fail_1",
            name="失败子 Agent",
            prompt="触发失败",
            workspace=str(self.workspace),
            model_factory=failing_factory,
            background=True,
        )
        await self.subagent_manager.wait(failed.subagent_id, wait_seconds=None)
        self.assertEqual(events, [("failed", "模拟子 Agent 失败", "")])

        slow_model = ScriptedSubAgentModel(
            "kimi/k3.1-pro", [ModelReply(content="不会到达")], delay=5.0
        )

        def slow_factory(model, effort):
            return slow_model, {
                "model": model or "kimi/k3.1-pro",
                "model_display": "Kimi K3.1 Pro",
                "model_source": "magpie",
                "reasoning_effort": effort,
            }

        stopped = self.subagent_manager.spawn(
            parent_task=task,
            session=self.task_manager.session,
            tool_call_id="bg_stop_1",
            name="停止子 Agent",
            prompt="等待停止",
            workspace=str(self.workspace),
            model_factory=slow_factory,
            background=True,
        )
        await asyncio.sleep(0.02)
        await self.subagent_manager.stop_subagent(stopped.subagent_id)
        await self.subagent_manager.wait(stopped.subagent_id, wait_seconds=None)
        self.assertEqual(len(events), 1)
        self.assertEqual(stopped.status, "stopped")


class SubAgentApiReadOnlyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp_dir.name) / "ws"
        self.workspace.mkdir(parents=True)
        (self.workspace / "readme.txt").write_text("api subagent test", encoding="utf-8")
        self.settings = Settings(
            api_key="test-key",
            base_url="http://127.0.0.1:9999/v1",
            model="deepseek-flash",
            magpie_enabled=False,
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_subagent_endpoints_are_strictly_readonly_and_expose_progress(self) -> None:
        sub_model = ScriptedSubAgentModel(
            "kimi/k3.1-pro",
            [
                ModelReply(
                    reasoning_content="子 Agent 正在读取 readme.txt" * 20,
                    tool_calls=[
                        ToolCallRequest(
                            id="api_sub_tool_1",
                            name="read_file",
                            arguments=json.dumps({"path": "readme.txt"}),
                        )
                    ],
                ),
                ModelReply(content="读取成功：api subagent test"),
            ],
        )

        class MainWithFactory(ScriptedSubAgentModel):
            def build_subagent_client(self, model: str | None, effort: str | None):
                return sub_model, {
                    "model": model or "kimi/k3.1-pro",
                    "model_display": "Kimi K3.1 Pro",
                    "model_source": "magpie",
                    "reasoning_effort": effort or "high",
                }

        main_model = MainWithFactory(
            "deepseek-flash",
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="api_main_sub_1",
                            name="run_subagent",
                            arguments=json.dumps(
                                {
                                    "name": "文件阅读者",
                                    "model": "kimi/k3.1-pro",
                                    "reasoning_effort": "high",
                                    "task": "读取 readme.txt",
                                },
                                ensure_ascii=False,
                            ),
                        )
                    ]
                ),
                ModelReply(content="主 Agent 已收到子 Agent 的读取结果。"),
            ],
        )

        app = create_app(
            settings=self.settings,
            model=main_model,
            default_workspace=self.workspace,
            sessions_dir=Path(self.temp_dir.name) / "sessions",
            config_file=Path(self.temp_dir.name) / "config.json",
            attachments_dir=Path(self.temp_dir.name) / "attachments",
            jobs_dir=Path(self.temp_dir.name) / "jobs",
        )

        with TestClient(app) as client:
            resp = client.post(
                "/api/tasks",
                json={"prompt": "请调用子 Agent 读文件", "workspace": str(self.workspace)},
            )
            self.assertEqual(resp.status_code, 202)
            deadline = time.time() + 5.0
            while time.time() < deadline:
                st = client.get("/api/state").json()
                if st["task"] and st["task"]["status"] in ("completed", "failed", "stopped"):
                    break
                time.sleep(0.02)

            state = client.get("/api/state").json()
            self.assertEqual(state["task"]["status"], "completed")
            self.assertEqual(len(state["subagents"]), 1)
            sub_summary = state["subagents"][0]
            sub_id = sub_summary["subagent_id"]
            self.assertEqual(sub_summary["model"], "kimi/k3.1-pro")
            self.assertFalse(sub_summary["user_modifiable"])
            self.assertFalse(sub_summary["uses_summary_model"])
            self.assertEqual(sub_model.summarize_calls, 0)

            listing = client.get("/api/subagents")
            self.assertEqual(listing.status_code, 200)
            self.assertEqual(len(listing.json()["subagents"]), 1)

            detail_resp = client.get(f"/api/subagents/{sub_id}")
            self.assertEqual(detail_resp.status_code, 200)
            detail = detail_resp.json()["subagent"]
            self.assertEqual(detail["result"], "读取成功：api subagent test")
            self.assertTrue(any(e.get("kind") == "tool" and e.get("name") == "read_file" for e in detail["transcript"]))

            # 严禁任何用户修改/新建/删除子 Agent 的写接口
            self.assertEqual(client.post("/api/subagents", json={"task": "x"}).status_code, 405)
            self.assertEqual(client.patch(f"/api/subagents/{sub_id}", json={"model": "x"}).status_code, 405)
            self.assertEqual(client.put(f"/api/subagents/{sub_id}", json={"model": "x"}).status_code, 405)
            self.assertEqual(client.delete(f"/api/subagents/{sub_id}").status_code, 405)
            self.assertEqual(client.post(f"/api/subagents/{sub_id}/stop").status_code, 404)
            self.assertEqual(client.get("/api/subagents/sub_not_exists").status_code, 404)

    def test_subagent_five_minute_ttl_eviction_and_detail_retention(self) -> None:
        now = datetime.now(timezone.utc)
        old_ts = (now - timedelta(seconds=360)).isoformat(timespec="milliseconds")
        fresh_ts = (now - timedelta(seconds=120)).isoformat(timespec="milliseconds")

        store = SessionStore(Path(self.temp_dir.name) / "ttl_sessions")
        manager = TaskManager(store=store)
        session = manager.session
        session.workspace = str(self.workspace)
        session.subagents = [
            {
                "subagent_id": "sub_expired_1",
                "parent_task_id": "t1",
                "session_id": session.id,
                "tool_call_id": "call_exp",
                "name": "已超时子Agent",
                "prompt": "old task",
                "workspace": str(self.workspace),
                "model": "kimi/k3.1-pro",
                "model_display": "Kimi K3.1 Pro",
                "status": "completed",
                "created_at": old_ts,
                "finished_at": old_ts,
                "result": "old result",
                "transcript": [],
            },
            {
                "subagent_id": "sub_fresh_1",
                "parent_task_id": "t1",
                "session_id": session.id,
                "tool_call_id": "call_fresh",
                "name": "近期子Agent",
                "prompt": "fresh task",
                "workspace": str(self.workspace),
                "model": "kimi/k3.1-pro",
                "model_display": "Kimi K3.1 Pro",
                "status": "completed",
                "created_at": fresh_ts,
                "finished_at": fresh_ts,
                "result": "fresh result",
                "transcript": [],
            },
            {
                "subagent_id": "sub_running_1",
                "parent_task_id": "t1",
                "session_id": session.id,
                "tool_call_id": "call_run",
                "name": "运行中子Agent",
                "prompt": "running task",
                "workspace": str(self.workspace),
                "model": "kimi/k3.1-pro",
                "model_display": "Kimi K3.1 Pro",
                "status": "running",
                "created_at": old_ts,
                "transcript": [],
            },
        ]
        sub_mgr = SubAgentManager()
        filtered = sub_mgr.list_for_session(session, now_ts=now.timestamp())
        self.assertEqual(
            [item["subagent_id"] for item in filtered],
            ["sub_fresh_1", "sub_running_1"],
        )
        # 显式关闭 TTL 时仍可查到全部记录，且 get_detail 仍保留已超时任务的详情回看
        unfiltered = sub_mgr.list_for_session(
            session, max_finished_age_seconds=None, now_ts=now.timestamp()
        )
        self.assertEqual(len(unfiltered), 3)
        detail = sub_mgr.get_detail("sub_expired_1", session=session)
        self.assertIsNotNone(detail)
        self.assertEqual(detail["result"], "old result")

        # 验证通过 API /api/subagents 自动踢掉超 5 分钟任务而 /api/subagents/{id} 仍可查看详情
        app = create_app(
            settings=self.settings,
            model=ScriptedSubAgentModel("deepseek-flash", [ModelReply(content="ok")]),
            manager=manager,
            default_workspace=self.workspace,
        )
        with TestClient(app) as client:
            api_list = client.get("/api/subagents").json()["subagents"]
            ids = [item["subagent_id"] for item in api_list]
            self.assertNotIn("sub_expired_1", ids)
            self.assertIn("sub_fresh_1", ids)
            self.assertEqual(client.get("/api/subagents/sub_expired_1").status_code, 200)

    def test_background_subagent_wakes_completed_main_task_with_result(self) -> None:
        sub_model = ScriptedSubAgentModel(
            "kimi/k3.1-pro",
            [ModelReply(content="后台子 Agent 最终结论：42")],
            delay=0.15,
        )

        class MainWithFactory(ScriptedSubAgentModel):
            def build_subagent_client(self, model: str | None, effort: str | None):
                return sub_model, {
                    "model": model or "kimi/k3.1-pro",
                    "model_display": "Kimi K3.1 Pro",
                    "model_source": "magpie",
                    "reasoning_effort": effort or "high",
                }

        main_model = MainWithFactory(
            "deepseek-flash",
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="bg_main_call_1",
                            name="run_subagent",
                            arguments=json.dumps(
                                {
                                    "name": "后台计算员",
                                    "model": "kimi/k3.1-pro",
                                    "task": "后台计算",
                                    "background": True,
                                },
                                ensure_ascii=False,
                            ),
                        )
                    ]
                ),
                ModelReply(content="已派发后台子 Agent，稍后自动汇报。"),
                ModelReply(content="后台子 Agent 已完成，我继续汇总结果。"),
            ],
        )
        app = create_app(
            settings=self.settings,
            model=main_model,
            default_workspace=self.workspace,
            sessions_dir=Path(self.temp_dir.name) / "wake_sessions",
            config_file=Path(self.temp_dir.name) / "wake_config.json",
            attachments_dir=Path(self.temp_dir.name) / "wake_attachments",
            jobs_dir=Path(self.temp_dir.name) / "wake_jobs",
        )

        with TestClient(app) as client:
            resp = client.post(
                "/api/tasks",
                json={"prompt": "请派发后台子 Agent", "workspace": str(self.workspace)},
            )
            self.assertEqual(resp.status_code, 202)
            first_task_id = resp.json()["task_id"]
            deadline = time.time() + 5.0
            wake_state = None
            while time.time() < deadline:
                state = client.get("/api/state").json()
                task = state.get("task")
                if (
                    task
                    and task["task_id"] != first_task_id
                    and task["status"] in ("completed", "failed", "stopped")
                ):
                    wake_state = state
                    break
                time.sleep(0.02)

            self.assertIsNotNone(wake_state, "后台子 Agent 完成后应创建并完成主 Agent 内部续跑任务")
            assert wake_state is not None
            self.assertTrue(wake_state["task"]["internal"])
            self.assertEqual(wake_state["task"]["status"], "completed")
            matching_calls = [
                call
                for call in main_model.calls
                if any(
                    "后台子 Agent 完成通知" in str(message.get("content") or "")
                    for message in call["messages"]
                )
            ]
            self.assertTrue(matching_calls)
            self.assertTrue(
                any(
                    "后台子 Agent 最终结论：42" in str(message.get("content") or "")
                    for message in matching_calls[-1]["messages"]
                )
            )
            transcript = wake_state["session"]["transcript"]
            self.assertEqual(
                sum(1 for item in transcript if item.get("kind") == "user"), 1
            )
            self.assertTrue(
                any(
                    item.get("kind") == "assistant"
                    and item.get("content") == "后台子 Agent 已完成，我继续汇总结果。"
                    for item in transcript
                )
            )
            sub_summary = wake_state["subagents"][0]
            detail = client.get(f"/api/subagents/{sub_summary['subagent_id']}").json()
            self.assertEqual(detail["subagent"]["result"], "后台子 Agent 最终结论：42")

    def test_background_subagent_result_merges_into_running_main_task(self) -> None:
        sub_model = ScriptedSubAgentModel(
            "kimi/k3.1-pro",
            [ModelReply(content="运行中合并结论：7")],
            delay=0.02,
        )

        class MainWithFactory(ScriptedSubAgentModel):
            def build_subagent_client(self, model: str | None, effort: str | None):
                return sub_model, {
                    "model": model or "kimi/k3.1-pro",
                    "model_display": "Kimi K3.1 Pro",
                    "model_source": "magpie",
                    "reasoning_effort": effort or "high",
                }

        main_model = MainWithFactory(
            "deepseek-flash",
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="bg_main_call_2",
                            name="run_subagent",
                            arguments=json.dumps(
                                {
                                    "name": "运行中后台员",
                                    "model": "kimi/k3.1-pro",
                                    "task": "后台计算",
                                    "background": True,
                                },
                                ensure_ascii=False,
                            ),
                        )
                    ]
                ),
                ModelReply(content="先给出阶段性回复。"),
                ModelReply(content="后台子 Agent 完成，继续汇总。"),
            ],
            delay=0.15,
        )
        app = create_app(
            settings=self.settings,
            model=main_model,
            default_workspace=self.workspace,
            sessions_dir=Path(self.temp_dir.name) / "running_sessions",
            config_file=Path(self.temp_dir.name) / "running_config.json",
            attachments_dir=Path(self.temp_dir.name) / "running_attachments",
            jobs_dir=Path(self.temp_dir.name) / "running_jobs",
        )

        with TestClient(app) as client:
            resp = client.post(
                "/api/tasks",
                json={"prompt": "请派发后台子 Agent", "workspace": str(self.workspace)},
            )
            self.assertEqual(resp.status_code, 202)
            first_task_id = resp.json()["task_id"]
            deadline = time.time() + 5.0
            state = {}
            while time.time() < deadline:
                state = client.get("/api/state").json()
                task = state.get("task")
                if task and task["status"] in ("completed", "failed", "stopped"):
                    break
                time.sleep(0.02)

            self.assertEqual(state["task"]["task_id"], first_task_id)
            self.assertFalse(state["task"]["internal"])
            self.assertEqual(state["task"]["status"], "completed")
            self.assertGreaterEqual(len(main_model.calls), 3)
            third_call = json.dumps(
                main_model.calls[2]["messages"], ensure_ascii=False
            )
            self.assertIn("后台子 Agent 完成通知", third_call)
            self.assertIn("运行中合并结论：7", third_call)
            transcript = state["session"]["transcript"]
            self.assertEqual(
                sum(1 for item in transcript if item.get("kind") == "user"), 1
            )


if __name__ == "__main__":
    unittest.main()

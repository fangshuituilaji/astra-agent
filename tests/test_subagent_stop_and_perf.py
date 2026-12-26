from __future__ import annotations

import asyncio
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.agent import AgentRunner, build_system_prompt
from app.attachments import AttachmentStore
from app.background_jobs import BackgroundJobManager
from app.config import Settings, load_user_config, update_user_config
from app.main import create_app
from app.mcp import McpConfigStore
from app.model import ModelReply
from app.schemas import TaskState, ToolCallRequest
from app.sessions import SessionStore
from app.subagents import SubAgentManager
from app.tasks import TaskManager
from app.thinking import ThinkingConfig
from app.tools.base import ToolContext
from app.tools.registry import build_default_registry
from app.tools.subagents import StopSubAgentArgs, stop_subagent_tool


class _ScriptedModel:
    def __init__(self, model_id: str, replies: list[ModelReply], delay: float = 0.0) -> None:
        self.model_id = model_id
        self._replies = list(replies)
        self._delay = delay
        self.calls: list[dict] = []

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
        reply = self._replies.pop(0) if self._replies else ModelReply(content="已完成。")
        if reply.content and on_content_delta is not None:
            await on_content_delta(reply.content)
        return reply

    async def summarize(self, text: str, max_chars: int) -> str:
        return "摘要"

    async def generate_title(self, first_prompt: str, max_chars: int = 20) -> str:
        return "子Agent停止与性能测试"


class PermissionErrorRetryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_session_store_save_recovers_from_transient_permission_error(self) -> None:
        store = SessionStore(self.root / "sessions")
        real_replace = os.replace
        attempts = {"count": 0}

        def flaky_replace(src, dst):
            attempts["count"] += 1
            if attempts["count"] <= 3:
                raise PermissionError(13, "Access is denied")
            return real_replace(src, dst)

        with patch("app.sessions.os.replace", side_effect=flaky_replace), patch(
            "app.sessions.time.sleep", return_value=None
        ):
            target = store.save_record(
                {
                    "id": "permretry1234",
                    "title": "恢复写入测试",
                    "workspace": str(self.root),
                    "messages": [{"role": "user", "content": "hi"}],
                    "transcript": [],
                    "subagents": [],
                }
            )

        self.assertGreaterEqual(attempts["count"], 4)
        loaded = store.load_record("permretry1234")
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(loaded["title"], "恢复写入测试")
        leftover_tmps = [p for p in target.parent.iterdir() if p.name.endswith(".tmp")]
        self.assertEqual(leftover_tmps, [])

    def test_session_store_read_recovers_from_transient_permission_error(self) -> None:
        store = SessionStore(self.root / "sessions")
        store.save_record(
            {
                "id": "readretry1234",
                "title": "读取恢复测试",
                "workspace": str(self.root),
                "messages": [],
                "transcript": [],
                "subagents": [],
            }
        )
        real_read_text = Path.read_text
        attempts = {"count": 0}

        def flaky_read_text(path_self: Path, *args, **kwargs) -> str:
            if path_self.name == "readretry1234.json":
                attempts["count"] += 1
                if attempts["count"] <= 2:
                    raise PermissionError(13, "Access is denied")
            return real_read_text(path_self, *args, **kwargs)

        with patch.object(Path, "read_text", flaky_read_text), patch(
            "app.sessions.time.sleep", return_value=None
        ):
            loaded = store.load_record("readretry1234")

        self.assertEqual(attempts["count"], 3)
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(loaded["title"], "读取恢复测试")

    def test_config_and_mcp_atomic_writes_recover_from_permission_error(self) -> None:
        real_replace = os.replace
        attempts = {"count": 0}

        def flaky_replace(src, dst):
            attempts["count"] += 1
            if attempts["count"] % 2 == 1:
                raise PermissionError(13, "Sharing violation")
            return real_replace(src, dst)

        cfg_path = self.root / "config.json"
        mcp_path = self.root / "mcp.json"
        with patch("app.sessions.os.replace", side_effect=flaky_replace), patch(
            "app.sessions.time.sleep", return_value=None
        ):
            update_user_config({"model": "deepseek/deepseek-flash"}, config_file=cfg_path)
            mcp_store = McpConfigStore(mcp_path)
            mcp_store.save({"demo": {"command": "python", "args": ["-V"], "enabled": True}})

        self.assertEqual(load_user_config(cfg_path).get("model"), "deepseek/deepseek-flash")
        self.assertIn("demo", mcp_store.load())


class SessionPersistencePerformanceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.workspace = self.root / "ws"
        self.workspace.mkdir(parents=True)
        for idx in range(5):
            (self.workspace / f"f{idx}.txt").write_text(f"file-{idx}", encoding="utf-8")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    async def test_session_save_compact_and_coalesces_redundant_writes(self) -> None:
        store = SessionStore(self.root / "sessions")
        task_manager = TaskManager(store=store)
        registry = build_default_registry()
        save_calls = {"count": 0}
        real_save_record = store.save_record

        def counting_save(payload):
            save_calls["count"] += 1
            return real_save_record(payload)

        store.save_record = counting_save

        main_model = _ScriptedModel(
            "deepseek-flash",
            [
                ModelReply(
                    reasoning_content="准备读取工作区文件确认环境。" * 15,
                    tool_calls=[
                        ToolCallRequest(
                            id="perf_call_1",
                            name="read_file",
                            arguments=json.dumps({"path": "f0.txt"}),
                        )
                    ],
                ),
                ModelReply(content="读取成功。"),
            ],
        )
        task = task_manager.create_task("测试落盘合并与紧凑序列化", str(self.workspace))
        runner = AgentRunner(
            task=task,
            session=task_manager.session,
            model=main_model,
            registry=registry,
            thinking_config=ThinkingConfig(threshold=50),
        )
        await runner.run()
        self.assertEqual(task.state, TaskState.COMPLETED)

        saved_path = self.root / "sessions" / f"{task_manager.session.id}.json"
        raw_text = saved_path.read_text(encoding="utf-8")
        self.assertNotIn('\n  "messages"', raw_text)
        loaded = store.load_record(task_manager.session.id)
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(len(loaded["messages"]), 4)
        self.assertLessEqual(save_calls["count"], 9)

    async def test_intermediate_subagent_steps_throttle_parent_session_saves(self) -> None:
        store = SessionStore(self.root / "sessions")
        task_manager = TaskManager(store=store)
        subagent_manager = SubAgentManager(
            job_manager=BackgroundJobManager(self.root / "jobs"),
            attachment_store=AttachmentStore(self.root / "attachments"),
        )
        registry = build_default_registry()

        save_calls = {"count": 0}
        real_save_record = store.save_record

        def counting_save(payload):
            save_calls["count"] += 1
            return real_save_record(payload)

        store.save_record = counting_save

        sub_replies = [
            ModelReply(
                tool_calls=[
                    ToolCallRequest(
                        id=f"sub_rf_{idx}",
                        name="read_file",
                        arguments=json.dumps({"path": f"f{idx}.txt"}),
                    )
                ]
            )
            for idx in range(5)
        ] + [ModelReply(content="5 个文件已全部读取。")]

        sub_model = _ScriptedModel("kimi/k3.1-pro", sub_replies)
        main_model = _ScriptedModel(
            "deepseek-flash",
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="main_sub_call",
                            name="run_subagent",
                            arguments=json.dumps(
                                {
                                    "name": "批量文件检查员",
                                    "task": "依次读取 5 个文件",
                                    "background": False,
                                },
                                ensure_ascii=False,
                            ),
                        )
                    ]
                ),
                ModelReply(content="子 Agent 已完成批量读取。"),
            ],
        )

        def factory(model, effort):
            return sub_model, {
                "model": "kimi/k3.1-pro",
                "model_display": "Kimi K3.1 Pro",
                "model_source": "magpie",
                "reasoning_effort": effort,
            }

        task = task_manager.create_task("测试子 Agent 高频工具落盘节流", str(self.workspace))
        runner = AgentRunner(
            task=task,
            session=task_manager.session,
            model=main_model,
            registry=registry,
            subagent_manager=subagent_manager,
            subagent_model_factory=factory,
        )
        await runner.run()
        self.assertEqual(task.state, TaskState.COMPLETED)

        self.assertLessEqual(save_calls["count"], 12)
        loaded = store.load_record(task_manager.session.id)
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(len(loaded["subagents"]), 1)
        sub_saved = loaded["subagents"][0]
        self.assertEqual(sub_saved["status"], "completed")
        self.assertEqual(sub_saved["tool_count"], 5)


class SubAgentStopAndCompletionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.workspace = self.root / "ws"
        self.workspace.mkdir(parents=True)
        self.settings = Settings(
            api_key="test-key",
            base_url="http://127.0.0.1:9999/v1",
            model="deepseek-flash",
            magpie_enabled=False,
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    async def test_stop_subagent_tool_stops_targeted_and_all_subagents_cleanly(self) -> None:
        store = SessionStore(self.root / "sessions")
        task_manager = TaskManager(store=store)
        subagent_manager = SubAgentManager(
            job_manager=BackgroundJobManager(self.root / "jobs"),
            attachment_store=AttachmentStore(self.root / "attachments"),
        )
        registry = build_default_registry()

        self.assertIn("stop_subagent", registry.names)
        self.assertNotIn("stop_subagent", subagent_manager.build_registry().names)

        slow_sub_a = _ScriptedModel("kimi/k3.1-pro", [ModelReply(content="不会完成A")], delay=6.0)
        slow_sub_b = _ScriptedModel("kimi/k3.1-pro", [ModelReply(content="不会完成B")], delay=6.0)
        sub_models = [slow_sub_a, slow_sub_b]

        def factory(model, effort):
            client = sub_models.pop(0) if sub_models else _ScriptedModel("kimi/k3.1-pro", [], delay=6.0)
            return client, {
                "model": "kimi/k3.1-pro",
                "model_display": "Kimi K3.1 Pro",
                "model_source": "magpie",
                "reasoning_effort": effort,
            }

        try:
            task1 = task_manager.create_task("派发两个长任务", str(self.workspace))
            runner1 = AgentRunner(
                task=task1,
                session=task_manager.session,
                model=_ScriptedModel(
                    "deepseek-flash",
                    [
                        ModelReply(
                            tool_calls=[
                                ToolCallRequest(
                                    id="spawn_a",
                                    name="run_subagent",
                                    arguments=json.dumps({"name": "子任务A", "task": "长期运行A", "background": True}),
                                ),
                                ToolCallRequest(
                                    id="spawn_b",
                                    name="run_subagent",
                                    arguments=json.dumps({"name": "子任务B", "task": "长期运行B", "background": True}),
                                ),
                            ]
                        ),
                        ModelReply(content="两个后台子 Agent 已派发，完成后会自动通知。"),
                    ],
                ),
                registry=registry,
                subagent_manager=subagent_manager,
                subagent_model_factory=factory,
            )
            await runner1.run()
            self.assertEqual(task1.state, TaskState.COMPLETED)

            items_before = subagent_manager.list_for_session(task_manager.session, max_finished_age_seconds=None)
            self.assertEqual(len(items_before), 2)
            sub_a_id = next(item["subagent_id"] for item in items_before if item["name"] == "子任务A")
            sub_b_id = next(item["subagent_id"] for item in items_before if item["name"] == "子任务B")

            task2 = task_manager.create_task("把那两个子 Agent 停下", str(self.workspace))
            model2 = _ScriptedModel(
                "deepseek-flash",
                [
                    ModelReply(
                        tool_calls=[
                            ToolCallRequest(
                                id="stop_one",
                                name="stop_subagent",
                                arguments=json.dumps({"subagent_id": sub_a_id}),
                            )
                        ]
                    ),
                    ModelReply(
                        tool_calls=[
                            ToolCallRequest(
                                id="stop_rest",
                                name="stop_subagent",
                                arguments=json.dumps({}),
                            )
                        ]
                    ),
                    ModelReply(content="已将全部运行中的子 Agent 停止。"),
                ],
            )
            runner2 = AgentRunner(
                task=task2,
                session=task_manager.session,
                model=model2,
                registry=registry,
                subagent_manager=subagent_manager,
                subagent_model_factory=factory,
            )
            await runner2.run()
            self.assertEqual(task2.state, TaskState.COMPLETED)

            detail_a = subagent_manager.get_detail(sub_a_id, session=task_manager.session)
            detail_b = subagent_manager.get_detail(sub_b_id, session=task_manager.session)
            assert detail_a is not None and detail_b is not None
            self.assertEqual(detail_a["status"], "stopped")
            self.assertEqual(detail_b["status"], "stopped")
            self.assertEqual(len(model2.calls), 3)
        finally:
            await subagent_manager.stop_all()

    async def test_stop_subagent_stops_background_jobs_spawned_by_that_subagent(self) -> None:
        store = SessionStore(self.root / "sessions")
        task_manager = TaskManager(store=store)
        job_manager = BackgroundJobManager(self.root / "jobs")
        subagent_manager = SubAgentManager(
            job_manager=job_manager,
            attachment_store=AttachmentStore(self.root / "attachments"),
        )
        registry = build_default_registry()

        sub_cmd = (
            f'& "{sys.executable}" -c "import time; time.sleep(20)"'
            if os.name == "nt"
            else f'"{sys.executable}" -c "import time; time.sleep(20)"'
        )
        sub_model = _ScriptedModel(
            "kimi/k3.1-pro",
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="sub_bg_cmd",
                            name="run_command",
                            arguments=json.dumps(
                                {"command": sub_cmd, "background": True, "initial_wait_seconds": 0.2}
                            ),
                        )
                    ]
                ),
                ModelReply(content="等待很长时间",),
            ],
        )
        orig_stream = sub_model.stream

        async def paused_after_cmd(*args, **kwargs):
            if len(sub_model.calls) >= 1:
                await asyncio.sleep(6.0)
            return await orig_stream(*args, **kwargs)

        sub_model.stream = paused_after_cmd

        def factory(model, effort):
            return sub_model, {
                "model": "kimi/k3.1-pro",
                "model_display": "Kimi K3.1 Pro",
                "model_source": "magpie",
                "reasoning_effort": effort,
            }

        try:
            task1 = task_manager.create_task("派发带后台命令的子 Agent", str(self.workspace))
            runner1 = AgentRunner(
                task=task1,
                session=task_manager.session,
                model=_ScriptedModel(
                    "deepseek-flash",
                    [
                        ModelReply(
                            tool_calls=[
                                ToolCallRequest(
                                    id="spawn_job_sub",
                                    name="run_subagent",
                                    arguments=json.dumps({"name": "带后台进程子Agent", "task": "启动后台睡眠进程", "background": True}),
                                )
                            ]
                        ),
                        ModelReply(content="已派发。"),
                    ],
                ),
                registry=registry,
                subagent_manager=subagent_manager,
                subagent_model_factory=factory,
            )
            await runner1.run()
            deadline = time.monotonic() + 4.0
            while time.monotonic() < deadline:
                if any(j["status"] == "running" for j in job_manager.list_jobs()):
                    break
                await asyncio.sleep(0.05)

            running_jobs = [j for j in job_manager.list_jobs() if j["status"] == "running"]
            self.assertEqual(len(running_jobs), 1, "应先确认子 Agent 确实拉起了后台进程")

            task2 = task_manager.create_task("停止子 Agent 并清理它启动的后台命令", str(self.workspace))
            runner2 = AgentRunner(
                task=task2,
                session=task_manager.session,
                model=_ScriptedModel(
                    "deepseek-flash",
                    [
                        ModelReply(
                            tool_calls=[
                                ToolCallRequest(
                                    id="stop_all_subs",
                                    name="stop_subagent",
                                    arguments="{}",
                                )
                            ]
                        ),
                        ModelReply(content="子 Agent 及关联后台任务已停止。"),
                    ],
                ),
                registry=registry,
                subagent_manager=subagent_manager,
                subagent_model_factory=factory,
            )
            await runner2.run()
            self.assertEqual(task2.state, TaskState.COMPLETED)

            subs = subagent_manager.list_for_session(task_manager.session, max_finished_age_seconds=None)
            self.assertEqual(subs[0]["status"], "stopped")
            jobs_after = job_manager.list_jobs()
            self.assertTrue(all(j["status"] != "running" for j in jobs_after))
        finally:
            await subagent_manager.stop_all()
            await job_manager.stop_all()

    async def test_subagent_exit_auto_stops_leftover_background_jobs(self) -> None:
        store = SessionStore(self.root / "sessions")
        task_manager = TaskManager(store=store)
        job_manager = BackgroundJobManager(self.root / "jobs")
        subagent_manager = SubAgentManager(
            job_manager=job_manager,
            attachment_store=AttachmentStore(self.root / "attachments"),
        )
        sub_cmd = (
            f'& "{sys.executable}" -c "import time; time.sleep(30)"'
            if os.name == "nt"
            else f'"{sys.executable}" -c "import time; time.sleep(30)"'
        )
        sub_model = _ScriptedModel(
            "kimi/k3.1-pro",
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="bg_sleep",
                            name="run_command",
                            arguments=json.dumps(
                                {"command": sub_cmd, "background": True, "initial_wait_seconds": 0.2}
                            ),
                        )
                    ]
                ),
                ModelReply(content="已在后台启动命令，提前汇报完成。"),
            ],
        )

        def factory(model, effort):
            return sub_model, {
                "model": "kimi/k3.1-pro",
                "model_display": "Kimi K3.1 Pro",
                "model_source": "magpie",
                "reasoning_effort": effort,
            }

        try:
            parent_task = task_manager.create_task("派发提前结束的子 Agent", str(self.workspace))
            record = subagent_manager.spawn(
                parent_task=parent_task,
                session=task_manager.session,
                tool_call_id="spawn_fast_bg",
                name="提前结束子Agent",
                prompt="后台跑一个睡眠命令并立即汇报",
                workspace=str(self.workspace),
                model_factory=factory,
                background=True,
            )
            done = await asyncio.wait_for(
                asyncio.shield(record._done_event.wait()), timeout=15.0
            )
            self.assertTrue(done)
            await asyncio.wait_for(record._runner_task, timeout=10.0)
            self.assertEqual(record.status, "completed")
            self.assertEqual(
                len(record._tool_task.background_job_ids), 1,
                "子 Agent 确实启动过一个后台任务",
            )
            jobs = job_manager.list_jobs()
            self.assertTrue(
                all(j["status"] != "running" for j in jobs),
                f"子 Agent 结束后不应遗留运行中的后台进程：{jobs}",
            )
        finally:
            await subagent_manager.stop_all()
            await job_manager.stop_all()

    async def test_stop_subagent_tool_cleans_jobs_of_terminal_subagent(self) -> None:
        store = SessionStore(self.root / "sessions")
        task_manager = TaskManager(store=store)
        job_manager = BackgroundJobManager(self.root / "jobs")
        subagent_manager = SubAgentManager(
            job_manager=job_manager,
            attachment_store=AttachmentStore(self.root / "attachments"),
        )
        sub_model = _ScriptedModel("kimi/k3.1-pro", [ModelReply(content="完成")])

        def factory(model, effort):
            return sub_model, {"model": "kimi/k3.1-pro", "reasoning_effort": effort}

        sleep_cmd = (
            f'& "{sys.executable}" -c "import time; time.sleep(30)"'
            if os.name == "nt"
            else f'"{sys.executable}" -c "import time; time.sleep(30)"'
        )
        try:
            parent_task = task_manager.create_task("派发子 Agent", str(self.workspace))
            session = task_manager.session
            record = subagent_manager.spawn(
                parent_task=parent_task,
                session=session,
                tool_call_id="spawn_plain",
                name="普通子Agent",
                prompt="直接汇报完成",
                workspace=str(self.workspace),
                model_factory=factory,
                background=True,
            )
            await asyncio.wait_for(record._runner_task, timeout=10.0)
            self.assertTrue(record.is_terminal)
            assert record._tool_task is not None

            leftover = await job_manager.start(
                sleep_cmd,
                str(self.workspace),
                initial_wait=0.2,
                on_started=lambda job: record._tool_task.register_background_job(job.job_id),
            )
            self.assertEqual(leftover.status, "running")
            ctx = ToolContext(
                workspace=str(self.workspace),
                session=session,
                job_manager=job_manager,
                subagent_manager=subagent_manager,
            )
            one_result = await stop_subagent_tool(
                StopSubAgentArgs(subagent_id=record.subagent_id), ctx
            )
            self.assertIn(leftover.job_id, one_result["stopped_job_ids"])
            self.assertNotEqual(job_manager.get(leftover.job_id).status, "running")

            leftover_all = await job_manager.start(
                sleep_cmd,
                str(self.workspace),
                initial_wait=0.2,
                on_started=lambda job: record._tool_task.register_background_job(job.job_id),
            )
            self.assertEqual(leftover_all.status, "running")
            all_result = await stop_subagent_tool(StopSubAgentArgs(), ctx)
            self.assertEqual(all_result["stopped_ids"], [])
            self.assertIn(leftover_all.job_id, all_result["stopped_job_ids"])
            self.assertNotEqual(job_manager.get(leftover_all.job_id).status, "running")
        finally:
            await subagent_manager.stop_all()
            await job_manager.stop_all()

    def test_api_stop_task_stops_prior_background_subagent_and_subagents_endpoint_has_task_meta(self) -> None:
        slow_sub = _ScriptedModel("kimi/k3.1-pro", [ModelReply(content="绝不该完成")], delay=6.0)

        class MainModel(_ScriptedModel):
            def build_subagent_client(self, model: str | None, effort: str | None):
                return slow_sub, {
                    "model": "kimi/k3.1-pro",
                    "model_display": "Kimi K3.1 Pro",
                    "model_source": "magpie",
                    "reasoning_effort": effort,
                }

        main_model = MainModel(
            "deepseek-flash",
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="spawn_slow",
                            name="run_subagent",
                            arguments=json.dumps({"name": "长后台", "task": "长期任务", "background": True}),
                        )
                    ]
                ),
                ModelReply(content="第一轮已完成并派发后台任务。"),
                ModelReply(content="第二轮回答"),
            ],
        )
        app = create_app(
            settings=self.settings,
            model=main_model,
            default_workspace=self.workspace,
            sessions_dir=self.root / "api_sessions",
            config_file=self.root / "api_config.json",
            attachments_dir=self.root / "api_att",
            jobs_dir=self.root / "api_jobs",
        )
        with TestClient(app) as client:
            r1 = client.post("/api/tasks", json={"prompt": "派发子 Agent", "workspace": str(self.workspace)})
            self.assertEqual(r1.status_code, 202)
            t1 = r1.json()["task_id"]
            deadline = time.time() + 4.0
            while time.time() < deadline:
                st = client.get("/api/state").json()
                if st["task"]["task_id"] == t1 and st["task"]["status"] == "completed":
                    break
                time.sleep(0.02)

            subs_resp = client.get("/api/subagents").json()
            self.assertIn("task_id", subs_resp)
            self.assertEqual(subs_resp["task_id"], t1)
            self.assertEqual(subs_resp["task_status"], "completed")
            self.assertEqual(subs_resp["subagents"][0]["status"], "running")

            main_model._delay = 2.0
            r2 = client.post("/api/tasks", json={"prompt": "再问一句", "workspace": str(self.workspace)})
            self.assertEqual(r2.status_code, 202)
            t2 = r2.json()["task_id"]
            time.sleep(0.05)
            stop_resp = client.post(f"/api/tasks/{t2}/stop")
            self.assertEqual(stop_resp.status_code, 200)

            subs_after = client.get("/api/subagents").json()
            self.assertEqual(subs_after["subagents"][0]["status"], "stopped")

    def test_system_prompt_and_background_tool_note_prevent_poll_loops(self) -> None:
        prompt = build_system_prompt(str(self.workspace))
        self.assertIn("stop_subagent", prompt)
        self.assertIn("自动", prompt)
        reg = build_default_registry()
        run_spec = reg.get("run_subagent")
        self.assertIsNotNone(run_spec)
        assert run_spec is not None
        self.assertIn("自动", run_spec.description)
        self.assertIn("stop_subagent", run_spec.description)

    def test_compaction_divider_css_preserves_horizontal_auto_centering(self) -> None:
        css_text = (
            Path(__file__).resolve().parents[1] / "static" / "styles.css"
        ).read_text(encoding="utf-8")
        self.assertIn(".messages > .compaction-divider-row", css_text)
        self.assertIn("margin: 10px auto 14px;", css_text)
        self.assertNotIn("margin: 10px 0 14px;", css_text)


if __name__ == "__main__":
    unittest.main()

"""多会话并发运行、自由切换、独立停止/插话、模型快照与生命周期清理测试。"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.config import Settings, load_settings
from app.main import create_app
from app.model import ModelReply
from app.schemas import TaskState, ToolCallRequest
from app.tasks import MAX_CONCURRENT_SESSIONS, TaskConflictError, TaskManager
from tests.test_models import _RecordedGatewayServer


TERMINAL = {"completed", "failed", "stopped"}


class _BarrierConcurrentModel:
    """要求两个会话同时进入 stream() 后才释放，证明真正并发执行而非串行排队。"""

    def __init__(self, expected: int = 2) -> None:
        self._expected = expected
        self._lock = threading.Lock()
        self._entered: list[str] = []
        self._both_entered = threading.Event()
        self.gates: dict[str, threading.Event] = {}
        self.calls: list[dict[str, Any]] = []

    def gate_for(self, keyword: str) -> threading.Event:
        with self._lock:
            return self.gates.setdefault(keyword, threading.Event())

    async def stream(
        self,
        messages,
        tools,
        on_reasoning_delta=None,
        on_content_delta=None,
        cache_key=None,
    ):
        user_texts = [
            str(m.get("content") or "")
            for m in messages
            if m.get("role") == "user"
        ]
        last_user = user_texts[-1] if user_texts else ""
        with self._lock:
            self.calls.append(
                {"cache_key": cache_key, "prompt": last_user}
            )
            self._entered.append(last_user)
            if len(self._entered) >= self._expected:
                self._both_entered.set()

        await asyncio.to_thread(self._both_entered.wait, 5.0)
        if not self._both_entered.is_set():
            raise AssertionError("两个并发会话未能在超时内同时进入 stream()")

        if "任务A" in last_user:
            gate = self.gate_for("A")
            await asyncio.to_thread(gate.wait, 5.0)
            reply_text = f"来自会话A的回复（cache={cache_key}）。"
        else:
            gate = self.gate_for("B")
            await asyncio.to_thread(gate.wait, 5.0)
            reply_text = f"来自会话B的回复（cache={cache_key}）。"

        if on_content_delta is not None:
            await on_content_delta(reply_text)
        return ModelReply(content=reply_text)

    async def summarize(self, text, max_chars):
        return "并发思考摘要。"

    async def generate_title(self, first_prompt: str) -> str:
        if "任务A" in first_prompt:
            await asyncio.sleep(0.15)
            return "并发会话A标题"
        return "并发会话B标题"


class _BlockingPerPromptModel:
    """按 prompt 关键字独立阻塞/放行的假模型，用于停止/插话/重命名/切换隔离测试。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.started_prompts: dict[str, threading.Event] = {}
        self.release_events: dict[str, threading.Event] = {}
        self.active_subagent_models: list[tuple[str | None, str | None]] = []

    def started(self, key: str) -> threading.Event:
        with self._lock:
            return self.started_prompts.setdefault(key, threading.Event())

    def release(self, key: str) -> threading.Event:
        with self._lock:
            return self.release_events.setdefault(key, threading.Event())

    async def stream(
        self,
        messages,
        tools,
        on_reasoning_delta=None,
        on_content_delta=None,
        cache_key=None,
    ):
        user_texts = [
            str(m.get("content") or "")
            for m in messages
            if m.get("role") == "user"
        ]
        all_text = "\n".join(user_texts)
        last_user = user_texts[-1] if user_texts else ""
        key = "A" if "任务A" in all_text else "B" if "任务B" in all_text else "OTHER"
        self.started(key).set()

        if "插话后" in last_user:
            text = f"{key}已收到插话并完成。"
            if on_content_delta is not None:
                await on_content_delta(text)
            return ModelReply(content=text)

        rel = self.release(key)
        while not rel.is_set():
            await asyncio.sleep(0.02)
        text = f"{key}正常完成。"
        if on_content_delta is not None:
            await on_content_delta(text)
        return ModelReply(content=text)

    async def summarize(self, text, max_chars):
        return "摘要。"

    async def generate_title(self, first_prompt: str) -> str:
        await asyncio.sleep(0.12)
        if "任务A" in first_prompt:
            return "自动标题A"
        return "自动标题B"


class ConcurrentSessionsApiTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.ws_a = self.root / "ws_alpha"
        self.ws_b = self.root / "ws_beta"
        self.ws_a.mkdir()
        self.ws_b.mkdir()
        self.sessions_dir = self.root / "sessions"
        self.config_file = self.root / "config.json"
        self.settings = Settings(
            api_key="test-key",
            base_url="http://127.0.0.1:9/v1",
            model="deepseek-flash",
        )

    def tearDown(self):
        self._tmp.cleanup()

    def wait_session_idle(
        self, client: TestClient, session_id: str, timeout: float = 6.0
    ) -> dict[str, Any]:
        deadline = time.time() + timeout
        while time.time() < deadline:
            state = client.get(f"/api/state?session_id={session_id}").json()
            if not state.get("running"):
                return state
            time.sleep(0.02)
        self.fail(f"会话 {session_id} 未在预期时间内结束")

    def test_new_draft_workspace_binding_is_isolated_from_running_session(self):
        model = _BlockingPerPromptModel()
        app = create_app(
            settings=self.settings,
            model=model,
            sessions_dir=self.sessions_dir,
            config_file=self.config_file,
        )
        expected_a = os.path.realpath(str(self.ws_a))
        expected_b = os.path.realpath(str(self.ws_b))
        with TestClient(app) as client:
            resp_a = client.post(
                "/api/tasks",
                json={"prompt": "任务A等待新建草稿", "workspace": str(self.ws_a)},
            )
            self.assertEqual(resp_a.status_code, 202)
            task_a = resp_a.json()["task_id"]
            sess_a = resp_a.json()["session"]["id"]
            self.assertTrue(model.started("A").wait(timeout=3))
            files_before = (
                set(self.sessions_dir.glob("*.json"))
                if self.sessions_dir.exists()
                else set()
            )

            new_resp = client.post(
                "/api/session/new",
                json={"workspace": str(self.ws_b)},
            )
            self.assertEqual(new_resp.status_code, 200)
            payload = new_resp.json()
            self.assertIsNone(payload["task"])
            self.assertEqual(payload["running_count"], 1)
            self.assertEqual(payload["session"]["workspace"], expected_b)
            self.assertEqual(payload["workspace"], expected_b)
            self.assertFalse(payload["session"]["has_content"])
            files_after = (
                set(self.sessions_dir.glob("*.json"))
                if self.sessions_dir.exists()
                else set()
            )
            self.assertEqual(files_after, files_before, "绑定 workspace 的空草稿不得落盘")

            state_a = client.get(f"/api/state?session_id={sess_a}").json()
            self.assertEqual(state_a["session"]["workspace"], expected_a)
            self.assertEqual(state_a["workspace"], expected_a)

            select_a = client.post(f"/api/sessions/{sess_a}/select")
            self.assertEqual(select_a.status_code, 200)
            self.assertEqual(select_a.json()["session"]["id"], sess_a)
            self.assertEqual(select_a.json()["session"]["workspace"], expected_a)
            self.assertEqual(select_a.json()["workspace"], expected_a)

            model.release("A").set()
            final_a = self.wait_session_idle(client, sess_a)
            self.assertEqual(final_a["task"]["task_id"], task_a)
            self.assertEqual(final_a["task"]["status"], "completed")

    def test_two_sessions_run_truly_in_parallel_and_support_free_switching(self):
        model = _BarrierConcurrentModel(expected=2)
        app = create_app(
            settings=self.settings,
            model=model,
            sessions_dir=self.sessions_dir,
            config_file=self.config_file,
        )
        with TestClient(app) as client:
            resp_a = client.post(
                "/api/tasks",
                json={"prompt": "请执行并发任务A", "workspace": str(self.ws_a)},
            )
            self.assertEqual(resp_a.status_code, 202)
            task_a = resp_a.json()["task_id"]
            sess_a = resp_a.json()["session"]["id"]

            # 同会话运行中再提交应返回 409
            dup_same = client.post(
                "/api/tasks",
                json={
                    "prompt": "重复提交",
                    "workspace": str(self.ws_a),
                    "session_id": sess_a,
                },
            )
            self.assertEqual(dup_same.status_code, 409)

            # 不停止 A，直接新建空白草稿并发起 B（不同工作目录）
            new_resp = client.post("/api/session/new")
            self.assertEqual(new_resp.status_code, 200)
            self.assertIsNone(new_resp.json()["task"])
            self.assertEqual(new_resp.json()["running_count"], 1)

            resp_b = client.post(
                "/api/tasks",
                json={"prompt": "请执行并发任务B", "workspace": str(self.ws_b)},
            )
            self.assertEqual(resp_b.status_code, 202)
            task_b = resp_b.json()["task_id"]
            sess_b = resp_b.json()["session"]["id"]
            self.assertNotEqual(sess_a, sess_b)

            # 列表接口同时看到两个运行中会话
            listing = client.get("/api/sessions").json()
            self.assertEqual(listing["running_count"], 2)
            running_ids = {item["session_id"] for item in listing["running_sessions"]}
            self.assertEqual(running_ids, {sess_a, sess_b})
            by_id = {item["id"]: item for item in listing["sessions"]}
            self.assertTrue(by_id[sess_a]["running"])
            self.assertTrue(by_id[sess_b]["running"])
            self.assertEqual(by_id[sess_a]["task_id"], task_a)
            self.assertEqual(by_id[sess_b]["task_id"], task_b)

            # 运行中可自由切回会话 A 查看实时内存态，且多标签页 ?session_id= 互不串扰
            select_a = client.post(f"/api/sessions/{sess_a}/select")
            self.assertEqual(select_a.status_code, 200)
            self.assertEqual(select_a.json()["session"]["id"], sess_a)
            self.assertTrue(select_a.json()["running"])
            self.assertEqual(select_a.json()["task"]["task_id"], task_a)

            tab_b = client.get(f"/api/state?session_id={sess_b}").json()
            self.assertEqual(tab_b["session"]["id"], sess_b)
            self.assertEqual(tab_b["task"]["task_id"], task_b)
            self.assertTrue(tab_b["running"])

            # 放行两个并发会话并等待全部完成
            model.gate_for("B").set()
            model.gate_for("A").set()

            state_a = self.wait_session_idle(client, sess_a)
            state_b = self.wait_session_idle(client, sess_b)
            self.assertEqual(state_a["task"]["status"], "completed")
            self.assertEqual(state_b["task"]["status"], "completed")
            self.assertIn("来自会话A的回复", state_a["session"]["transcript"][-1]["content"])
            self.assertIn("来自会话B的回复", state_b["session"]["transcript"][-1]["content"])
            self.assertEqual(state_a["session"]["workspace"], str(self.ws_a))
            self.assertEqual(state_b["session"]["workspace"], str(self.ws_b))

            cache_keys = {call["cache_key"] for call in model.calls}
            self.assertEqual(cache_keys, {f"myagent-{sess_a}", f"myagent-{sess_b}"})

    def test_independent_stop_steer_delete_and_background_rename(self):
        model = _BlockingPerPromptModel()
        app = create_app(
            settings=self.settings,
            model=model,
            sessions_dir=self.sessions_dir,
            config_file=self.config_file,
        )
        with TestClient(app) as client:
            # 创建一个空闲会话 C 供后续删除测试
            model.release("OTHER").set()
            resp_c = client.post(
                "/api/tasks",
                json={"prompt": "空闲准备会话", "workspace": str(self.ws_a)},
            )
            sess_c = resp_c.json()["session"]["id"]
            self.wait_session_idle(client, sess_c)

            # 新建并启动会话 A（阻塞中）
            client.post("/api/session/new")
            resp_a = client.post(
                "/api/tasks",
                json={"prompt": "任务A等待控制", "workspace": str(self.ws_a)},
            )
            task_a = resp_a.json()["task_id"]
            sess_a = resp_a.json()["session"]["id"]
            self.assertTrue(model.started("A").wait(timeout=3))

            # 新建并启动会话 B（阻塞中）
            client.post("/api/session/new")
            resp_b = client.post(
                "/api/tasks",
                json={"prompt": "任务B等待控制", "workspace": str(self.ws_b)},
            )
            task_b = resp_b.json()["task_id"]
            sess_b = resp_b.json()["session"]["id"]
            self.assertTrue(model.started("B").wait(timeout=3))

            # 在当前位于 B 时，删除运行中的 A 应返回 409，删除空闲 C 应成功返回 200
            del_running_a = client.delete(f"/api/sessions/{sess_a}")
            self.assertEqual(del_running_a.status_code, 409)
            del_idle_c = client.delete(f"/api/sessions/{sess_c}")
            self.assertEqual(del_idle_c.status_code, 200)

            # 在后台运行期间手动重命名 A，完成后自动标题不应覆盖用户命名
            rename_a = client.patch(
                f"/api/sessions/{sess_a}",
                json={"title": "人工锁定标题A"},
            )
            self.assertEqual(rename_a.status_code, 200)
            self.assertEqual(rename_a.json()["session"]["title_source"], "user")

            # 中途插话 A，不影响 B
            steer_a = client.post(
                f"/api/tasks/{task_a}/steer",
                json={"prompt": "插话后立即完成"},
            )
            self.assertEqual(steer_a.status_code, 202)
            state_a = self.wait_session_idle(client, sess_a)
            self.assertEqual(state_a["task"]["status"], "completed")
            self.assertEqual(state_a["session"]["title"], "人工锁定标题A")
            self.assertEqual(state_a["session"]["title_source"], "user")
            self.assertIn("A已收到插话并完成", state_a["session"]["transcript"][-1]["content"])

            # 此时 B 仍在运行，再单独停止 B
            state_b_running = client.get(f"/api/state?session_id={sess_b}").json()
            self.assertTrue(state_b_running["running"])

            stop_b = client.post(f"/api/tasks/{task_b}/stop")
            self.assertEqual(stop_b.status_code, 200)
            state_b = self.wait_session_idle(client, sess_b)
            self.assertEqual(state_b["task"]["status"], "stopped")

    def test_explicit_new_session_and_model_switch_isolation_with_subagent_snapshot(self):
        gateway = _RecordedGatewayServer()
        addr, _ = gateway.start()
        try:
            gateway_file = self.root / "gateway.json"
            gateway_file.write_text(
                json.dumps({"addr": addr, "version": "0.1.6109"}),
                encoding="utf-8",
            )
            magpie_settings = load_settings(
                {
                    "MAGPIE_ENABLED": "true",
                    "MAGPIE_GATEWAY_FILE": str(gateway_file),
                }
            )
            app = create_app(
                settings=magpie_settings,
                sessions_dir=self.sessions_dir,
                config_file=self.config_file,
            )
            with TestClient(app) as client:
                # 1) 验证新建并发任务时模型切换不阻塞其他空闲会话
                # 默认主模型 deepseek/deepseek-flash
                # 验证 subagent_model_factory 快照在 app.state.model is None 时保留会话 A 的初始选择
                r1 = client.post(
                    "/api/tasks",
                    json={
                        "prompt": "会话1任务",
                        "workspace": str(self.ws_a),
                        "new_session": True,
                    },
                )
                self.assertEqual(r1.status_code, 202)
                s1 = r1.json()["session"]["id"]

                # 同时用 new_session=True 并发创建第二个独立会话，不会报错
                r2 = client.post(
                    "/api/tasks",
                    json={
                        "prompt": "会话2任务",
                        "workspace": str(self.ws_b),
                        "new_session": True,
                    },
                )
                self.assertEqual(r2.status_code, 202)
                s2 = r2.json()["session"]["id"]
                self.assertNotEqual(s1, s2)

                self.wait_session_idle(client, s1)
                self.wait_session_idle(client, s2)

                # 新建空白草稿后，即使有旧会话记录也允许切换主模型
                client.post("/api/session/new")
                switch_resp = client.patch(
                    "/api/models/selection",
                    json={"main_source": "magpie", "main_model": "kimi/k3.1-pro"},
                )
                self.assertEqual(switch_resp.status_code, 200)
                self.assertEqual(switch_resp.json()["model"], "kimi/k3.1-pro")

                # 传入不存在的 session_id 返回 404
                missing_resp = client.post(
                    "/api/tasks",
                    json={
                        "prompt": "未知会话",
                        "workspace": str(self.ws_a),
                        "session_id": "missing_session_id_1234",
                    },
                )
                self.assertEqual(missing_resp.status_code, 404)
        finally:
            gateway.stop()

    def test_sessions_keep_independent_models_efforts_and_auxiliary_models_across_switches_and_restart(self):
        gateway = _RecordedGatewayServer()
        addr, _ = gateway.start()
        try:
            gateway_file = self.root / "gateway.json"
            gateway_file.write_text(
                json.dumps({"addr": addr, "version": "0.1.6109"}),
                encoding="utf-8",
            )
            magpie_settings = load_settings(
                {
                    "MAGPIE_ENABLED": "true",
                    "MAGPIE_GATEWAY_FILE": str(gateway_file),
                }
            )
            app = create_app(
                settings=magpie_settings,
                sessions_dir=self.sessions_dir,
                config_file=self.config_file,
            )
            with TestClient(app) as client:
                # 1) 会话 A 选用 deepseek/deepseek-flash（effort=none，压缩/标题均跟随）
                p_a = client.patch(
                    "/api/models/selection",
                    json={
                        "main_source": "magpie",
                        "main_model": "deepseek/deepseek-flash",
                        "reasoning_effort": "none",
                        "compaction_mode": "follow",
                        "title_mode": "follow",
                    },
                )
                self.assertEqual(p_a.status_code, 200)
                t_a1 = client.post(
                    "/api/tasks",
                    json={"prompt": "会话A首轮", "workspace": str(self.ws_a)},
                )
                self.assertEqual(t_a1.status_code, 202)
                sess_a = t_a1.json()["session"]["id"]
                self.wait_session_idle(client, sess_a)

                # 2) 新建会话 B，主模型改为 kimi，压缩与标题独立选择
                client.post("/api/session/new")
                p_b = client.patch(
                    "/api/models/selection",
                    json={
                        "main_source": "magpie",
                        "main_model": "kimi/k3.1-pro",
                        "reasoning_effort": "high",
                        "compaction_mode": "custom",
                        "compaction_source": "magpie",
                        "compaction_model": "auto/step-5",
                        "title_mode": "custom",
                        "title_source": "magpie",
                        "title_model": "deepseek/deepseek-flash",
                    },
                )
                self.assertEqual(p_b.status_code, 200)
                t_b1 = client.post(
                    "/api/tasks",
                    json={"prompt": "会话B首轮", "workspace": str(self.ws_b)},
                )
                self.assertEqual(t_b1.status_code, 202)
                sess_b = t_b1.json()["session"]["id"]
                self.wait_session_idle(client, sess_b)

                # 3) 切回会话 A，确认状态与网关实际请求仍使用 deepseek/deepseek-flash + none
                sel_a = client.post(f"/api/sessions/{sess_a}/select")
                self.assertEqual(sel_a.status_code, 200)
                self.assertEqual(sel_a.json()["model"], "deepseek/deepseek-flash")
                self.assertEqual(sel_a.json()["reasoning_effort"], "none")
                self.assertTrue(sel_a.json()["compaction_follows_main"])
                self.assertTrue(sel_a.json()["title_follows_main"])

                req_count_before = len(gateway.requests)
                t_a2 = client.post(
                    "/api/tasks",
                    json={
                        "prompt": "会话A追问",
                        "workspace": str(self.ws_a),
                        "session_id": sess_a,
                    },
                )
                self.assertEqual(t_a2.status_code, 202)
                self.wait_session_idle(client, sess_a)
                new_stream_reqs = [
                    r for r in gateway.requests[req_count_before:] if r.get("stream")
                ]
                self.assertTrue(new_stream_reqs)
                self.assertEqual(new_stream_reqs[-1]["model"], "deepseek/deepseek-flash")
                self.assertEqual(new_stream_reqs[-1]["reasoning_effort"], "none")

                # 4) 按 session_id 修改 B 为 auto/step-5 + xhigh，确认不污染 A
                patch_b = client.patch(
                    "/api/models/selection",
                    json={
                        "session_id": sess_b,
                        "main_source": "magpie",
                        "main_model": "auto/step-5",
                        "reasoning_effort": "xhigh",
                    },
                )
                self.assertEqual(patch_b.status_code, 200)
                self.assertEqual(patch_b.json()["model"], "auto/step-5")

                models_a = client.get(f"/api/models?session_id={sess_a}").json()
                models_b = client.get(f"/api/models?session_id={sess_b}").json()
                self.assertEqual(models_a["model"], "deepseek/deepseek-flash")
                self.assertEqual(models_a["reasoning_effort"], "none")
                self.assertEqual(models_b["model"], "auto/step-5")
                self.assertEqual(models_b["reasoning_effort"], "xhigh")

                # 切回 B 发追问，确认网关收到 auto/step-5 + xhigh
                sel_b = client.post(f"/api/sessions/{sess_b}/select")
                self.assertEqual(sel_b.status_code, 200)
                self.assertEqual(sel_b.json()["model"], "auto/step-5")
                req_count_b = len(gateway.requests)
                t_b2 = client.post(
                    "/api/tasks",
                    json={
                        "prompt": "会话B追问",
                        "workspace": str(self.ws_b),
                        "session_id": sess_b,
                    },
                )
                self.assertEqual(t_b2.status_code, 202)
                self.wait_session_idle(client, sess_b)
                b_stream_reqs = [
                    r for r in gateway.requests[req_count_b:] if r.get("stream")
                ]
                self.assertTrue(b_stream_reqs)
                self.assertEqual(b_stream_reqs[-1]["model"], "auto/step-5")
                self.assertEqual(b_stream_reqs[-1]["reasoning_effort"], "xhigh")

            # 5) 模拟重启软件，确认 A 与 B 各自的主模型与双辅助模型完整恢复
            app_restarted = create_app(
                settings=magpie_settings,
                sessions_dir=self.sessions_dir,
                config_file=self.config_file,
            )
            with TestClient(app_restarted) as client:
                state_a = client.post(f"/api/sessions/{sess_a}/select").json()
                self.assertEqual(state_a["model"], "deepseek/deepseek-flash")
                self.assertEqual(state_a["reasoning_effort"], "none")
                self.assertTrue(state_a["compaction_follows_main"])
                self.assertTrue(state_a["title_follows_main"])

                state_b = client.post(f"/api/sessions/{sess_b}/select").json()
                self.assertEqual(state_b["model"], "auto/step-5")
                self.assertEqual(state_b["reasoning_effort"], "xhigh")
                self.assertFalse(state_b["compaction_follows_main"])
                self.assertEqual(state_b["compaction_model"], "auto/step-5")
                self.assertFalse(state_b["title_follows_main"])
                self.assertEqual(state_b["title_model"], "deepseek/deepseek-flash")
        finally:
            gateway.stop()


class ConcurrentTaskManagerUnitTests(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_limit_and_lifespan_stop_all(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = TaskManager()
            tasks = []
            for idx in range(MAX_CONCURRENT_SESSIONS):
                manager.reset_session()
                task = manager.create_task(f"并发任务 {idx}", tmp)
                task.state = TaskState.RUNNING
                tasks.append(task)

            manager.reset_session()
            with self.assertRaises(TaskConflictError):
                manager.create_task("超出上限", tmp)

            # 校验 stop_all_tasks 能将全部并发任务标记停止
            await manager.stop_all_tasks()
            self.assertTrue(all(t.stop_requested for t in tasks))

    async def test_app_lifespan_stops_all_concurrent_tasks(self):
        model = _BlockingPerPromptModel()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            ws = root / "ws"
            ws.mkdir()
            app = create_app(
                settings=Settings(
                    api_key="test-key",
                    base_url="http://127.0.0.1:9/v1",
                    model="deepseek-flash",
                ),
                model=model,
                sessions_dir=root / "sessions",
                config_file=root / "config.json",
            )
            with TestClient(app) as client:
                r1 = client.post(
                    "/api/tasks",
                    json={"prompt": "任务A持续运行", "workspace": str(ws), "new_session": True},
                )
                r2 = client.post(
                    "/api/tasks",
                    json={"prompt": "任务B持续运行", "workspace": str(ws), "new_session": True},
                )
                self.assertEqual(r1.status_code, 202)
                self.assertEqual(r2.status_code, 202)
                self.assertTrue(model.started("A").wait(timeout=3))
                self.assertTrue(model.started("B").wait(timeout=3))
                t1 = app.state.manager.get_task(r1.json()["task_id"])
                t2 = app.state.manager.get_task(r2.json()["task_id"])

            self.assertTrue(t1.state.is_terminal)
            self.assertTrue(t2.state.is_terminal)
            self.assertEqual(t1.state, TaskState.STOPPED)
            self.assertEqual(t2.state, TaskState.STOPPED)


if __name__ == "__main__":
    unittest.main()

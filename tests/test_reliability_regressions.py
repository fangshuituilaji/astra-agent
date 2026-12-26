from __future__ import annotations

import asyncio
import contextlib
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

from app.agent import AgentRunner
from app.background_jobs import BackgroundJob, BackgroundJobManager
from app.mcp import McpManager, McpTimeoutError, McpTransportError, StdioMcpTransport
from app.model import ModelReply
from app.subagents import SubAgentManager
from app.tasks import TaskConflictError, TaskManager
from app.tools.commands import _windows_no_window_kwargs
from app.tools.registry import build_default_registry
from app.schemas import TaskState
from tests.test_scroll_bottom import run_app_js_scenario


class BackgroundJobFailureCleanupTests(unittest.IsolatedAsyncioTestCase):
    async def test_monitor_log_error_terminates_process_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log_path = root / "log-is-a-directory"
            log_path.mkdir()
            kwargs: dict[str, object] = {
                "stdin": asyncio.subprocess.DEVNULL,
                "stdout": asyncio.subprocess.PIPE,
                "stderr": asyncio.subprocess.STDOUT,
            }
            if os.name == "nt":
                kwargs.update(_windows_no_window_kwargs())
            else:
                kwargs["start_new_session"] = True
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-c",
                "import time; time.sleep(30)",
                **kwargs,
            )
            job = BackgroundJob(
                job_id="job_monitor_error",
                command="sleep",
                workspace=str(root),
                pid=process.pid,
                log_path=log_path,
                _process=process,
            )
            manager = BackgroundJobManager(root / "jobs")
            try:
                await asyncio.wait_for(manager._monitor_job(job), timeout=6.0)
                self.assertEqual(job.status, "failed")
                self.assertIsNotNone(process.returncode, "监控异常后必须终止子进程")
                self.assertTrue(job._done_event.is_set())
            finally:
                if process.returncode is None:
                    with contextlib.suppress(Exception):
                        process.kill()
                    with contextlib.suppress(Exception):
                        await process.wait()

    @unittest.skipUnless(os.name == "nt", "仅在 Windows 验证后台监控异常清理 PowerShell")
    async def test_monitor_log_error_terminates_windows_powershell(self) -> None:
        from app.tools.commands import build_shell_program

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log_path = root / "log-is-a-directory"
            log_path.mkdir()
            command = "Start-Sleep -Seconds 30"
            process = await asyncio.create_subprocess_exec(
                *build_shell_program(command),
                cwd=str(root),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                **_windows_no_window_kwargs(),
            )
            job = BackgroundJob(
                job_id="job_monitor_error_ps",
                command=command,
                workspace=str(root),
                pid=process.pid,
                log_path=log_path,
                _process=process,
            )
            manager = BackgroundJobManager(root / "jobs")
            try:
                await asyncio.wait_for(manager._monitor_job(job), timeout=10.0)
                self.assertEqual(job.status, "failed")
                self.assertIsNotNone(process.returncode, "监控异常后必须终止 PowerShell 进程")
                self.assertTrue(job._done_event.is_set())
            finally:
                if process.returncode is None:
                    with contextlib.suppress(Exception):
                        process.kill()
                    with contextlib.suppress(Exception):
                        await process.wait()


class McpReliabilityTests(unittest.IsolatedAsyncioTestCase):
    async def test_request_timeout_covers_stdin_backpressure_write(self) -> None:
        class HangingWriteTransport(StdioMcpTransport):
            async def _write_json(self, payload):
                await asyncio.Event().wait()

        transport = HangingWriteTransport(
            command="unused", args=(), env={}, cwd=None, secrets=()
        )
        started = time.monotonic()
        with self.assertRaises(McpTimeoutError):
            await transport.request("tools/list", {}, timeout=0.05)
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 1.0, "stdin 写入阻塞必须受请求总超时约束")

    async def test_stdio_oversized_line_fails_pending_requests(self) -> None:
        class FakeStream:
            def __init__(self, chunks: list[bytes]) -> None:
                self._chunks = list(chunks)

            async def read(self, _size: int = -1) -> bytes:
                await asyncio.sleep(0)
                return self._chunks.pop(0) if self._chunks else b""

        class FakeProcess:
            returncode = None

            def __init__(self) -> None:
                self.stdout = FakeStream([b"x" * 64])
                self.stderr = FakeStream([])

        transport = StdioMcpTransport(
            command="unused", args=(), env={}, cwd=None, secrets=()
        )
        transport._process = FakeProcess()
        loop = asyncio.get_running_loop()
        pending: asyncio.Future[dict] = loop.create_future()
        transport._pending["1"] = pending
        with mock.patch("app.mcp.MAX_STDIO_LINE_BYTES", 16):
            await asyncio.wait_for(transport._read_stdout_loop(), timeout=2.0)
        self.assertTrue(pending.done())
        exc = pending.exception()
        self.assertIsInstance(exc, McpTransportError)
        assert isinstance(exc, McpTransportError)
        self.assertEqual(exc.code, "mcp_frame_too_large")

    async def test_list_resources_follows_next_cursor(self) -> None:
        class FakeSupervisor:
            enabled = True
            supports_resources = True

            def __init__(self) -> None:
                self.params: list[dict] = []

            async def request_active(self, method: str, params: dict | None, **_kwargs):
                self.params.append({"method": method, "params": dict(params or {})})
                cursor = (params or {}).get("cursor")
                if cursor is None:
                    return {
                        "resources": [{"uri": "demo://one", "name": "one"}],
                        "nextCursor": "page-2",
                    }
                if cursor == "page-2":
                    return {
                        "resources": [{"uri": "demo://two", "name": "two"}],
                        "nextCursor": "page-3",
                    }
                return {"resources": [{"uri": "demo://three", "name": "three"}]}

        with tempfile.TemporaryDirectory() as tmp:
            manager = McpManager(config_file=Path(tmp) / "mcp.json")
            fake = FakeSupervisor()
            manager._supervisors["demo"] = fake
            single = await manager.list_resources(server_id="demo")
            uris = [item["uri"] for item in single["resources"]]
            self.assertEqual(uris, ["demo://one", "demo://two", "demo://three"])
            self.assertEqual(
                [call["params"].get("cursor") for call in fake.params],
                [None, "page-2", "page-3"],
            )
            combined = await manager.list_resources()
            self.assertEqual(len(combined["resources"]), 3)


    async def test_list_resources_marks_repeated_cursor_truncated(self) -> None:
        class CyclingSupervisor:
            enabled = True
            supports_resources = True
            server_id = "demo"
            calls = 0

            async def request_active(self, method: str, params: dict | None, **_kwargs):
                del method, params
                self.calls += 1
                return {
                    "resources": [{"uri": f"demo://{self.calls}", "name": "x"}],
                    "nextCursor": "same-cursor",
                }

        with tempfile.TemporaryDirectory() as tmp:
            manager = McpManager(config_file=Path(tmp) / "mcp.json")
            fake = CyclingSupervisor()
            manager._supervisors["demo"] = fake
            payload = await manager.list_resources(server_id="demo")
            self.assertTrue(payload.get("truncated"))
            self.assertEqual(fake.calls, 2, "重复游标须在第二轮立即停止，不得空转 50 页")
            self.assertEqual(len(payload["resources"]), 2)


class AgentTurnIntegrityTests(unittest.IsolatedAsyncioTestCase):
    async def test_stopped_partial_reply_is_kept_in_model_messages(self) -> None:
        class SlowStreamModel:
            def __init__(self) -> None:
                self.sent = asyncio.Event()

            async def stream(
                self,
                messages,
                tools,
                on_reasoning_delta=None,
                on_content_delta=None,
            ):
                if on_content_delta is not None:
                    await on_content_delta("已输出的前半段正文")
                self.sent.set()
                await asyncio.Event().wait()

        with tempfile.TemporaryDirectory() as tmp:
            manager = TaskManager()
            task = manager.create_task("停止前保留正文", tmp)
            model = SlowStreamModel()
            runner = AgentRunner(
                task=task,
                session=manager.session,
                model=model,
                registry=build_default_registry(),
            )
            running = asyncio.create_task(runner.run())
            await asyncio.wait_for(model.sent.wait(), timeout=2.0)
            task.request_stop()
            await asyncio.wait_for(running, timeout=3.0)
            self.assertEqual(task.state, TaskState.STOPPED)
            last = manager.session.messages[-1]
            self.assertEqual(last["role"], "assistant")
            self.assertIn("已输出的前半段正文", last["content"])
            self.assertIn("reasoning_content", last)

    async def test_new_turn_repairs_dangling_user_before_request(self) -> None:
        class BlockedBeforeOutputModel:
            def __init__(self) -> None:
                self.entered = asyncio.Event()

            async def stream(self, *args, **kwargs):
                self.entered.set()
                await asyncio.Event().wait()

        class CaptureModel:
            def __init__(self) -> None:
                self.calls: list[list[dict]] = []

            async def stream(self, messages, *args, **kwargs):
                self.calls.append([dict(item) for item in messages])
                return ModelReply(content="第二轮正常完成")

        with tempfile.TemporaryDirectory() as tmp:
            manager = TaskManager()
            first_task = manager.create_task("第一轮不产生输出", tmp)
            first = AgentRunner(
                task=first_task,
                session=manager.session,
                model=BlockedBeforeOutputModel(),
                registry=build_default_registry(),
            )
            assert isinstance(first.model, BlockedBeforeOutputModel)
            running = asyncio.create_task(first.run())
            await asyncio.wait_for(first.model.entered.wait(), timeout=2.0)
            first_task.request_stop()
            await asyncio.wait_for(running, timeout=3.0)
            self.assertEqual(manager.session.messages[-1]["role"], "user")

            second_task = manager.create_task("第二轮正常继续", tmp)
            capture = CaptureModel()
            second = AgentRunner(
                task=second_task,
                session=manager.session,
                model=capture,
                registry=build_default_registry(),
            )
            await second.run()
            self.assertEqual(second_task.state, TaskState.COMPLETED)
            roles = [item["role"] for item in capture.calls[0]]
            for prev, cur in zip(roles, roles[1:]):
                self.assertFalse(
                    prev == "user" and cur == "user",
                    f"模型请求不得出现连续 user：{roles}",
                )


class SubAgentInitFailureTests(unittest.IsolatedAsyncioTestCase):
    async def test_spawn_persist_failure_releases_pending_slot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tasks = TaskManager()
            parent = tasks.create_task("派发子 Agent 测试", tmp)
            session = tasks.session
            manager = SubAgentManager()

            def factory(_model, _effort):
                return object(), {
                    "model": "demo/model",
                    "model_display": "Demo Model",
                    "model_source": "direct",
                    "reasoning_effort": None,
                }

            manager._persist_subagent = mock.Mock(side_effect=OSError("disk full"))
            with self.assertRaises(OSError):
                await manager.spawn(
                    parent_task=parent,
                    session=session,
                    tool_call_id="call_fail",
                    name="失败子 Agent",
                    prompt="不会启动",
                    workspace=tmp,
                    model_factory=factory,
                )
            self.assertEqual(manager._records, {})
            self.assertEqual(session.subagents, [])
            self.assertEqual(manager._running_count(), 0)

    async def test_runner_cancelled_before_start_finalizes_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tasks = TaskManager()
            parent = tasks.create_task("启动前取消子 Agent", tmp)
            session = tasks.session
            manager = SubAgentManager()

            def factory(_model, _effort):
                return object(), {
                    "model": "demo/model",
                    "model_display": "Demo Model",
                    "model_source": "direct",
                    "reasoning_effort": None,
                }

            record = manager.spawn(
                parent_task=parent,
                session=session,
                tool_call_id="call_cancel_early",
                name="取消测试",
                prompt="不会开始",
                workspace=tmp,
                model_factory=factory,
            )
            assert record._runner_task is not None
            record._runner_task.cancel()
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            self.assertTrue(record._done_event.is_set())
            self.assertIn(record.status, ("stopped", "failed"))
            self.assertEqual(manager._running_count(), 0)


class CompactionReservationTests(unittest.TestCase):
    def test_compaction_reservation_blocks_new_task_and_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manager = TaskManager()
            task = manager.create_task("先建立会话", tmp)
            session_id = manager.session.id
            task.state = TaskState.COMPLETED

            self.assertTrue(manager.begin_session_compaction(session_id))
            self.assertTrue(manager.is_session_compacting(session_id))
            with self.assertRaises(TaskConflictError):
                manager.create_task("压缩期间不能提交", tmp, session_id=session_id)
            with self.assertRaises(TaskConflictError):
                manager.delete_session(session_id)
            with self.assertRaises(TaskConflictError):
                manager.select_session(session_id)
            with self.assertRaises(TaskConflictError):
                manager.rename_session(session_id, "压缩中不可改名")
            self.assertFalse(manager.begin_session_compaction(session_id))

            manager.end_session_compaction(session_id)
            self.assertFalse(manager.is_session_compacting(session_id))
            next_task = manager.create_task("压缩结束后恢复", tmp, session_id=session_id)
            self.assertEqual(next_task.state, TaskState.PENDING)


class FrontendResponsivenessTests(unittest.TestCase):
    def test_thinking_deltas_are_batched_until_animation_frame(self) -> None:
        running_state = {
            "task": {
                "task_id": "task_batch_thinking",
                "status": "running",
                "prompt": "检查思考节流",
                "created_at": "2026-01-01T00:00:00Z",
                "started_at": "2026-01-01T00:00:00Z",
            },
            "session": {
                "id": "sess_batch_thinking",
                "title": "思考节流",
                "has_content": True,
                "workspace": "C:/demo/workspace",
                "transcript": [],
            },
        }
        run_app_js_scenario(
            r"""
            h.emitSse({
              task_id: "task_batch_thinking",
              type: "model.thinking.started",
              data: { thinking_id: "th_batch" },
              timestamp: "2026-01-01T00:00:00Z",
            });
            h.emitSse({
              task_id: "task_batch_thinking",
              type: "model.thinking.delta",
              data: { thinking_id: "th_batch", delta: "第一段" },
              timestamp: "2026-01-01T00:00:01Z",
            });
            h.emitSse({
              task_id: "task_batch_thinking",
              type: "model.thinking.delta",
              data: { thinking_id: "th_batch", delta: "第二段" },
              timestamp: "2026-01-01T00:00:02Z",
            });
            const card = h.doc.querySelector('.thinking[data-thinking-id="th_batch"]');
            const body = card.querySelector(".thinking-body");
            h.assert.strictEqual(body.textContent, "", "连续思考增量在 rAF 前不应反复重写 DOM");
            h.flushRaf();
            h.assert.strictEqual(body.textContent, "第一段第二段", "rAF 必须一次性写入完整原文");
            h.emitSse({
              task_id: "task_batch_thinking",
              type: "model.thinking.finished",
              data: { thinking_id: "th_batch", content: "第一段第二段", length: 6 },
              timestamp: "2026-01-01T00:00:03Z",
            });
            h.assert.strictEqual(body.textContent, "第一段第二段");
            """,
            initial_state=running_state,
        )

    def test_topbar_rename_survives_background_session_refresh(self) -> None:
        base = {
            "session": {
                "id": "sess_edit",
                "title": "原名",
                "has_content": True,
                "workspace": "C:/demo/workspace",
                "transcript": [
                    {
                        "kind": "user",
                        "content": "历史消息",
                        "timestamp": "2026-01-01T00:00:00Z",
                    }
                ],
            },
            "sessions": [
                {"id": "sess_edit", "title": "原名", "workspace": "C:/demo/workspace"}
            ],
            "workspace_groups": [
                {
                    "workspace": "C:/demo/workspace",
                    "label": "workspace",
                    "sessions": [
                        {"id": "sess_edit", "title": "原名", "workspace": "C:/demo/workspace"}
                    ],
                }
            ],
            "running_sessions": [],
            "default_workspace": "C:/demo/workspace",
            "workspace": "C:/demo/workspace",
            "task": None,
        }
        run_app_js_scenario(
            r"""
            h.clickElement(h.doc.getElementById("editCrumbTitle"));
            const wrap = h.doc.getElementById("crumbWrap");
            const titleInput = h.doc.getElementById("crumbTitleInput");
            h.assert.ok(wrap.classList.contains("editing"));
            titleInput.value = "正在输入的标题";
            h.setRoute("GET /api/sessions", {
              sessions: [{ id: "sess_edit", title: "后台刷新标题", workspace: "C:/demo/workspace" }],
              workspace_groups: [{
                workspace: "C:/demo/workspace",
                label: "workspace",
                sessions: [{ id: "sess_edit", title: "后台刷新标题", workspace: "C:/demo/workspace" }],
              }],
              running_sessions: [],
            });
            h.clickElement(h.doc.getElementById("viewTabTasks"));
            await h.flushMicrotasks();
            h.assert.ok(wrap.classList.contains("editing"), "后台会话刷新不得取消顶栏重命名");
            h.assert.strictEqual(titleInput.value, "正在输入的标题");
            """,
            initial_state=base,
        )

    def test_select_current_session_again_cancels_pending_other_selection(self) -> None:
        def session_payload(sid: str, title: str, text: str) -> dict:
            return {
                "session": {
                    "id": sid,
                    "title": title,
                    "has_content": True,
                    "workspace": "C:/demo/workspace",
                    "transcript": [{
                        "kind": "user",
                        "content": text,
                        "timestamp": "2026-01-01T00:00:00Z",
                    }],
                },
                "sessions": [
                    {"id": "sess_a", "title": title if sid == "sess_a" else "A 原始", "workspace": "C:/demo/workspace"},
                    {"id": "sess_b", "title": title if sid == "sess_b" else "B 原始", "workspace": "C:/demo/workspace"},
                ],
                "workspace_groups": [{
                    "workspace": "C:/demo/workspace",
                    "label": "workspace",
                    "sessions": [
                        {"id": "sess_a", "title": "A 原始", "workspace": "C:/demo/workspace"},
                        {"id": "sess_b", "title": "B 原始", "workspace": "C:/demo/workspace"},
                    ],
                }],
                "running_sessions": [],
                "task": None,
                "default_workspace": "C:/demo/workspace",
                "workspace": "C:/demo/workspace",
            }

        initial = session_payload("sess_a", "A 原始", "A 的唯一消息")
        run_app_js_scenario(
            r"""
            let releaseB = null;
            let aSelectCalls = 0;
            h.setRoute("POST /api/sessions/sess_b/select", () => new Promise((resolve) => {
              releaseB = () => resolve({
                session: {
                  id: "sess_b", title: "B 标题", has_content: true,
                  workspace: "C:/demo/workspace",
                  transcript: [{ kind: "user", content: "B 的消息", timestamp: "2026-01-01T00:00:00Z" }],
                },
                sessions: [], workspace_groups: [], running_sessions: [], task: null,
              });
            }));
            h.setRoute("POST /api/sessions/sess_a/select", () => {
              aSelectCalls += 1;
              return {
                session: {
                  id: "sess_a", title: "A 恢复", has_content: true,
                  workspace: "C:/demo/workspace",
                  transcript: [{ kind: "user", content: "A 恢复后的唯一消息", timestamp: "2026-01-01T00:00:00Z" }],
                },
                sessions: [], workspace_groups: [], running_sessions: [], task: null,
              };
            });
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_b"]'));
            for (let i = 0; i < 6; i += 1) await Promise.resolve();
            h.assert.strictEqual(typeof releaseB, "function", "B 选择请求应在途");
            // 此时界面仍激活 A：再次点击 A 必须取消在途 B，而不是提前返回。
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_a"]'));
            releaseB();
            await h.flushMicrotasks();
            h.assert.strictEqual(aSelectCalls, 1, "最后点击 A 必须重新选择 A 以校正服务端状态");
            h.assert.strictEqual(h.doc.getElementById("crumbTitle").textContent, "A 恢复");
            const users = [...h.doc.querySelectorAll(".message.user")];
            h.assert.strictEqual(users.length, 1);
            h.assert.ok(users[0].textContent.includes("A 恢复后的唯一消息"));
            """,
            initial_state=initial,
        )

    def test_sse_recovery_replays_state_without_duplicating_messages(self) -> None:
        initial = {
            "session": {
                "id": "sess_sse",
                "title": "SSE 恢复",
                "has_content": True,
                "workspace": "C:/demo/workspace",
                "transcript": [{
                    "kind": "user",
                    "content": "断线前的历史消息",
                    "timestamp": "2026-01-01T00:00:00Z",
                    "task_id": "task_sse",
                }],
            },
            "task": {
                "task_id": "task_sse",
                "status": "running",
                "prompt": "仍在运行的任务",
                "created_at": "2026-01-01T00:00:00Z",
                "started_at": "2026-01-01T00:00:00Z",
            },
            "default_workspace": "C:/demo/workspace",
            "workspace": "C:/demo/workspace",
        }
        run_app_js_scenario(
            r"""
            h.setRoute("GET /api/state", {
              session: {
                id: "sess_sse",
                title: "SSE 恢复",
                has_content: true,
                workspace: "C:/demo/workspace",
                transcript: [{
                  kind: "user",
                  content: "恢复后的唯一消息",
                  timestamp: "2026-01-01T00:00:01Z",
                }],
              },
              sessions: [], workspace_groups: [], running_sessions: [],
              task: null, running: false,
              default_workspace: "C:/demo/workspace", workspace: "C:/demo/workspace",
            });
            const es = h.eventSources[h.eventSources.length - 1];
            h.assert.ok(es && typeof es.onerror === "function", "运行中 SSE 必须注册错误恢复入口");
            es.onerror();
            await new Promise((resolve) => setTimeout(resolve, 1700));
            await h.flushMicrotasks();
            const messages = [...h.doc.querySelectorAll("#messages .message")];
            h.assert.strictEqual(messages.length, 1, "恢复重放前必须清空旧视图，避免重复追加");
            h.assert.ok(messages[0].textContent.includes("恢复后的唯一消息"));
            h.assert.ok(h.doc.getElementById("stateText").textContent.includes("等待任务"));
            """,
            initial_state=initial,
        )

    def test_submit_response_from_old_session_does_not_pollute_new_draft(self) -> None:
        initial = {
            "session": {
                "id": "sess_old",
                "title": "旧会话",
                "has_content": True,
                "workspace": "C:/demo/workspace",
                "transcript": [
                    {
                        "kind": "assistant",
                        "content": "旧历史",
                        "timestamp": "2026-01-01T00:00:00Z",
                    }
                ],
            },
            "default_workspace": "C:/demo/workspace",
            "workspace": "C:/demo/workspace",
            "task": None,
        }
        run_app_js_scenario(
            r"""
            let releaseSubmit = null;
            h.setRoute("POST /api/tasks", () => new Promise((resolve) => {
              releaseSubmit = () => resolve({
                task_id: "task_old_session",
                status: "pending",
                attachments: [],
                session: { id: "sess_old", title: "旧会话" },
              });
            }));
            h.setRoute("POST /api/session/new", {
              models: [],
              running_sessions: [],
              subagents: [],
              workspace_groups: [],
              session: { id: "draft_new", title: "新任务", has_content: false, transcript: [] },
            });
            h.setRoute("GET /api/sessions", {
              sessions: [], workspace_groups: [], running_sessions: [],
            });
            const inputEl = h.doc.getElementById("input");
            inputEl.value = "旧会话里提交的任务";
            h.clickElement(h.doc.getElementById("send"));
            for (let i = 0; i < 6; i += 1) await Promise.resolve();
            h.assert.strictEqual(typeof releaseSubmit, "function", "提交请求应已发出");
            h.clickElement(h.doc.getElementById("newTask"));
            await h.flushMicrotasks();
            inputEl.value = "新会话草稿";
            releaseSubmit();
            await h.flushMicrotasks();
            h.assert.strictEqual(h.doc.getElementById("crumbTitle").textContent, "新任务");
            h.assert.strictEqual(inputEl.value, "新会话草稿", "旧提交响应不得清空新会话草稿");
            h.assert.ok(!h.doc.getElementById("messages").textContent.includes("旧会话里提交的任务"));
            """,
            initial_state=initial,
        )

    def test_new_session_sends_current_workspace_and_history_switch_keeps_session_workspace(self) -> None:
        groups = [
            {
                "workspace_key": "c:\\projecta\\app",
                "workspace": "C:/ProjectA/app",
                "label": "app",
                "sessions": [
                    {"id": "sess_hist_a", "title": "A 会话", "workspace": "C:/ProjectA/app"}
                ],
            }
        ]
        initial = {
            "session": {
                "id": "sess_hist_a",
                "title": "A 会话",
                "has_content": True,
                "workspace": "C:/ProjectA/app",
                "transcript": [
                    {"kind": "user", "content": "A 历史", "timestamp": "2026-01-01T00:00:00Z"}
                ],
            },
            "sessions": groups[0]["sessions"],
            "workspace_groups": groups,
            "running_sessions": [],
            "default_workspace": "C:/ProjectA/app",
            "workspace": "C:/ProjectA/app",
            "task": None,
        }
        run_app_js_scenario(
            r"""
            const workspaceInput = h.doc.getElementById("workspace");
            workspaceInput.value = " C:/ProjectB/app ";
            workspaceInput.dispatchEvent(new h.DomEvent("input", { bubbles: true }));
            let newSessionBody = null;
            h.setRoute("POST /api/session/new", (url, options) => {
              newSessionBody = JSON.parse(String((options && options.body) || "{}"));
              return {
                ok: true,
                ...h.makeBaseState({
                  workspace: "C:/ProjectB/app",
                  workspace_groups: [{
                    workspace_key: "c:\\projecta\\app",
                    workspace: "C:/ProjectA/app",
                    label: "app",
                    sessions: [
                      { id: "sess_hist_a", title: "A 会话", workspace: "C:/ProjectA/app" },
                    ],
                  }],
                  session: {
                    id: "sess_new_draft_b",
                    title: "新任务",
                    has_content: false,
                    workspace: "C:/ProjectB/app",
                    transcript: [],
                  },
                }),
              };
            });
            h.clickElement(h.doc.getElementById("newTask"));
            await h.flushMicrotasks();
            h.assert.ok(newSessionBody, "新建会话必须发出 POST /api/session/new 请求");
            h.assert.strictEqual(newSessionBody.workspace, "C:/ProjectB/app", "请求体必须携带当前 workspaceInput 值");
            h.assert.strictEqual(workspaceInput.value.trim(), "C:/ProjectB/app", "新建草稿后当前项目仍为 B");

            h.setRoute("POST /api/sessions/sess_hist_a/select", () => h.makeBaseState({
              workspace: "C:/ProjectA/app",
              workspace_groups: [{
                workspace_key: "c:\\projecta\\app",
                workspace: "C:/ProjectA/app",
                label: "app",
                sessions: [
                  { id: "sess_hist_a", title: "A 会话", workspace: "C:/ProjectA/app" },
                ],
              }],
              session: {
                id: "sess_hist_a",
                title: "A 会话",
                has_content: true,
                workspace: "C:/ProjectA/app",
                transcript: [
                  { kind: "user", content: "A 历史", timestamp: "2026-01-01T00:00:00Z" },
                ],
              },
            }));
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_hist_a"]'));
            await h.flushMicrotasks();
            h.assert.strictEqual(workspaceInput.value, "C:/ProjectA/app", "历史会话切换必须使用会话自身 workspace");
            """,
            initial_state=initial,
        )

    def test_failed_stop_does_not_suppress_later_completion_notice(self) -> None:
        running_state = {
            "task": {
                "task_id": "task_stop_retry",
                "status": "running",
                "prompt": "停止失败后仍应提醒完成",
                "created_at": "2026-01-01T00:00:00Z",
                "started_at": "2026-01-01T00:00:00Z",
            },
            "session": {
                "id": "sess_stop_retry",
                "title": "停止失败通知",
                "has_content": True,
                "workspace": "C:/demo/workspace",
                "transcript": [],
            },
        }
        run_app_js_scenario(
            r"""
            h.setRoute("POST /api/tasks/task_stop_retry/stop", () => {
              throw new Error("模拟网络中断");
            });
            h.clickElement(h.doc.getElementById("stop"));
            await h.flushMicrotasks();
            h.emitSse({
              task_id: "task_stop_retry",
              type: "task.completed",
              data: { status: "completed" },
              timestamp: "2026-01-01T00:00:01Z",
            });
            const toast = h.doc.getElementById("toastBanner");
            h.assert.strictEqual(toast.hidden, false, "停止失败后任务完成仍应产生完成提示");
            h.assert.ok(toast.textContent.includes("完成"), "完成提示文本缺失");
            """,
            initial_state=running_state,
        )


if __name__ == "__main__":
    unittest.main()

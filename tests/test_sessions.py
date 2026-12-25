"""会话持久化、工作目录分组、无思考自动标题与手动改名测试。"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient

from app.agent import AgentRunner
from app.config import Settings
from app.main import create_app
from app.model import DeepSeekClient, ModelError, ModelReply, clean_session_title
from app.sessions import (
    SessionStore,
    group_sessions_by_workspace,
    merge_projects_with_groups,
    normalize_workspace_key,
    workspace_display_name,
)
from app.tasks import Session, TaskConflictError, TaskManager
from app.tools.registry import build_default_registry


TERMINAL = {"completed", "failed", "stopped"}


class TitleScriptedModel:
    """支持无思考自动标题生成和记忆检验的脚本模型。"""

    def __init__(
        self,
        replies: list[ModelReply] | None = None,
        title_result: str | Exception = "自动生成的简短标题",
        title_delay: float = 0.0,
    ) -> None:
        self.replies = list(replies or [])
        self.title_result = title_result
        self.title_delay = title_delay
        self.stream_calls: list[list[dict[str, Any]]] = []
        self.title_calls: list[str] = []

    async def stream(self, messages, tools, on_reasoning_delta=None):
        self.stream_calls.append(copy.deepcopy(messages))
        if not self.replies:
            return ModelReply(content="默认回复。")
        reply = self.replies.pop(0)
        if reply.reasoning_content and on_reasoning_delta is not None:
            await on_reasoning_delta(reply.reasoning_content)
        return reply

    async def summarize(self, text, max_chars):
        return "思考摘要。"

    async def generate_title(self, first_prompt: str) -> str:
        self.title_calls.append(first_prompt)
        if self.title_delay > 0:
            await asyncio.sleep(self.title_delay)
        if isinstance(self.title_result, Exception):
            raise self.title_result
        return self.title_result


class SessionStoreUnitTests(unittest.TestCase):
    def test_store_round_trip_sanitizes_interrupted_items_and_rejects_bad_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SessionStore(Path(tmp) / "sessions")
            record = {
                "id": "sess12345678",
                "title": "测试持久化",
                "title_source": "auto",
                "workspace": tmp,
                "created_at": "2026-12-12T01:00:00.000Z",
                "updated_at": "2026-12-12T01:05:00.000Z",
                "tool_count": 1,
                "messages": [
                    {"role": "user", "content": "hi"},
                    {
                        "role": "assistant",
                        "content": None,
                        "reasoning_content": "",
                        "tool_calls": [
                            {"id": "c_done", "type": "function", "function": {"name": "list_files", "arguments": "{}"}},
                            {"id": "c_unclosed", "type": "function", "function": {"name": "read_file", "arguments": "{}"}},
                        ],
                    },
                    {"role": "tool", "tool_call_id": "c_done", "content": '{"ok":true}'},
                    {"role": "user", "content": "继续"},
                    {
                        "role": "assistant",
                        "content": None,
                        "reasoning_content": "",
                        "tool_calls": [
                            {"id": "c_tail", "type": "function", "function": {"name": "list_files", "arguments": "{}"}},
                        ],
                    },
                ],
                "transcript": [
                    {
                        "kind": "tool",
                        "tool_call_id": "c1",
                        "name": "list_files",
                        "status": "running",
                    },
                    {
                        "kind": "thinking",
                        "thinking_id": "t1",
                        "content": "历史会话必须保留的完整思考原文。",
                        "length": len("历史会话必须保留的完整思考原文。"),
                        "summaries": [
                            {"index": 0, "summary": "旧摘要不得重放。", "status": "ready"}
                        ],
                        "summary_status": "completed",
                    },
                ],
            }
            path = store.save_record(record)
            self.assertTrue(path.is_file())

            # 写入一个损坏 JSON 文件，应被跳过而不是崩溃
            (Path(tmp) / "sessions" / "broken12345.json").write_text("{bad", encoding="utf-8")

            loaded = store.load_record("sess12345678")
            assert loaded is not None
            self.assertEqual(loaded["title"], "测试持久化")
            self.assertEqual(loaded["transcript"][0]["status"], "stopped")
            loaded_thinking = loaded["transcript"][1]
            self.assertEqual(
                loaded_thinking["content"], "历史会话必须保留的完整思考原文。"
            )
            self.assertNotIn("summaries", loaded_thinking)
            self.assertNotIn("summary_status", loaded_thinking)
            # 未闭合的 c_unclosed 与 c_tail 应分别补齐，且 c_done 保持原位置
            roles_and_ids = [
                (m.get("role"), m.get("tool_call_id")) for m in loaded["messages"]
            ]
            self.assertEqual(
                roles_and_ids,
                [
                    ("user", None),
                    ("assistant", None),
                    ("tool", "c_done"),
                    ("tool", "c_unclosed"),
                    ("user", None),
                    ("assistant", None),
                    ("tool", "c_tail"),
                ],
            )
            repaired_payload = json.loads(loaded["messages"][3]["content"])
            self.assertFalse(repaired_payload["ok"])
            self.assertEqual(repaired_payload["error"]["code"], "stopped")
            session_obj = Session.from_dict(record)
            self.assertEqual(
                [(m.get("role"), m.get("tool_call_id")) for m in session_obj.messages],
                roles_and_ids,
            )
            self.assertEqual(len(store.list_records()), 1)

            with self.assertRaises(ValueError):
                store.save_record({"id": "../escape"})
            self.assertIsNone(store.load_record("../escape"))

    def test_group_sessions_by_workspace_disambiguates_same_folder_name(self):
        groups = group_sessions_by_workspace(
            [
                {
                    "id": "aaaa1111",
                    "title": "前端旧任务",
                    "workspace": r"C:\Work\teamA\app",
                    "updated_at": "2026-12-12T01:00:00Z",
                    "created_at": "2026-12-12T01:00:00Z",
                },
                {
                    "id": "bbbb2222",
                    "title": "前端新任务",
                    "workspace": r"c:/work/teamA/app",
                    "updated_at": "2026-12-12T03:00:00Z",
                    "created_at": "2026-12-12T03:00:00Z",
                },
                {
                    "id": "cccc3333",
                    "title": "另一组任务",
                    "workspace": r"C:\Work\teamB\app",
                    "updated_at": "2026-12-12T02:00:00Z",
                    "created_at": "2026-12-12T02:00:00Z",
                },
            ]
        )
        self.assertEqual(len(groups), 2)
        # 组间按项目建立时间倒序：teamB（02:00 建组）在上，teamA（01:00 建组，虽有 03:00 会话活动）在下
        self.assertEqual(groups[0]["label"], "teamB/app")
        self.assertEqual(groups[1]["label"], "teamA/app")
        self.assertEqual([item["id"] for item in groups[1]["sessions"]], ["bbbb2222", "aaaa1111"])
        self.assertEqual(
            normalize_workspace_key(r"C:\Work\teamA\app"),
            normalize_workspace_key(r"c:/work/teamA/app"),
        )

    def test_workspace_group_order_uses_creation_desc_and_never_activity(self):
        base = [
            {"id": "a1", "title": "老项目会话1", "workspace": "/ws/old-proj", "created_at": "2026-12-01T08:00:00Z", "updated_at": "2026-12-01T08:00:00Z"},
            {"id": "b1", "title": "新项目会话1", "workspace": "/ws/new-proj", "created_at": "2026-12-10T09:00:00Z", "updated_at": "2026-12-10T09:00:00Z"},
            {"id": "m1", "title": "中间项目会话1", "workspace": "/ws/mid-proj", "created_at": "2026-12-05T09:00:00Z", "updated_at": "2026-12-05T09:00:00Z"},
            {"id": "a2", "title": "老项目后来新增会话", "workspace": "/ws/old-proj", "created_at": "2026-12-20T10:00:00Z", "updated_at": "2026-12-20T10:00:00Z"},
        ]
        groups = group_sessions_by_workspace(base)
        # new-proj 是最晚建立的项目在最上；old-proj 最早建立且 12-20 刚加了新会话，仍在最下
        self.assertEqual([g["label"] for g in groups], ["new-proj", "mid-proj", "old-proj"])
        self.assertEqual(groups[2]["created_at"], "2026-12-01T08:00:00Z")
        # 组内会话仍按最近更新时间倒序
        self.assertEqual([s["id"] for s in groups[2]["sessions"]], ["a2", "a1"])

        # 模拟任务实时更新/结束导致老项目 updated_at 不断刷新，组间顺序保持不变
        for i, day in enumerate((21, 22, 23, 24)):
            base[0]["updated_at"] = f"2026-12-{day}T10:00:00Z"
            base.append({
                "id": f"a-new-{i}", "title": f"老项目新活动{i}", "workspace": "/ws/old-proj",
                "created_at": f"2026-12-{day}T11:00:00Z", "updated_at": f"2026-12-{day}T11:00:00Z",
            })
            again = group_sessions_by_workspace(base)
            self.assertEqual([g["label"] for g in again], ["new-proj", "mid-proj", "old-proj"])

    def test_windows_workspace_paths_use_windows_semantics_on_every_host(self):
        windows_groups = group_sessions_by_workspace(
            [
                {
                    "id": "drive0001",
                    "title": "盘符路径",
                    "workspace": r"C:\Work\teamA\app",
                    "updated_at": "2026-12-12T01:00:00Z",
                    "created_at": "2026-12-12T01:00:00Z",
                },
                {
                    "id": "drive0002",
                    "title": "盘符路径别名",
                    "workspace": r"c:/work/teamA/app/",
                    "updated_at": "2026-12-12T02:00:00Z",
                    "created_at": "2026-12-12T02:00:00Z",
                },
                {
                    "id": "unc00001",
                    "title": "UNC 路径",
                    "workspace": r"\\Server\Share\Project\App",
                    "updated_at": "2026-12-12T03:00:00Z",
                    "created_at": "2026-12-12T03:00:00Z",
                },
                {
                    "id": "unc00002",
                    "title": "UNC 路径别名",
                    "workspace": "//server/share/project/app/",
                    "updated_at": "2026-12-12T04:00:00Z",
                    "created_at": "2026-12-12T04:00:00Z",
                },
            ]
        )

        self.assertEqual(len(windows_groups), 2)
        self.assertEqual(normalize_workspace_key(r"C:\Work\teamA\app"), r"c:\work\teama\app")
        self.assertEqual(
            normalize_workspace_key(r"\\Server\Share\Project\App"),
            normalize_workspace_key("//server/share/project/app/"),
        )
        self.assertEqual(workspace_display_name(r"C:\Work\teamA\app"), "app")
        self.assertEqual(workspace_display_name(r"\\Server\Share\Project\App"), "App")
        self.assertEqual(workspace_display_name("C:\\Work\\teamA\\app\\"), "app")

    def test_posix_workspace_paths_preserve_case_and_normalize_segments(self):
        posix_groups = group_sessions_by_workspace(
            [
                {
                    "id": "posix001",
                    "title": "大写目录",
                    "workspace": "/tmp/Project/./app/",
                    "updated_at": "2026-12-12T01:00:00Z",
                    "created_at": "2026-12-12T01:00:00Z",
                },
                {
                    "id": "posix002",
                    "title": "大写目录别名",
                    "workspace": "/tmp/Project/app",
                    "updated_at": "2026-12-12T02:00:00Z",
                    "created_at": "2026-12-12T02:00:00Z",
                },
                {
                    "id": "posix003",
                    "title": "小写目录",
                    "workspace": "/tmp/project/app",
                    "updated_at": "2026-12-12T03:00:00Z",
                    "created_at": "2026-12-12T03:00:00Z",
                },
            ]
        )

        self.assertEqual(len(posix_groups), 2)
        self.assertNotEqual(
            normalize_workspace_key("/tmp/Project/app"),
            normalize_workspace_key("/tmp/project/app"),
        )
        self.assertEqual(normalize_workspace_key("/tmp/Project/./app/"), "/tmp/Project/app")
        self.assertEqual(normalize_workspace_key("/tmp/Project/team/../app"), "/tmp/Project/app")
        self.assertEqual(normalize_workspace_key("/"), "/")
        self.assertEqual(normalize_workspace_key("  "), "")
        self.assertEqual(workspace_display_name("/tmp/Project/app/"), "app")
        labels = {group["label"] for group in posix_groups}
        self.assertEqual(labels, {"Project/app", "project/app"})

    def test_merge_projects_with_groups_preserves_stable_group_and_session_sorting(self):
        summaries = [
            {
                "id": "sess_a1",
                "workspace": "C:/Work/alpha",
                "created_at": "2026-01-01T00:00:00+00:00",
                "updated_at": "2026-03-01T00:00:00+00:00",
            },
            {
                "id": "sess_b1",
                "workspace": "C:/Work/beta",
                "created_at": "2026-02-01T00:00:00+00:00",
                "updated_at": "2026-02-05T00:00:00+00:00",
            },
        ]
        persisted = [
            {
                "workspace_key": normalize_workspace_key("C:/Work/alpha"),
                "workspace": "C:/Work/alpha",
                "created_at": "2026-04-01T00:00:00+00:00",
            }
        ]
        merged = merge_projects_with_groups(persisted, summaries)
        self.assertEqual(
            [g["workspace_key"] for g in merged],
            [
                normalize_workspace_key("C:/Work/alpha"),
                normalize_workspace_key("C:/Work/beta"),
            ],
        )
        legacy = group_sessions_by_workspace(summaries)
        self.assertEqual(
            [g["workspace_key"] for g in legacy],
            [
                normalize_workspace_key("C:/Work/beta"),
                normalize_workspace_key("C:/Work/alpha"),
            ],
            "纯历史分组排序不被持久化项目创建时间改写",
        )

    def test_clean_session_title_strips_quotes_prefixes_and_truncates(self):
        self.assertEqual(clean_session_title("标题：《检查目录与锁文件》。"), "检查目录与锁文件")
        self.assertEqual(clean_session_title('"部署排查"\n额外解释'), "部署排查")
        self.assertEqual(len(clean_session_title("非常长的会话标题测试" * 5, max_chars=20)), 20)
        with self.assertRaises(ModelError):
            clean_session_title("  \"\"  ")


class TitleGenerationClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_deepseek_generate_title_disables_thinking_mode(self):
        client = DeepSeekClient(
            Settings(
                api_key="test-key",
                base_url="http://127.0.0.1:9/v1",
                model="deepseek-flash",
            )
        )
        captured: dict[str, Any] = {}

        async def fake_create(**kwargs: Any) -> Any:
            captured.update(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="「读取目录并排查锁文件」。")
                    )
                ]
            )

        client._client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create))
        )
        title = await client.generate_title("请帮我查看当前目录的文档和临时锁文件")
        self.assertEqual(title, "读取目录并排查锁文件")
        self.assertEqual(captured["model"], "deepseek-flash")
        self.assertEqual(captured["extra_body"], {"thinking": {"type": "disabled"}})
        self.assertIn("会话标题生成器", captured["messages"][0]["content"])


class TitleRaceAndFallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_user_manual_rename_is_not_overwritten_by_late_auto_title(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            workspace = root / "ws"
            workspace.mkdir()
            store = SessionStore(root / "sessions")
            manager = TaskManager(store=store)
            model = TitleScriptedModel(
                replies=[ModelReply(content="完成。")],
                title_result="较晚到达的自动标题",
                title_delay=0.15,
            )
            task = manager.create_task("帮我检查一下配置文件", str(workspace))
            session_id = manager.session.id
            runner = AgentRunner(
                task=task,
                session=manager.session,
                model=model,
                registry=build_default_registry(),
                on_auto_title=manager.apply_auto_title,
            )

            run_task = asyncio.create_task(runner.run())
            await asyncio.sleep(0.03)
            # 用户在自动标题返回前手动修改标题
            renamed = manager.rename_session(session_id, "我手动指定的标题")
            self.assertEqual(renamed["title_source"], "user")
            await run_task

            self.assertEqual(manager.session.title, "我手动指定的标题")
            self.assertEqual(manager.session.title_source, "user")
            reloaded = store.load_record(session_id)
            assert reloaded is not None
            self.assertEqual(reloaded["title"], "我手动指定的标题")
            self.assertEqual(reloaded["title_source"], "user")

    async def test_title_generation_failure_falls_back_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            workspace = root / "ws"
            workspace.mkdir()
            store = SessionStore(root / "sessions")
            manager = TaskManager(store=store)
            model = TitleScriptedModel(
                replies=[ModelReply(content="任务正常结束。")],
                title_result=ModelError("标题模型超时"),
            )
            task = manager.create_task("检查项目测试并整理结论", str(workspace))
            runner = AgentRunner(
                task=task,
                session=manager.session,
                model=model,
                registry=build_default_registry(),
                on_auto_title=manager.apply_auto_title,
            )
            await runner.run()

            self.assertEqual(task.state.value, "completed")
            self.assertEqual(manager.session.title_source, "fallback")
            self.assertIn("检查项目测试", manager.session.title)


class SessionPersistenceApiTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.ws_a = self.root / "project_alpha"
        self.ws_b = self.root / "project_beta"
        self.ws_a.mkdir()
        self.ws_b.mkdir()
        self.sessions_dir = self.root / "sessions"
        self.settings = Settings(
            api_key="secret",
            base_url="http://127.0.0.1:9/v1",
            model="deepseek-flash",
        )

    def tearDown(self):
        self._tmp.cleanup()

    def wait_terminal(self, client: TestClient, task_id: str, timeout: float = 5.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            state = client.get("/api/state").json()
            task = state.get("task")
            if task and task["task_id"] == task_id and task["status"] in TERMINAL:
                return state
            time.sleep(0.02)
        self.fail("任务超时未结束")

    def test_new_session_binds_workspace_without_persisting_draft(self):
        app = create_app(
            settings=self.settings,
            model=TitleScriptedModel(),
            sessions_dir=self.sessions_dir,
        )
        expected = os.path.realpath(str(self.ws_a))
        with TestClient(app) as client:
            response = client.post(
                "/api/session/new",
                json={"workspace": str(self.ws_a)},
            )
            self.assertEqual(response.status_code, 200)
            payload = response.json()
            self.assertEqual(payload["session"]["workspace"], expected)
            self.assertEqual(payload["workspace"], expected)
            self.assertFalse(payload["session"]["has_content"])
            self.assertEqual(payload["sessions"], [])
            session_files = (
                list(self.sessions_dir.glob("*.json"))
                if self.sessions_dir.exists()
                else []
            )
            self.assertEqual(session_files, [], "新建空草稿不得写入 sessions/*.json")

            # 草稿仍在内存中保持项目 A 绑定，再次读取状态不被其他目录污染
            state = client.get("/api/state").json()
            self.assertEqual(state["session"]["workspace"], expected)
            self.assertEqual(state["workspace"], expected)

    def test_new_session_without_workspace_keeps_existing_default_behavior(self):
        model = TitleScriptedModel(
            replies=[ModelReply(content="兼容回复。")],
            title_result="兼容会话",
        )
        app = create_app(
            settings=self.settings,
            model=model,
            sessions_dir=self.sessions_dir,
        )
        expected_a = os.path.realpath(str(self.ws_a))
        with TestClient(app) as client:
            fresh = client.post("/api/session/new")
            self.assertEqual(fresh.status_code, 200)
            fresh_payload = fresh.json()
            self.assertEqual(fresh_payload["session"]["workspace"], "")
            self.assertIsNone(fresh_payload["workspace"])

            created = client.post(
                "/api/tasks",
                json={"prompt": "兼容性任务", "workspace": str(self.ws_a)},
            )
            self.assertEqual(created.status_code, 202)
            self.wait_terminal(client, created.json()["task_id"])

            reset = client.post("/api/session/new")
            self.assertEqual(reset.status_code, 200)
            payload = reset.json()
            self.assertEqual(payload["session"]["workspace"], "")
            self.assertEqual(payload["workspace"], expected_a)

            blank = client.post("/api/session/new", json={"workspace": "   "})
            self.assertEqual(blank.status_code, 200)
            self.assertEqual(blank.json()["session"]["workspace"], "")

    def test_bound_draft_persists_on_first_message_and_restores_after_restart(self):
        expected_a = os.path.realpath(str(self.ws_a))
        model_1 = TitleScriptedModel(
            replies=[ModelReply(content="首条消息已收到。")],
            title_result="首条消息会话",
        )
        app_1 = create_app(
            settings=self.settings,
            model=model_1,
            sessions_dir=self.sessions_dir,
        )
        with TestClient(app_1) as client:
            draft_payload = client.post(
                "/api/session/new",
                json={"workspace": str(self.ws_a)},
            ).json()
            draft_id = draft_payload["session"]["id"]
            self.assertFalse((self.sessions_dir / f"{draft_id}.json").exists())

            created = client.post(
                "/api/tasks",
                json={"prompt": "首条消息绑定项目", "workspace": str(self.ws_a)},
            )
            self.assertEqual(created.status_code, 202)
            self.assertEqual(created.json()["session"]["id"], draft_id)
            self.wait_terminal(client, created.json()["task_id"])
            self.assertTrue((self.sessions_dir / f"{draft_id}.json").exists())
            saved = json.loads(
                (self.sessions_dir / f"{draft_id}.json").read_text(encoding="utf-8")
            )
            self.assertEqual(saved["workspace"], expected_a)

        model_2 = TitleScriptedModel()
        app_2 = create_app(
            settings=self.settings,
            model=model_2,
            sessions_dir=self.sessions_dir,
        )
        with TestClient(app_2) as client:
            state = client.get(f"/api/state?session_id={draft_id}").json()
            self.assertEqual(state["session"]["id"], draft_id)
            self.assertEqual(state["session"]["workspace"], expected_a)
            self.assertEqual(state["workspace"], expected_a)
            self.assertIn(
                "首条消息已收到。",
                json.dumps(state["session"]["transcript"], ensure_ascii=False),
            )

    def test_select_history_session_keeps_its_own_workspace_over_bound_draft(self):
        expected_a = os.path.realpath(str(self.ws_a))
        expected_b = os.path.realpath(str(self.ws_b))
        model = TitleScriptedModel(
            replies=[ModelReply(content="A 会话回复。")],
            title_result="A 会话",
        )
        app = create_app(
            settings=self.settings,
            model=model,
            sessions_dir=self.sessions_dir,
        )
        with TestClient(app) as client:
            created = client.post(
                "/api/tasks",
                json={"prompt": "在项目 A 建历史会话", "workspace": str(self.ws_a)},
            )
            self.assertEqual(created.status_code, 202)
            session_a_id = created.json()["session"]["id"]
            self.wait_terminal(client, created.json()["task_id"])

            draft = client.post(
                "/api/session/new",
                json={"workspace": str(self.ws_b)},
            )
            self.assertEqual(draft.status_code, 200)
            self.assertEqual(draft.json()["session"]["workspace"], expected_b)
            self.assertEqual(draft.json()["workspace"], expected_b)

            selected = client.post(f"/api/sessions/{session_a_id}/select")
            self.assertEqual(selected.status_code, 200)
            payload = selected.json()
            self.assertEqual(payload["session"]["id"], session_a_id)
            self.assertEqual(payload["session"]["workspace"], expected_a)
            self.assertEqual(payload["workspace"], expected_a)

    def test_multi_workspace_persistence_restart_recovery_and_rename(self):
        # 第一次服务生命周期：在两个不同工作目录各创建一个会话
        model_1 = TitleScriptedModel(
            replies=[ModelReply(content="已记住暗号 ALPHA-99。")],
            title_result="Alpha 暗号会话",
        )
        app_1 = create_app(
            settings=self.settings,
            model=model_1,
            sessions_dir=self.sessions_dir,
        )
        with TestClient(app_1) as client:
            resp_a = client.post(
                "/api/tasks",
                json={"prompt": "记住暗号 ALPHA-99", "workspace": str(self.ws_a)},
            )
            self.assertEqual(resp_a.status_code, 202)
            sess_a_id = resp_a.json()["session"]["id"]
            state_a = self.wait_terminal(client, resp_a.json()["task_id"])
            self.assertEqual(state_a["session"]["title"], "Alpha 暗号会话")
            self.assertEqual(state_a["session"]["title_source"], "auto")
            self.assertEqual(len(model_1.title_calls), 1)

            # 新建会话并切到第二个工作目录
            self.assertEqual(client.post("/api/session/new").status_code, 200)
            model_1.replies.append(ModelReply(content="Beta 目录检查完毕。"))
            model_1.title_result = "Beta 目录检查"
            resp_b = client.post(
                "/api/tasks",
                json={"prompt": "检查 Beta 目录", "workspace": str(self.ws_b)},
            )
            self.assertEqual(resp_b.status_code, 202)
            sess_b_id = resp_b.json()["session"]["id"]
            self.wait_terminal(client, resp_b.json()["task_id"])

            # 手动修改会话 A 的标题
            rename_resp = client.patch(
                f"/api/sessions/{sess_a_id}",
                json={"title": "我的自定义 Alpha 标题"},
            )
            self.assertEqual(rename_resp.status_code, 200)
            self.assertEqual(rename_resp.json()["session"]["title"], "我的自定义 Alpha 标题")
            self.assertEqual(rename_resp.json()["session"]["title_source"], "user")

            # 按工作目录应分为两组
            groups = rename_resp.json()["workspace_groups"]
            self.assertEqual(len(groups), 2)
            labels = {group["label"] for group in groups}
            self.assertEqual(labels, {"project_alpha", "project_beta"})

        # 模拟重启软件：用同一个 sessions_dir 创建全新的 FastAPI 应用实例
        model_2 = TitleScriptedModel(
            replies=[ModelReply(content="上一轮暗号是 ALPHA-99。")],
            title_result="不应再触发的新标题",
        )
        app_2 = create_app(
            settings=self.settings,
            model=model_2,
            sessions_dir=self.sessions_dir,
        )
        with TestClient(app_2) as client:
            initial = client.get("/api/state").json()
            # 启动后侧栏已有两个工作目录分类
            self.assertEqual(len(initial["workspace_groups"]), 2)
            self.assertEqual(len(initial["sessions"]), 2)

            # 切回会话 A，验证标题、工作目录与历史记录均完整恢复
            selected = client.post(f"/api/sessions/{sess_a_id}/select")
            self.assertEqual(selected.status_code, 200)
            payload = selected.json()
            self.assertEqual(payload["session"]["id"], sess_a_id)
            self.assertEqual(payload["session"]["title"], "我的自定义 Alpha 标题")
            self.assertEqual(payload["session"]["workspace"], str(self.ws_a))
            self.assertEqual(len(payload["session"]["transcript"]), 2)

            # 在恢复后的会话 A 中续聊，确认历史上下文完整传给模型，且不再重复生成标题
            follow = client.post(
                "/api/tasks",
                json={"prompt": "我之前让你记的暗号是什么？", "workspace": str(self.ws_a)},
            )
            self.assertEqual(follow.status_code, 202)
            self.wait_terminal(client, follow.json()["task_id"])

            sent_messages = model_2.stream_calls[0]
            self.assertTrue(
                any(
                    m.get("role") == "user" and "ALPHA-99" in str(m.get("content"))
                    for m in sent_messages
                )
            )
            self.assertEqual(model_2.title_calls, [])

            # 删除会话 B，验证磁盘文件也被移除
            deleted = client.delete(f"/api/sessions/{sess_b_id}")
            self.assertEqual(deleted.status_code, 200)
            self.assertEqual(len(deleted.json()["sessions"]), 1)
            self.assertFalse((self.sessions_dir / f"{sess_b_id}.json").exists())

            # 空白标题和不存在会话的错误码校验
            self.assertEqual(
                client.patch(f"/api/sessions/{sess_a_id}", json={"title": "   "}).status_code,
                422,
            )
            self.assertEqual(
                client.post("/api/sessions/nonexistent123/select").status_code,
                404,
            )


if __name__ == "__main__":
    unittest.main()

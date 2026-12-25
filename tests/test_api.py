"""HTTP API、SSE 与安全边界测试。"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.agent import build_system_prompt
from app.config import Settings
from app.main import create_app
from app.model import ModelReply
from app.schemas import ToolCallRequest
from app.subagents import build_subagent_system_prompt


TERMINAL = {"completed", "failed", "stopped"}


class ScriptedModel:
    def __init__(self, replies: list[ModelReply] | None = None) -> None:
        self.replies = list(replies or [])
        self.calls: list[list[dict[str, Any]]] = []

    async def stream(self, messages, tools, on_reasoning_delta=None):
        self.calls.append(copy.deepcopy(messages))
        if not self.replies:
            return ModelReply(content="默认回复。")
        reply = self.replies.pop(0)
        if reply.reasoning_content and on_reasoning_delta is not None:
            await on_reasoning_delta(reply.reasoning_content)
        return reply

    async def summarize(self, text, max_chars):
        return "思考摘要。"


class BlockingModel:
    def __init__(self) -> None:
        self.started = threading.Event()

    async def stream(self, messages, tools, on_reasoning_delta=None):
        self.started.set()
        await asyncio.Event().wait()

    async def summarize(self, text, max_chars):
        return "思考摘要。"


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.workspace = str(Path(self._tmp.name).resolve())
        (Path(self.workspace) / "demo.txt").write_text("demo", encoding="utf-8")
        self.settings = Settings(
            api_key="test-secret-key-value",
            base_url="http://127.0.0.1:9/v1",
            model="deepseek-chat",
        )

    def tearDown(self):
        self._tmp.cleanup()

    def make_client(self, model) -> TestClient:
        app = create_app(
            settings=self.settings,
            model=model,
            sessions_dir=Path(self._tmp.name) / "sessions",
        )
        return TestClient(app)

    def wait_for_terminal(self, client: TestClient, task_id: str, timeout: float = 6.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            state = client.get("/api/state").json()
            task = state.get("task")
            if task and task["task_id"] == task_id and task["status"] in TERMINAL:
                return state
            time.sleep(0.02)
        self.fail("任务未在预期时间内进入终态")

    def test_page_and_state_do_not_leak_api_key(self):
        model = ScriptedModel()
        with self.make_client(model) as client:
            page = client.get("/")
            self.assertEqual(page.status_code, 200)
            self.assertIn("<title>Astra · 本地工作台</title>", page.text)
            self.assertIn("Astra", page.text)
            self.assertNotIn("MyAgent", page.text)
            self.assertNotIn("test-secret-key-value", page.text)

            state = client.get("/api/state")
            self.assertEqual(state.status_code, 200)
            payload = state.json()
            self.assertEqual(payload["model"], "deepseek-chat")
            self.assertEqual(len(payload["tools"]), 11)
            self.assertEqual(payload["subagents"], [])
            self.assertEqual(payload["session"]["transcript"], [])
            self.assertIsNone(payload["task"])
            self.assertNotIn("test-secret-key-value", state.text)
            self.assertNotIn("DEEPSEEK_API_KEY", state.text)
            self.assertNotIn("127.0.0.1:9", state.text)

    def test_application_metadata_and_agent_identity_use_astra(self):
        with self.make_client(ScriptedModel()) as client:
            self.assertEqual(client.app.title, "Astra")
        for prompt in (
            build_system_prompt(self.workspace),
            build_subagent_system_prompt(self.workspace),
        ):
            with self.subTest(prompt=prompt[:30]):
                self.assertTrue(prompt.startswith("你是 Astra"), prompt[:80])
                self.assertNotIn("MyAgent", prompt)

    def test_page_exposes_two_independent_auxiliary_model_choices(self):
        with self.make_client(ScriptedModel()) as client:
            page = client.get("/")
            self.assertEqual(page.status_code, 200)
            self.assertIn("压缩模型", page.text)
            self.assertIn("标题模型", page.text)
            self.assertNotIn("思考摘要模型", page.text)
            self.assertNotIn("summaryModelList", page.text)
            self.assertIn("compactionModelList", page.text)
            self.assertIn("titleModelList", page.text)

    def test_static_assets_are_served(self):
        with self.make_client(ScriptedModel()) as client:
            css = client.get("/static/styles.css")
            md = client.get("/static/markdown.js")
            js = client.get("/static/app.js")
            self.assertEqual(css.status_code, 200)
            self.assertEqual(md.status_code, 200)
            self.assertEqual(js.status_code, 200)
            self.assertEqual(css.headers.get("cache-control"), "no-store")
            self.assertEqual(md.headers.get("cache-control"), "no-store")
            self.assertEqual(js.headers.get("cache-control"), "no-store")
            self.assertIn("--accent", css.text)
            self.assertIn("AstraMarkdown", md.text)
            self.assertIn("/api/tasks", js.text)
            self.assertIn("EventSource", js.text)

    def test_index_injects_content_hash_versions_to_bust_webview_cache(self):
        with self.make_client(ScriptedModel()) as client:
            page = client.get("/")
            self.assertEqual(page.status_code, 200)
            self.assertEqual(page.headers.get("cache-control"), "no-store")
            for asset in ("styles.css", "markdown.js", "app.js"):
                self.assertRegex(
                    page.text,
                    rf'"/static/{asset}\?v=[0-9a-f]{{12}}"',
                )

    def test_submit_task_completes_with_tool_loop(self):
        model = ScriptedModel(
            [
                ModelReply(
                    content=None,
                    tool_calls=[
                        ToolCallRequest(
                            id="call_1",
                            name="list_files",
                            arguments='{"path":"."}',
                        )
                    ],
                ),
                ModelReply(content="目录里有一个 demo.txt。"),
            ]
        )
        with self.make_client(model) as client:
            response = client.post(
                "/api/tasks",
                json={"prompt": "看看目录", "workspace": self.workspace},
            )
            self.assertEqual(response.status_code, 202)
            task_id = response.json()["task_id"]

            state = self.wait_for_terminal(client, task_id)
            self.assertEqual(state["task"]["status"], "completed")
            transcript = state["session"]["transcript"]
            self.assertEqual(transcript[0]["kind"], "user")
            self.assertTrue(any(item["kind"] == "tool" for item in transcript))
            self.assertEqual(transcript[-1]["kind"], "assistant")
            self.assertIn("demo.txt", json.dumps(transcript, ensure_ascii=False))

    def test_follow_up_task_keeps_session_transcript(self):
        model = ScriptedModel(
            [
                ModelReply(content="第一次任务完成。"),
                ModelReply(content="第二次任务完成。"),
            ]
        )
        with self.make_client(model) as client:
            first = client.post(
                "/api/tasks",
                json={"prompt": "第一个任务", "workspace": self.workspace},
            )
            self.wait_for_terminal(client, first.json()["task_id"])

            second = client.post(
                "/api/tasks",
                json={"prompt": "第二个任务", "workspace": self.workspace},
            )
            self.assertEqual(second.status_code, 202)
            state = self.wait_for_terminal(client, second.json()["task_id"])

            kinds = [item["kind"] for item in state["session"]["transcript"]]
            self.assertEqual(kinds, ["user", "assistant", "user", "assistant"])
            self.assertEqual(
                state["session"]["transcript"][0]["content"], "第一个任务"
            )
            self.assertEqual(
                state["session"]["transcript"][-1]["content"], "第二次任务完成。"
            )

    def test_sse_stream_contains_expected_events(self):
        model = ScriptedModel(
            [
                ModelReply(
                    content=None,
                    tool_calls=[
                        ToolCallRequest(
                            id="call_1",
                            name="read_file",
                            arguments='{"path":"demo.txt"}',
                        )
                    ],
                ),
                ModelReply(content="读取完成。"),
            ]
        )
        with self.make_client(model) as client:
            response = client.post(
                "/api/tasks",
                json={"prompt": "读取 demo.txt", "workspace": self.workspace},
            )
            task_id = response.json()["task_id"]
            events = []
            with client.stream(
                "GET", f"/api/tasks/{task_id}/events"
            ) as stream:
                self.assertEqual(stream.status_code, 200)
                self.assertTrue(
                    stream.headers["content-type"].startswith("text/event-stream")
                )
                for line in stream.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line[len("data: "):])
                    events.append(event)
                    if event["type"] in ("task.completed", "task.failed", "task.stopped"):
                        break

            types = [event["type"] for event in events]
            self.assertIn("task.state", types)
            self.assertIn("tool.started", types)
            self.assertIn("tool.finished", types)
            self.assertIn("model.message", types)
            self.assertEqual(types[-1], "task.completed")
            for event in events:
                self.assertEqual(
                    set(event),
                    {"type", "task_id", "timestamp", "data"},
                )

    def test_sse_stream_contains_thinking_events(self):
        reasoning = "我先检查目录结构，确认可以读取的文件。" * 40
        model = ScriptedModel(
            [
                ModelReply(
                    content=None,
                    reasoning_content=reasoning,
                    tool_calls=[
                        ToolCallRequest(
                            id="call_1",
                            name="read_file",
                            arguments='{"path":"demo.txt"}',
                        )
                    ],
                ),
                ModelReply(content="读取完成。"),
            ]
        )
        with self.make_client(model) as client:
            response = client.post(
                "/api/tasks",
                json={"prompt": "读取 demo.txt", "workspace": self.workspace},
            )
            task_id = response.json()["task_id"]
            events = []
            with client.stream("GET", f"/api/tasks/{task_id}/events") as stream:
                for line in stream.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line[len("data: "):])
                    events.append(event)
                    if event["type"] in ("task.completed", "task.failed", "task.stopped"):
                        break

            types = [event["type"] for event in events]
            for thinking_event in (
                "model.thinking.started",
                "model.thinking.delta",
                "model.thinking.finished",
            ):
                self.assertIn(thinking_event, types)

            state = client.get("/api/state").json()
            thinkings = [
                item
                for item in state["session"]["transcript"]
                if item["kind"] == "thinking"
            ]
            self.assertEqual(len(thinkings), 1)
            self.assertEqual(thinkings[0]["content"], reasoning)
            self.assertNotIn("model.thinking.summary", types)
            self.assertFalse(thinkings[0].get("summaries"))

    def test_conflict_stop_and_reset(self):
        model = BlockingModel()
        with self.make_client(model) as client:
            first = client.post(
                "/api/tasks",
                json={"prompt": "阻塞任务", "workspace": self.workspace},
            )
            self.assertEqual(first.status_code, 202)
            task_id = first.json()["task_id"]
            first_session_id = first.json()["session"]["id"]
            self.assertTrue(model.started.wait(timeout=3))

            conflict = client.post(
                "/api/tasks",
                json={"prompt": "第二个任务", "workspace": self.workspace},
            )
            self.assertEqual(conflict.status_code, 409)
            self.assertIn("正在运行", conflict.json()["detail"])

            # 允许在有任务运行时新建空白草稿，原会话继续在后台运行
            reset_while_running = client.post("/api/session/new")
            self.assertEqual(reset_while_running.status_code, 200)
            reset_state = reset_while_running.json()
            self.assertIsNone(reset_state["task"])
            self.assertEqual(reset_state["running_count"], 1)
            self.assertTrue(reset_state["any_running"])

            stopped = client.post(f"/api/tasks/{task_id}/stop")
            self.assertEqual(stopped.status_code, 200)
            self.assertTrue(stopped.json()["stop_requested"])

            # 切回原会话等待进入终态
            client.post(f"/api/sessions/{first_session_id}/select")
            state = self.wait_for_terminal(client, task_id)
            self.assertEqual(state["task"]["status"], "stopped")

            reset = client.post("/api/session/new")
            self.assertEqual(reset.status_code, 200)
            state = client.get("/api/state").json()
            self.assertIsNone(state["task"])
            self.assertEqual(state["session"]["transcript"], [])

    def test_new_session_workspace_validation_and_compat(self):
        with self.make_client(ScriptedModel()) as client:
            expected = os.path.realpath(self.workspace)
            ok = client.post(
                "/api/session/new",
                json={"workspace": self.workspace},
            )
            self.assertEqual(ok.status_code, 200)
            payload = ok.json()
            self.assertEqual(payload["session"]["workspace"], expected)
            self.assertEqual(payload["workspace"], expected)
            draft_id = payload["session"]["id"]

            relative = client.post(
                "/api/session/new",
                json={"workspace": "relative/dir"},
            )
            self.assertEqual(relative.status_code, 400)
            self.assertIn("工作目录", relative.json()["detail"])

            missing = client.post(
                "/api/session/new",
                json={"workspace": str(Path(self._tmp.name) / "missing")},
            )
            self.assertEqual(missing.status_code, 400)
            self.assertIn("工作目录", missing.json()["detail"])

            state = client.get("/api/state").json()
            self.assertEqual(state["session"]["id"], draft_id)
            self.assertEqual(state["session"]["workspace"], expected)

            compat = client.post("/api/session/new")
            self.assertEqual(compat.status_code, 200)
            self.assertEqual(compat.json()["session"]["workspace"], "")

    def test_projects_api_and_state_contract(self):
        with self.make_client(ScriptedModel()) as client:
            state = client.get("/api/state").json()
            self.assertIsInstance(state.get("projects"), list)
            self.assertIn("active_project_key", state)

            added = client.post("/api/projects", json={"workspace": self.workspace})
            self.assertEqual(added.status_code, 200)
            project = added.json()["project"]
            self.assertEqual(project["sessions"], [])

            selected = client.post(
                "/api/projects/select",
                json={"workspace_key": project["workspace_key"]},
            )
            self.assertEqual(selected.status_code, 200)
            payload = selected.json()
            self.assertEqual(
                payload["active_project_key"], project["workspace_key"]
            )
            self.assertEqual(payload["session"]["workspace"], os.path.realpath(self.workspace))
            self.assertFalse(payload["session"]["has_content"])
            self.assertFalse(
                (Path(self._tmp.name) / "sessions" / f"{payload['session']['id']}.json").exists()
            )

    def test_invalid_workspace_is_rejected(self):
        with self.make_client(ScriptedModel()) as client:
            relative = client.post(
                "/api/tasks",
                json={"prompt": "任务", "workspace": "relative/dir"},
            )
            self.assertEqual(relative.status_code, 400)
            missing = client.post(
                "/api/tasks",
                json={
                    "prompt": "任务",
                    "workspace": str(Path(self._tmp.name) / "missing"),
                },
            )
            self.assertEqual(missing.status_code, 400)
            self.assertIn("工作目录", missing.json()["detail"])

            blank = client.post(
                "/api/tasks", json={"prompt": "   ", "workspace": self.workspace}
            )
            self.assertEqual(blank.status_code, 422)

    def test_missing_model_config_returns_readable_error(self):
        app = create_app(
            settings=Settings(),
            model=None,
            sessions_dir=Path(self._tmp.name) / "sessions",
        )
        with TestClient(app) as client:
            state = client.get("/api/state").json()
            self.assertIn("DEEPSEEK_API_KEY", state["config_error"])
            response = client.post(
                "/api/tasks",
                json={"prompt": "任务", "workspace": self.workspace},
            )
            self.assertEqual(response.status_code, 503)
            self.assertIn("DEEPSEEK_API_KEY", response.json()["detail"])

    def test_request_body_limit(self):
        with self.make_client(ScriptedModel()) as client:
            huge = (
                '{"prompt":"'
                + "x" * (2 * 1024 * 1024 + 100)
                + '","workspace":'
                + json.dumps(self.workspace)
                + "}"
            )
            response = client.post(
                "/api/tasks",
                content=huge.encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            self.assertEqual(response.status_code, 413)

    def test_unknown_task_endpoints(self):
        with self.make_client(ScriptedModel()) as client:
            self.assertEqual(
                client.get("/api/tasks/not-exist/events").status_code, 404
            )
            self.assertEqual(
                client.post("/api/tasks/not-exist/stop").status_code, 404
            )

    def test_last_event_id_resumes_stream(self):
        model = ScriptedModel([ModelReply(content="完成。")])
        with self.make_client(model) as client:
            response = client.post(
                "/api/tasks",
                json={"prompt": "任务", "workspace": self.workspace},
            )
            task_id = response.json()["task_id"]
            self.wait_for_terminal(client, task_id)
            state = client.get("/api/state").json()
            last_index = state["task"]["event_count"] - 2
            events = []
            with client.stream(
                "GET",
                f"/api/tasks/{task_id}/events",
                headers={"Last-Event-ID": str(last_index)},
            ) as stream:
                for line in stream.iter_lines():
                    if line.startswith("data: "):
                        events.append(json.loads(line[len("data: "):]))
            self.assertEqual(events[-1]["type"], "task.completed")
            self.assertLessEqual(len(events), 2)

    def test_workspace_image_file_endpoint_serves_images_and_blocks_escapes(self):
        import base64

        png_bytes = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
        )
        plots_dir = Path(self.workspace) / "experiment_outputs"
        plots_dir.mkdir(parents=True, exist_ok=True)
        img_path = plots_dir / "plot.png"
        img_path.write_bytes(png_bytes)
        (Path(self.workspace) / ".env").write_text("SECRET=1\n", encoding="utf-8")
        (Path(self.workspace) / "evil.svg").write_text("<svg onload='alert(1)'/>", encoding="utf-8")
        outside = Path(self._tmp.name) / "outside.png"
        outside.write_bytes(png_bytes)

        with self.make_client(ScriptedModel()) as client:
            ok = client.get(
                "/api/workspace/file",
                params={"path": "experiment_outputs/plot.png", "workspace": self.workspace, "v": "1"},
            )
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(ok.headers.get("content-type"), "image/png")
            self.assertEqual(ok.headers.get("x-content-type-options"), "nosniff")
            self.assertIn("no-store", ok.headers.get("cache-control", ""))
            self.assertNotIn("etag", ok.headers)
            self.assertNotIn("last-modified", ok.headers)
            self.assertEqual(ok.content, png_bytes)

            # 原地覆盖同名图片后立即可读到新字节
            new_png_bytes = base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAYAAABytg0kAAAAEklEQVR42mNk+M9QzwAEjAwMAC6GAwH4x4nXAAAAAElFTkSuQmCC"
            )
            img_path.write_bytes(new_png_bytes)
            refreshed = client.get(
                "/api/workspace/file",
                params={"path": "experiment_outputs/plot.png", "workspace": self.workspace, "v": "2"},
            )
            self.assertEqual(refreshed.status_code, 200)
            self.assertEqual(refreshed.content, new_png_bytes)
            self.assertNotEqual(refreshed.content, png_bytes)

            traversal = client.get(
                "/api/workspace/file",
                params={"path": "../outside.png", "workspace": self.workspace},
            )
            self.assertEqual(traversal.status_code, 403)

            env_resp = client.get(
                "/api/workspace/file",
                params={"path": ".env", "workspace": self.workspace},
            )
            self.assertEqual(env_resp.status_code, 415)

            svg_resp = client.get(
                "/api/workspace/file",
                params={"path": "evil.svg", "workspace": self.workspace},
            )
            self.assertEqual(svg_resp.status_code, 415)

            missing = client.get(
                "/api/workspace/file",
                params={"path": "missing.png", "workspace": self.workspace},
            )
            self.assertEqual(missing.status_code, 404)

    def test_assistant_image_snapshots_preserve_per_turn_versions(self):
        import base64

        red_png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
        )
        blue_png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAYAAABytg0kAAAAEklEQVR42mNk+M9QzwAEjAwMAC6GAwH4x4nXAAAAAElFTkSuQmCC"
        )
        plot_path = Path(self.workspace) / "plot.png"
        plot_path.write_bytes(red_png)

        model = ScriptedModel(
            [
                ModelReply(content="第一轮红图：\n\n![实验图](plot.png)"),
                ModelReply(content="第二轮蓝图：\n\n![实验图](plot.png)"),
            ]
        )
        with self.make_client(model) as client:
            r1 = client.post(
                "/api/tasks",
                json={"prompt": "第一轮", "workspace": self.workspace},
            )
            self.assertEqual(r1.status_code, 202)
            state1 = self.wait_for_terminal(client, r1.json()["task_id"])

            # 覆盖为蓝图后再发起第二轮
            plot_path.write_bytes(blue_png)
            r2 = client.post(
                "/api/tasks",
                json={"prompt": "第二轮", "workspace": self.workspace},
            )
            self.assertEqual(r2.status_code, 202)
            state2 = self.wait_for_terminal(client, r2.json()["task_id"])

            assistants = [
                item
                for item in state2["session"]["transcript"]
                if item.get("kind") == "assistant"
            ]
            self.assertEqual(len(assistants), 2)
            snap1 = assistants[0]["image_snapshots"]["plot.png"]
            snap2 = assistants[1]["image_snapshots"]["plot.png"]
            self.assertTrue(snap1.startswith("/api/attachments/"))
            self.assertTrue(snap2.startswith("/api/attachments/"))
            self.assertNotEqual(snap1, snap2)

            resp1 = client.get(snap1)
            resp2 = client.get(snap2)
            self.assertEqual(resp1.status_code, 200)
            self.assertEqual(resp2.status_code, 200)
            self.assertEqual(resp1.content, red_png)
            self.assertEqual(resp2.content, blue_png)

            # 第二轮传给模型的历史消息保持原始 Markdown 不被改写
            self.assertEqual(len(model.calls), 2)
            second_call_assistants = [
                m for m in model.calls[1] if m.get("role") == "assistant"
            ]
            self.assertEqual(
                second_call_assistants[0]["content"],
                "第一轮红图：\n\n![实验图](plot.png)",
            )


if __name__ == "__main__":
    unittest.main()

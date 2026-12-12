"""后台长时间命令、read_file 图片读取、图片附件上传预览与多模态 Agent 闭环测试。"""

from __future__ import annotations

import asyncio
import base64
import copy
import json
import struct
import sys
import tempfile
import time
import unittest
import zlib
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.attachments import AttachmentError, AttachmentStore, detect_image_info
from app.background_jobs import BackgroundJobManager
from app.config import Settings
from app.main import create_app
from app.model import ModelReply
from app.schemas import ToolCallRequest
from app.tools.base import ToolContext
from app.tools.registry import build_default_registry


def make_test_png(width: int = 4, height: int = 3, rgb: tuple[int, int, int] = (220, 40, 60)) -> bytes:
    """用纯标准库构造合法 PNG 图片字节，零外部依赖。"""
    sig = b"\x89PNG\r\n\x1a\n"

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    row = b"\x00" + bytes(rgb) * width
    raw = row * height
    idat = zlib.compress(raw)
    return sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


class RecordingMultimodalModel:
    """记录每轮模型收到的 messages（含多模态 image_url）的假模型。"""

    def __init__(self, replies: list[ModelReply]) -> None:
        self.replies = list(replies)
        self.calls: list[list[dict[str, Any]]] = []

    async def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        on_reasoning_delta=None,
        on_content_delta=None,
    ) -> ModelReply:
        self.calls.append(copy.deepcopy(messages))
        reply = self.replies.pop(0) if self.replies else ModelReply(content="完成。")
        if reply.content and on_content_delta is not None:
            await on_content_delta(reply.content)
        return reply

    async def summarize(self, text: str, max_chars: int) -> str:
        return "思考摘要。"


class AttachmentAndReadImageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.workspace = self.root / "ws"
        self.workspace.mkdir()
        self.store = AttachmentStore(self.root / "attachments")
        self.registry = build_default_registry()

    def tearDown(self):
        self._tmp.cleanup()

    def test_detect_and_store_png_image(self):
        png = make_test_png(16, 12)
        detected = detect_image_info(png)
        self.assertEqual(detected, ("image/png", ".png", 16, 12))

        info = self.store.save_bytes(png, filename="chart.png")
        self.assertEqual(info.mime_type, "image/png")
        self.assertEqual(info.width, 16)
        self.assertEqual(info.height, 12)
        self.assertTrue(info.url.startswith("/api/attachments/img_"))

        data_uri = self.store.to_data_uri(info.id)
        self.assertIsNotNone(data_uri)
        assert data_uri is not None
        self.assertTrue(data_uri.startswith("data:image/png;base64,"))

    def test_invalid_image_bytes_rejected(self):
        with self.assertRaises(AttachmentError):
            self.store.save_bytes(b"not an image at all", filename="fake.png")

    async def test_read_file_reads_image_and_respects_workspace_boundary(self):
        img_path = self.workspace / "diagram.png"
        img_path.write_bytes(make_test_png(32, 24))

        result = await self.registry.execute(
            "read_file",
            {"path": "diagram.png"},
            ToolContext(workspace=str(self.workspace), attachment_store=self.store),
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.data["kind"], "image")
        self.assertEqual(result.data["mime_type"], "image/png")
        self.assertEqual(result.data["width"], 32)
        self.assertEqual(result.data["height"], 24)
        self.assertTrue(result.data["attachment_id"])
        self.assertTrue(result.data["url"].startswith("/api/attachments/"))

        # 伪造扩展名的损坏图片返回结构化错误
        (self.workspace / "broken.png").write_text("plain text", encoding="utf-8")
        broken = await self.registry.execute(
            "read_file",
            {"path": "broken.png"},
            ToolContext(workspace=str(self.workspace), attachment_store=self.store),
        )
        self.assertFalse(broken.ok)
        self.assertEqual(broken.error.code, "invalid_image")

        # 越界路径依然被拦截
        escape = await self.registry.execute(
            "read_file",
            {"path": "../escape.png"},
            ToolContext(workspace=str(self.workspace), attachment_store=self.store),
        )
        self.assertFalse(escape.ok)
        self.assertEqual(escape.error.code, "path_outside_workspace")


class BackgroundJobToolsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.workspace = self.root / "ws"
        self.workspace.mkdir()
        self.job_manager = BackgroundJobManager(self.root / "jobs")
        self.registry = build_default_registry()

    async def asyncTearDown(self):
        await self.job_manager.stop_all()
        self._tmp.cleanup()

    async def test_background_command_lifecycle_start_status_and_stop(self):
        py = sys.executable
        cmd = (
            f'"{py}" -u -c "import time; '
            "print('TRAIN_START', flush=True); "
            "time.sleep(20); "
            "print('TRAIN_END', flush=True)\""
        )
        ctx = ToolContext(workspace=str(self.workspace), job_manager=self.job_manager)
        started = await self.registry.execute(
            "run_command",
            {"command": cmd, "background": True, "initial_wait_seconds": 1.0},
            ctx,
        )
        self.assertTrue(started.ok, started.error)
        self.assertTrue(started.data["background"])
        self.assertEqual(started.data["status"], "running")
        job_id = started.data["job_id"]
        self.assertTrue(job_id.startswith("job_"))

        # 等待初始日志写入并用 command_status 校验
        deadline = time.monotonic() + 5.0
        output = started.data.get("output", "")
        while "TRAIN_START" not in output and time.monotonic() < deadline:
            await asyncio.sleep(0.15)
            st = await self.registry.execute(
                "command_status", {"job_id": job_id, "tail_lines": 50}, ctx
            )
            self.assertTrue(st.ok)
            output = st.data["output"]
        self.assertIn("TRAIN_START", output)

        # 不传 job_id 返回后台任务列表
        listed = await self.registry.execute("command_status", {}, ctx)
        self.assertTrue(listed.ok)
        self.assertEqual(listed.data["total"], 1)
        self.assertEqual(listed.data["jobs"][0]["job_id"], job_id)

        # 终止后台任务
        stopped = await self.registry.execute("stop_command", {"job_id": job_id}, ctx)
        self.assertTrue(stopped.ok)
        self.assertEqual(stopped.data["status"], "stopped")


class MultimodalAndJobsApiTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.workspace = self.root / "ws"
        self.workspace.mkdir()
        self.settings = Settings(
            api_key="test-key",
            base_url="http://127.0.0.1:9/v1",
            model="deepseek-flash",
        )

    def tearDown(self):
        self._tmp.cleanup()

    def _wait_terminal(self, client: TestClient, task_id: str, timeout: float = 6.0) -> dict[str, Any]:
        deadline = time.time() + timeout
        while time.time() < deadline:
            state = client.get("/api/state").json()
            task = state.get("task")
            if task and task["task_id"] == task_id and task["status"] in ("completed", "failed", "stopped"):
                return state
            time.sleep(0.02)
        self.fail("任务未在预期时间内完成")

    def test_upload_preview_send_image_and_read_file_image_end_to_end(self):
        (self.workspace / "plot.png").write_bytes(make_test_png(20, 15))
        model = RecordingMultimodalModel(
            [
                ModelReply(
                    content=None,
                    tool_calls=[
                        ToolCallRequest(
                            id="call_img",
                            name="read_file",
                            arguments='{"path":"plot.png"}',
                        )
                    ],
                ),
                ModelReply(content="我已经看到了你发的图片和 plot.png。"),
            ]
        )
        sessions_dir = self.root / "sessions"
        app = create_app(
            settings=self.settings,
            model=model,
            sessions_dir=sessions_dir,
            config_file=self.root / "config.json",
            attachments_dir=self.root / "attachments",
            jobs_dir=self.root / "jobs",
        )
        with TestClient(app) as client:
            png = make_test_png(12, 8)
            # 1) 原始二进制上传图片并获取预览
            up = client.post(
                "/api/attachments",
                content=png,
                headers={"Content-Type": "image/png", "X-Filename": "user_shot.png"},
            )
            self.assertEqual(up.status_code, 201)
            att = up.json()
            self.assertEqual(att["filename"], "user_shot.png")
            self.assertEqual(att["width"], 12)
            self.assertEqual(att["height"], 8)

            fetched = client.get(att["url"])
            self.assertEqual(fetched.status_code, 200)
            self.assertEqual(fetched.headers["content-type"], "image/png")
            self.assertEqual(fetched.content, png)

            # 2) 支持 JSON base64 上传，非法数据返回 400
            up_b64 = client.post(
                "/api/attachments",
                json={
                    "filename": "second.png",
                    "data_base64": base64.b64encode(png).decode("ascii"),
                },
            )
            self.assertEqual(up_b64.status_code, 201)
            bad_up = client.post(
                "/api/attachments",
                content=b"plain text",
                headers={"Content-Type": "image/png"},
            )
            self.assertEqual(bad_up.status_code, 400)

            # 3) 仅发图片（prompt 为空）提交任务并触发 read_file 读取工作目录图片
            resp = client.post(
                "/api/tasks",
                json={
                    "prompt": "",
                    "workspace": str(self.workspace),
                    "attachments": [att["id"]],
                },
            )
            self.assertEqual(resp.status_code, 202)
            task_id = resp.json()["task_id"]
            state = self._wait_terminal(client, task_id)
            self.assertEqual(state["task"]["status"], "completed")

            # 第一轮发往模型时携带用户上传图片的 image_url
            first_user_msg = model.calls[0][1]
            self.assertIsInstance(first_user_msg["content"], list)
            img_parts = [p for p in first_user_msg["content"] if p.get("type") == "image_url"]
            self.assertEqual(len(img_parts), 1)
            self.assertTrue(img_parts[0]["image_url"]["url"].startswith("data:image/png;base64,"))

            # 第二轮发往模型时携带 read_file 读取出的 plot.png 多模态消息
            second_call = model.calls[1]
            self.assertEqual(second_call[-1]["role"], "user")
            self.assertIsInstance(second_call[-1]["content"], list)
            read_img_parts = [p for p in second_call[-1]["content"] if p.get("type") == "image_url"]
            self.assertEqual(len(read_img_parts), 1)

            # 落盘的 session JSON 不含膨胀的原始 base64 字符串
            saved_files = list(sessions_dir.glob("*.json"))
            self.assertEqual(len(saved_files), 1)
            saved_text = saved_files[0].read_text(encoding="utf-8")
            self.assertNotIn("data:image/png;base64,", saved_text)
            self.assertIn(att["id"], saved_text)

    def test_background_jobs_http_endpoints(self):
        py = sys.executable
        cmd = f'"{py}" -u -c "import time; print(\'BG_HTTP_OK\', flush=True); time.sleep(20)"'
        model = RecordingMultimodalModel(
            [
                ModelReply(
                    content=None,
                    tool_calls=[
                        ToolCallRequest(
                            id="call_bg",
                            name="run_command",
                            arguments=json.dumps(
                                {"command": cmd, "background": True, "initial_wait_seconds": 0.8}
                            ),
                        )
                    ],
                ),
                ModelReply(content="后台命令已启动。"),
            ]
        )
        app = create_app(
            settings=self.settings,
            model=model,
            sessions_dir=self.root / "sessions",
            config_file=self.root / "config.json",
            attachments_dir=self.root / "attachments",
            jobs_dir=self.root / "jobs",
        )
        with TestClient(app) as client:
            resp = client.post(
                "/api/tasks",
                json={"prompt": "后台运行", "workspace": str(self.workspace)},
            )
            self.assertEqual(resp.status_code, 202)
            state = self._wait_terminal(client, resp.json()["task_id"])
            self.assertEqual(state["task"]["status"], "completed")

            # 任务结束后，后台进程依然存活
            jobs = client.get("/api/jobs").json()["jobs"]
            self.assertEqual(len(jobs), 1)
            job_id = jobs[0]["job_id"]
            self.assertEqual(jobs[0]["status"], "running")

            # 读取日志
            deadline = time.time() + 5.0
            log_text = ""
            while "BG_HTTP_OK" not in log_text and time.time() < deadline:
                log_resp = client.get(f"/api/jobs/{job_id}/log")
                self.assertEqual(log_resp.status_code, 200)
                log_text = log_resp.json()["output"]
                time.sleep(0.1)
            self.assertIn("BG_HTTP_OK", log_text)

            # 通过 HTTP 接口停止后台任务
            stop_resp = client.post(f"/api/jobs/{job_id}/stop")
            self.assertEqual(stop_resp.status_code, 200)
            self.assertEqual(stop_resp.json()["job"]["status"], "stopped")


if __name__ == "__main__":
    unittest.main()

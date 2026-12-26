from __future__ import annotations

import asyncio
import base64
import contextlib
import copy
import json
import os
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zlib
from pathlib import Path
from typing import Any
from unittest import mock

from fastapi.testclient import TestClient

from app.attachments import (
    AttachmentError,
    AttachmentStore,
    detect_image_info,
    hydrate_message_for_api,
)
from app.background_jobs import BackgroundJobManager
from app.config import Settings
from app.main import create_app
from app.model import ModelReply
from app.schemas import ToolCallRequest
from app.tools.base import ToolContext
from app.tools.registry import build_default_registry


def make_test_png(width: int = 4, height: int = 3, rgb: tuple[int, int, int] = (220, 40, 60)) -> bytes:
    sig = b"\x89PNG\r\n\x1a\n"

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    row = b"\x00" + bytes(rgb) * width
    raw = row * height
    idat = zlib.compress(raw)
    return sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _windows_process_running(pid: int) -> bool:
    import ctypes
    import ctypes.wintypes

    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x1000, False, int(pid))
    if not handle:
        return False
    try:
        code = ctypes.wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == 259
    finally:
        kernel32.CloseHandle(handle)


def _kill_windows_pid(pid: int | None) -> None:
    if pid is None or os.name != "nt":
        return
    subprocess.run(
        ["taskkill", "/F", "/T", "/PID", str(pid)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


_WIN_TREE_SCRIPT = """import os, pathlib, subprocess, sys, time
child_pid_file, grandchild_pid_file = sys.argv[1], sys.argv[2]
pathlib.Path(child_pid_file).write_text(str(os.getpid()), encoding="utf-8")
inner = (
    "import os, pathlib, sys, time\\n"
    "pathlib.Path(sys.argv[1]).write_text(str(os.getpid()), encoding='utf-8')\\n"
    "print('GRANDCHILD_READY', flush=True)\\n"
    "time.sleep(60)\\n"
)
subprocess.Popen([sys.executable, "-u", "-c", inner, grandchild_pid_file])
print("CHILD_READY", flush=True)
for tick in range(300):
    print(f"BG_TICK={tick}", flush=True)
    time.sleep(0.2)
"""

_POWERSHELL_UTF8_BOOTSTRAP = (
    "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
    "$OutputEncoding = [System.Text.Encoding]::UTF8;"
)
_POWERSHELL_FLAGS = [
    "-NoLogo",
    "-NoProfile",
    "-NonInteractive",
    "-ExecutionPolicy",
    "Bypass",
    "-Command",
]


class RecordingMultimodalModel:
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

    def test_corrupt_image_bytes_rejected_and_omitted_from_model_history(self):
        corrupt = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2nH8AAAAASUVORK5CYII="
        )
        with self.assertRaises(AttachmentError) as ctx:
            self.store.save_bytes(corrupt, filename="corrupt.png")
        self.assertEqual(ctx.exception.code, "invalid_image")

        info = self.store.save_bytes(make_test_png(8, 6), filename="ok.png")
        found = self.store.get_file(info.id)
        assert found is not None
        blob_path, _ = found
        blob_path.write_bytes(corrupt)
        self.assertIsNone(self.store.to_data_uri(info.id))
        hydrated = hydrate_message_for_api(
            {"role": "user", "content": "看这张图", "attachments": [{"id": info.id}]},
            self.store,
        )
        self.assertEqual(hydrated["content"], "看这张图")
        self.assertNotIn("attachments", hydrated)

    async def test_read_file_rejects_corrupt_image_bytes(self):
        corrupt = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2nH8AAAAASUVORK5CYII="
        )
        (self.workspace / "corrupt.png").write_bytes(corrupt)
        result = await self.registry.execute(
            "read_file",
            {"path": "corrupt.png"},
            ToolContext(workspace=str(self.workspace), attachment_store=self.store),
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "invalid_image")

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

        (self.workspace / "broken.png").write_text("plain text", encoding="utf-8")
        broken = await self.registry.execute(
            "read_file",
            {"path": "broken.png"},
            ToolContext(workspace=str(self.workspace), attachment_store=self.store),
        )
        self.assertFalse(broken.ok)
        self.assertEqual(broken.error.code, "invalid_image")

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
        invoker = f'& "{py}"' if os.name == "nt" else f'"{py}"'
        cmd = (
            f'{invoker} -u -c "import time; '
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

        listed = await self.registry.execute("command_status", {}, ctx)
        self.assertTrue(listed.ok)
        self.assertEqual(listed.data["total"], 1)
        self.assertEqual(listed.data["jobs"][0]["job_id"], job_id)

        stopped = await self.registry.execute("stop_command", {"job_id": job_id}, ctx)
        self.assertTrue(stopped.ok)
        self.assertEqual(stopped.data["status"], "stopped")


@unittest.skipUnless(os.name == "posix", "仅在 POSIX 验证独立后台进程组")
class PosixBackgroundJobProcessTreeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.workspace = self.root / "ws"
        self.workspace.mkdir()
        self.job_manager = BackgroundJobManager(self.root / "jobs")
        self.registry = build_default_registry()
        self.ctx = ToolContext(workspace=str(self.workspace), job_manager=self.job_manager)
        self._tree_pids: set[int] = set()

    async def asyncTearDown(self):
        await self._cleanup_processes()
        self._tmp.cleanup()

    async def _cleanup_processes(self):
        for job in self.job_manager._jobs.values():
            monitor = job._monitor_task
            if monitor is not None and not monitor.done():
                monitor.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await asyncio.wait_for(monitor, timeout=2)
        for pid in sorted(self._tree_pids, reverse=True):
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
        for job in self.job_manager._jobs.values():
            process = job._process
            if process is None:
                continue
            with contextlib.suppress(ProcessLookupError):
                if os.getpgid(process.pid) == process.pid:
                    os.killpg(process.pid, signal.SIGKILL)
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(process.wait(), timeout=2)

    def _assert_pid_gone(self, pid: int, timeout: float = 5.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.05)
        self.fail(f"进程树成员仍存活：PID {pid}")

    async def _start_tree(self, name: str):
        parent_file = self.root / f"{name}-parent.pid"
        child_file = self.root / f"{name}-child.pid"
        parent_code = (
            "import os,pathlib,subprocess,sys,time;"
            "pathlib.Path(sys.argv[1]).write_text(str(os.getpid()));"
            "child = subprocess.Popen([sys.executable, '-u', '-c', "
            "'import os,pathlib,sys,time;pathlib.Path(sys.argv[1]).write_text(str(os.getpid()));"
            "print(\"GRANDCHILD_READY\", flush=True);time.sleep(60)', sys.argv[2]],"
            "stdout=sys.stdout, stderr=sys.stdout);"
            "print('CHILD_READY', flush=True);time.sleep(60)"
        )
        command = (
            f'exec "{sys.executable}" -u -c "{parent_code}" '
            f'"{parent_file}" "{child_file}"'
        )
        started = await self.registry.execute(
            "run_command",
            {"command": command, "background": True, "initial_wait_seconds": 0.2},
            self.ctx,
        )
        self.assertTrue(started.ok, started.error)
        job = self.job_manager.get(started.data["job_id"])
        self.assertIsNotNone(job)
        assert job is not None
        self._tree_pids.add(job.pid)
        deadline = time.monotonic() + 5
        pids = []
        while time.monotonic() < deadline:
            if parent_file.exists() and child_file.exists():
                try:
                    pids = [int(parent_file.read_text()), int(child_file.read_text())]
                    if len(set(pids)) == 2:
                        break
                except ValueError:
                    pass
            await asyncio.sleep(0.05)
        self.assertEqual(len(set(pids)), 2, "子进程与孙进程未按时启动")
        self._tree_pids.update(pids)
        for pid in [job.pid, *pids]:
            os.kill(pid, 0)
        log = self.job_manager.read_log(job.job_id)["output"]
        self.assertIn("CHILD_READY", log)
        self.assertIn("GRANDCHILD_READY", log)
        return job, pids

    async def test_stop_command_terminates_entire_posix_process_tree_and_closes_monitor(self):
        job, descendants = await self._start_tree("stop")
        self.assertEqual(os.getpgid(job.pid), job.pid, "后台 job 必须创建独立进程组")
        self.assertNotEqual(os.getpgrp(), job.pid, "后台 job 不得共享测试进程组")

        stopped = await self.registry.execute(
            "stop_command", {"job_id": job.job_id}, self.ctx
        )
        self.assertTrue(stopped.ok, stopped.error)
        self.assertEqual(stopped.data["status"], "stopped")
        self.assertIsNotNone(job.finished_at)
        self.assertTrue(job._monitor_task.done(), "停止后监视协程必须有界结束")
        self.assertTrue(job._done_event.is_set())
        self.assertIn("GRANDCHILD_READY", stopped.data["output"])
        for pid in [job.pid, *descendants]:
            self._assert_pid_gone(pid)

        full_log = self.job_manager.read_log(job.job_id)["output"]
        incremental = self.job_manager.read_log(
            job.job_id, offset=len(full_log.encode("utf-8"))
        )
        self.assertEqual(incremental["output"], "")
        self.assertEqual(incremental["next_offset"], job.log_bytes)

    async def test_stop_all_terminates_every_posix_job_tree_and_closes_monitors(self):
        first_job, first_descendants = await self._start_tree("stop-all-first")
        second_job, second_descendants = await self._start_tree("stop-all-second")
        self.assertEqual(os.getpgid(first_job.pid), first_job.pid)
        self.assertEqual(os.getpgid(second_job.pid), second_job.pid)
        self.assertNotEqual(first_job.pid, second_job.pid)
        self.assertNotEqual(os.getpgrp(), first_job.pid)

        await asyncio.wait_for(self.job_manager.stop_all(), timeout=12)
        for job in (first_job, second_job):
            self.assertEqual(job.status, "stopped")
            self.assertIsNotNone(job.finished_at)
            self.assertTrue(job._monitor_task.done(), "stop_all 后监视协程必须有界结束")
            self.assertTrue(job._done_event.is_set())
            self.assertIn("GRANDCHILD_READY", self.job_manager.read_log(job.job_id)["output"])
            for pid in [job.pid]:
                self._assert_pid_gone(pid)
        for pid in [*first_descendants, *second_descendants]:
            self._assert_pid_gone(pid)


@unittest.skipUnless(os.name == "nt", "仅在 Windows 验证后台 PowerShell 无黑框与树终止")
class WindowsBackgroundJobProcessTreeTests(unittest.IsolatedAsyncioTestCase):
    async def test_background_start_and_stop_preserve_windows_no_window_and_taskkill(self):
        expected_shell = "pwsh" if shutil.which("pwsh") else "powershell.exe"
        with tempfile.TemporaryDirectory() as tmp:
            manager = BackgroundJobManager(Path(tmp) / "jobs")
            exec_calls = []
            real_exec = asyncio.create_subprocess_exec

            async def spy_exec(*args, **kwargs):
                exec_calls.append((args, dict(kwargs)))
                return await real_exec(*args, **kwargs)

            command = f'& "{sys.executable}" -c "import time; time.sleep(60)"'
            try:
                with mock.patch(
                    "app.background_jobs.asyncio.create_subprocess_exec",
                    side_effect=spy_exec,
                ):
                    job = await manager.start(
                        command,
                        tmp,
                        initial_wait=0.1,
                    )
                    await asyncio.wait_for(manager.stop(job.job_id), timeout=10)
            finally:
                await manager.stop_all()

            start_calls = [item for item in exec_calls if item[0][0] != "taskkill"]
            self.assertEqual(len(start_calls), 1)
            start_args, start_kwargs = start_calls[0]
            self.assertEqual(start_args[0], expected_shell)
            self.assertEqual(list(start_args[1:7]), _POWERSHELL_FLAGS)
            self.assertEqual(len(start_args), 8)
            self.assertIn(_POWERSHELL_UTF8_BOOTSTRAP, start_args[7])
            self.assertIn(command, start_args[7])
            self.assertEqual(
                start_kwargs.get("creationflags"), subprocess.CREATE_NO_WINDOW
            )
            self.assertNotIn("start_new_session", start_kwargs)

            taskkill_calls = [item for item in exec_calls if item[0][0] == "taskkill"]
            self.assertEqual(len(taskkill_calls), 1)
            self.assertIn("/F", taskkill_calls[0][0])
            self.assertIn("/T", taskkill_calls[0][0])
            self.assertEqual(
                taskkill_calls[0][1].get("creationflags"),
                subprocess.CREATE_NO_WINDOW,
            )


@unittest.skipUnless(os.name == "nt", "仅在 Windows 验证后台 PowerShell 执行")
class WindowsBackgroundPowerShellTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.workspace = self.root / "ws"
        self.workspace.mkdir()
        self.job_manager = BackgroundJobManager(self.root / "jobs")
        self.registry = build_default_registry()
        self.ctx = ToolContext(
            workspace=str(self.workspace), job_manager=self.job_manager
        )
        self._tree_pids: set[int] = set()

    async def asyncTearDown(self):
        with contextlib.suppress(Exception):
            await asyncio.wait_for(self.job_manager.stop_all(), timeout=12)
        for pid in self._tree_pids:
            _kill_windows_pid(pid)
        self._tmp.cleanup()

    def _assert_gone(self, pids, timeout: float = 6.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not any(_windows_process_running(pid) for pid in pids):
                return
            time.sleep(0.05)
        self.fail(f"进程树成员仍存活：{pids}")

    async def _start_tree(self, name: str):
        script = self.root / f"{name}-tree.py"
        script.write_text(_WIN_TREE_SCRIPT, encoding="utf-8")
        parent_file = self.root / f"{name}-parent.pid"
        child_file = self.root / f"{name}-child.pid"
        command = (
            f'& "{sys.executable}" -u "{script}" '
            f'"{parent_file}" "{child_file}"'
        )
        started = await self.registry.execute(
            "run_command",
            {"command": command, "background": True, "initial_wait_seconds": 0.2},
            self.ctx,
        )
        self.assertTrue(started.ok, started.error)
        job = self.job_manager.get(started.data["job_id"])
        self.assertIsNotNone(job)
        assert job is not None
        self._tree_pids.add(job.pid)
        deadline = time.monotonic() + 10
        pids: list[int] = []
        while time.monotonic() < deadline:
            if parent_file.exists() and child_file.exists():
                try:
                    pids = [
                        int(parent_file.read_text(encoding="utf-8").strip()),
                        int(child_file.read_text(encoding="utf-8").strip()),
                    ]
                    if len(set(pids)) == 2:
                        break
                except ValueError:
                    pass
            await asyncio.sleep(0.05)
        self.assertEqual(len(set(pids)), 2, "子进程与孙进程未按时启动")
        self._tree_pids.update(pids)
        log = ""
        log_deadline = time.monotonic() + 6
        while time.monotonic() < log_deadline:
            log = self.job_manager.read_log(job.job_id)["output"]
            if (
                "CHILD_READY" in log
                and "GRANDCHILD_READY" in log
                and "BG_TICK=1" in log
            ):
                break
            await asyncio.sleep(0.05)
        self.assertIn("CHILD_READY", log)
        self.assertIn("GRANDCHILD_READY", log)
        self.assertIn("BG_TICK=1", log)
        return job, pids

    async def test_background_powershell_loop_streams_log_and_status(self):
        command = (
            '1..25 | ForEach-Object { Write-Output "BG_PS_TICK=$_"; '
            "Start-Sleep -Milliseconds 200 }"
        )
        started = await self.registry.execute(
            "run_command",
            {"command": command, "background": True, "initial_wait_seconds": 0.5},
            self.ctx,
        )
        self.assertTrue(started.ok, started.error)
        self.assertTrue(started.data["background"])
        job_id = started.data["job_id"]
        output = started.data.get("output", "")
        deadline = time.monotonic() + 8
        while "BG_PS_TICK=1" not in output and time.monotonic() < deadline:
            await asyncio.sleep(0.1)
            status = await self.registry.execute(
                "command_status", {"job_id": job_id}, self.ctx
            )
            self.assertTrue(status.ok)
            output = status.data["output"]
        self.assertIn("BG_PS_TICK=1", output)

        job = self.job_manager.get(job_id)
        assert job is not None
        first_size = job.log_bytes
        await asyncio.sleep(0.6)
        incremental = await self.registry.execute(
            "command_status", {"job_id": job_id, "offset": first_size}, self.ctx
        )
        self.assertTrue(incremental.ok)
        self.assertEqual(incremental.data["status"], "running")
        self.assertGreater(incremental.data["log_bytes"], first_size)
        self.assertTrue(incremental.data["output"].strip())

        stopped = await self.registry.execute(
            "stop_command", {"job_id": job_id}, self.ctx
        )
        self.assertTrue(stopped.ok, stopped.error)
        self.assertEqual(stopped.data["status"], "stopped")
        self.assertTrue(job._monitor_task.done())
        self.assertTrue(job._done_event.is_set())
        self._assert_gone([job.pid])

    async def test_background_powershell_stop_command_terminates_process_tree(self):
        job, pids = await self._start_tree("stop")
        stopped = await self.registry.execute(
            "stop_command", {"job_id": job.job_id}, self.ctx
        )
        self.assertTrue(stopped.ok, stopped.error)
        self.assertEqual(stopped.data["status"], "stopped")
        self.assertIsNotNone(job.finished_at)
        self.assertTrue(job._monitor_task.done())
        self.assertTrue(job._done_event.is_set())
        full_log = self.job_manager.read_log(job.job_id, tail_lines=1000)["output"]
        self.assertIn("GRANDCHILD_READY", full_log)
        self._assert_gone([job.pid, *pids])

    async def test_stop_all_terminates_windows_background_job_tree(self):
        first_job, first_pids = await self._start_tree("stop-all-first")
        second_job, second_pids = await self._start_tree("stop-all-second")
        self.assertNotEqual(first_job.pid, second_job.pid)
        await asyncio.wait_for(self.job_manager.stop_all(), timeout=15)
        for job in (first_job, second_job):
            self.assertEqual(job.status, "stopped")
            self.assertTrue(job._monitor_task.done())
            self.assertTrue(job._done_event.is_set())
        self._assert_gone(
            [first_job.pid, second_job.pid, *first_pids, *second_pids]
        )

    async def test_background_powershell_nonzero_exit_marks_failed(self):
        started = await self.registry.execute(
            "run_command",
            {
                "command": (
                    "Write-Output 'BG_FAIL_OUT'; "
                    "[Console]::Error.WriteLine('BG_FAIL_ERR'); exit 4"
                ),
                "background": True,
                "initial_wait_seconds": 3.0,
            },
            self.ctx,
        )
        self.assertTrue(started.ok, started.error)
        job_id = started.data["job_id"]
        job = self.job_manager.get(job_id)
        assert job is not None
        deadline = time.monotonic() + 8
        while job.status == "running" and time.monotonic() < deadline:
            await asyncio.sleep(0.1)
        self.assertEqual(job.status, "failed")
        self.assertEqual(job.exit_code, 4)
        full_log = self.job_manager.read_log(job_id, tail_lines=1000)["output"]
        self.assertIn("BG_FAIL_OUT", full_log)
        self.assertIn("BG_FAIL_ERR", full_log)


class PosixBackgroundShellSelectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_posix_background_keeps_create_subprocess_shell_and_process_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = BackgroundJobManager(Path(tmp) / "jobs")
            captured: dict[str, Any] = {}

            class FakeProcess:
                pid = 43210
                returncode = None

                def __init__(self):
                    self.stdout = asyncio.StreamReader()
                    self.stdout.feed_eof()

                async def wait(self):
                    self.returncode = 0
                    return 0

            async def fake_shell(command, **kwargs):
                captured["command"] = command
                captured["kwargs"] = dict(kwargs)
                return FakeProcess()

            with (
                mock.patch("app.background_jobs.os.name", "posix"),
                mock.patch(
                    "app.background_jobs.asyncio.create_subprocess_shell",
                    side_effect=fake_shell,
                ),
                mock.patch(
                    "app.background_jobs.asyncio.create_subprocess_exec",
                    side_effect=AssertionError("POSIX 后台任务不得改用 create_subprocess_exec"),
                ),
            ):
                job = await manager.start("echo posix-bg", tmp, initial_wait=1.0)
                if job._monitor_task is not None:
                    await asyncio.wait_for(job._monitor_task, timeout=5.0)
            self.assertEqual(captured.get("command"), "echo posix-bg")
            self.assertTrue(captured["kwargs"].get("start_new_session"))
            self.assertNotIn("creationflags", captured["kwargs"])
            self.assertEqual(job.pid, 43210)
            self.assertEqual(job.status, "completed")
            self.assertEqual(job.exit_code, 0)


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

            first_user_msg = model.calls[0][1]
            self.assertIsInstance(first_user_msg["content"], list)
            img_parts = [p for p in first_user_msg["content"] if p.get("type") == "image_url"]
            self.assertEqual(len(img_parts), 1)
            self.assertTrue(img_parts[0]["image_url"]["url"].startswith("data:image/png;base64,"))

            second_call = model.calls[1]
            self.assertEqual(second_call[-1]["role"], "user")
            self.assertIsInstance(second_call[-1]["content"], list)
            read_img_parts = [p for p in second_call[-1]["content"] if p.get("type") == "image_url"]
            self.assertEqual(len(read_img_parts), 1)

            saved_files = list(sessions_dir.glob("*.json"))
            self.assertEqual(len(saved_files), 1)
            saved_text = saved_files[0].read_text(encoding="utf-8")
            self.assertNotIn("data:image/png;base64,", saved_text)
            self.assertIn(att["id"], saved_text)

    def test_background_jobs_http_endpoints(self):
        py = sys.executable
        invoker = f'& "{py}"' if os.name == "nt" else f'"{py}"'
        cmd = f'{invoker} -u -c "import time; print(\'BG_HTTP_OK\', flush=True); time.sleep(20)"'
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

            jobs = client.get("/api/jobs").json()["jobs"]
            self.assertEqual(len(jobs), 1)
            job_id = jobs[0]["job_id"]
            self.assertEqual(jobs[0]["status"], "running")

            deadline = time.time() + 5.0
            log_text = ""
            while "BG_HTTP_OK" not in log_text and time.time() < deadline:
                log_resp = client.get(f"/api/jobs/{job_id}/log")
                self.assertEqual(log_resp.status_code, 200)
                log_text = log_resp.json()["output"]
                time.sleep(0.1)
            self.assertIn("BG_HTTP_OK", log_text)

            stop_resp = client.post(f"/api/jobs/{job_id}/stop")
            self.assertEqual(stop_resp.status_code, 200)
            self.assertEqual(stop_resp.json()["job"]["status"], "stopped")


if __name__ == "__main__":
    unittest.main()

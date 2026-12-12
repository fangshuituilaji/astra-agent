"""内置工具的行为与安全边界测试。"""

from __future__ import annotations

import asyncio
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from app.tools.base import ToolContext
from app.tools.commands import MAX_COMMAND_OUTPUT_BYTES, _read_stream
from app.tools.files import MAX_READ_BYTES, MAX_WRITE_BYTES
from app.tools.registry import build_default_registry


class ToolTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.registry = build_default_registry()
        self.ctx = ToolContext(workspace=str(self.workspace))

    def tearDown(self):
        self._tmp.cleanup()

    def execute(self, name, arguments):
        return asyncio.run(self.registry.execute(name, arguments, self.ctx))


class FileToolTests(ToolTestCase):
    def test_write_read_and_list(self):
        target = self.workspace / "nested" / "hello.txt"

        written = self.execute(
            "write_file",
            {"path": "nested/hello.txt", "content": "你好，MyAgent"},
        )
        self.assertTrue(written.ok)
        self.assertEqual(written.data["bytes_written"], len("你好，MyAgent".encode("utf-8")))
        self.assertEqual(written.data["path"], "nested/hello.txt")
        self.assertTrue(target.is_file())

        read = self.execute("read_file", {"path": "nested/hello.txt"})
        self.assertTrue(read.ok)
        self.assertEqual(read.data["content"], "你好，MyAgent")
        self.assertEqual(read.data["encoding"], "utf-8")
        self.assertFalse(read.data["truncated"])

        listed = self.execute("list_files", {"path": "."})
        self.assertTrue(listed.ok)
        self.assertEqual(listed.data["entries"][0]["name"], "nested")
        self.assertEqual(listed.data["entries"][0]["type"], "directory")

        listed_nested = self.execute("list_files", {"path": "nested"})
        self.assertTrue(listed_nested.ok)
        self.assertEqual(listed_nested.data["entries"][0]["name"], "hello.txt")
        self.assertEqual(listed_nested.data["entries"][0]["type"], "file")

    def test_read_missing_file_returns_structured_error(self):
        result = self.execute("read_file", {"path": "missing.txt"})
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "path_not_found")

    def test_read_directory_is_rejected(self):
        (self.workspace / "folder").mkdir()
        result = self.execute("read_file", {"path": "folder"})
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "not_a_file")

    def test_relative_path_escape_is_rejected(self):
        outside = self.root / "outside.txt"
        outside.write_text("secret", encoding="utf-8")

        for name, args in (
            ("read_file", {"path": "../outside.txt"}),
            ("write_file", {"path": "../outside.txt", "content": "x"}),
            ("list_files", {"path": ".."}),
        ):
            result = self.execute(name, args)
            self.assertFalse(result.ok, name)
            self.assertEqual(result.error.code, "path_outside_workspace", name)

    def test_absolute_path_outside_workspace_is_rejected(self):
        outside = self.root / "outside.txt"
        outside.write_text("secret", encoding="utf-8")
        result = self.execute("read_file", {"path": str(outside)})
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "path_outside_workspace")
        self.assertNotIn("secret", str(result.data))

    def test_symlink_escape_is_rejected(self):
        outside_dir = self.root / "outside"
        outside_dir.mkdir()
        (outside_dir / "secret.txt").write_text("secret", encoding="utf-8")
        link = self.workspace / "link"
        if os.name == "nt":
            # Windows 创建目录符号链接需要特权，改用无需管理员权限的目录联接。
            result = subprocess.run(
                ["cmd.exe", "/c", "mklink", "/J", str(link), str(outside_dir)],
                capture_output=True,
            )
            if result.returncode != 0:
                output = (result.stderr or result.stdout).decode(
                    "utf-8", errors="replace"
                )
                self.skipTest(f"当前系统无法创建目录联接：{output}")
        else:
            try:
                os.symlink(outside_dir, link, target_is_directory=True)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"当前系统无法创建符号链接：{exc}")

        result = self.execute("read_file", {"path": "link/secret.txt"})
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "path_outside_workspace")

    def test_read_file_is_truncated(self):
        target = self.workspace / "big.txt"
        target.write_bytes(b"a" * (MAX_READ_BYTES + 1024))
        result = self.execute("read_file", {"path": "big.txt"})
        self.assertTrue(result.ok)
        self.assertTrue(result.data["truncated"])
        self.assertEqual(len(result.data["content"]), MAX_READ_BYTES)
        self.assertEqual(result.data["size_bytes"], MAX_READ_BYTES + 1024)

    def test_write_file_rejects_oversized_content(self):
        result = self.execute(
            "write_file",
            {"path": "big.txt", "content": "x" * (MAX_WRITE_BYTES + 1)},
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "content_too_large")
        self.assertFalse((self.workspace / "big.txt").exists())

    def test_invalid_arguments_are_reported(self):
        result = self.execute("read_file", {"wrong": "x"})
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "invalid_arguments")

    def test_malformed_json_arguments_are_reported(self):
        result = asyncio.run(self.registry.execute("read_file", "{bad json", self.ctx))
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "invalid_arguments")

    def test_unknown_tool_is_reported(self):
        result = self.execute("delete_everything", {})
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "unknown_tool")


class CommandToolTests(ToolTestCase):
    def test_command_runs_in_workspace(self):
        result = self.execute("run_command", {"command": "echo hello"})
        self.assertTrue(result.ok)
        self.assertEqual(result.data["exit_code"], 0)
        self.assertIn("hello", result.data["stdout"].lower())
        self.assertEqual(result.data["workdir"], str(self.workspace.resolve()))

    def test_command_nonzero_exit_is_failure(self):
        result = self.execute("run_command", {"command": "exit 3"})
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "command_failed")
        self.assertEqual(result.data["exit_code"], 3)

    def test_command_timeout_terminates_process(self):
        command = "ping -n 20 127.0.0.1" if os.name == "nt" else "sleep 20"
        result = self.execute(
            "run_command", {"command": command, "timeout_seconds": 0.5}
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "command_timeout")
        self.assertTrue(result.data["timed_out"])
        self.assertLess(result.duration_ms, 8000)

    def test_command_output_limit_is_enforced(self):
        command = (
            "for /L %i in (1,1,20000) do @echo xxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
            if os.name == "nt"
            else "yes xxxxxxxxxxxxxxxxxxxxxxxxxxxxxx | head -n 20000"
        )
        result = self.execute(
            "run_command", {"command": command, "timeout_seconds": 30}
        )
        self.assertTrue(result.ok)
        self.assertTrue(result.data["stdout_truncated"])
        self.assertLessEqual(
            len(result.data["stdout"].encode("utf-8")), MAX_COMMAND_OUTPUT_BYTES
        )

    def test_command_timeout_upper_bound_is_validated(self):
        result = self.execute(
            "run_command", {"command": "echo hi", "timeout_seconds": 601}
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code, "invalid_arguments")

    @unittest.skipUnless(os.name == "nt", "仅在 Windows 验证 CREATE_NO_WINDOW")
    def test_windows_command_and_taskkill_hide_console_window(self):
        import subprocess
        from unittest import mock

        from app.tools.commands import terminate_process

        recorded_kwargs: list[dict] = []
        real_exec = asyncio.create_subprocess_exec

        async def spy_exec(*args, **kwargs):
            recorded_kwargs.append(dict(kwargs))
            return await real_exec(*args, **kwargs)

        with mock.patch("app.tools.commands.asyncio.create_subprocess_exec", side_effect=spy_exec):
            result = self.execute("run_command", {"command": "echo silent"})
            self.assertTrue(result.ok)
            self.assertEqual(len(recorded_kwargs), 1)
            self.assertEqual(
                recorded_kwargs[0].get("creationflags"),
                subprocess.CREATE_NO_WINDOW,
            )

        # 同时验证 terminate_process 调用 taskkill 时同样传递 CREATE_NO_WINDOW
        kill_kwargs: list[dict] = []

        class DummyKiller:
            async def wait(self):
                return 0

        class DummyTarget:
            pid = 999999
            returncode = None

            async def wait(self):
                self.returncode = 0
                return 0

        async def fake_kill_exec(*args, **kwargs):
            kill_kwargs.append(dict(kwargs))
            return DummyKiller()

        with mock.patch("app.tools.commands.asyncio.create_subprocess_exec", side_effect=fake_kill_exec):
            asyncio.run(terminate_process(DummyTarget()))
        self.assertEqual(len(kill_kwargs), 1)
        self.assertEqual(
            kill_kwargs[0].get("creationflags"),
            subprocess.CREATE_NO_WINDOW,
        )


class StreamReaderTests(unittest.IsolatedAsyncioTestCase):
    async def test_read_stream_keeps_prefix_and_marks_truncation(self):
        reader = asyncio.StreamReader()
        reader.feed_data(b"x" * 10_000)
        reader.feed_eof()
        kept, truncated = await _read_stream(reader, 1024)
        self.assertEqual(kept, b"x" * 1024)
        self.assertTrue(truncated)


if __name__ == "__main__":
    unittest.main()

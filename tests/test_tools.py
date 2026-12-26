from __future__ import annotations

import asyncio
import base64
import hashlib
import os
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from app.tools.base import ToolContext
from app.tools.commands import MAX_COMMAND_OUTPUT_BYTES, _read_stream
from app.tools.files import MAX_READ_BYTES, MAX_WRITE_BYTES
from app.tools.registry import build_default_registry

_MAX_EDIT_FILE_BYTES = 10 * 1024 * 1024
_TINY_PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _posix_process_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:
        state = subprocess.check_output(
            ["ps", "-o", "stat=", "-p", str(pid)], text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return False
    return not state.startswith("Z")


def _kill_posix_process(pid: int | None) -> None:
    if pid is None:
        return
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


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


def _wait_until(predicate, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


_TREE_CHILD_SCRIPT = """import os, pathlib, subprocess, sys, time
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
time.sleep(60)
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


class FileLineIOTests(ToolTestCase):
    def _make_large_lf_file(self, name: str = "large.txt", lines: int = 10_000):
        raw_lines = [f"line-{i:05d}-" + "x" * 30 + "\n" for i in range(1, lines + 1)]
        raw_bytes = "".join(raw_lines).encode("utf-8")
        self.assertGreater(len(raw_bytes), MAX_READ_BYTES)
        target = self.workspace / name
        target.write_bytes(raw_bytes)
        return target, raw_lines, raw_bytes

    def _assert_no_temp_files(self, directory: Path) -> None:
        leftovers = list(directory.glob(".astra-write-*.tmp"))
        self.assertEqual(leftovers, [], f"残留临时文件：{leftovers}")

    def test_read_file_line_range_on_large_file(self):
        _target, raw_lines, raw_bytes = self._make_large_lf_file()

        result = self.execute(
            "read_file", {"path": "large.txt", "offset": 9000, "limit": 21}
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.data["content"], "".join(raw_lines[8999:9020]))
        self.assertEqual(result.data["start_line"], 9000)
        self.assertEqual(result.data["end_line"], 9020)
        self.assertEqual(result.data["total_lines"], 10_000)
        self.assertFalse(result.data["truncated"])
        self.assertTrue(result.data["has_more"])
        self.assertEqual(result.data["line_ending"], "lf")
        self.assertEqual(result.data["encoding"], "utf-8")
        self.assertEqual(result.data["size_bytes"], len(raw_bytes))
        self.assertNotIn("numbered_content", result.data)

    def test_read_file_default_limit_and_offset_defaults(self):
        _target, raw_lines, _raw_bytes = self._make_large_lf_file()

        only_offset = self.execute("read_file", {"path": "large.txt", "offset": 1})
        self.assertTrue(only_offset.ok)
        self.assertEqual(only_offset.data["start_line"], 1)
        self.assertEqual(only_offset.data["end_line"], 2000)
        self.assertEqual(only_offset.data["total_lines"], 10_000)
        self.assertTrue(only_offset.data["truncated"])
        self.assertTrue(only_offset.data["has_more"])
        self.assertEqual(only_offset.data["content"], "".join(raw_lines[:2000]))
        self.assertNotIn("numbered_content", only_offset.data)

        only_limit = self.execute("read_file", {"path": "large.txt", "limit": 5})
        self.assertTrue(only_limit.ok)
        self.assertEqual(only_limit.data["start_line"], 1)
        self.assertEqual(only_limit.data["end_line"], 5)
        self.assertEqual(only_limit.data["total_lines"], 10_000)
        self.assertFalse(only_limit.data["truncated"])
        self.assertTrue(only_limit.data["has_more"])
        self.assertEqual(only_limit.data["content"], "".join(raw_lines[:5]))

    def test_read_file_include_line_numbers_keeps_plain_content(self):
        _target, raw_lines, _raw_bytes = self._make_large_lf_file()

        result = self.execute(
            "read_file",
            {
                "path": "large.txt",
                "offset": 9000,
                "limit": 3,
                "include_line_numbers": True,
            },
        )
        self.assertTrue(result.ok)
        self.assertEqual(result.data["content"], "".join(raw_lines[8999:9002]))
        expected_numbered = [
            f"{lineno:>6}\t{raw_lines[lineno - 1].rstrip(chr(10))}"
            for lineno in range(9000, 9003)
        ]
        self.assertEqual(
            result.data["numbered_content"].splitlines(),
            expected_numbered,
        )

    def test_read_file_batch_truncates_on_line_and_utf8_boundaries(self):
        cn_lines = [
            f"中文测试行-{i:04d}-" + "汉字" * 40 + "\n" for i in range(1, 2001)
        ]
        raw_bytes = "".join(cn_lines).encode("utf-8")
        self.assertGreater(len(raw_bytes), MAX_READ_BYTES)
        (self.workspace / "cn_big.txt").write_bytes(raw_bytes)

        result = self.execute(
            "read_file", {"path": "cn_big.txt", "offset": 1, "limit": 2000}
        )
        self.assertTrue(result.ok)
        self.assertTrue(result.data["truncated"])
        self.assertTrue(result.data["has_more"])
        self.assertEqual(result.data["encoding"], "utf-8")
        self.assertEqual(result.data["total_lines"], 2000)
        content = result.data["content"]
        self.assertNotIn("\ufffd", content)
        self.assertLessEqual(len(content.encode("utf-8")), MAX_READ_BYTES)
        self.assertTrue(content.endswith("\n"))
        returned_lines = content.splitlines(keepends=True)
        self.assertGreater(len(returned_lines), 0)
        self.assertLess(len(returned_lines), 2000)
        self.assertEqual(returned_lines, cn_lines[: len(returned_lines)])
        self.assertEqual(result.data["end_line"], len(returned_lines))

        single_raw = ("汉" * (MAX_READ_BYTES // 2)).encode("utf-8")
        self.assertGreater(len(single_raw), MAX_READ_BYTES)
        (self.workspace / "single_cn_big.txt").write_bytes(single_raw)

        single = self.execute(
            "read_file", {"path": "single_cn_big.txt", "offset": 1, "limit": 1}
        )
        self.assertTrue(single.ok)
        self.assertTrue(single.data["truncated"])
        self.assertTrue(single.data["has_more"])
        self.assertEqual(single.data["encoding"], "utf-8")
        self.assertEqual(single.data["total_lines"], 1)
        self.assertEqual(single.data["start_line"], 1)
        self.assertEqual(single.data["end_line"], 1)
        self.assertNotIn("\ufffd", single.data["content"])
        self.assertLessEqual(len(single.data["content"].encode("utf-8")), MAX_READ_BYTES)
        self.assertGreater(len(single.data["content"]), 0)

    def test_read_file_without_range_keeps_all_lines_within_256kb(self):
        text = "".join(f"L{i}\n" for i in range(1, 2501))
        raw = text.encode("utf-8")
        self.assertLessEqual(len(raw), MAX_READ_BYTES)
        (self.workspace / "many_short.txt").write_bytes(raw)

        result = self.execute("read_file", {"path": "many_short.txt"})
        self.assertTrue(result.ok)
        self.assertEqual(result.data["content"], text)
        self.assertEqual(result.data["start_line"], 1)
        self.assertEqual(result.data["end_line"], 2500)
        self.assertEqual(result.data["total_lines"], 2500)
        self.assertFalse(result.data["truncated"])
        self.assertFalse(result.data["has_more"])

    def test_read_file_empty_and_out_of_bounds(self):
        (self.workspace / "empty.txt").write_bytes(b"")

        for args in ({"path": "empty.txt"}, {"path": "empty.txt", "offset": 1}):
            result = self.execute("read_file", args)
            self.assertTrue(result.ok, args)
            self.assertEqual(result.data["content"], "")
            self.assertEqual(result.data["start_line"], 0)
            self.assertEqual(result.data["end_line"], 0)
            self.assertEqual(result.data["total_lines"], 0)
            self.assertFalse(result.data["truncated"])
            self.assertFalse(result.data["has_more"])
            self.assertEqual(result.data["line_ending"], "none")

        oob_empty = self.execute("read_file", {"path": "empty.txt", "offset": 2})
        self.assertFalse(oob_empty.ok)
        self.assertEqual(oob_empty.error.code, "line_range_out_of_bounds")

        (self.workspace / "three.txt").write_bytes(b"a\nb\nc\n")
        oob_nonempty = self.execute("read_file", {"path": "three.txt", "offset": 4})
        self.assertFalse(oob_nonempty.ok)
        self.assertEqual(oob_nonempty.error.code, "line_range_out_of_bounds")

    def test_read_file_rejects_invalid_line_arguments(self):
        (self.workspace / "doc.txt").write_bytes(b"a\nb\n")

        for extra in ({"offset": 0}, {"offset": -1}, {"limit": 0}):
            result = self.execute("read_file", {"path": "doc.txt", **extra})
            self.assertFalse(result.ok, extra)
            self.assertEqual(result.error.code, "invalid_arguments", extra)

    def test_read_file_image_ignores_line_range_options(self):
        (self.workspace / "tiny.png").write_bytes(_TINY_PNG_BYTES)

        for extra in (
            {"offset": 1},
            {"limit": 1},
            {"offset": 1, "limit": 10, "include_line_numbers": False},
            {"include_line_numbers": True},
        ):
            result = self.execute("read_file", {"path": "tiny.png", **extra})
            self.assertTrue(result.ok, extra)
            self.assertEqual(result.data["kind"], "image", extra)
            self.assertNotIn("numbered_content", result.data, extra)

        normal = self.execute("read_file", {"path": "tiny.png"})
        self.assertTrue(normal.ok)
        self.assertEqual(normal.data["kind"], "image")

    def test_null_like_optional_arguments_are_treated_as_omitted(self):
        target = self.workspace / "nullish.txt"
        written = self.execute(
            "write_file",
            {
                "path": "nullish.txt",
                "content": "alpha\nbeta\n",
                "mode": "write",
                "start_line": "None",
                "end_line": "None",
            },
        )
        self.assertTrue(written.ok)
        self.assertEqual(target.read_bytes(), b"alpha\nbeta\n")

        read = self.execute(
            "read_file",
            {
                "path": "nullish.txt",
                "offset": "None",
                "limit": "null",
                "include_line_numbers": False,
            },
        )
        self.assertTrue(read.ok)
        self.assertEqual(read.data["content"], "alpha\nbeta\n")

        inserted = self.execute(
            "write_file",
            {
                "path": "nullish.txt",
                "mode": "insert",
                "start_line": 2,
                "end_line": "None",
                "content": "mid",
            },
        )
        self.assertTrue(inserted.ok)
        self.assertEqual(target.read_bytes(), b"alpha\nmid\nbeta\n")

    def test_read_file_detects_line_endings(self):
        cases = (
            ("lf.txt", b"a\nb\n", "lf"),
            ("crlf.txt", b"a\r\nb\r\n", "crlf"),
            ("cr.txt", b"a\rb\r", "cr"),
            ("mixed.txt", b"a\r\nb\nc\n", "mixed"),
            ("none.txt", b"single line", "none"),
        )
        for name, raw, expected in cases:
            (self.workspace / name).write_bytes(raw)
            result = self.execute("read_file", {"path": name})
            self.assertTrue(result.ok, name)
            self.assertEqual(result.data["line_ending"], expected, name)

    def test_write_file_rejects_read_mode_and_range_with_write_mode(self):
        target = self.workspace / "doc.txt"
        original = b"alpha\nbeta\n"
        target.write_bytes(original)

        for args in (
            {"path": "doc.txt", "mode": "read"},
            {"path": "doc.txt", "mode": "read", "start_line": 1, "end_line": 1},
            {"path": "doc.txt", "content": "x", "start_line": 1},
            {"path": "doc.txt", "content": "x", "end_line": 1},
            {"path": "doc.txt", "mode": "write", "content": "x", "start_line": 1},
            {"path": "doc.txt", "mode": "write", "content": "x", "end_line": 1},
        ):
            result = self.execute("write_file", args)
            self.assertFalse(result.ok, args)
            self.assertEqual(result.error.code, "invalid_arguments", args)
            self.assertEqual(target.read_bytes(), original, args)

    def test_write_file_replace_multiline_single_and_trailing_newline(self):
        target = self.workspace / "multi.txt"
        target.write_bytes(b"l1\nl2\nl3\nl4\n")

        multi = self.execute(
            "write_file",
            {
                "path": "multi.txt",
                "mode": "replace",
                "start_line": 2,
                "end_line": 3,
                "content": "n2\nn3\nn3b",
            },
        )
        self.assertTrue(multi.ok)
        expected_multi = b"l1\nn2\nn3\nn3b\nl4\n"
        self.assertEqual(target.read_bytes(), expected_multi)
        self.assertEqual(multi.data["mode"], "replace")
        self.assertEqual(multi.data["lines_replaced"], 2)
        self.assertEqual(multi.data["lines_written"], 3)
        self.assertEqual(multi.data["total_lines"], 5)
        self.assertEqual(multi.data["bytes_written"], len(expected_multi))
        self.assertEqual(multi.data["encoding"], "utf-8")
        self.assertEqual(multi.data["line_ending"], "lf")
        self._assert_no_temp_files(self.workspace)

        single = self.execute(
            "write_file",
            {
                "path": "multi.txt",
                "mode": "replace",
                "start_line": 2,
                "content": "ONLY2",
            },
        )
        self.assertTrue(single.ok)
        self.assertEqual(target.read_bytes(), b"l1\nONLY2\nn3\nn3b\nl4\n")
        self.assertEqual(single.data["lines_replaced"], 1)
        self.assertEqual(single.data["lines_written"], 1)
        self.assertEqual(single.data["total_lines"], 5)

        keep_eol = self.execute(
            "write_file",
            {
                "path": "multi.txt",
                "mode": "replace",
                "start_line": 5,
                "content": "END5",
            },
        )
        self.assertTrue(keep_eol.ok)
        self.assertEqual(target.read_bytes(), b"l1\nONLY2\nn3\nn3b\nEND5\n")

        no_eol = self.workspace / "no_eol.txt"
        no_eol.write_bytes(b"a\nb\nc")
        replaced_no_eol = self.execute(
            "write_file",
            {
                "path": "no_eol.txt",
                "mode": "replace",
                "start_line": 3,
                "content": "C_NEW",
            },
        )
        self.assertTrue(replaced_no_eol.ok)
        self.assertEqual(no_eol.read_bytes(), b"a\nb\nC_NEW")

    def test_write_file_replace_preserves_crlf_bom_and_gbk(self):
        crlf_target = self.workspace / "crlf.txt"
        crlf_target.write_bytes(b"a\r\nb\r\nc\r\n")
        crlf_res = self.execute(
            "write_file",
            {
                "path": "crlf.txt",
                "mode": "replace",
                "start_line": 2,
                "content": "B1\nB2",
            },
        )
        self.assertTrue(crlf_res.ok)
        self.assertEqual(crlf_target.read_bytes(), b"a\r\nB1\r\nB2\r\nc\r\n")
        self.assertEqual(crlf_res.data["line_ending"], "crlf")

        bom_target = self.workspace / "bom.txt"
        bom_target.write_bytes(b"\xef\xbb\xbf" + "甲\n乙\n丙\n".encode("utf-8"))
        bom_res = self.execute(
            "write_file",
            {
                "path": "bom.txt",
                "mode": "replace",
                "start_line": 2,
                "content": "丁",
            },
        )
        self.assertTrue(bom_res.ok)
        bom_bytes = bom_target.read_bytes()
        self.assertTrue(bom_bytes.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(bom_bytes, b"\xef\xbb\xbf" + "甲\n丁\n丙\n".encode("utf-8"))
        self.assertEqual(bom_res.data["encoding"], "utf-8-sig")

        bom_delete = self.execute(
            "write_file",
            {
                "path": "bom.txt",
                "mode": "delete",
                "start_line": 1,
                "end_line": 2,
            },
        )
        self.assertTrue(bom_delete.ok)
        self.assertTrue(bom_target.read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertEqual(bom_target.read_bytes(), b"\xef\xbb\xbf" + "丙\n".encode("utf-8"))
        self.assertEqual(bom_delete.data["encoding"], "utf-8-sig")

        gbk_target = self.workspace / "gbk.txt"
        gbk_original = "第一行\n第二行\n第三行\n".encode("gbk")
        gbk_target.write_bytes(gbk_original)
        gbk_res = self.execute(
            "write_file",
            {
                "path": "gbk.txt",
                "mode": "replace",
                "start_line": 2,
                "content": "新二行",
            },
        )
        self.assertTrue(gbk_res.ok)
        expected_gbk = "第一行\n新二行\n第三行\n".encode("gbk")
        self.assertEqual(gbk_target.read_bytes(), expected_gbk)
        self.assertEqual(gbk_res.data["encoding"], "gbk")

        bad_gbk = self.execute(
            "write_file",
            {
                "path": "gbk.txt",
                "mode": "replace",
                "start_line": 2,
                "content": "😀",
            },
        )
        self.assertFalse(bad_gbk.ok)
        self.assertEqual(bad_gbk.error.code, "encoding_error")
        self.assertEqual(gbk_target.read_bytes(), expected_gbk)
        self._assert_no_temp_files(self.workspace)

    def test_write_file_insert_positions_and_validation(self):
        target = self.workspace / "ins.txt"
        target.write_bytes(b"a\nb\n")

        at_start = self.execute(
            "write_file",
            {"path": "ins.txt", "mode": "insert", "start_line": 1, "content": "top"},
        )
        self.assertTrue(at_start.ok)
        self.assertEqual(at_start.data["mode"], "insert")
        self.assertEqual(at_start.data["total_lines"], 3)
        self.assertEqual(target.read_bytes(), b"top\na\nb\n")

        at_mid = self.execute(
            "write_file",
            {"path": "ins.txt", "mode": "insert", "start_line": 2, "content": "m1\nm2"},
        )
        self.assertTrue(at_mid.ok)
        self.assertEqual(at_mid.data["total_lines"], 5)
        self.assertEqual(target.read_bytes(), b"top\nm1\nm2\na\nb\n")

        ignored_end = self.execute(
            "write_file",
            {
                "path": "ins.txt",
                "mode": "insert",
                "start_line": 1,
                "end_line": 1,
                "content": "x",
            },
        )
        self.assertTrue(ignored_end.ok)
        self.assertIsNone(ignored_end.data["end_line"])
        self.assertEqual(target.read_bytes(), b"x\ntop\nm1\nm2\na\nb\n")

        no_eol = self.workspace / "append_no_eol.txt"
        no_eol.write_bytes(b"a\nb")
        appended = self.execute(
            "write_file",
            {
                "path": "append_no_eol.txt",
                "mode": "insert",
                "start_line": 3,
                "content": "c",
            },
        )
        self.assertTrue(appended.ok)
        self.assertEqual(appended.data["total_lines"], 3)
        appended_bytes = no_eol.read_bytes()
        self.assertNotIn(b"bc", appended_bytes)
        self.assertIn(appended_bytes, (b"a\nb\nc", b"a\nb\nc\n"))

        empty = self.workspace / "empty_ins.txt"
        empty.write_bytes(b"")
        ins_empty = self.execute(
            "write_file",
            {
                "path": "empty_ins.txt",
                "mode": "insert",
                "start_line": 1,
                "content": "first",
            },
        )
        self.assertTrue(ins_empty.ok)
        self.assertEqual(ins_empty.data["total_lines"], 1)
        self.assertIn(empty.read_bytes(), (b"first", b"first\n"))
        self._assert_no_temp_files(self.workspace)

    def test_write_file_delete_single_range_all_and_validation(self):
        target = self.workspace / "del.txt"
        target.write_bytes(b"a\nb\nc\nd\n")

        reject_content = self.execute(
            "write_file",
            {
                "path": "del.txt",
                "mode": "delete",
                "start_line": 2,
                "content": "unexpected",
            },
        )
        self.assertFalse(reject_content.ok)
        self.assertEqual(reject_content.error.code, "invalid_arguments")
        self.assertEqual(target.read_bytes(), b"a\nb\nc\nd\n")

        del_one = self.execute(
            "write_file",
            {"path": "del.txt", "mode": "delete", "start_line": 2},
        )
        self.assertTrue(del_one.ok)
        self.assertEqual(del_one.data["mode"], "delete")
        self.assertEqual(del_one.data["total_lines"], 3)
        self.assertEqual(target.read_bytes(), b"a\nc\nd\n")

        del_range = self.execute(
            "write_file",
            {"path": "del.txt", "mode": "delete", "start_line": 2, "end_line": 3},
        )
        self.assertTrue(del_range.ok)
        self.assertEqual(del_range.data["total_lines"], 1)
        self.assertEqual(target.read_bytes(), b"a\n")

        del_all = self.execute(
            "write_file",
            {"path": "del.txt", "mode": "delete", "start_line": 1, "end_line": 1},
        )
        self.assertTrue(del_all.ok)
        self.assertEqual(del_all.data["total_lines"], 0)
        self.assertEqual(target.read_bytes(), b"")
        self._assert_no_temp_files(self.workspace)

    def test_write_file_line_edit_bounds_and_target_errors(self):
        target = self.workspace / "bounds.txt"
        original = b"one\ntwo\n"
        target.write_bytes(original)

        for args, expected_code in (
            ({"mode": "replace", "start_line": 1, "end_line": 3, "content": "x"}, "line_range_out_of_bounds"),
            ({"mode": "replace", "start_line": 3, "content": "x"}, "line_range_out_of_bounds"),
            ({"mode": "replace", "start_line": 2, "end_line": 1, "content": "x"}, "invalid_arguments"),
            ({"mode": "delete", "start_line": 1, "end_line": 3}, "line_range_out_of_bounds"),
            ({"mode": "delete", "start_line": 3}, "line_range_out_of_bounds"),
            ({"mode": "delete", "start_line": 2, "end_line": 1}, "invalid_arguments"),
            ({"mode": "insert", "start_line": 4, "content": "x"}, "line_range_out_of_bounds"),
        ):
            res = self.execute("write_file", {"path": "bounds.txt", **args})
            self.assertFalse(res.ok, args)
            self.assertEqual(res.error.code, expected_code, args)
            self.assertEqual(target.read_bytes(), original, args)

        for mode in ("replace", "insert", "delete"):
            extra = {"content": "x"} if mode != "delete" else {}
            missing = self.execute(
                "write_file", {"path": "nope.txt", "mode": mode, "start_line": 1, **extra}
            )
            self.assertFalse(missing.ok, mode)
            self.assertEqual(missing.error.code, "path_not_found", mode)
            self.assertFalse((self.workspace / "nope.txt").exists())

        folder = self.workspace / "dir"
        folder.mkdir()
        for mode in ("replace", "insert", "delete"):
            extra = {"content": "x"} if mode != "delete" else {}
            on_dir = self.execute(
                "write_file", {"path": "dir", "mode": mode, "start_line": 1, **extra}
            )
            self.assertFalse(on_dir.ok, mode)
            self.assertEqual(on_dir.error.code, "not_a_file", mode)

    def test_write_file_rejects_binary_lossy_and_image_line_edits(self):
        bin_target = self.workspace / "bin.dat"
        bin_raw = b"hello\x00world\n"
        bin_target.write_bytes(bin_raw)
        bin_res = self.execute(
            "write_file",
            {"path": "bin.dat", "mode": "replace", "start_line": 1, "content": "x"},
        )
        self.assertFalse(bin_res.ok)
        self.assertIn(bin_res.error.code, ("binary_file", "unsupported_encoding"))
        self.assertEqual(bin_target.read_bytes(), bin_raw)

        lossy_target = self.workspace / "lossy.txt"
        lossy_raw = b"\xff\xfe\x80\x81\nline2\n"
        lossy_target.write_bytes(lossy_raw)
        lossy_res = self.execute(
            "write_file",
            {"path": "lossy.txt", "mode": "replace", "start_line": 1, "content": "x"},
        )
        self.assertFalse(lossy_res.ok)
        self.assertIn(lossy_res.error.code, ("binary_file", "unsupported_encoding"))
        self.assertEqual(lossy_target.read_bytes(), lossy_raw)

        img_target = self.workspace / "pic.png"
        img_target.write_bytes(_TINY_PNG_BYTES)
        img_res = self.execute(
            "write_file",
            {"path": "pic.png", "mode": "replace", "start_line": 1, "content": "x"},
        )
        self.assertFalse(img_res.ok)
        self.assertIn(img_res.error.code, ("not_a_text_file", "binary_file"))
        self.assertEqual(img_target.read_bytes(), _TINY_PNG_BYTES)

    def test_line_io_blocks_workspace_escape(self):
        outside = self.root / "outside.txt"
        original = b"secret1\nsecret2\n"
        outside.write_bytes(original)

        for tool, args in (
            ("read_file", {"path": "../outside.txt", "offset": 1, "limit": 1}),
            ("write_file", {"path": "../outside.txt", "mode": "replace", "start_line": 1, "content": "x"}),
            ("write_file", {"path": "../outside.txt", "mode": "insert", "start_line": 1, "content": "x"}),
            ("write_file", {"path": "../outside.txt", "mode": "delete", "start_line": 1}),
        ):
            res = self.execute(tool, args)
            self.assertFalse(res.ok, (tool, args))
            self.assertEqual(res.error.code, "path_outside_workspace", (tool, args))
            self.assertEqual(outside.read_bytes(), original)

    def test_write_file_line_edit_enforces_size_limits(self):
        small = self.workspace / "small.txt"
        small_original = b"line1\nline2\n"
        small.write_bytes(small_original)

        too_big_content = self.execute(
            "write_file",
            {
                "path": "small.txt",
                "mode": "replace",
                "start_line": 1,
                "content": "x" * (MAX_WRITE_BYTES + 1),
            },
        )
        self.assertFalse(too_big_content.ok)
        self.assertEqual(too_big_content.error.code, "content_too_large")
        self.assertEqual(small.read_bytes(), small_original)

        huge = self.workspace / "huge.txt"
        chunk = b"x" * 1023 + b"\n"
        huge_bytes = chunk * (_MAX_EDIT_FILE_BYTES // len(chunk)) + b"z"
        self.assertEqual(len(huge_bytes), _MAX_EDIT_FILE_BYTES + 1)
        huge.write_bytes(huge_bytes)
        expected_hash = hashlib.sha256(huge_bytes).hexdigest()

        too_big_file = self.execute(
            "write_file",
            {
                "path": "huge.txt",
                "mode": "replace",
                "start_line": 1,
                "content": "short",
            },
        )
        self.assertFalse(too_big_file.ok)
        self.assertEqual(too_big_file.error.code, "file_too_large")
        self.assertEqual(huge.stat().st_size, _MAX_EDIT_FILE_BYTES + 1)
        self.assertEqual(hashlib.sha256(huge.read_bytes()).hexdigest(), expected_hash)
        self._assert_no_temp_files(self.workspace)

    @unittest.skipIf(os.name == "nt", "POSIX 权限位行为")
    def test_posix_write_file_line_edit_preserves_executable_mode(self):
        script = self.workspace / "run.sh"
        script.write_bytes(b"#!/bin/sh\necho old\n")
        os.chmod(script, 0o755)

        res = self.execute(
            "write_file",
            {
                "path": "run.sh",
                "mode": "replace",
                "start_line": 2,
                "content": "echo new",
            },
        )
        self.assertTrue(res.ok)
        self.assertEqual(script.read_bytes(), b"#!/bin/sh\necho new\n")
        self.assertEqual(stat.S_IMODE(script.stat().st_mode), 0o755)
        self._assert_no_temp_files(self.workspace)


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

    @unittest.skipIf(os.name == "nt", "POSIX 独立进程组行为")
    def test_posix_timeout_terminates_entire_process_group(self):
        shell_pid_file = self.root / "shell.pid"
        shell_pgid_file = self.root / "shell.pgid"
        child_pid_file = self.root / "child.pid"
        command = (
            f"echo $$ > {shlex.quote(str(shell_pid_file))}; "
            f"ps -o pgid= -p $$ | tr -d ' ' > {shlex.quote(str(shell_pgid_file))}; "
            f"sleep 30 >/dev/null 2>&1 & echo $! > {shlex.quote(str(child_pid_file))}; "
            "wait"
        )
        shell_pid = None
        child_pid = None
        try:
            result = self.execute(
                "run_command", {"command": command, "timeout_seconds": 0.2}
            )
            self.assertFalse(result.ok)
            self.assertEqual(result.error.code, "command_timeout")
            shell_pid = int(shell_pid_file.read_text(encoding="utf-8").strip())
            shell_pgid = int(shell_pgid_file.read_text(encoding="utf-8").strip())
            child_pid = int(child_pid_file.read_text(encoding="utf-8").strip())
            self.assertEqual(shell_pgid, shell_pid)
            self.assertNotEqual(shell_pgid, os.getpgrp())
            self.assertFalse(_posix_process_running(child_pid))
        finally:
            _kill_posix_process(child_pid)
            _kill_posix_process(shell_pid)

    @unittest.skipIf(os.name == "nt", "POSIX 子进程继承输出管道行为")
    def test_posix_timeout_does_not_wait_for_inherited_pipes(self):
        child_pid_file = self.root / "pipe-child.pid"
        command = (
            f"sleep 2 & echo $! > {shlex.quote(str(child_pid_file))}; wait"
        )
        child_pid = None
        try:
            started = time.monotonic()
            result = self.execute(
                "run_command", {"command": command, "timeout_seconds": 0.2}
            )
            elapsed = time.monotonic() - started
            child_pid = int(child_pid_file.read_text(encoding="utf-8").strip())
            self.assertFalse(result.ok)
            self.assertEqual(result.error.code, "command_timeout")
            self.assertLess(elapsed, 1.5)
            self.assertFalse(_posix_process_running(child_pid))
        finally:
            _kill_posix_process(child_pid)

    @unittest.skipIf(os.name == "nt", "POSIX 独立进程组取消行为")
    def test_posix_cancellation_terminates_entire_process_group(self):
        child_pid_file = self.root / "cancelled-child.pid"
        command = (
            f"sleep 30 >/dev/null 2>&1 & echo $! > {shlex.quote(str(child_pid_file))}; "
            "wait"
        )
        child_pid = None
        try:
            asyncio.run(self._cancel_command(command, child_pid_file))
            child_pid = int(child_pid_file.read_text(encoding="utf-8").strip())
            self.assertFalse(_posix_process_running(child_pid))
        finally:
            _kill_posix_process(child_pid)

    async def _cancel_command(self, command, child_pid_file, extra_pid_file=None):
        task = asyncio.create_task(
            self.registry.execute(
                "run_command", {"command": command, "timeout_seconds": 60}, self.ctx
            )
        )
        for _ in range(500):
            ready = child_pid_file.exists() and child_pid_file.stat().st_size > 0
            if extra_pid_file is not None:
                ready = (
                    ready
                    and extra_pid_file.exists()
                    and extra_pid_file.stat().st_size > 0
                )
            if ready:
                break
            await asyncio.sleep(0.02)
        self.assertTrue(child_pid_file.exists())
        if extra_pid_file is not None:
            self.assertTrue(extra_pid_file.exists())
            await asyncio.sleep(0.05)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task

    def test_command_output_limit_is_enforced(self):
        command = (
            "1..20000 | ForEach-Object { 'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxx' }"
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

    def _write_tree_script(self, name: str) -> tuple[Path, Path, Path]:
        script = self.root / f"{name}-tree.py"
        script.write_text(_TREE_CHILD_SCRIPT, encoding="utf-8")
        return (
            script,
            self.root / f"{name}-child.pid",
            self.root / f"{name}-grandchild.pid",
        )

    def test_shell_program_selects_powershell_on_windows_and_sh_on_posix(self):
        from app.tools import commands

        commands._windows_powershell.cache_clear()
        try:
            with (
                mock.patch.object(commands.os, "name", "nt"),
                mock.patch.object(
                    commands.shutil, "which", return_value="/usr/local/bin/pwsh"
                ) as which,
            ):
                program = commands.build_shell_program("Write-Output 'hi'")
                self.assertEqual(program[0], "pwsh")
                self.assertEqual(program[1:7], _POWERSHELL_FLAGS)
                self.assertEqual(len(program), 8)
                self.assertIn(_POWERSHELL_UTF8_BOOTSTRAP, program[7])
                self.assertIn("Write-Output 'hi'", program[7])
                commands.build_shell_program("Get-Location")
                self.assertEqual(which.call_count, 1, "pwsh 探测结果必须缓存")
            commands._windows_powershell.cache_clear()
            with (
                mock.patch.object(commands.os, "name", "nt"),
                mock.patch.object(commands.shutil, "which", return_value=None) as which,
            ):
                program = commands.build_shell_program("Get-Location")
                self.assertEqual(program[0], "powershell.exe")
                self.assertEqual(program[1:7], _POWERSHELL_FLAGS)
                which.assert_called_once_with("pwsh")
            with mock.patch.object(commands.os, "name", "posix"):
                self.assertEqual(
                    commands.build_shell_program("echo hi"),
                    ["/bin/sh", "-c", "echo hi"],
                )
        finally:
            commands._windows_powershell.cache_clear()

    def test_posix_foreground_command_uses_bin_sh_and_new_session(self):
        from app.tools import commands

        with tempfile.TemporaryDirectory() as tmp:
            registry = build_default_registry()
            ctx = ToolContext(workspace=tmp)
            created: list[tuple[tuple, dict]] = []

            class FakeProcess:
                pid = 424242
                returncode = None

                def __init__(self):
                    self.stdout = asyncio.StreamReader()
                    self.stderr = asyncio.StreamReader()
                    self.stdout.feed_data(b"posix-ok\n")
                    self.stdout.feed_eof()
                    self.stderr.feed_eof()

                async def wait(self):
                    self.returncode = 0
                    return 0

            async def fake_exec(*args, **kwargs):
                created.append((args, dict(kwargs)))
                return FakeProcess()

            with (
                mock.patch.object(commands.os, "name", "posix"),
                mock.patch.object(
                    commands.asyncio,
                    "create_subprocess_exec",
                    side_effect=fake_exec,
                ),
            ):
                result = asyncio.run(
                    registry.execute("run_command", {"command": "echo posix-ok"}, ctx)
                )
            self.assertTrue(result.ok, result.error)
            self.assertEqual(result.data["stdout"], "posix-ok\n")
            self.assertEqual(len(created), 1)
            args, kwargs = created[0]
            self.assertEqual(list(args), ["/bin/sh", "-c", "echo posix-ok"])
            self.assertTrue(kwargs.get("start_new_session"))
            self.assertNotIn("creationflags", kwargs)

    @unittest.skipUnless(os.name == "nt", "仅在 Windows 验证 PowerShell 执行语义")
    def test_windows_command_runs_in_powershell(self):
        location = self.execute("run_command", {"command": "Get-Location"})
        self.assertTrue(location.ok, location.error)
        self.assertEqual(location.data["exit_code"], 0)
        self.assertIn(
            os.path.normcase(str(self.workspace.resolve())),
            os.path.normcase(location.data["stdout"]),
        )
        version = self.execute(
            "run_command", {"command": "$PSVersionTable.PSVersion.ToString()"}
        )
        self.assertTrue(version.ok, version.error)
        self.assertRegex(version.data["stdout"].strip(), r"^\d+\.\d+")
        edition = self.execute(
            "run_command", {"command": "$PSVersionTable.PSEdition"}
        )
        self.assertTrue(edition.ok, edition.error)
        self.assertIn(edition.data["stdout"].strip(), ("Desktop", "Core"))

    @unittest.skipUnless(os.name == "nt", "仅在 Windows 验证 PowerShell 语法")
    def test_windows_command_supports_powershell_syntax(self):
        pipeline = self.execute(
            "run_command", {"command": "1..3 | ForEach-Object { $_ * 2 }"}
        )
        self.assertTrue(pipeline.ok, pipeline.error)
        self.assertEqual(pipeline.data["stdout"].split(), ["2", "4", "6"])

        env_cmd = (
            "$env:MYAGENT_PS_VAR = 'ps-value'; "
            'Write-Output "env=$env:MYAGENT_PS_VAR"; '
            "Write-Output 'second-step'"
        )
        env_result = self.execute("run_command", {"command": env_cmd})
        self.assertTrue(env_result.ok, env_result.error)
        self.assertIn("env=ps-value", env_result.data["stdout"])
        self.assertIn("second-step", env_result.data["stdout"])

        multiline = (
            "$total = 0\n"
            "1..5 | ForEach-Object { $total += $_ }\n"
            'Write-Output "total=$total"'
        )
        multiline_result = self.execute("run_command", {"command": multiline})
        self.assertTrue(multiline_result.ok, multiline_result.error)
        self.assertIn("total=15", multiline_result.data["stdout"])

        quotes = self.execute(
            "run_command",
            {"command": "Write-Output ('quoted ' + \"双引号\" + ' ' + (2 + 3))"},
        )
        self.assertTrue(quotes.ok, quotes.error)
        self.assertIn("quoted 双引号 5", quotes.data["stdout"])

    @unittest.skipUnless(os.name == "nt", "仅在 Windows 验证 PowerShell 退出码语义")
    def test_windows_command_exit_codes_preserve_stdout_and_stderr(self):
        exited = self.execute(
            "run_command",
            {
                "command": (
                    "Write-Output 'out-before'; "
                    "[Console]::Error.WriteLine('err-before'); exit 3"
                )
            },
        )
        self.assertFalse(exited.ok)
        self.assertEqual(exited.error.code, "command_failed")
        self.assertEqual(exited.data["exit_code"], 3)
        self.assertIn("out-before", exited.data["stdout"])
        self.assertIn("err-before", exited.data["stderr"])

        native_script = (
            "import sys; print('native-out'); "
            "sys.stderr.write('native-err'); sys.exit(7)"
        )
        native = self.execute(
            "run_command",
            {"command": f'& "{sys.executable}" -c "{native_script}"'},
        )
        self.assertFalse(native.ok)
        self.assertEqual(native.error.code, "command_failed")
        self.assertEqual(native.data["exit_code"], 7)
        self.assertIn("native-out", native.data["stdout"])
        self.assertIn("native-err", native.data["stderr"])

        continued = self.execute(
            "run_command",
            {
                "command": (
                    "Get-Item 'no_such_path_myagent_xyz'; "
                    "Write-Output 'continued-after-error'"
                )
            },
        )
        self.assertTrue(continued.ok, continued.error)
        self.assertIn("continued-after-error", continued.data["stdout"])
        self.assertIn("no_such_path_myagent_xyz", continued.data["stderr"])

        cmdlet_error = self.execute(
            "run_command", {"command": "Write-Error 'cmdlet-boom'"}
        )
        self.assertFalse(cmdlet_error.ok)
        self.assertEqual(cmdlet_error.error.code, "command_failed")
        self.assertNotEqual(cmdlet_error.data["exit_code"], 0)
        self.assertIn("cmdlet-boom", cmdlet_error.data["stderr"])

    @unittest.skipUnless(os.name == "nt", "仅在 Windows 验证中文 UTF-8 输出")
    def test_windows_command_utf8_chinese_output(self):
        native_script = (
            "import sys; "
            "sys.stdout.buffer.write('原生命令中文'.encode('utf-8'))"
        )
        command = (
            "Write-Output '中文输出无乱码'; "
            f'& "{sys.executable}" -c "{native_script}"'
        )
        result = self.execute("run_command", {"command": command})
        self.assertTrue(result.ok, result.error)
        self.assertIn("中文输出无乱码", result.data["stdout"])
        self.assertIn("原生命令中文", result.data["stdout"])
        self.assertEqual(result.data["encoding"], "utf-8")
        self.assertFalse(result.data["stdout_truncated"])

    @unittest.skipUnless(os.name == "nt", "仅在 Windows 验证 PowerShell 进程树超时终止")
    def test_windows_command_timeout_terminates_powershell_process_tree(self):
        script, child_pid_file, grandchild_pid_file = self._write_tree_script(
            "timeout"
        )
        command = (
            f'& "{sys.executable}" -u "{script}" '
            f'"{child_pid_file}" "{grandchild_pid_file}"'
        )
        launched: list[int] = []
        real_exec = asyncio.create_subprocess_exec

        async def spy_exec(*args, **kwargs):
            process = await real_exec(*args, **kwargs)
            if args and args[0] != "taskkill":
                launched.append(process.pid)
            return process

        pids: list[int] = []
        try:
            with mock.patch(
                "app.tools.commands.asyncio.create_subprocess_exec",
                side_effect=spy_exec,
            ):
                result = self.execute(
                    "run_command", {"command": command, "timeout_seconds": 2.0}
                )
            self.assertFalse(result.ok)
            self.assertEqual(result.error.code, "command_timeout")
            self.assertTrue(result.data["timed_out"])
            self.assertLess(result.duration_ms, 8000)
            self.assertEqual(len(launched), 1)
            child_pid = int(child_pid_file.read_text(encoding="utf-8").strip())
            grandchild_pid = int(
                grandchild_pid_file.read_text(encoding="utf-8").strip()
            )
            pids = [*launched, child_pid, grandchild_pid]
            self.assertTrue(
                _wait_until(
                    lambda: not any(_windows_process_running(pid) for pid in pids)
                ),
                f"进程树成员仍存活：{pids}",
            )
        finally:
            for pid in pids:
                _kill_windows_pid(pid)

    @unittest.skipUnless(os.name == "nt", "仅在 Windows 验证 PowerShell 进程树取消终止")
    def test_windows_cancellation_terminates_powershell_process_tree(self):
        script, child_pid_file, grandchild_pid_file = self._write_tree_script(
            "cancel"
        )
        command = (
            f'& "{sys.executable}" -u "{script}" '
            f'"{child_pid_file}" "{grandchild_pid_file}"'
        )
        launched: list[int] = []
        real_exec = asyncio.create_subprocess_exec

        async def spy_exec(*args, **kwargs):
            process = await real_exec(*args, **kwargs)
            if args and args[0] != "taskkill":
                launched.append(process.pid)
            return process

        pids: list[int] = []
        try:
            with mock.patch(
                "app.tools.commands.asyncio.create_subprocess_exec",
                side_effect=spy_exec,
            ):
                asyncio.run(
                    self._cancel_command(
                        command, child_pid_file, extra_pid_file=grandchild_pid_file
                    )
                )
            child_pid = int(child_pid_file.read_text(encoding="utf-8").strip())
            grandchild_pid = int(
                grandchild_pid_file.read_text(encoding="utf-8").strip()
            )
            pids = [*launched, child_pid, grandchild_pid]
            self.assertEqual(len(launched), 1)
            self.assertTrue(
                _wait_until(
                    lambda: not any(_windows_process_running(pid) for pid in pids)
                ),
                f"进程树成员仍存活：{pids}",
            )
        finally:
            for pid in pids:
                _kill_windows_pid(pid)

    @unittest.skipUnless(os.name == "nt", "仅在 Windows 验证 CREATE_NO_WINDOW")
    def test_windows_command_and_taskkill_hide_console_window(self):
        from app.tools.commands import terminate_process

        recorded: list[tuple[tuple, dict]] = []
        real_exec = asyncio.create_subprocess_exec

        async def spy_exec(*args, **kwargs):
            recorded.append((args, dict(kwargs)))
            return await real_exec(*args, **kwargs)

        with mock.patch("app.tools.commands.asyncio.create_subprocess_exec", side_effect=spy_exec):
            result = self.execute("run_command", {"command": "echo silent"})
            self.assertTrue(result.ok)
            self.assertEqual(len(recorded), 1)
            launch_args, launch_kwargs = recorded[0]
            self.assertEqual(
                launch_args[0],
                "pwsh" if shutil.which("pwsh") else "powershell.exe",
            )
            self.assertEqual(list(launch_args[1:7]), _POWERSHELL_FLAGS)
            self.assertEqual(len(launch_args), 8)
            self.assertIn(_POWERSHELL_UTF8_BOOTSTRAP, launch_args[7])
            self.assertIn("echo silent", launch_args[7])
            self.assertEqual(
                launch_kwargs.get("creationflags"),
                subprocess.CREATE_NO_WINDOW,
            )

        kill_calls: list[tuple[tuple, dict]] = []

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
            kill_calls.append((args, dict(kwargs)))
            return DummyKiller()

        with mock.patch("app.tools.commands.asyncio.create_subprocess_exec", side_effect=fake_kill_exec):
            asyncio.run(terminate_process(DummyTarget()))
        self.assertEqual(len(kill_calls), 1)
        kill_args, kill_kwargs = kill_calls[0]
        self.assertEqual(kill_args[:2], ("taskkill", "/F"))
        self.assertIn("/T", kill_args)
        self.assertIn("/PID", kill_args)
        self.assertEqual(
            kill_kwargs.get("creationflags"),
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

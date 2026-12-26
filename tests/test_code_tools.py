from __future__ import annotations

import asyncio
import base64
import codecs
import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from app.schemas import PERMISSION_MODE_AUTO, PERMISSION_MODE_BYPASS
from app.tools.base import ToolContext
from app.tools.registry import build_default_registry, build_subagent_registry

_TINY_PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
_ENVELOPE_DURATION_MS = 9_999_999_999
_MAX_OUTPUT_BYTES = 64 * 1024


def _envelope_bytes(data: dict) -> int:
    envelope = {
        "ok": True,
        "data": data,
        "error": None,
        "duration_ms": _ENVELOPE_DURATION_MS,
    }
    return len(json.dumps(envelope, ensure_ascii=False).encode("utf-8"))


def _make_dir_link(link: Path, target: Path) -> None:
    if os.name == "nt":
        result = subprocess.run(
            ["cmd.exe", "/c", "mklink", "/J", str(link), str(target)],
            capture_output=True,
        )
        if result.returncode != 0:
            output = (result.stderr or result.stdout).decode("utf-8", errors="replace")
            raise unittest.SkipTest(f"当前系统无法创建目录联接：{output}")
    else:
        try:
            os.symlink(target, link, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            raise unittest.SkipTest(f"当前系统无法创建目录符号链接：{exc}") from exc


def _make_file_link(link: Path, target: Path) -> None:
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError) as exc:
        raise unittest.SkipTest(f"当前系统无法创建文件符号链接：{exc}") from exc


class CodeToolTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.registry = build_default_registry()
        self.auto_ctx = ToolContext(
            workspace=str(self.workspace), permission_mode=PERMISSION_MODE_AUTO
        )
        self.bypass_ctx = ToolContext(
            workspace=str(self.workspace), permission_mode=PERMISSION_MODE_BYPASS
        )

    def tearDown(self):
        self._tmp.cleanup()

    def execute(self, name, arguments, ctx=None):
        return asyncio.run(self.registry.execute(name, arguments, ctx or self.auto_ctx))

    def write(self, rel_path: str, content: str | bytes, encoding: str = "utf-8") -> Path:
        target = self.workspace / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_bytes(content.encode(encoding))
        return target


class CodeToolRegistryTests(CodeToolTestCase):
    def test_specs_and_registries_register_code_tools(self):
        from app.tools.search import GLOB_SPEC, GREP_SPEC, PATCH_FILE_SPEC

        self.assertEqual(GREP_SPEC.name, "grep")
        self.assertEqual(GLOB_SPEC.name, "glob")
        self.assertEqual(PATCH_FILE_SPEC.name, "patch_file")

        default_registry = build_default_registry()
        for name in ("grep", "glob", "patch_file"):
            self.assertIn(name, default_registry.names)
        for legacy in (
            "read_file",
            "write_file",
            "list_files",
            "run_command",
            "command_status",
            "stop_command",
            "run_subagent",
            "subagent_status",
            "stop_subagent",
            "load_skill",
            "read_skill_resource",
            "web_search",
            "fetch_url",
        ):
            self.assertIn(legacy, default_registry.names)

        sub_registry = build_subagent_registry()
        for name in ("grep", "glob", "patch_file"):
            self.assertIn(name, sub_registry.names)
        for name in ("read_file", "write_file", "list_files", "run_command", "web_search", "fetch_url"):
            self.assertIn(name, sub_registry.names)
        self.assertNotIn("load_skill", sub_registry.names)
        self.assertNotIn("read_skill_resource", sub_registry.names)

        definitions = default_registry.definitions()
        names = [item["function"]["name"] for item in definitions]
        for name in ("grep", "glob", "patch_file"):
            self.assertEqual(names.count(name), 1)
        sub_names = [item["function"]["name"] for item in sub_registry.definitions()]
        for name in ("grep", "glob", "patch_file"):
            self.assertEqual(sub_names.count(name), 1)

    def test_schemas_required_fields_defaults_and_bounds(self):
        from app.tools.search import GLOB_SPEC, GREP_SPEC, PATCH_FILE_SPEC

        grep_schema = GREP_SPEC.raw_schema()
        self.assertEqual(grep_schema["required"], ["pattern"])
        grep_props = grep_schema["properties"]
        self.assertEqual(grep_props["path"]["default"], ".")
        self.assertEqual(grep_props["case_sensitive"]["default"], True)
        self.assertEqual(grep_props["context_lines"]["default"], 0)
        self.assertEqual(grep_props["context_lines"]["minimum"], 0)
        self.assertEqual(grep_props["context_lines"]["maximum"], 5)
        self.assertEqual(grep_props["max_results"]["default"], 100)
        self.assertEqual(grep_props["max_results"]["minimum"], 1)
        self.assertEqual(grep_props["max_results"]["maximum"], 500)
        self.assertIn("include", grep_props)

        glob_schema = GLOB_SPEC.raw_schema()
        self.assertEqual(glob_schema["required"], ["pattern"])
        glob_props = glob_schema["properties"]
        self.assertEqual(glob_props["path"]["default"], ".")
        self.assertEqual(glob_props["limit"]["default"], 200)
        self.assertEqual(glob_props["limit"]["minimum"], 1)
        self.assertEqual(glob_props["limit"]["maximum"], 1000)

        patch_schema = PATCH_FILE_SPEC.raw_schema()
        self.assertEqual(
            sorted(patch_schema["required"]), ["new_string", "old_string", "path"]
        )
        patch_props = patch_schema["properties"]
        self.assertEqual(patch_props["replace_all"]["default"], False)
        self.assertEqual(patch_props["old_string"]["minLength"], 1)


class GrepToolTests(CodeToolTestCase):
    def test_grep_include_case_context_sorting_and_file_path(self):
        self.write(
            "app/a.py",
            "alpha\nneedle one\nmiddle\nneedle two\ntail\n",
        )
        self.write("app/sub/b.py", "header\nNeedle upper\nneedle lower\n")
        self.write("docs/readme.md", "intro\nneedle in md\n")
        self.write("root.py", "needle root\n")

        result = self.execute("grep", {"pattern": "needle"})
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.data["pattern"], "needle")
        self.assertEqual(result.data["path"], ".")
        pairs = [(m["path"], m["line"]) for m in result.data["matches"]]
        self.assertEqual(
            pairs,
            [
                ("app/a.py", 2),
                ("app/a.py", 4),
                ("app/sub/b.py", 3),
                ("docs/readme.md", 2),
                ("root.py", 1),
            ],
        )
        self.assertEqual(result.data["matches"][0]["text"], "needle one")
        self.assertEqual(result.data["total_matches"], 5)
        self.assertFalse(result.data["truncated"])
        self.assertNotIn("before", result.data["matches"][0])
        self.assertNotIn("after", result.data["matches"][0])

        sensitive = self.execute("grep", {"pattern": "needle", "case_sensitive": False})
        self.assertTrue(sensitive.ok, sensitive.error)
        insensitive_pairs = [(m["path"], m["line"]) for m in sensitive.data["matches"]]
        self.assertIn(("app/sub/b.py", 2), insensitive_pairs)
        self.assertEqual(sensitive.data["total_matches"], 6)

        py_only = self.execute("grep", {"pattern": "needle", "include": "*.py"})
        self.assertTrue(py_only.ok, py_only.error)
        py_paths = [m["path"] for m in py_only.data["matches"]]
        self.assertNotIn("docs/readme.md", py_paths)
        self.assertIn("app/sub/b.py", py_paths)
        self.assertIn("root.py", py_paths)

        brace = self.execute("grep", {"pattern": "needle", "include": "*.{py,md}"})
        brace_paths = {m["path"] for m in brace.data["matches"]}
        self.assertIn("docs/readme.md", brace_paths)
        self.assertIn("app/a.py", brace_paths)

        double_star = self.execute("grep", {"pattern": "needle", "include": "**/*.py"})
        star_paths = {m["path"] for m in double_star.data["matches"]}
        self.assertEqual(
            star_paths, {"app/a.py", "app/sub/b.py", "root.py"}
        )

        context = self.execute(
            "grep",
            {"pattern": "needle two", "path": "app/a.py", "context_lines": 2},
        )
        self.assertTrue(context.ok, context.error)
        self.assertEqual(context.data["path"], "app/a.py")
        self.assertEqual(len(context.data["matches"]), 1)
        match = context.data["matches"][0]
        self.assertEqual(match["path"], "app/a.py")
        self.assertEqual(match["line"], 4)
        self.assertEqual(match["before"], ["needle one", "middle"])
        self.assertEqual(match["after"], ["tail"])

        edge_context = self.execute(
            "grep", {"pattern": "needle", "path": "root.py", "context_lines": 3}
        )
        edge_match = edge_context.data["matches"][0]
        self.assertEqual(edge_match["before"], [])
        self.assertEqual(edge_match["after"], [])

    def test_grep_invalid_arguments(self):
        self.write("a.txt", "needle\n")
        for payload in (
            {"pattern": "("},
            {"pattern": "[unclosed"},
            {"pattern": ""},
            {"pattern": "needle", "context_lines": 6},
            {"pattern": "needle", "context_lines": -1},
            {"pattern": "needle", "max_results": 0},
            {"pattern": "needle", "max_results": 501},
            {"pattern": "needle", "path": ""},
            {"pattern": "needle", "include": ""},
        ):
            result = self.execute("grep", payload)
            self.assertFalse(result.ok, payload)
            self.assertEqual(result.error.code, "invalid_arguments", (payload, result.error))

        result = self.execute("grep", {"pattern": "needle", "max_results": 500})
        self.assertTrue(result.ok, result.error)
        self.assertTrue(
            self.execute("grep", {"pattern": "needle", "context_lines": 5}).ok
        )

    def test_grep_max_results_truncation_and_total_matches(self):
        self.write("a.py", "".join(f"hit {i}\n" for i in range(1, 4)))
        self.write("b.py", "".join(f"hit {i}\n" for i in range(1, 4)))

        result = self.execute("grep", {"pattern": "hit", "max_results": 4})
        self.assertTrue(result.ok, result.error)
        self.assertTrue(result.data["truncated"])
        self.assertEqual(result.data["total_matches"], 6)
        self.assertEqual(len(result.data["matches"]), 4)
        self.assertEqual(
            [(m["path"], m["line"]) for m in result.data["matches"]],
            [("a.py", 1), ("a.py", 2), ("a.py", 3), ("b.py", 1)],
        )

    def test_grep_truncates_output_to_64kb_utf8(self):
        lines = "".join(f"needle {'长' * 400} {i}\n" for i in range(200))
        self.write("big_lines.txt", lines)
        result = self.execute("grep", {"pattern": "needle"})
        self.assertTrue(result.ok, result.error)
        self.assertTrue(result.data["truncated"])
        self.assertLessEqual(_envelope_bytes(result.data), _MAX_OUTPUT_BYTES)
        self.assertGreaterEqual(len(result.data["matches"]), 1)
        self.assertEqual(result.data["total_matches"], 200)

        huge = "needle " + "宽" * 50_000 + "\nsecond needle\n"
        self.write("huge_line.txt", huge)
        result = self.execute("grep", {"pattern": "needle", "path": "huge_line.txt"})
        self.assertTrue(result.ok, result.error)
        self.assertTrue(result.data["truncated"])
        self.assertLessEqual(_envelope_bytes(result.data), _MAX_OUTPUT_BYTES)
        self.assertEqual(len(result.data["matches"]), 1)
        self.assertLess(len(result.data["matches"][0]["text"]), 50_000)
        self.assertTrue(result.data["matches"][0]["text"].startswith("needle"))

    def test_grep_skips_binary_undecodable_large_ignored_and_links(self):
        self.write("good.py", "needle good\n")
        self.write("binary.py", b"abc\x00needle\x00def")
        self.write("image.png", _TINY_PNG_BYTES)
        self.write("fake_image.png", "needle in fake image\n", encoding="utf-8")
        self.write("undecodable.txt", b"\xff\xfe needle \x81\x20\n")
        self.write("huge.txt", b"needle\n" + b"a" * (2 * 1024 * 1024))
        ignored_dirs = (
            ".git",
            "node_modules",
            "__pycache__",
            ".venv",
            "venv",
            "dist",
            "build",
            ".mypy_cache",
            ".pytest_cache",
        )
        for dirname in ignored_dirs:
            self.write(f"{dirname}/nested/file.py", "needle ignored\n")

        outside = self.root / "outside"
        outside.mkdir()
        (outside / "secret.py").write_text("needle outside\n", encoding="utf-8")
        _make_dir_link(self.workspace / "linked_outside", outside)
        try:
            _make_file_link(self.workspace / "linked_file.py", outside / "secret.py")
            file_link_created = True
        except unittest.SkipTest:
            file_link_created = False

        result = self.execute("grep", {"pattern": "needle"})
        self.assertTrue(result.ok, result.error)
        paths = [m["path"] for m in result.data["matches"]]
        self.assertEqual(paths, ["good.py"])
        self.assertEqual(result.data["total_matches"], 1)
        joined = json.dumps(result.data, ensure_ascii=False)
        self.assertNotIn("outside", joined)
        for dirname in ignored_dirs:
            self.assertNotIn(dirname, joined)
        if file_link_created:
            self.assertNotIn("linked_file", joined)

        explicit_link = self.execute("grep", {"pattern": "needle", "path": "linked_outside"})
        self.assertFalse(explicit_link.ok)
        self.assertEqual(explicit_link.error.code, "path_outside_workspace")
        self.assertNotIn("needle outside", json.dumps(explicit_link.data, ensure_ascii=False))

    def test_grep_boundaries_bypass_missing_path_and_absolute_inside(self):
        outside_file = self.root / "outside.txt"
        outside_file.write_text("needle outside secret\n", encoding="utf-8")
        inside = self.write("inside.txt", "needle inside\n")

        for raw_path in ("../outside.txt", str(outside_file)):
            result = self.execute("grep", {"pattern": "needle", "path": raw_path})
            self.assertFalse(result.ok, raw_path)
            self.assertEqual(result.error.code, "path_outside_workspace", raw_path)
            self.assertNotIn("secret", json.dumps(result.data, ensure_ascii=False))

        missing = self.execute("grep", {"pattern": "needle", "path": "missing"})
        self.assertFalse(missing.ok)
        self.assertEqual(missing.error.code, "path_not_found")

        bad_nul = self.execute("grep", {"pattern": "needle", "path": "inside\x00.txt"})
        self.assertFalse(bad_nul.ok)
        self.assertEqual(bad_nul.error.code, "invalid_path")

        absolute_inside = self.execute(
            "grep", {"pattern": "needle", "path": str(inside)}
        )
        self.assertTrue(absolute_inside.ok, absolute_inside.error)
        self.assertEqual(absolute_inside.data["matches"][0]["path"], "inside.txt")

        bypass = self.execute(
            "grep", {"pattern": "secret", "path": "../outside.txt"}, self.bypass_ctx
        )
        self.assertTrue(bypass.ok, bypass.error)
        self.assertEqual(bypass.data["matches"][0]["line"], 1)
        self.assertIn("secret", bypass.data["matches"][0]["text"])

    def test_grep_handles_crlf_gbk_and_utf8_sig(self):
        self.write("crlf.txt", b"line1\r\nneedle here\r\nline3\r\n")
        crlf = self.execute(
            "grep", {"pattern": "needle", "path": "crlf.txt", "context_lines": 1}
        )
        self.assertTrue(crlf.ok, crlf.error)
        match = crlf.data["matches"][0]
        self.assertEqual(match["line"], 2)
        self.assertEqual(match["text"], "needle here")
        self.assertEqual(match["before"], ["line1"])
        self.assertEqual(match["after"], ["line3"])

        self.write("gbk.txt", "第一行\n需要搜索\n末行\n".encode("gbk"))
        gbk = self.execute("grep", {"pattern": "搜索", "path": "gbk.txt"})
        self.assertTrue(gbk.ok, gbk.error)
        self.assertEqual(gbk.data["matches"][0]["line"], 2)
        self.assertEqual(gbk.data["matches"][0]["text"], "需要搜索")

        self.write("bom.txt", codecs.BOM_UTF8 + "needle first\nsecond\n".encode("utf-8"))
        bom = self.execute("grep", {"pattern": "^needle", "path": "bom.txt"})
        self.assertTrue(bom.ok, bom.error)
        self.assertEqual(bom.data["matches"][0]["line"], 1)
        self.assertEqual(bom.data["matches"][0]["text"], "needle first")
        self.assertNotIn("\ufeff", bom.data["matches"][0]["text"])

    def test_grep_and_glob_use_asyncio_to_thread(self):
        from app.tools import search as search_module

        self.write("a.py", "needle\n")
        calls = []

        async def fake_to_thread(func, *args, **kwargs):
            calls.append(func)
            return func(*args, **kwargs)

        with mock.patch.object(
            search_module, "asyncio", SimpleNamespace(to_thread=fake_to_thread)
        ):
            grep_result = self.execute("grep", {"pattern": "needle"})
            glob_result = self.execute("glob", {"pattern": "*.py"})
            patch_result = self.execute(
                "patch_file",
                {"path": "a.py", "old_string": "needle", "new_string": "changed"},
            )

        self.assertTrue(grep_result.ok, grep_result.error)
        self.assertTrue(glob_result.ok, glob_result.error)
        self.assertTrue(patch_result.ok, patch_result.error)
        self.assertEqual(len(calls), 2)


class GlobToolTests(CodeToolTestCase):
    def test_glob_patterns_sorted_relative_and_no_match(self):
        for rel_path in (
            "root.py",
            "README.md",
            "src/app.py",
            "src/util/helper.py",
            "src/a.test.js",
            "src/deep/c.test.js",
            "src/deep/nested/b.test.js",
            "src/not.test.ts",
            "docs/guide.md",
            "docs/sub/notes.md",
        ):
            self.write(rel_path, "content\n")
        (self.workspace / "empty_folder").mkdir()

        recursive = self.execute("glob", {"pattern": "**/*.py"})
        self.assertTrue(recursive.ok, recursive.error)
        self.assertEqual(recursive.data["pattern"], "**/*.py")
        self.assertEqual(recursive.data["path"], ".")
        self.assertEqual(
            recursive.data["files"], ["root.py", "src/app.py", "src/util/helper.py"]
        )
        self.assertEqual(recursive.data["total"], 3)
        self.assertFalse(recursive.data["truncated"])

        root_md = self.execute("glob", {"pattern": "*.md"})
        self.assertTrue(root_md.ok, root_md.error)
        self.assertEqual(root_md.data["files"], ["README.md"])
        self.assertEqual(root_md.data["total"], 1)

        nested_md = self.execute("glob", {"pattern": "docs/**/*.md"})
        self.assertEqual(
            nested_md.data["files"], ["docs/guide.md", "docs/sub/notes.md"]
        )

        base_src = self.execute("glob", {"pattern": "*.test.js", "path": "src"})
        self.assertTrue(base_src.ok, base_src.error)
        self.assertEqual(base_src.data["path"], "src")
        self.assertEqual(base_src.data["files"], ["src/a.test.js"])

        base_recursive = self.execute(
            "glob", {"pattern": "**/*.test.js", "path": "src"}
        )
        self.assertEqual(
            base_recursive.data["files"],
            [
                "src/a.test.js",
                "src/deep/c.test.js",
                "src/deep/nested/b.test.js",
            ],
        )

        src_pattern = self.execute("glob", {"pattern": "src/**/*.test.js"})
        self.assertEqual(
            src_pattern.data["files"],
            [
                "src/a.test.js",
                "src/deep/c.test.js",
                "src/deep/nested/b.test.js",
            ],
        )

        classes = self.execute("glob", {"pattern": "src/[au]*.py"})
        self.assertEqual(classes.data["files"], ["src/app.py"])
        self.assertEqual(self.execute("glob", {"pattern": "src/?.py"}).data["files"], [])

        no_match = self.execute("glob", {"pattern": "**/*.rs"})
        self.assertTrue(no_match.ok, no_match.error)
        self.assertEqual(no_match.data["files"], [])
        self.assertEqual(no_match.data["total"], 0)
        self.assertFalse(no_match.data["truncated"])

    def test_glob_ignores_binary_large_undecodable_dirs_and_links(self):
        self.write("good.txt", "plain text\n")
        self.write("binary.txt", b"abc\x00def")
        self.write("image.png", _TINY_PNG_BYTES)
        self.write("undecodable.txt", b"\xff\xfe invalid \x81\x20")
        self.write("huge.txt", b"a" * (2 * 1024 * 1024 + 1))
        for dirname in (
            ".git",
            "node_modules",
            "__pycache__",
            ".venv",
            "venv",
            "dist",
            "build",
            ".mypy_cache",
            ".pytest_cache",
        ):
            self.write(f"{dirname}/hidden.txt", "hidden\n")
        (self.workspace / "folder").mkdir()
        outside = self.root / "outside_glob"
        outside.mkdir()
        (outside / "outside.py").write_text("secret\n", encoding="utf-8")
        _make_dir_link(self.workspace / "linked", outside)

        result = self.execute("glob", {"pattern": "**/*"})
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.data["files"], ["good.txt"])
        self.assertEqual(result.data["total"], 1)
        self.assertNotIn("outside", json.dumps(result.data, ensure_ascii=False))

        pruned = self.execute("glob", {"pattern": "**/*.py", "path": "linked"})
        self.assertFalse(pruned.ok)
        self.assertEqual(pruned.error.code, "path_outside_workspace")

    def test_glob_limit_and_64kb_truncation(self):
        for index in range(12):
            self.write(f"f{index:02d}.txt", "x")
        limited = self.execute("glob", {"pattern": "*.txt", "limit": 5})
        self.assertTrue(limited.ok, limited.error)
        self.assertEqual(limited.data["files"], [f"f{i:02d}.txt" for i in range(5)])
        self.assertEqual(limited.data["total"], 12)
        self.assertTrue(limited.data["truncated"])

        for index in range(600):
            self.write(f"g{index:04d}_{'a' * 110}.txt", "")

        big = self.execute("glob", {"pattern": "*.txt", "limit": 1000})
        self.assertTrue(big.ok, big.error)
        self.assertEqual(big.data["total"], 612)
        self.assertTrue(big.data["truncated"])
        self.assertLess(len(big.data["files"]), 612)
        self.assertLessEqual(_envelope_bytes(big.data), _MAX_OUTPUT_BYTES)
        self.assertEqual(big.data["files"], sorted(big.data["files"]))

        for payload in (
            {"pattern": ""},
            {"pattern": "*.txt", "limit": 0},
            {"pattern": "*.txt", "limit": 1001},
            {"pattern": "*.txt", "path": ""},
        ):
            result = self.execute("glob", payload)
            self.assertFalse(result.ok, payload)
            self.assertEqual(result.error.code, "invalid_arguments", (payload, result.error))

    def test_glob_base_path_errors_and_bypass(self):
        self.write("file.txt", "x")
        missing = self.execute("glob", {"pattern": "*", "path": "missing_dir"})
        self.assertFalse(missing.ok)
        self.assertEqual(missing.error.code, "path_not_found")

        file_base = self.execute("glob", {"pattern": "*", "path": "file.txt"})
        self.assertFalse(file_base.ok)
        self.assertEqual(file_base.error.code, "not_a_directory")

        outside_dir = self.root / "outside_base"
        outside_dir.mkdir()
        (outside_dir / "a.py").write_text("x", encoding="utf-8")
        for raw_path in ("..", str(outside_dir)):
            result = self.execute("glob", {"pattern": "*", "path": raw_path})
            self.assertFalse(result.ok, raw_path)
            self.assertEqual(result.error.code, "path_outside_workspace", raw_path)

        bypass = self.execute(
            "glob", {"pattern": "*.py", "path": "../outside_base"}, self.bypass_ctx
        )
        self.assertTrue(bypass.ok, bypass.error)
        self.assertEqual(len(bypass.data["files"]), 1)
        self.assertTrue(bypass.data["files"][0].endswith("outside_base/a.py"))
        self.assertNotIn("\\", bypass.data["files"][0])


class PatchFileToolTests(CodeToolTestCase):
    def test_patch_file_unique_literal_replacement_stats_and_deletion(self):
        target = self.write(
            "app/note.py",
            "line one\nvalue = old_value\nline three\nline four\nline five\n",
        )
        result = self.execute(
            "patch_file",
            {
                "path": "app/note.py",
                "old_string": "value = old_value",
                "new_string": "value = new_value",
            },
        )
        self.assertTrue(result.ok, result.error)
        expected = "line one\nvalue = new_value\nline three\nline four\nline five\n"
        self.assertEqual(
            result.data,
            {
                "path": "app/note.py",
                "replacements": 1,
                "replace_all": False,
                "lines_before": 5,
                "lines_after": 5,
                "bytes_written": len(expected.encode("utf-8")),
                "encoding": "utf-8",
                "line_ending": "lf",
            },
        )
        self.assertEqual(target.read_bytes(), expected.encode("utf-8"))

        multiline = self.execute(
            "patch_file",
            {
                "path": "app/note.py",
                "old_string": "line three\nline four\n",
                "new_string": "line 3-4\n",
            },
        )
        self.assertTrue(multiline.ok, multiline.error)
        self.assertEqual(multiline.data["lines_before"], 5)
        self.assertEqual(multiline.data["lines_after"], 4)
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            "line one\nvalue = new_value\nline 3-4\nline five\n",
        )

        deleted = self.execute(
            "patch_file",
            {
                "path": "app/note.py",
                "old_string": "value = new_value\n",
                "new_string": "",
            },
        )
        self.assertTrue(deleted.ok, deleted.error)
        self.assertEqual(deleted.data["replacements"], 1)
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            "line one\nline 3-4\nline five\n",
        )

    def test_patch_file_not_found_not_unique_and_replace_all(self):
        original = "alpha\nfoo first\nbeta\nfoo second\n"
        target = self.write("multi.txt", original)
        original_bytes = target.read_bytes()

        missing = self.execute(
            "patch_file",
            {"path": "multi.txt", "old_string": "absent", "new_string": "x"},
        )
        self.assertFalse(missing.ok)
        self.assertEqual(missing.error.code, "patch_target_not_found")
        self.assertEqual(target.read_bytes(), original_bytes)

        whitespace_mismatch = self.execute(
            "patch_file",
            {"path": "multi.txt", "old_string": "foo  first", "new_string": "x"},
        )
        self.assertFalse(whitespace_mismatch.ok)
        self.assertEqual(whitespace_mismatch.error.code, "patch_target_not_found")
        self.assertEqual(target.read_bytes(), original_bytes)

        not_unique = self.execute(
            "patch_file",
            {"path": "multi.txt", "old_string": "foo", "new_string": "bar"},
        )
        self.assertFalse(not_unique.ok)
        self.assertEqual(not_unique.error.code, "patch_target_not_unique")
        self.assertEqual(not_unique.data["occurrences"], 2)
        self.assertEqual(not_unique.data["line_numbers"], [2, 4])
        self.assertIn("2", not_unique.error.message)
        self.assertIn("replace_all", not_unique.error.message)
        self.assertEqual(target.read_bytes(), original_bytes)

        replaced_all = self.execute(
            "patch_file",
            {
                "path": "multi.txt",
                "old_string": "foo",
                "new_string": "bar",
                "replace_all": True,
            },
        )
        self.assertTrue(replaced_all.ok, replaced_all.error)
        self.assertEqual(replaced_all.data["replacements"], 2)
        self.assertTrue(replaced_all.data["replace_all"])
        self.assertEqual(replaced_all.data["lines_before"], 4)
        self.assertEqual(replaced_all.data["lines_after"], 4)
        self.assertEqual(
            target.read_text(encoding="utf-8"),
            "alpha\nbar first\nbeta\nbar second\n",
        )

        all_missing = self.execute(
            "patch_file",
            {
                "path": "multi.txt",
                "old_string": "absent",
                "new_string": "x",
                "replace_all": True,
            },
        )
        self.assertFalse(all_missing.ok)
        self.assertEqual(all_missing.error.code, "patch_target_not_found")

        for payload in (
            {"path": "multi.txt", "old_string": "", "new_string": "x"},
            {"path": "multi.txt", "old_string": "alpha"},
            {"path": "", "old_string": "alpha", "new_string": "x"},
        ):
            invalid = self.execute("patch_file", payload)
            self.assertFalse(invalid.ok, payload)
            self.assertEqual(invalid.error.code, "invalid_arguments", (payload, invalid.error))

    def test_patch_file_rejects_binary_image_missing_dir_and_oversize(self):
        binary = self.write("binary.py", b"abc\x00old\x00def")
        binary_bytes = binary.read_bytes()
        binary_result = self.execute(
            "patch_file",
            {"path": "binary.py", "old_string": "old", "new_string": "new"},
        )
        self.assertFalse(binary_result.ok)
        self.assertEqual(binary_result.error.code, "binary_file")
        self.assertEqual(binary.read_bytes(), binary_bytes)

        image = self.write("image.png", _TINY_PNG_BYTES)
        image_result = self.execute(
            "patch_file",
            {"path": "image.png", "old_string": "IHDR", "new_string": "XHDR"},
        )
        self.assertFalse(image_result.ok)
        self.assertEqual(image_result.error.code, "not_a_text_file")
        self.assertEqual(image.read_bytes(), _TINY_PNG_BYTES)

        fake_image = self.write("fake.png", "old text here\n")
        fake_result = self.execute(
            "patch_file",
            {"path": "fake.png", "old_string": "old", "new_string": "new"},
        )
        self.assertFalse(fake_result.ok)
        self.assertEqual(fake_result.error.code, "not_a_text_file")
        self.assertEqual(fake_image.read_text(encoding="utf-8"), "old text here\n")

        undecodable = self.write("bad.txt", b"\xff\xfe old \x81\x20")
        undecodable_bytes = undecodable.read_bytes()
        undecodable_result = self.execute(
            "patch_file",
            {"path": "bad.txt", "old_string": "old", "new_string": "new"},
        )
        self.assertFalse(undecodable_result.ok)
        self.assertEqual(undecodable_result.error.code, "unsupported_encoding")
        self.assertEqual(undecodable.read_bytes(), undecodable_bytes)

        missing = self.execute(
            "patch_file",
            {"path": "brand_new.txt", "old_string": "old", "new_string": "new"},
        )
        self.assertFalse(missing.ok)
        self.assertEqual(missing.error.code, "path_not_found")
        self.assertFalse((self.workspace / "brand_new.txt").exists())

        (self.workspace / "folder").mkdir()
        directory = self.execute(
            "patch_file",
            {"path": "folder", "old_string": "old", "new_string": "new"},
        )
        self.assertFalse(directory.ok)
        self.assertEqual(directory.error.code, "not_a_file")

        oversize = self.write("oversize.txt", "TARGET" + "a" * 900_000)
        oversize_bytes = oversize.read_bytes()
        oversize_result = self.execute(
            "patch_file",
            {"path": "oversize.txt", "old_string": "TARGET", "new_string": "b" * 200_000},
        )
        self.assertFalse(oversize_result.ok)
        self.assertEqual(oversize_result.error.code, "file_too_large")
        self.assertEqual(oversize.read_bytes(), oversize_bytes)

        too_big_source = self.write("huge_source.txt", b"a" * (10 * 1024 * 1024 + 1))
        huge_result = self.execute(
            "patch_file",
            {"path": "huge_source.txt", "old_string": "a", "new_string": "b"},
        )
        self.assertFalse(huge_result.ok)
        self.assertEqual(huge_result.error.code, "file_too_large")
        self.assertEqual(too_big_source.stat().st_size, 10 * 1024 * 1024 + 1)

    def test_patch_file_preserves_encodings_line_endings_and_mode(self):
        crlf = self.write(
            "crlf.txt", "第一行\r\nalpha here\r\n第三行\r\n".encode("utf-8")
        )
        crlf_result = self.execute(
            "patch_file",
            {"path": "crlf.txt", "old_string": "alpha", "new_string": "x\ny"},
        )
        self.assertTrue(crlf_result.ok, crlf_result.error)
        self.assertEqual(crlf_result.data["encoding"], "utf-8")
        self.assertEqual(crlf_result.data["line_ending"], "crlf")
        self.assertEqual(crlf_result.data["lines_before"], 3)
        self.assertEqual(crlf_result.data["lines_after"], 4)
        self.assertEqual(
            crlf.read_bytes(), "第一行\r\nx\r\ny here\r\n第三行\r\n".encode("utf-8")
        )

        literal_crlf_mismatch = self.execute(
            "patch_file",
            {"path": "crlf.txt", "old_string": "x\ny", "new_string": "z"},
        )
        self.assertFalse(literal_crlf_mismatch.ok)
        self.assertEqual(literal_crlf_mismatch.error.code, "patch_target_not_found")

        exact_crlf = self.execute(
            "patch_file",
            {"path": "crlf.txt", "old_string": "x\r\ny", "new_string": "only"},
        )
        self.assertTrue(exact_crlf.ok, exact_crlf.error)
        self.assertEqual(exact_crlf.data["lines_after"], 3)

        bom = self.write(
            "bom.txt", codecs.BOM_UTF8 + "标题\r\n旧内容\r\n".encode("utf-8")
        )
        bom_result = self.execute(
            "patch_file",
            {"path": "bom.txt", "old_string": "旧内容", "new_string": "新内容"},
        )
        self.assertTrue(bom_result.ok, bom_result.error)
        self.assertEqual(bom_result.data["encoding"], "utf-8-sig")
        self.assertEqual(bom_result.data["line_ending"], "crlf")
        expected_bom = codecs.BOM_UTF8 + "标题\r\n新内容\r\n".encode("utf-8")
        self.assertEqual(bom.read_bytes(), expected_bom)
        self.assertFalse(bom.read_bytes().startswith(codecs.BOM_UTF8 * 2))

        gbk = self.write("gbk.txt", "标题\n旧值\n末尾\n".encode("gbk"))
        gbk_result = self.execute(
            "patch_file",
            {"path": "gbk.txt", "old_string": "旧值", "new_string": "新值"},
        )
        self.assertTrue(gbk_result.ok, gbk_result.error)
        self.assertEqual(gbk_result.data["encoding"], "gbk")
        gbk_bytes = gbk.read_bytes()
        self.assertEqual(gbk_bytes, "标题\n新值\n末尾\n".encode("gbk"))

        gbk_error = self.execute(
            "patch_file",
            {"path": "gbk.txt", "old_string": "新值", "new_string": "表情😀"},
        )
        self.assertFalse(gbk_error.ok)
        self.assertEqual(gbk_error.error.code, "encoding_error")
        self.assertEqual(gbk.read_bytes(), gbk_bytes)

        if os.name != "nt":
            os.chmod(gbk, 0o640)
            mode_result = self.execute(
                "patch_file",
                {"path": "gbk.txt", "old_string": "新值", "new_string": "改值"},
            )
            self.assertTrue(mode_result.ok, mode_result.error)
            self.assertEqual(stat.S_IMODE(gbk.stat().st_mode), 0o640)

    def test_patch_file_is_atomic_and_never_leaves_partial_file(self):
        from app.tools import files as files_module
        from app.tools import search as search_module

        target = self.write("atomic.txt", "before value after\n")
        original = target.read_bytes()
        wrapped = mock.Mock(wraps=files_module._atomic_write_bytes)
        with mock.patch.object(search_module, "_atomic_write_bytes", wrapped):
            ok_result = self.execute(
                "patch_file",
                {"path": "atomic.txt", "old_string": "value", "new_string": "NEW"},
            )
        self.assertTrue(ok_result.ok, ok_result.error)
        self.assertTrue(wrapped.called)
        call_args, call_kwargs = wrapped.call_args
        self.assertEqual(Path(call_args[0]).resolve(), target.resolve())
        self.assertEqual(call_args[1], b"before NEW after\n")
        self.assertTrue(call_kwargs.get("preserve_mode"))

        with mock.patch.object(
            files_module, "replace_with_retry", side_effect=OSError("simulated failure")
        ):
            failed = self.execute(
                "patch_file",
                {"path": "atomic.txt", "old_string": "NEW", "new_string": "BROKEN"},
            )
        self.assertFalse(failed.ok)
        self.assertEqual(failed.error.code, "io_error")
        self.assertEqual(target.read_bytes(), b"before NEW after\n")
        leftovers = [p.name for p in self.workspace.iterdir() if p.name.startswith(".astra-write-")]
        self.assertEqual(leftovers, [])
        self.assertNotEqual(target.read_bytes(), original)


class SubagentCodeToolTests(CodeToolTestCase):
    def test_subagent_registry_supports_code_tools_with_same_boundaries(self):
        sub_registry = build_subagent_registry()
        ctx = ToolContext(
            workspace=str(self.workspace), permission_mode=PERMISSION_MODE_AUTO
        )
        self.write("src/mod.py", "alpha\nneedle one\n")
        outside = self.root / "outside_sub.txt"
        outside.write_text("secret needle\n", encoding="utf-8")

        grep_result = asyncio.run(
            sub_registry.execute("grep", {"pattern": "needle"}, ctx)
        )
        self.assertTrue(grep_result.ok, grep_result.error)
        self.assertEqual(grep_result.data["matches"][0]["path"], "src/mod.py")

        glob_result = asyncio.run(
            sub_registry.execute("glob", {"pattern": "**/*.py"}, ctx)
        )
        self.assertTrue(glob_result.ok, glob_result.error)
        self.assertEqual(glob_result.data["files"], ["src/mod.py"])

        patch_result = asyncio.run(
            sub_registry.execute(
                "patch_file",
                {"path": "src/mod.py", "old_string": "alpha", "new_string": "beta"},
                ctx,
            )
        )
        self.assertTrue(patch_result.ok, patch_result.error)
        self.assertEqual(patch_result.data["replacements"], 1)
        self.assertEqual(
            (self.workspace / "src" / "mod.py").read_text(encoding="utf-8"),
            "beta\nneedle one\n",
        )

        for name, args in (
            ("grep", {"pattern": "needle", "path": "../outside_sub.txt"}),
            ("glob", {"pattern": "*", "path": ".."}),
            (
                "patch_file",
                {"path": "../outside_sub.txt", "old_string": "secret", "new_string": "x"},
            ),
        ):
            blocked = asyncio.run(sub_registry.execute(name, args, ctx))
            self.assertFalse(blocked.ok, name)
            self.assertEqual(blocked.error.code, "path_outside_workspace", name)
        self.assertEqual(outside.read_text(encoding="utf-8"), "secret needle\n")

        not_unique = asyncio.run(
            sub_registry.execute(
                "patch_file",
                {"path": "src/mod.py", "old_string": "e", "new_string": "E"},
                ctx,
            )
        )
        self.assertFalse(not_unique.ok)
        self.assertEqual(not_unique.error.code, "patch_target_not_unique")


if __name__ == "__main__":
    unittest.main()

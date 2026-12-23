"""无限制权限模式（Auto / Bypass Permission）聚焦防退化测试。"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock
import zlib

from fastapi.testclient import TestClient

import app.config as config_mod
import app.schemas as schemas_mod
from app.agent import AgentRunner, build_system_prompt
from app.attachments import AttachmentStore, snapshot_markdown_workspace_images
from app.background_jobs import BackgroundJobManager
from app.config import Settings
from app.main import create_app
from app.model import ModelReply
from app.schemas import TaskState, ToolCallRequest
from app.sessions import SessionStore
from app.skills import SkillManager
from app.subagents import SubAgentManager, build_subagent_system_prompt
from app.tasks import Session, TaskManager
from app.thinking import ThinkingConfig
from app.tools.base import ToolContext
from app.tools.files import MAX_READ_BYTES, MAX_WRITE_BYTES, relative_display
from app.tools.registry import build_default_registry
from tests.test_scroll_bottom import (
    INDEX_HTML,
    NODE_BIN,
    STYLES_CSS,
    _find_by_id,
    _find_first_by_class,
    _node_classes,
    _parse_html_tree,
    _walk_elements,
    run_app_js_scenario,
)


TERMINAL_STATES = {"completed", "failed", "stopped"}


def _make_png(width: int = 4, height: int = 3, rgb: tuple[int, int, int] = (32, 140, 220)) -> bytes:
    """用标准库生成真实有效 PNG 字节。"""
    sig = b"\x89PNG\r\n\x1a\n"

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    row = b"\x00" + bytes(rgb) * width
    idat = zlib.compress(row * height)
    return sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _create_dir_link(link_path: Path, target_dir: Path, test_case: unittest.TestCase) -> None:
    """创建指向外部目录的符号链接或 Windows 目录联接。"""
    link_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(target_dir, link_path, target_is_directory=True)
        return
    except (OSError, NotImplementedError) as sym_exc:
        if os.name != "nt":
            test_case.skipTest(f"当前系统无法创建目录符号链接：{sym_exc}")
    proc = subprocess.run(
        ["cmd.exe", "/c", "mklink", "/J", str(link_path), str(target_dir)],
        capture_output=True,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).decode("utf-8", errors="replace")
        test_case.skipTest(f"当前 Windows 环境无法创建目录联接：{detail}")


def _write_skill(
    root_dir: Path,
    dir_name: str,
    *,
    name: str | None = None,
    description: str = "权限测试技能",
    body: str = "# Permission Test Skill\n按需加载测试内容。",
    resources: dict[str, str | bytes] | None = None,
) -> Path:
    skill_dir = root_dir / dir_name
    skill_dir.mkdir(parents=True, exist_ok=True)
    skill_name = name or dir_name
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {skill_name}\ndescription: {description}\n---\n\n{body}\n",
        encoding="utf-8",
    )
    for rel_path, content in (resources or {}).items():
        target = skill_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8")
    return skill_dir


def _assert_canonical_external_display(
    test_case: unittest.TestCase,
    displayed: str,
    expected_path: Path,
) -> None:
    test_case.assertTrue(displayed)
    test_case.assertFalse(displayed.startswith(".."), f"工作区外展示路径不得为相对逃逸路径：{displayed!r}")
    test_case.assertTrue(os.path.isabs(displayed), f"工作区外展示路径必须为规范绝对路径：{displayed!r}")
    test_case.assertEqual(
        os.path.normcase(os.path.realpath(displayed)),
        os.path.normcase(os.path.realpath(str(expected_path))),
    )


class ScriptedPermissionModel:
    """记录每次发给模型的消息、系统提示词与工具，并支持子 Agent 工厂。"""

    def __init__(
        self,
        replies: list[ModelReply] | None = None,
        subagent_clients: list[Any] | None = None,
        delay: float = 0.0,
    ) -> None:
        self.replies = list(replies or [])
        self.subagent_clients = list(subagent_clients or [])
        self.delay = delay
        self.calls: list[dict[str, Any]] = []

    async def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        on_reasoning_delta=None,
        on_content_delta=None,
        *,
        cache_key: str | None = None,
    ) -> ModelReply:
        self.calls.append(
            {
                "messages": copy.deepcopy(messages),
                "tools": copy.deepcopy(tools),
                "cache_key": cache_key,
            }
        )
        if self.delay:
            await asyncio.sleep(self.delay)
        reply = self.replies.pop(0) if self.replies else ModelReply(content="默认完成。")
        if reply.reasoning_content and on_reasoning_delta is not None:
            await on_reasoning_delta(reply.reasoning_content)
        if reply.content and on_content_delta is not None:
            await on_content_delta(reply.content)
        return reply

    async def summarize(self, text: str, max_chars: int) -> str:
        return "思考摘要。"

    def build_subagent_client(self, model: str | None, effort: str | None):
        client = self.subagent_clients.pop(0) if self.subagent_clients else ScriptedPermissionModel()
        label = (model or "").strip() or "deepseek-chat"
        return client, {
            "model": label,
            "model_display": label,
            "model_source": "direct",
            "reasoning_effort": (effort or "").strip().lower() or None,
        }


class BlockingStreamModel:
    """阻塞 stream 调用用于验证运行中锁定。"""

    def __init__(self) -> None:
        self.started = threading.Event()

    async def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        on_reasoning_delta=None,
        on_content_delta=None,
        *,
        cache_key: str | None = None,
    ) -> ModelReply:
        self.started.set()
        await asyncio.Event().wait()
        return ModelReply(content="不会到达")

    async def summarize(self, text: str, max_chars: int) -> str:
        return "摘要"


class BlockingCompactModel(ScriptedPermissionModel):
    """阻塞 compact_history 调用用于验证压缩中锁定。"""

    def __init__(self, replies: list[ModelReply] | None = None) -> None:
        super().__init__(replies=replies)
        self.compact_started = threading.Event()
        self.compact_release = threading.Event()

    async def compact_history(
        self,
        payload_text: str,
        *,
        extra_instructions: str | None = None,
    ) -> str:
        self.compact_started.set()
        while not self.compact_release.is_set():
            await asyncio.sleep(0.02)
        return "## 一、用户想要什么\n压缩测试接力背景"


class PermissionModeAndConfigTests(unittest.TestCase):
    """契约 1：模式常量、config.json 默认偏好读写与 Session 持久化。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.config_file = self.root / "config.json"
        self.sessions_dir = self.root / "sessions"

    def test_permission_mode_constants_only_two_modes(self) -> None:
        self.assertTrue(
            hasattr(schemas_mod, "PERMISSION_MODE_AUTO"),
            "app/schemas.py 必须定义 PERMISSION_MODE_AUTO",
        )
        self.assertTrue(
            hasattr(schemas_mod, "PERMISSION_MODE_BYPASS"),
            "app/schemas.py 必须定义 PERMISSION_MODE_BYPASS",
        )
        self.assertEqual(getattr(schemas_mod, "PERMISSION_MODE_AUTO"), "auto")
        self.assertEqual(getattr(schemas_mod, "PERMISSION_MODE_BYPASS"), "bypass")

        if hasattr(schemas_mod, "PermissionModeRequest"):
            req_cls = getattr(schemas_mod, "PermissionModeRequest")
            ok_bypass = req_cls(permission_mode="bypass", confirmed=True)
            self.assertEqual(ok_bypass.permission_mode, "bypass")
            with self.assertRaises(Exception):
                req_cls(permission_mode="ask", confirmed=True)

    def test_load_and_save_default_permission_mode_roundtrip_and_validation(self) -> None:
        load_fn = getattr(config_mod, "load_default_permission_mode", None)
        save_fn = getattr(config_mod, "save_default_permission_mode", None)
        self.assertTrue(callable(load_fn), "app/config.py 必须提供 load_default_permission_mode")
        self.assertTrue(callable(save_fn), "app/config.py 必须提供 save_default_permission_mode")

        # 缺失 config.json 时默认返回 "auto"
        self.assertEqual(load_fn(config_file=self.config_file), "auto")

        # 预置其他配置字段，保存权限默认偏好不得擦除既有配置
        self.config_file.write_text(
            json.dumps(
                {
                    "model_selection": {"main_model": "deepseek-chat"},
                    "skills": {"disabled": ["demo-skill"]},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        save_fn("bypass", config_file=self.config_file)
        self.assertEqual(load_fn(config_file=self.config_file), "bypass")

        saved_json = json.loads(self.config_file.read_text(encoding="utf-8"))
        self.assertEqual(saved_json["default_permission_mode"], "bypass")
        self.assertEqual(saved_json["model_selection"]["main_model"], "deepseek-chat")
        self.assertEqual(saved_json["skills"]["disabled"], ["demo-skill"])

        # 无效模式值必须抛 ValueError 且不覆盖原配置
        for invalid in ("ask", "", "BYPASS", "sudo", "restricted", None, 123):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    save_fn(invalid, config_file=self.config_file)
        self.assertEqual(load_fn(config_file=self.config_file), "bypass")

        # 切回 auto
        save_fn("auto", config_file=self.config_file)
        self.assertEqual(load_fn(config_file=self.config_file), "auto")

        # 损坏或含非法值的 config.json 安全回退 "auto"
        self.config_file.write_text('{"default_permission_mode": "ask"}', encoding="utf-8")
        self.assertEqual(load_fn(config_file=self.config_file), "auto")
        self.config_file.write_text("{corrupt json", encoding="utf-8")
        self.assertEqual(load_fn(config_file=self.config_file), "auto")

    def test_session_permission_mode_persistence_and_legacy_fallback(self) -> None:
        fresh = Session()
        self.assertTrue(hasattr(fresh, "permission_mode"), "Session 必须包含 permission_mode 字段")
        self.assertTrue(
            hasattr(fresh, "system_prompt_permission_mode"),
            "Session 必须包含 system_prompt_permission_mode 字段",
        )
        self.assertEqual(fresh.permission_mode, "auto")

        fresh.permission_mode = "bypass"
        fresh.system_prompt = "已冻结系统提示词"
        fresh.system_prompt_workspace = "/tmp/ws"
        fresh.system_prompt_permission_mode = "bypass"
        fresh.transcript.append({"kind": "user", "content": "hi", "timestamp": "2026-01-01T00:00:00Z"})

        dumped = fresh.to_dict()
        self.assertEqual(dumped.get("permission_mode"), "bypass")
        self.assertEqual(dumped.get("system_prompt_permission_mode"), "bypass")

        restored = Session.from_dict(dumped)
        self.assertEqual(restored.permission_mode, "bypass")
        self.assertEqual(restored.system_prompt_permission_mode, "bypass")

        # 真实 SessionStore 磁盘持久化往返
        store = SessionStore(self.sessions_dir)
        store.save_record(dumped)
        loaded_record = store.load_record(fresh.id)
        self.assertIsNotNone(loaded_record)
        assert loaded_record is not None
        disk_session = Session.from_dict(loaded_record)
        self.assertEqual(disk_session.permission_mode, "bypass")
        self.assertEqual(disk_session.system_prompt_permission_mode, "bypass")

        # 缺失字段的旧会话 JSON 必须加载为 "auto"
        legacy_payload = {
            "id": "legacy_session_001",
            "title": "旧会话",
            "workspace": "/tmp/legacy",
            "messages": [{"role": "user", "content": "old"}],
            "transcript": [{"kind": "user", "content": "old", "timestamp": "2026-01-01T00:00:00Z"}],
            "system_prompt": "legacy prompt",
            "system_prompt_workspace": "/tmp/legacy",
        }
        legacy_session = Session.from_dict(legacy_payload)
        self.assertEqual(legacy_session.permission_mode, "auto")

        # 非法 permission_mode 值也应安全降级为 "auto"
        corrupt_perm = dict(legacy_payload, permission_mode="ask")
        self.assertEqual(Session.from_dict(corrupt_perm).permission_mode, "auto")

        # reset() 清理状态
        restored.reset()
        self.assertEqual(restored.permission_mode, "auto")
        self.assertFalse(restored.system_prompt_permission_mode)


class ToolBoundaryAutoAndBypassTests(unittest.IsolatedAsyncioTestCase):
    """契约 2：ToolContext.permission_mode 控制文件/命令/Skills/Markdown 图片边界。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.workspace = self.root / "ws"
        self.workspace.mkdir(parents=True)
        (self.workspace / "inner_sub").mkdir()
        (self.workspace / "inside.txt").write_text("inside ok\n", encoding="utf-8")

        self.outside_dir = self.root / "outside_dir"
        self.outside_dir.mkdir(parents=True)
        (self.outside_dir / "sub_probe.txt").write_text("SUB_PROBE_OK\n", encoding="utf-8")
        self.outside_file = self.root / "outside.txt"
        self.outside_file.write_text("line1\nline2\nline3\n", encoding="utf-8", newline="\n")
        self.outside_secret = self.outside_dir / "secret.txt"
        self.outside_secret.write_text("EXTERNAL_SECRET_DATA\n", encoding="utf-8")
        self.outside_png = self.root / "outside_chart.png"
        self.outside_png.write_bytes(_make_png(12, 8))

        self.ws_escape_link = self.workspace / "ws_escape_link"
        _create_dir_link(self.ws_escape_link, self.outside_dir, self)

        self.global_skills_dir = self.root / "global_skills"
        self.global_skills_dir.mkdir(parents=True)
        self.skill_outside_dir = self.root / "skill_outside_dir"
        self.skill_outside_dir.mkdir(parents=True)
        (self.skill_outside_dir / "ext_res.txt").write_text("SKILL_SYMLINK_OUTSIDE", encoding="utf-8")
        self.skill_outside_file = self.global_skills_dir / "skill_root_outside.txt"
        self.skill_outside_file.write_text("SKILL_OUTSIDE_FILE", encoding="utf-8")

        self.skill_dir = _write_skill(
            self.global_skills_dir,
            "perm-skill",
            name="perm-skill",
            description="权限边界测试技能",
            resources={
                "references/safe.md": "SAFE_SKILL_REF",
                ".env": "SKILL_ROOT_ENV_SECRET=1",
                "references/.env": "SKILL_NESTED_ENV_SECRET=2",
            },
        )
        _create_dir_link(self.skill_dir / "references" / "escape_link", self.skill_outside_dir, self)

        self.config_file = self.root / "config.json"
        self.skill_manager = SkillManager(
            config_file=self.config_file,
            global_skills_dir=self.global_skills_dir,
        )
        self.attachment_store = AttachmentStore(self.root / "attachments")
        self.job_manager = BackgroundJobManager(self.root / "jobs")
        self.registry = build_default_registry()

    async def asyncTearDown(self) -> None:
        await self.job_manager.stop_all()
        self._tmp.cleanup()

    def _ctx(self, mode: str | None = None) -> ToolContext:
        kwargs: dict[str, Any] = {
            "workspace": str(self.workspace),
            "attachment_store": self.attachment_store,
            "job_manager": self.job_manager,
            "skill_manager": self.skill_manager,
        }
        if mode is not None:
            kwargs["permission_mode"] = mode
        return ToolContext(**kwargs)

    async def test_tool_context_defaults_to_auto(self) -> None:
        ctx = ToolContext(workspace=str(self.workspace))
        self.assertTrue(hasattr(ctx, "permission_mode"), "ToolContext 必须包含 permission_mode 字段")
        self.assertEqual(ctx.permission_mode, "auto")

    async def test_auto_mode_enforces_workspace_and_skill_boundaries(self) -> None:
        ctx = self._ctx("auto")
        orig_outside = self.outside_file.read_text(encoding="utf-8")
        orig_secret = self.outside_secret.read_text(encoding="utf-8")

        # 1) read_file / write_file / list_files 在 auto 下拒绝 ../、外部绝对路径、工作区外软链/联接
        for tool_name, args in (
            ("read_file", {"path": "../outside.txt"}),
            ("read_file", {"path": str(self.outside_file)}),
            ("read_file", {"path": "ws_escape_link/secret.txt"}),
            ("write_file", {"path": "../outside.txt", "content": "hacked"}),
            ("write_file", {"path": str(self.outside_file), "mode": "replace", "start_line": 1, "content": "hacked"}),
            ("write_file", {"path": "ws_escape_link/secret.txt", "mode": "insert", "start_line": 1, "content": "hacked"}),
            ("write_file", {"path": "../outside.txt", "mode": "delete", "start_line": 1}),
            ("list_files", {"path": ".."}),
            ("list_files", {"path": str(self.outside_dir)}),
            ("list_files", {"path": "ws_escape_link"}),
        ):
            res = await self.registry.execute(tool_name, args, ctx)
            self.assertFalse(res.ok, f"auto 模式必须拒绝 {(tool_name, args)}")
            self.assertEqual(res.error.code, "path_outside_workspace", (tool_name, args))

        self.assertEqual(self.outside_file.read_text(encoding="utf-8"), orig_outside)
        self.assertEqual(self.outside_secret.read_text(encoding="utf-8"), orig_secret)

        # 2) run_command(cwd=...) 在 auto 下拒绝外部 cwd，允许工作区内子目录 cwd
        for bad_cwd in ("../outside_dir", str(self.outside_dir), "ws_escape_link"):
            fg_res = await self.registry.execute(
                "run_command", {"command": "echo nope", "cwd": bad_cwd}, ctx
            )
            self.assertFalse(fg_res.ok, bad_cwd)
            self.assertEqual(fg_res.error.code, "path_outside_workspace", bad_cwd)

            bg_res = await self.registry.execute(
                "run_command",
                {"command": "echo nope", "cwd": bad_cwd, "background": True},
                ctx,
            )
            self.assertFalse(bg_res.ok, bad_cwd)
            self.assertEqual(bg_res.error.code, "path_outside_workspace", bad_cwd)
        self.assertEqual(self.job_manager.list_jobs(), [])

        ok_sub_cmd = await self.registry.execute(
            "run_command",
            {
                "command": "cd" if os.name == "nt" else "pwd",
                "cwd": "inner_sub",
            },
            ctx,
        )
        self.assertTrue(ok_sub_cmd.ok, ok_sub_cmd.error)
        self.assertEqual(
            os.path.normcase(os.path.realpath(ok_sub_cmd.data["workdir"])),
            os.path.normcase(os.path.realpath(str(self.workspace / "inner_sub"))),
        )
        self.assertEqual(
            os.path.normcase(os.path.realpath(ok_sub_cmd.data["stdout"].strip())),
            os.path.normcase(os.path.realpath(str(self.workspace / "inner_sub"))),
        )

        # 3) read_skill_resource 在 auto 下继续拒绝 .env 与技能根目录外路径
        for blocked_res in (
            ".env",
            "references/.env",
            "../skill_root_outside.txt",
            str(self.skill_outside_file),
            "references/escape_link/ext_res.txt",
        ):
            res = await self.registry.execute(
                "read_skill_resource",
                {"name": "perm-skill", "path": blocked_res},
                ctx,
            )
            self.assertFalse(res.ok, blocked_res)
            self.assertIn(res.error.code, ("forbidden_path", "path_outside_skill"), blocked_res)

    async def test_bypass_mode_allows_external_read_write_list_and_display_paths(self) -> None:
        ctx = self._ctx("bypass")

        # relative_display 直接校验：工作区内相对路径，工作区外规范绝对路径
        self.assertEqual(
            relative_display(str(self.workspace), str((self.workspace / "inside.txt").resolve())),
            "inside.txt",
        )
        ext_disp = relative_display(str(self.workspace), str(self.outside_file.resolve()))
        _assert_canonical_external_display(self, ext_disp, self.outside_file)

        # read_file：../、外部绝对路径、软链/联接、按行读取、外部 PNG 图片
        for path_arg, expected_text, expected_target in (
            ("../outside.txt", "line2", self.outside_file),
            (str(self.outside_file), "line1", self.outside_file),
            ("ws_escape_link/secret.txt", "EXTERNAL_SECRET_DATA", self.outside_secret),
        ):
            res = await self.registry.execute("read_file", {"path": path_arg}, ctx)
            self.assertTrue(res.ok, f"bypass 读取失败 {path_arg}: {res.error}")
            self.assertIn(expected_text, res.data["content"])
            _assert_canonical_external_display(self, res.data["path"], expected_target)

        line_res = await self.registry.execute(
            "read_file",
            {"path": "../outside.txt", "offset": 2, "limit": 1, "include_line_numbers": True},
            ctx,
        )
        self.assertTrue(line_res.ok, line_res.error)
        self.assertEqual(line_res.data["content"], "line2\n")
        self.assertIn("2\tline2", line_res.data["numbered_content"])

        img_res = await self.registry.execute(
            "read_file", {"path": str(self.outside_png)}, ctx
        )
        self.assertTrue(img_res.ok, img_res.error)
        self.assertEqual(img_res.data["kind"], "image")
        self.assertEqual(img_res.data["width"], 12)
        self.assertEqual(img_res.data["height"], 8)
        self.assertTrue(img_res.data["attachment_id"])
        _assert_canonical_external_display(self, img_res.data["path"], self.outside_png)

        # write_file：write（自动创建外部父目录）/ replace / insert / delete
        created_ext = self.root / "ext_created" / "nested" / "note.txt"
        write_rel = await self.registry.execute(
            "write_file",
            {"path": "../ext_created/nested/note.txt", "content": "a\nb\nc\n"},
            ctx,
        )
        self.assertTrue(write_rel.ok, write_rel.error)
        _assert_canonical_external_display(self, write_rel.data["path"], created_ext)
        self.assertEqual(created_ext.read_text(encoding="utf-8"), "a\nb\nc\n")

        replace_abs = await self.registry.execute(
            "write_file",
            {"path": str(created_ext), "mode": "replace", "start_line": 2, "content": "B2"},
            ctx,
        )
        self.assertTrue(replace_abs.ok, replace_abs.error)
        _assert_canonical_external_display(self, replace_abs.data["path"], created_ext)
        self.assertEqual(created_ext.read_text(encoding="utf-8"), "a\nB2\nc\n")

        insert_link = await self.registry.execute(
            "write_file",
            {"path": "ws_escape_link/secret.txt", "mode": "insert", "start_line": 1, "content": "TOP_LINE"},
            ctx,
        )
        self.assertTrue(insert_link.ok, insert_link.error)
        _assert_canonical_external_display(self, insert_link.data["path"], self.outside_secret)
        self.assertEqual(
            self.outside_secret.read_text(encoding="utf-8"),
            "TOP_LINE\nEXTERNAL_SECRET_DATA\n",
        )

        del_abs = await self.registry.execute(
            "write_file",
            {"path": str(created_ext), "mode": "delete", "start_line": 2},
            ctx,
        )
        self.assertTrue(del_abs.ok, del_abs.error)
        self.assertEqual(created_ext.read_text(encoding="utf-8"), "a\nc\n")

        # list_files：..、外部绝对路径、工作区外软链/联接
        for dir_arg, expected_entry, expected_dir in (
            ("..", "outside.txt", self.root),
            (str(self.outside_dir), "secret.txt", self.outside_dir),
            ("ws_escape_link", "secret.txt", self.outside_dir),
        ):
            listed = await self.registry.execute("list_files", {"path": dir_arg}, ctx)
            self.assertTrue(listed.ok, f"bypass 枚举失败 {dir_arg}: {listed.error}")
            _assert_canonical_external_display(self, listed.data["path"], expected_dir)
            names = [item["name"] for item in listed.data["entries"]]
            self.assertIn(expected_entry, names)

    async def test_bypass_mode_retains_technical_guardrails(self) -> None:
        ctx = self._ctx("bypass")

        # 空路径与 NUL 非法字符仍必须拒绝
        for bad_path in ("", "   ", "../bad\x00file.txt"):
            r1 = await self.registry.execute("read_file", {"path": bad_path}, ctx)
            self.assertFalse(r1.ok, bad_path)
            self.assertIn(r1.error.code, ("invalid_arguments", "invalid_path", "io_error"))

            r2 = await self.registry.execute(
                "write_file", {"path": bad_path, "content": "x"}, ctx
            )
            self.assertFalse(r2.ok, bad_path)
            self.assertIn(r2.error.code, ("invalid_arguments", "invalid_path", "io_error"))

            r3 = await self.registry.execute("list_files", {"path": bad_path}, ctx)
            self.assertFalse(r3.ok, bad_path)
            self.assertIn(r3.error.code, ("invalid_arguments", "invalid_path", "io_error"))

        # MAX_WRITE_BYTES (1 MB) 护栏在外部路径仍然生效
        too_big_target = self.root / "too_big_write.txt"
        big_write = await self.registry.execute(
            "write_file",
            {"path": str(too_big_target), "content": "x" * (MAX_WRITE_BYTES + 1)},
            ctx,
        )
        self.assertFalse(big_write.ok)
        self.assertEqual(big_write.error.code, "content_too_large")
        self.assertFalse(too_big_target.exists())

        # MAX_READ_BYTES (256 KB) 分段截断在外部路径仍然生效
        huge_ext = self.root / "huge_external.txt"
        huge_ext.write_bytes(b"z" * (MAX_READ_BYTES + 2048))
        big_read = await self.registry.execute("read_file", {"path": str(huge_ext)}, ctx)
        self.assertTrue(big_read.ok)
        self.assertTrue(big_read.data["truncated"])
        self.assertEqual(len(big_read.data["content"]), MAX_READ_BYTES)

        # 二进制文件与图片文件禁止按行修改
        bin_ext = self.root / "bin_external.dat"
        bin_raw = b"abc\x00def\n"
        bin_ext.write_bytes(bin_raw)
        bin_edit = await self.registry.execute(
            "write_file",
            {"path": str(bin_ext), "mode": "replace", "start_line": 1, "content": "x"},
            ctx,
        )
        self.assertFalse(bin_edit.ok)
        self.assertEqual(bin_edit.error.code, "binary_file")
        self.assertEqual(bin_ext.read_bytes(), bin_raw)

        img_edit = await self.registry.execute(
            "write_file",
            {"path": str(self.outside_png), "mode": "replace", "start_line": 1, "content": "x"},
            ctx,
        )
        self.assertFalse(img_edit.ok)
        self.assertEqual(img_edit.error.code, "not_a_text_file")

        # 目录/文件错用护栏保留
        self.assertEqual(
            (await self.registry.execute("read_file", {"path": str(self.outside_dir)}, ctx)).error.code,
            "not_a_file",
        )
        self.assertEqual(
            (await self.registry.execute("list_files", {"path": str(self.outside_file)}, ctx)).error.code,
            "not_a_directory",
        )
        self.assertEqual(
            (
                await self.registry.execute(
                    "write_file", {"path": str(self.outside_dir), "content": "x"}, ctx
                )
            ).error.code,
            "not_a_file",
        )

    async def test_bypass_mode_run_command_cwd_foreground_and_background_and_errors(self) -> None:
        ctx = self._ctx("bypass")

        # 不传 cwd 仍默认会话工作目录
        default_fg = await self.registry.execute(
            "run_command",
            {"command": "cd" if os.name == "nt" else "pwd"},
            ctx,
        )
        self.assertTrue(default_fg.ok, default_fg.error)
        self.assertEqual(
            os.path.normcase(os.path.realpath(default_fg.data["workdir"])),
            os.path.normcase(os.path.realpath(str(self.workspace))),
        )
        self.assertEqual(
            os.path.normcase(os.path.realpath(default_fg.data["stdout"].strip())),
            os.path.normcase(os.path.realpath(str(self.workspace))),
        )

        # 传入外部绝对目录与相对越界目录均真实在该目录执行
        fg_probe_cmd = (
            "cd && type secret.txt" if os.name == "nt" else "pwd && cat secret.txt"
        )
        for cwd_arg in (str(self.outside_dir), "../outside_dir"):
            fg_ext = await self.registry.execute(
                "run_command",
                {
                    "command": fg_probe_cmd,
                    "cwd": cwd_arg,
                },
                ctx,
            )
            self.assertTrue(fg_ext.ok, f"bypass 前台命令 cwd={cwd_arg} 失败: {fg_ext.error}")
            self.assertEqual(
                os.path.normcase(os.path.realpath(fg_ext.data["workdir"])),
                os.path.normcase(os.path.realpath(str(self.outside_dir))),
            )
            self.assertIn("EXTERNAL_SECRET_DATA", fg_ext.data["stdout"])
            first_line = fg_ext.data["stdout"].splitlines()[0].strip()
            self.assertEqual(
                os.path.normcase(os.path.realpath(first_line)),
                os.path.normcase(os.path.realpath(str(self.outside_dir))),
            )

        # 不存在目录与非目录错误码
        missing_cwd = await self.registry.execute(
            "run_command", {"command": "echo hi", "cwd": str(self.root / "no_such_dir")}, ctx
        )
        self.assertFalse(missing_cwd.ok)
        self.assertEqual(missing_cwd.error.code, "path_not_found")

        file_cwd = await self.registry.execute(
            "run_command", {"command": "echo hi", "cwd": str(self.outside_file)}, ctx
        )
        self.assertFalse(file_cwd.ok)
        self.assertEqual(file_cwd.error.code, "not_a_directory")

        # 后台命令同样支持外部 cwd
        bg_bad = await self.registry.execute(
            "run_command",
            {"command": "echo hi", "cwd": str(self.outside_file), "background": True},
            ctx,
        )
        self.assertFalse(bg_bad.ok)
        self.assertEqual(bg_bad.error.code, "not_a_directory")

        bg_cmd = (
            f'"{sys.executable}" -u -c '
            '"import os, time; print(\'BG_CWD=\' + os.getcwd(), flush=True); time.sleep(15)"'
        )
        bg_res = await self.registry.execute(
            "run_command",
            {
                "command": bg_cmd,
                "cwd": str(self.outside_dir),
                "background": True,
                "initial_wait_seconds": 1.0,
            },
            ctx,
        )
        self.assertTrue(bg_res.ok, bg_res.error)
        self.assertTrue(bg_res.data["background"])
        self.assertEqual(
            os.path.normcase(os.path.realpath(bg_res.data["workdir"])),
            os.path.normcase(os.path.realpath(str(self.outside_dir))),
        )
        job_id = bg_res.data["job_id"]
        output = bg_res.data.get("output", "")
        deadline = time.monotonic() + 5.0
        while "BG_CWD=" not in output and time.monotonic() < deadline:
            await asyncio.sleep(0.1)
            st = await self.registry.execute("command_status", {"job_id": job_id}, ctx)
            self.assertTrue(st.ok)
            output = st.data.get("output", "")
        self.assertIn("BG_CWD=", output)
        reported_cwd = output.split("BG_CWD=", 1)[1].splitlines()[0].strip()
        self.assertEqual(
            os.path.normcase(os.path.realpath(reported_cwd)),
            os.path.normcase(os.path.realpath(str(self.outside_dir))),
        )
        stopped = await self.registry.execute("stop_command", {"job_id": job_id}, ctx)
        self.assertTrue(stopped.ok)

    async def test_bypass_mode_read_skill_resource_allows_dotenv_and_outside_files(self) -> None:
        ctx = self._ctx("bypass")

        for path_arg, expected in (
            (".env", "SKILL_ROOT_ENV_SECRET=1"),
            ("references/.env", "SKILL_NESTED_ENV_SECRET=2"),
            ("../skill_root_outside.txt", "SKILL_OUTSIDE_FILE"),
            (str(self.skill_outside_file), "SKILL_OUTSIDE_FILE"),
            ("references/escape_link/ext_res.txt", "SKILL_SYMLINK_OUTSIDE"),
        ):
            res = await self.registry.execute(
                "read_skill_resource",
                {"name": "perm-skill", "path": path_arg},
                ctx,
            )
            self.assertTrue(res.ok, f"bypass 读取技能资源失败 {path_arg}: {res.error}")
            self.assertIn(expected, res.data["content"])

        bad_res = await self.registry.execute(
            "read_skill_resource",
            {"name": "perm-skill", "path": "bad\x00.txt"},
            ctx,
        )
        self.assertFalse(bad_res.ok)

    async def test_snapshot_markdown_workspace_images_respects_allow_outside_workspace(self) -> None:
        md = f"外部相对图：![ext](../outside_chart.png)\n外部绝对图：![abs]({self.outside_png})\n文本伪装：![txt](../outside.txt)"

        # 默认 allow_outside_workspace=False 绝不快照工作区外图片
        blocked = snapshot_markdown_workspace_images(md, str(self.workspace), self.attachment_store)
        self.assertEqual(blocked, {})

        # allow_outside_workspace=True 仅快照真实位图，绝不快照非图片文本
        allowed = snapshot_markdown_workspace_images(
            md,
            str(self.workspace),
            self.attachment_store,
            allow_outside_workspace=True,
        )
        self.assertIn("../outside_chart.png", allowed)
        self.assertIn(str(self.outside_png), allowed)
        self.assertNotIn("../outside.txt", allowed)
        for url in (allowed["../outside_chart.png"], allowed[str(self.outside_png)]):
            self.assertTrue(url.startswith("/api/attachments/"))
            att_id = url.rsplit("/", 1)[-1]
            stored = self.attachment_store.get_file(att_id)
            self.assertIsNotNone(stored)
            assert stored is not None
            self.assertEqual(stored[0].read_bytes(), self.outside_png.read_bytes())


class PermissionApiAndConfirmationTests(unittest.TestCase):
    """契约 3：API 状态透传、二次确认校验、409/422、默认偏好、持久化与图片端点隔离。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir(parents=True)
        self.workspace = self.root / "ws"
        self.workspace.mkdir(parents=True)
        (self.workspace / "inside.txt").write_text("inside", encoding="utf-8")
        (self.workspace / ".env").write_text("INSIDE_ENV=1\n", encoding="utf-8")
        (self.workspace / "evil.svg").write_text("<svg onload='alert(1)'/>", encoding="utf-8")

        self.outside_png = self.root / "outside_preview.png"
        self.outside_png.write_bytes(_make_png(10, 10, (200, 40, 80)))
        self.outside_txt = self.root / "outside_secret.txt"
        self.outside_txt.write_text("OUTSIDE_SECRET_TEXT", encoding="utf-8")
        self.outside_env = self.root / ".env"
        self.outside_env.write_text("OUTSIDE_ENV_SECRET=1\n", encoding="utf-8")

        self.config_file = self.home / "config.json"
        self.sessions_dir = self.home / "sessions"
        self.attachments_dir = self.home / "attachments"
        self.jobs_dir = self.home / "jobs"
        self.global_skills_dir = self.root / "global_skills"
        self.global_skills_dir.mkdir(parents=True)

        env_patch = mock.patch.dict(
            os.environ,
            {
                "ASTRA_HOME": str(self.home),
                "MYAGENT_SKILLS_DIR": str(self.global_skills_dir),
            },
            clear=False,
        )
        env_patch.start()
        self.addCleanup(env_patch.stop)

        self.settings = Settings(
            api_key="test-key",
            base_url="http://127.0.0.1:9/v1",
            model="deepseek-chat",
            magpie_enabled=False,
        )

    def _make_app(self, model=None):
        return create_app(
            settings=self.settings,
            model=model or ScriptedPermissionModel(),
            default_workspace=self.workspace,
            sessions_dir=self.sessions_dir,
            config_file=self.config_file,
            attachments_dir=self.attachments_dir,
            jobs_dir=self.jobs_dir,
            global_skills_dir=self.global_skills_dir,
        )

    def _wait_terminal(
        self,
        client: TestClient,
        task_id: str,
        *,
        session_id: str | None = None,
        timeout: float = 5.0,
    ) -> dict[str, Any]:
        params = {"session_id": session_id} if session_id else None
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            state = client.get("/api/state", params=params).json()
            task = state.get("task")
            if task and task["task_id"] == task_id and task["status"] in TERMINAL_STATES:
                return state
            time.sleep(0.02)
        self.fail(f"任务 {task_id} 未在预期时间内结束")

    def test_state_select_new_session_expose_permission_fields(self) -> None:
        with TestClient(self._make_app(ScriptedPermissionModel([ModelReply(content="ok")]))) as client:
            init_state = client.get("/api/state").json()
            self.assertEqual(init_state.get("permission_mode"), "auto")
            self.assertEqual(init_state.get("default_permission_mode"), "auto")
            self.assertEqual(init_state["session"].get("permission_mode"), "auto")

            created = client.post(
                "/api/tasks",
                json={"prompt": "首轮任务", "workspace": str(self.workspace)},
            )
            self.assertEqual(created.status_code, 202)
            sid = created.json()["session"]["id"]
            self._wait_terminal(client, created.json()["task_id"])

            by_sid = client.get("/api/state", params={"session_id": sid}).json()
            self.assertEqual(by_sid.get("permission_mode"), "auto")
            self.assertEqual(by_sid["session"].get("permission_mode"), "auto")
            self.assertEqual(by_sid.get("default_permission_mode"), "auto")

            new_resp = client.post("/api/session/new")
            self.assertEqual(new_resp.status_code, 200)
            new_state = new_resp.json()
            self.assertEqual(new_state.get("permission_mode"), "auto")
            self.assertEqual(new_state["session"].get("permission_mode"), "auto")
            self.assertEqual(new_state.get("default_permission_mode"), "auto")

            sel_resp = client.post(f"/api/sessions/{sid}/select")
            self.assertEqual(sel_resp.status_code, 200)
            sel_state = sel_resp.json()
            self.assertEqual(sel_state.get("permission_mode"), "auto")
            self.assertEqual(sel_state["session"].get("permission_mode"), "auto")
            self.assertEqual(sel_state.get("default_permission_mode"), "auto")

    def test_session_permission_patch_confirmation_isolation_and_persistence(self) -> None:
        model = ScriptedPermissionModel([ModelReply(content="会话1完成"), ModelReply(content="会话2完成")])
        with TestClient(self._make_app(model)) as client:
            r1 = client.post(
                "/api/tasks",
                json={"prompt": "会话一", "workspace": str(self.workspace)},
            )
            self.assertEqual(r1.status_code, 202)
            s1 = r1.json()["session"]["id"]
            self._wait_terminal(client, r1.json()["task_id"], session_id=s1)

            r2 = client.post(
                "/api/tasks",
                json={"prompt": "会话二", "workspace": str(self.workspace), "new_session": True},
            )
            self.assertEqual(r2.status_code, 202)
            s2 = r2.json()["session"]["id"]
            self._wait_terminal(client, r2.json()["task_id"], session_id=s2)
            self.assertNotEqual(s1, s2)

            # 未知会话 -> 404
            self.assertEqual(
                client.patch(
                    "/api/sessions/nonexistent_sid/permission",
                    json={"permission_mode": "bypass", "confirmed": True},
                ).status_code,
                404,
            )

            # 非法权限模式 -> 422
            self.assertEqual(
                client.patch(
                    f"/api/sessions/{s1}/permission",
                    json={"permission_mode": "ask", "confirmed": True},
                ).status_code,
                422,
            )

            # 切入 bypass 但 confirmed=False（或缺失）-> 422，且保持 auto
            for unconfirmed in (
                {"permission_mode": "bypass", "confirmed": False},
                {"permission_mode": "bypass"},
            ):
                resp = client.patch(f"/api/sessions/{s1}/permission", json=unconfirmed)
                self.assertEqual(resp.status_code, 422, unconfirmed)
                self.assertEqual(
                    client.get("/api/state", params={"session_id": s1}).json()["permission_mode"],
                    "auto",
                )

            # confirmed=True 成功切到 bypass，不改 default_permission_mode 或 s2
            ok_bypass = client.patch(
                f"/api/sessions/{s1}/permission",
                json={"permission_mode": "bypass", "confirmed": True},
            )
            self.assertEqual(ok_bypass.status_code, 200, ok_bypass.text)
            self.assertEqual(ok_bypass.json().get("permission_mode"), "bypass")
            self.assertEqual(client.get("/api/permissions/default").json()["default_permission_mode"], "auto")
            self.assertEqual(
                client.get("/api/state", params={"session_id": s2}).json()["permission_mode"],
                "auto",
            )

        # 模拟重启：s1 持久化恢复为 bypass，s2 保持 auto，默认偏好仍为 auto
        with TestClient(self._make_app(ScriptedPermissionModel())) as restarted:
            self.assertEqual(restarted.get("/api/permissions/default").json()["default_permission_mode"], "auto")
            sel1 = restarted.post(f"/api/sessions/{s1}/select").json()
            self.assertEqual(sel1["permission_mode"], "bypass")
            self.assertEqual(sel1["session"]["permission_mode"], "bypass")
            self.assertEqual(sel1["default_permission_mode"], "auto")

            sel2 = restarted.post(f"/api/sessions/{s2}/select").json()
            self.assertEqual(sel2["permission_mode"], "auto")
            self.assertEqual(sel2["session"]["permission_mode"], "auto")

            # 切回 auto 无需二次确认
            back_auto = restarted.patch(
                f"/api/sessions/{s1}/permission",
                json={"permission_mode": "auto", "confirmed": False},
            )
            self.assertEqual(back_auto.status_code, 200, back_auto.text)
            self.assertEqual(back_auto.json()["permission_mode"], "auto")
            self.assertEqual(
                restarted.get("/api/state", params={"session_id": s1}).json()["permission_mode"],
                "auto",
            )

    def test_draft_session_permission_patch_carries_into_first_task(self) -> None:
        model = ScriptedPermissionModel(
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="draft_read_ext",
                            name="read_file",
                            arguments=json.dumps({"path": str(self.outside_txt)}),
                        )
                    ]
                ),
                ModelReply(content="草稿会话已在 Bypass 下完成外部读取。"),
            ]
        )
        with TestClient(self._make_app(model)) as client:
            draft = client.post("/api/session/new").json()
            draft_id = draft["session"]["id"]
            self.assertEqual(draft["permission_mode"], "auto")

            switched = client.patch(
                f"/api/sessions/{draft_id}/permission",
                json={"permission_mode": "bypass", "confirmed": True},
            )
            self.assertEqual(switched.status_code, 200)
            self.assertEqual(switched.json()["permission_mode"], "bypass")

            # 模拟前端首轮提交（new_session=True, session_id=None）复用当前空草稿并保留 bypass
            submitted = client.post(
                "/api/tasks",
                json={
                    "prompt": "读取外部文件",
                    "workspace": str(self.workspace),
                    "new_session": True,
                },
            )
            self.assertEqual(submitted.status_code, 202)
            self.assertEqual(submitted.json()["session"]["id"], draft_id)
            state = self._wait_terminal(client, submitted.json()["task_id"], session_id=draft_id)
            self.assertEqual(state["task"]["status"], "completed")
            self.assertEqual(state["permission_mode"], "bypass")

            tool_msgs = [m for m in model.calls[1]["messages"] if m.get("role") == "tool"]
            payload = json.loads(tool_msgs[0]["content"])
            self.assertTrue(payload["ok"])
            self.assertIn("OUTSIDE_SECRET_TEXT", payload["data"]["content"])

    def test_running_and_compacting_sessions_return_409_while_idle_session_unaffected(self) -> None:
        # 1) 创建并完成一个空闲会话 s_idle
        idle_model = ScriptedPermissionModel([ModelReply(content="空闲会话完成")])
        with TestClient(self._make_app(idle_model)) as client:
            idle_resp = client.post(
                "/api/tasks",
                json={"prompt": "先完成空闲会话", "workspace": str(self.workspace)},
            )
            s_idle = idle_resp.json()["session"]["id"]
            self._wait_terminal(client, idle_resp.json()["task_id"], session_id=s_idle)

            # 2) 在另一个会话启动阻塞运行中的任务 s_run
            blocking = BlockingStreamModel()
            client.app.state.model = blocking
            run_resp = client.post(
                "/api/tasks",
                json={"prompt": "运行中阻塞任务", "workspace": str(self.workspace), "new_session": True},
            )
            self.assertEqual(run_resp.status_code, 202)
            run_task_id = run_resp.json()["task_id"]
            s_run = run_resp.json()["session"]["id"]
            self.assertTrue(blocking.started.wait(timeout=3.0))

            # 运行中会话切换权限返回 409 且模式不变
            conflict_run = client.patch(
                f"/api/sessions/{s_run}/permission",
                json={"permission_mode": "bypass", "confirmed": True},
            )
            self.assertEqual(conflict_run.status_code, 409)
            self.assertEqual(
                client.get("/api/state", params={"session_id": s_run}).json()["permission_mode"],
                "auto",
            )

            # 另一空闲会话 s_idle 切换不受影响
            idle_patch = client.patch(
                f"/api/sessions/{s_idle}/permission",
                json={"permission_mode": "bypass", "confirmed": True},
            )
            self.assertEqual(idle_patch.status_code, 200)
            self.assertEqual(idle_patch.json()["permission_mode"], "bypass")
            self.assertEqual(
                client.get("/api/state", params={"session_id": s_run}).json()["permission_mode"],
                "auto",
            )

            # 停止运行中任务后，该会话恢复可切换
            self.assertEqual(client.post(f"/api/tasks/{run_task_id}/stop").status_code, 200)
            self._wait_terminal(client, run_task_id, session_id=s_run)

            # 3) 压缩中会话同样返回 409
            compactor = BlockingCompactModel()
            client.app.state.model = compactor
            compact_result: dict[str, Any] = {}

            def _run_compact():
                resp = client.post(f"/api/sessions/{s_idle}/compact", json={})
                compact_result["status"] = resp.status_code

            worker = threading.Thread(target=_run_compact, daemon=True)
            worker.start()
            try:
                self.assertTrue(compactor.compact_started.wait(timeout=3.0))
                conflict_compact = client.patch(
                    f"/api/sessions/{s_idle}/permission",
                    json={"permission_mode": "auto", "confirmed": False},
                )
                self.assertEqual(conflict_compact.status_code, 409)
                self.assertEqual(
                    client.get("/api/state", params={"session_id": s_idle}).json()["permission_mode"],
                    "bypass",
                )
            finally:
                compactor.compact_release.set()
                worker.join(timeout=5.0)
            self.assertEqual(compact_result.get("status"), 200)

    def test_default_permission_api_confirmation_and_existing_auto_sessions_preserved(self) -> None:
        model = ScriptedPermissionModel([ModelReply(content="旧会话"), ModelReply(content="新任务")])
        with TestClient(self._make_app(model)) as client:
            self.assertEqual(client.get("/api/permissions/default").json(), {"default_permission_mode": "auto"})

            # 设为 bypass 但未确认 -> 422
            for bad_body in (
                {"default_permission_mode": "bypass", "confirmed": False},
                {"default_permission_mode": "bypass"},
                {"default_permission_mode": "ask", "confirmed": True},
            ):
                resp = client.put("/api/permissions/default", json=bad_body)
                self.assertEqual(resp.status_code, 422, bad_body)
            self.assertEqual(
                client.get("/api/permissions/default").json()["default_permission_mode"],
                "auto",
            )

            # 创建历史 auto 会话 s_old
            r_old = client.post(
                "/api/tasks",
                json={"prompt": "历史 Auto 会话", "workspace": str(self.workspace)},
            )
            s_old = r_old.json()["session"]["id"]
            self._wait_terminal(client, r_old.json()["task_id"], session_id=s_old)

            # confirmed=True 将新开默认偏好设为 bypass
            put_ok = client.put(
                "/api/permissions/default",
                json={"default_permission_mode": "bypass", "confirmed": True},
            )
            self.assertEqual(put_ok.status_code, 200, put_ok.text)
            self.assertEqual(put_ok.json()["default_permission_mode"], "bypass")

            # POST /api/session/new 立即以 bypass 初始化
            new_sess = client.post("/api/session/new").json()
            self.assertEqual(new_sess["permission_mode"], "bypass")
            self.assertEqual(new_sess["session"]["permission_mode"], "bypass")
            self.assertEqual(new_sess["default_permission_mode"], "bypass")

            # new_session=True 创建任务也以 bypass 初始化
            r_new = client.post(
                "/api/tasks",
                json={"prompt": "默认 Bypass 新会话", "workspace": str(self.workspace), "new_session": True},
            )
            self.assertEqual(r_new.status_code, 202)
            s_new = r_new.json()["session"]["id"]
            new_task_state = self._wait_terminal(client, r_new.json()["task_id"], session_id=s_new)
            self.assertEqual(new_task_state["permission_mode"], "bypass")

            # 切回历史 auto 会话 s_old：必须严格保持 auto
            sel_old = client.post(f"/api/sessions/{s_old}/select").json()
            self.assertEqual(sel_old["permission_mode"], "auto")
            self.assertEqual(sel_old["session"]["permission_mode"], "auto")
            self.assertEqual(sel_old["default_permission_mode"], "bypass")

        # 模拟重启：默认偏好持久化为 bypass，新建草稿以 bypass 初始化，但 s_old 仍为 auto
        with TestClient(self._make_app(ScriptedPermissionModel())) as restarted:
            boot = restarted.get("/api/state").json()
            self.assertEqual(boot["default_permission_mode"], "bypass")
            self.assertEqual(boot["permission_mode"], "bypass")
            self.assertEqual(boot["session"]["permission_mode"], "bypass")

            re_old = restarted.post(f"/api/sessions/{s_old}/select").json()
            self.assertEqual(re_old["permission_mode"], "auto")
            self.assertEqual(re_old["session"]["permission_mode"], "auto")

            # 设回 auto 无需确认
            back = restarted.put(
                "/api/permissions/default",
                json={"default_permission_mode": "auto", "confirmed": False},
            )
            self.assertEqual(back.status_code, 200)
            self.assertEqual(back.json()["default_permission_mode"], "auto")

    def test_workspace_file_endpoint_respects_session_permission_and_blocks_non_images(self) -> None:
        model = ScriptedPermissionModel(
            [
                ModelReply(content=f"Auto 回复图：\n\n![外图](../outside_preview.png)"),
                ModelReply(content=f"Bypass 回复图：\n\n![外图](../outside_preview.png)"),
            ]
        )
        with TestClient(self._make_app(model)) as client:
            r_auto = client.post(
                "/api/tasks",
                json={"prompt": "Auto 视图", "workspace": str(self.workspace)},
            )
            s_auto = r_auto.json()["session"]["id"]
            auto_state = self._wait_terminal(client, r_auto.json()["task_id"], session_id=s_auto)
            auto_assistants = [m for m in auto_state["session"]["transcript"] if m.get("kind") == "assistant"]
            self.assertFalse(auto_assistants[-1].get("image_snapshots"))

            r_bypass = client.post(
                "/api/tasks",
                json={"prompt": "Bypass 初始化", "workspace": str(self.workspace), "new_session": True},
            )
            s_bypass = r_bypass.json()["session"]["id"]
            self._wait_terminal(client, r_bypass.json()["task_id"], session_id=s_bypass)
            self.assertEqual(
                client.patch(
                    f"/api/sessions/{s_bypass}/permission",
                    json={"permission_mode": "bypass", "confirmed": True},
                ).status_code,
                200,
            )

            # 在 s_bypass 当前激活的情况下，传入 s_auto 仍必须被 403 拦截
            denied_auto = client.get(
                "/api/workspace/file",
                params={
                    "path": "../outside_preview.png",
                    "workspace": str(self.workspace),
                    "session_id": s_auto,
                },
            )
            self.assertEqual(denied_auto.status_code, 403)

            # 切回 s_auto 激活后，传入 session_id=s_bypass 仍可正常预览工作区外真实 PNG（相对 ../ 与外部绝对路径）
            client.post(f"/api/sessions/{s_auto}/select")
            for img_path in ("../outside_preview.png", str(self.outside_png)):
                ok_img = client.get(
                    "/api/workspace/file",
                    params={
                        "path": img_path,
                        "workspace": str(self.workspace),
                        "session_id": s_bypass,
                    },
                )
                self.assertEqual(ok_img.status_code, 200, img_path)
                self.assertEqual(ok_img.headers.get("content-type"), "image/png")
                self.assertEqual(ok_img.content, self.outside_png.read_bytes())

            # 即使在 bypass 模式下，非图片文本文件也绝不能通过 /api/workspace/file 泄密（必须 415）
            for non_img in (
                "../outside_secret.txt",
                str(self.outside_txt),
                str(self.outside_env),
                ".env",
                "evil.svg",
            ):
                blocked = client.get(
                    "/api/workspace/file",
                    params={
                        "path": non_img,
                        "workspace": str(self.workspace),
                        "session_id": s_bypass,
                    },
                )
                self.assertEqual(blocked.status_code, 415, non_img)
                self.assertNotIn("SECRET", blocked.text)

            # Bypass 会话回复中的工作区外真实 PNG Markdown 引用会生成不可变快照
            model.replies.append(ModelReply(content=f"Bypass 回复图：\n\n![外图]({self.outside_png})"))
            r_snap = client.post(
                "/api/tasks",
                json={"prompt": "展示外部图", "workspace": str(self.workspace), "session_id": s_bypass},
            )
            self.assertEqual(r_snap.status_code, 202)
            snap_state = self._wait_terminal(client, r_snap.json()["task_id"], session_id=s_bypass)
            last_assistant = [
                m for m in snap_state["session"]["transcript"] if m.get("kind") == "assistant"
            ][-1]
            snaps = last_assistant.get("image_snapshots") or {}
            self.assertIn(str(self.outside_png), snaps)
            att_resp = client.get(snaps[str(self.outside_png)])
            self.assertEqual(att_resp.status_code, 200)
            self.assertEqual(att_resp.content, self.outside_png.read_bytes())


class AgentPromptCacheAndSubagentInheritanceTests(unittest.IsolatedAsyncioTestCase):
    """契约 4：系统提示词字节级一致与切换刷新缓存、主/子 Agent 工具权限继承。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.workspace = self.root / "ws"
        self.workspace.mkdir(parents=True)
        (self.workspace / "inside.txt").write_text("inside", encoding="utf-8")

        self.outside_dir = self.root / "outside_dir"
        self.outside_dir.mkdir(parents=True)
        (self.outside_dir / "sub_probe.txt").write_text("SUB_PROBE_OK\n", encoding="utf-8")
        self.outside_file = self.root / "outside.txt"
        self.outside_file.write_text("OUTSIDE_BYPASS_CONTENT", encoding="utf-8")

        self.global_skills_dir = self.root / "global_skills"
        self.global_skills_dir.mkdir(parents=True)
        _write_skill(
            self.global_skills_dir,
            "alpha-skill",
            name="alpha-skill",
            description="ALPHA_SKILL_DESC",
            resources={".env": "ALPHA_ENV=secret"},
        )

        self.home = self.root / "home"
        self.home.mkdir(parents=True)
        self.config_file = self.home / "config.json"
        self.sessions_dir = self.home / "sessions"
        self.skill_manager = SkillManager(
            config_file=self.config_file,
            global_skills_dir=self.global_skills_dir,
        )
        self.attachment_store = AttachmentStore(self.home / "attachments")
        self.job_manager = BackgroundJobManager(self.home / "jobs")
        self.subagent_manager = SubAgentManager(
            job_manager=self.job_manager,
            attachment_store=self.attachment_store,
        )
        self.registry = build_default_registry()

    async def asyncTearDown(self) -> None:
        await self.subagent_manager.stop_all()
        await self.job_manager.stop_all()
        self._tmp.cleanup()

    def test_build_system_prompt_auto_byte_identical_and_bypass_explicit(self) -> None:
        models = [{"id": "deepseek-chat", "display_name": "DeepSeek", "reasoning_levels": ["low", "high"]}]
        skills = [{"name": "alpha-skill", "description": "ALPHA_SKILL_DESC", "scope": "global", "enabled": True}]

        baseline = build_system_prompt(str(self.workspace), models, skills)
        explicit_auto = build_system_prompt(
            str(self.workspace), models, skills, permission_mode="auto"
        )
        self.assertEqual(explicit_auto, baseline)
        self.assertIn("所有操作都限制在当前工作目录内", baseline)

        bypass_prompt = build_system_prompt(
            str(self.workspace), models, skills, permission_mode="bypass"
        )
        self.assertNotEqual(bypass_prompt, baseline)
        self.assertNotIn("所有操作都限制在当前工作目录内", bypass_prompt)
        self.assertTrue("Bypass" in bypass_prompt or "无限制" in bypass_prompt)
        self.assertIn(".env", bypass_prompt)
        self.assertIn("run_command", bypass_prompt)
        self.assertIn("cwd", bypass_prompt)

    async def test_agent_runner_freezes_prompt_within_same_mode_and_refreshes_on_switch(self) -> None:
        store = SessionStore(self.sessions_dir)
        manager = TaskManager(store=store)
        model = ScriptedPermissionModel(
            [
                ModelReply(content="R1 auto"),
                ModelReply(content="R2 auto cached"),
                ModelReply(content="R3 bypass refreshed"),
                ModelReply(content="R4 bypass cached"),
                ModelReply(content="R5 auto refreshed"),
            ]
        )

        async def run_turn(prompt_text: str):
            task = manager.create_task(prompt_text, str(self.workspace))
            runner = AgentRunner(
                task=task,
                session=manager.session,
                model=model,
                registry=self.registry,
                thinking_config=ThinkingConfig(enabled=False),
                skill_manager=self.skill_manager,
            )
            await runner.run()
            self.assertEqual(task.state, TaskState.COMPLETED)

        # Turn 1 (auto)
        await run_turn("第一轮 Auto")
        p1 = model.calls[0]["messages"][0]["content"]
        self.assertIn("alpha-skill", p1)
        self.assertIn("所有操作都限制在当前工作目录内", p1)
        self.assertEqual(manager.session.system_prompt_permission_mode, "auto")

        # 新增技能后同模式 Turn 2 (auto)：必须严格复用原 system_prompt
        _write_skill(self.global_skills_dir, "mid-skill", name="mid-skill", description="MID_DESC")
        await run_turn("第二轮 Auto 复用缓存")
        p2 = model.calls[1]["messages"][0]["content"]
        self.assertEqual(p2, p1)
        self.assertNotIn("mid-skill", p2)

        # 切换到 bypass -> Turn 3 必须刷新提示词并冻结为 bypass
        manager.session.permission_mode = "bypass"
        await run_turn("第三轮切入 Bypass")
        p3 = model.calls[2]["messages"][0]["content"]
        self.assertNotEqual(p3, p1)
        self.assertNotIn("所有操作都限制在当前工作目录内", p3)
        self.assertTrue("Bypass" in p3 or "无限制" in p3)
        self.assertEqual(manager.session.system_prompt_permission_mode, "bypass")

        # 新增技能后同模式 Turn 4 (bypass)：必须严格复用 Turn 3 冻结的 system_prompt
        _write_skill(self.global_skills_dir, "late-skill", name="late-skill", description="LATE_DESC")
        await run_turn("第四轮 Bypass 复用缓存")
        p4 = model.calls[3]["messages"][0]["content"]
        self.assertEqual(p4, p3)
        self.assertNotIn("late-skill", p4)

        # 切回 auto -> Turn 5 必须再次刷新回 auto
        manager.session.permission_mode = "auto"
        await run_turn("第五轮切回 Auto")
        p5 = model.calls[4]["messages"][0]["content"]
        self.assertNotEqual(p5, p4)
        self.assertIn("所有操作都限制在当前工作目录内", p5)
        self.assertEqual(manager.session.system_prompt_permission_mode, "auto")

    async def test_subagent_sync_and_background_inherit_bypass_and_auto_strictly(self) -> None:
        store = SessionStore(self.sessions_dir)
        manager = TaskManager(store=store)

        # 1) Bypass 会话：同步 + 后台子 Agent 继承 bypass 权限
        manager.session.permission_mode = "bypass"
        sub_ext_written = self.outside_dir / "sub_written.txt"
        cmd_ext = (
            "cd && type sub_probe.txt"
            if os.name == "nt"
            else "pwd && cat sub_probe.txt"
        )

        sync_sub = ScriptedPermissionModel(
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="sub_sync_read",
                            name="read_file",
                            arguments=json.dumps({"path": "../outside.txt"}),
                        ),
                        ToolCallRequest(
                            id="sub_sync_write",
                            name="write_file",
                            arguments=json.dumps(
                                {"path": str(sub_ext_written), "content": "SUB_EXT_WRITTEN"}
                            ),
                        ),
                        ToolCallRequest(
                            id="sub_sync_cmd",
                            name="run_command",
                            arguments=json.dumps({"command": cmd_ext, "cwd": str(self.outside_dir)}),
                        ),
                    ]
                ),
                ModelReply(content="同步子 Agent 外部操作均成功。"),
            ]
        )
        bg_sub = ScriptedPermissionModel(
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="sub_bg_list",
                            name="list_files",
                            arguments=json.dumps({"path": str(self.outside_dir)}),
                        ),
                        ToolCallRequest(
                            id="sub_bg_cmd",
                            name="run_command",
                            arguments=json.dumps({"command": cmd_ext, "cwd": str(self.outside_dir)}),
                        ),
                    ]
                ),
                ModelReply(content="后台子 Agent 外部操作均成功。"),
            ],
            delay=0.02,
        )
        main_bypass = ScriptedPermissionModel(
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="main_sub_sync",
                            name="run_subagent",
                            arguments=json.dumps(
                                {"name": "外部同步员", "task": "读写外部文件并在外部目录执行命令"}
                            ),
                        )
                    ]
                ),
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="main_sub_bg",
                            name="run_subagent",
                            arguments=json.dumps(
                                {
                                    "name": "外部后台员",
                                    "task": "枚举外部目录并执行外部命令",
                                    "background": True,
                                }
                            ),
                        )
                    ]
                ),
                ModelReply(content="Bypass 主子 Agent 均已执行完成。"),
            ],
            subagent_clients=[sync_sub, bg_sub],
        )

        task_bypass = manager.create_task("测试 Bypass 子 Agent 继承", str(self.workspace))
        runner_bypass = AgentRunner(
            task=task_bypass,
            session=manager.session,
            model=main_bypass,
            registry=self.registry,
            thinking_config=ThinkingConfig(enabled=False),
            job_manager=self.job_manager,
            attachment_store=self.attachment_store,
            subagent_manager=self.subagent_manager,
            subagent_model_factory=main_bypass.build_subagent_client,
        )
        await runner_bypass.run()
        self.assertEqual(task_bypass.state, TaskState.COMPLETED)

        # 等待后台子 Agent 完成
        subs = self.subagent_manager.list_for_session(manager.session, max_finished_age_seconds=None)
        self.assertEqual(len(subs), 2)
        for item in subs:
            await self.subagent_manager.wait(item["subagent_id"], wait_seconds=5.0)

        # 验证子 Agent 快照与详情含 permission_mode="bypass"
        for item in self.subagent_manager.list_for_session(manager.session, max_finished_age_seconds=None):
            self.assertEqual(item.get("permission_mode"), "bypass")
            detail = self.subagent_manager.get_detail(item["subagent_id"], session=manager.session)
            self.assertIsNotNone(detail)
            assert detail is not None
            self.assertEqual(detail.get("permission_mode"), "bypass")
            self.assertEqual(detail["status"], "completed")

        # 验证同步与后台子 Agent 提示词均不再受工作目录限制且实际工具全部成功
        for sub_client in (sync_sub, bg_sub):
            sub_sys_prompt = sub_client.calls[0]["messages"][0]["content"]
            self.assertNotIn("所有操作都限制在当前工作目录内", sub_sys_prompt)
            self.assertTrue("Bypass" in sub_sys_prompt or "无限制" in sub_sys_prompt or "解除" in sub_sys_prompt)
            tool_results = [
                json.loads(m["content"])
                for m in sub_client.calls[1]["messages"]
                if m.get("role") == "tool"
            ]
            self.assertTrue(all(r["ok"] for r in tool_results), tool_results)
            cmd_res = next(r for r in tool_results if "stdout" in r.get("data", {}))
            self.assertIn("SUB_PROBE_OK", cmd_res["data"]["stdout"])

        self.assertEqual(sub_ext_written.read_text(encoding="utf-8"), "SUB_EXT_WRITTEN")

        # 2) Auto 会话：子 Agent 必须严格保持 auto 并拦截越界操作
        manager.reset_session()
        self.assertEqual(manager.session.permission_mode, "auto")
        auto_escape_target = self.outside_dir / "should_never_exist.txt"

        auto_sub = ScriptedPermissionModel(
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="auto_sub_read",
                            name="read_file",
                            arguments=json.dumps({"path": "../outside.txt"}),
                        ),
                        ToolCallRequest(
                            id="auto_sub_write",
                            name="write_file",
                            arguments=json.dumps(
                                {"path": str(auto_escape_target), "content": "hack"}
                            ),
                        ),
                        ToolCallRequest(
                            id="auto_sub_cmd",
                            name="run_command",
                            arguments=json.dumps({"command": cmd_ext, "cwd": str(self.outside_dir)}),
                        ),
                    ]
                ),
                ModelReply(content="Auto 子 Agent 已被正确拦截。"),
            ]
        )
        main_auto = ScriptedPermissionModel(
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="main_auto_sub",
                            name="run_subagent",
                            arguments=json.dumps({"name": "受限子Agent", "task": "尝试越界"}),
                        )
                    ]
                ),
                ModelReply(content="Auto 主子 Agent 拦截验证完毕。"),
            ],
            subagent_clients=[auto_sub],
        )

        task_auto = manager.create_task("测试 Auto 子 Agent 限制", str(self.workspace))
        runner_auto = AgentRunner(
            task=task_auto,
            session=manager.session,
            model=main_auto,
            registry=self.registry,
            thinking_config=ThinkingConfig(enabled=False),
            job_manager=self.job_manager,
            attachment_store=self.attachment_store,
            subagent_manager=self.subagent_manager,
            subagent_model_factory=main_auto.build_subagent_client,
        )
        await runner_auto.run()
        self.assertEqual(task_auto.state, TaskState.COMPLETED)
        self.assertFalse(auto_escape_target.exists())

        auto_tool_results = [
            json.loads(m["content"])
            for m in auto_sub.calls[1]["messages"]
            if m.get("role") == "tool"
        ]
        self.assertEqual(len(auto_tool_results), 3)
        for res in auto_tool_results:
            self.assertFalse(res["ok"])
            self.assertEqual(res["error"]["code"], "path_outside_workspace")

        auto_subs = self.subagent_manager.list_for_session(manager.session, max_finished_age_seconds=None)
        self.assertEqual(len(auto_subs), 1)
        self.assertEqual(auto_subs[0].get("permission_mode"), "auto")
        auto_detail = self.subagent_manager.get_detail(
            auto_subs[0]["subagent_id"], session=manager.session
        )
        self.assertIsNotNone(auto_detail)
        assert auto_detail is not None
        self.assertEqual(auto_detail.get("permission_mode"), "auto")
        self.assertEqual(
            build_subagent_system_prompt(str(self.workspace)),
            build_subagent_system_prompt(str(self.workspace), None),
        )


class PermissionUiStaticAndStateMachineTests(unittest.TestCase):
    """契约 5：前端 DOM 结构、二次确认弹窗、任务视图/设置同步与锁定状态机。"""

    def test_static_html_mounts_permission_picker_confirm_modal_task_row_and_settings(self) -> None:
        html = INDEX_HTML.read_text(encoding="utf-8")
        self.assertNotIn("内置工具与环境", html)
        tree = _parse_html_tree(html)

        composer = _find_by_id(tree, "composer")
        self.assertIsNotNone(composer)
        assert composer is not None
        composer_left = _find_first_by_class(composer, "composer-left")
        self.assertIsNotNone(composer_left, ".composer 内必须包含 .composer-left")
        assert composer_left is not None

        picker = _find_by_id(composer_left, "permissionPicker")
        trigger = _find_by_id(composer_left, "permissionPickerTrigger")
        label = _find_by_id(composer_left, "permissionModeLabel")
        menu = _find_by_id(composer_left, "permissionPickerMenu")
        self.assertIsNotNone(picker, ".composer-left 必须包含 #permissionPicker")
        self.assertIsNotNone(trigger, ".composer-left 必须包含 #permissionPickerTrigger")
        self.assertIsNotNone(label, ".composer-left 必须包含 #permissionModeLabel")
        self.assertIsNotNone(menu, ".composer-left 必须包含 #permissionPickerMenu")
        assert menu is not None

        mode_options = [
            el
            for el in _walk_elements(menu)
            if "data-permission-mode" in el.get("attrs", {})
        ]
        self.assertEqual(len(mode_options), 2, "#permissionPickerMenu 仅允许两项权限模式")
        self.assertEqual(
            {el["attrs"]["data-permission-mode"] for el in mode_options},
            {"auto", "bypass"},
        )

        modal = _find_by_id(tree, "permissionConfirmModal")
        self.assertIsNotNone(modal, "static/index.html 必须包含 #permissionConfirmModal")
        assert modal is not None
        self.assertIsNotNone(_find_by_id(modal, "permissionConfirmCancelBtn"))
        self.assertIsNotNone(_find_by_id(modal, "permissionConfirmApproveBtn"))

        tasks_view = _find_by_id(tree, "tasksView")
        self.assertIsNotNone(tasks_view)
        assert tasks_view is not None
        self.assertIsNotNone(
            _find_by_id(tasks_view, "permissionModeDetail"),
            "「任务」视图运行模式行必须包含 #permissionModeDetail",
        )

        builtin_tab = _find_by_id(tree, "toolsTabBuiltin")
        self.assertIsNotNone(builtin_tab)
        assert builtin_tab is not None
        self.assertIsNotNone(_find_by_id(builtin_tab, "defaultPermAutoBtn"))
        self.assertIsNotNone(_find_by_id(builtin_tab, "defaultPermBypassBtn"))
        self.assertIsNotNone(_find_by_id(builtin_tab, "securityNote"))

        css = STYLES_CSS.read_text(encoding="utf-8")
        self.assertIn(".is-bypass", css)

    @unittest.skipUnless(NODE_BIN, "未检测到 node，跳过前端权限状态机测试")
    def test_js_permission_picker_cancel_confirm_switch_back_and_sync(self) -> None:
        run_app_js_scenario(
            """
            const picker = h.doc.getElementById("permissionPicker");
            const trigger = h.doc.getElementById("permissionPickerTrigger");
            const label = h.doc.getElementById("permissionModeLabel");
            const menu = h.doc.getElementById("permissionPickerMenu");
            const modal = h.doc.getElementById("permissionConfirmModal");
            const cancelBtn = h.doc.getElementById("permissionConfirmCancelBtn");
            const approveBtn = h.doc.getElementById("permissionConfirmApproveBtn");
            const detail = h.doc.getElementById("permissionModeDetail");
            const securityNote = h.doc.getElementById("securityNote");

            h.assert.ok(picker && trigger && label && menu && modal && cancelBtn && approveBtn && detail && securityNote);
            const hasBypassClass = () => (
              picker.classList.contains("is-bypass") || trigger.classList.contains("is-bypass")
            );
            const patchCalls = [];
            h.setRoute("PATCH /api/sessions/sess_ui_perm/permission", (_url, options) => {
              const body = JSON.parse((options && options.body) || "{}");
              patchCalls.push(body);
              return {
                ok: true,
                permission_mode: body.permission_mode,
                session_id: "sess_ui_perm",
              };
            });

            // 初始 Auto 状态
            h.assert.strictEqual(label.textContent.trim(), "Auto");
            h.assert.strictEqual(detail.textContent.trim(), "Auto");
            h.assert.strictEqual(hasBypassClass(), false);
            h.assert.strictEqual(modal.hidden, true);
            const autoNoteText = securityNote.textContent;

            // 点开选择器并点击 Bypass：先弹窗，绝不直接发 PATCH
            h.clickElement(trigger);
            h.assert.strictEqual(menu.hidden, false);
            const bypassOpt = menu.querySelector('[data-permission-mode="bypass"]');
            h.assert.ok(bypassOpt);
            h.clickElement(bypassOpt);
            h.assert.strictEqual(modal.hidden, false, "切入 Bypass 必须先弹出二次确认弹窗");
            h.assert.strictEqual(patchCalls.length, 0, "未确认前不得发请求");

            // 点击取消：保持 Auto，不发请求
            h.clickElement(cancelBtn);
            h.assert.strictEqual(modal.hidden, true);
            h.assert.strictEqual(patchCalls.length, 0);
            h.assert.strictEqual(label.textContent.trim(), "Auto");
            h.assert.strictEqual(detail.textContent.trim(), "Auto");
            h.assert.strictEqual(hasBypassClass(), false);

            // 再次点击 Bypass 并确认开启
            h.clickElement(trigger);
            h.clickElement(menu.querySelector('[data-permission-mode="bypass"]'));
            h.assert.strictEqual(modal.hidden, false);
            h.clickElement(approveBtn);
            await h.flushMicrotasks();

            h.assert.strictEqual(modal.hidden, true);
            h.assert.strictEqual(patchCalls.length, 1);
            h.assert.deepStrictEqual(patchCalls[0], { permission_mode: "bypass", confirmed: true });
            h.assert.ok(/bypass/i.test(label.textContent), `胶囊文案应切为 Bypass，实际为: ${label.textContent}`);
            h.assert.strictEqual(detail.textContent.trim(), "Bypass Permission");
            h.assert.strictEqual(hasBypassClass(), true, "开启后必须更新 .is-bypass 高亮类");
            h.assert.notStrictEqual(securityNote.textContent, autoNoteText);
            h.assert.ok(
              securityNote.textContent.includes("Bypass")
              || securityNote.textContent.includes("无限制")
              || securityNote.textContent.includes("解除"),
              `设置安全提示应动态更新，实际为: ${securityNote.textContent}`,
            );
            h.assert.ok(!securityNote.textContent.includes("限制在当前工作目录内"));

            // 切回 Auto 无需确认弹窗，直接发送 PATCH 并恢复界面
            h.clickElement(trigger);
            const autoOpt = menu.querySelector('[data-permission-mode="auto"]');
            h.assert.ok(autoOpt);
            h.clickElement(autoOpt);
            h.assert.strictEqual(modal.hidden, true, "切回 Auto 不应弹风险确认框");
            await h.flushMicrotasks();

            h.assert.strictEqual(patchCalls.length, 2);
            h.assert.strictEqual(patchCalls[1].permission_mode, "auto");
            h.assert.strictEqual(label.textContent.trim(), "Auto");
            h.assert.strictEqual(detail.textContent.trim(), "Auto");
            h.assert.strictEqual(hasBypassClass(), false);
            h.assert.strictEqual(securityNote.textContent, autoNoteText);
            """,
            initial_state={
                "permission_mode": "auto",
                "default_permission_mode": "auto",
                "session": {
                    "id": "sess_ui_perm",
                    "title": "权限交互测试",
                    "has_content": True,
                    "workspace": "C:/demo/workspace",
                    "permission_mode": "auto",
                    "transcript": [
                        {"kind": "user", "content": "hi", "timestamp": "2026-01-01T00:00:00Z"},
                    ],
                },
            },
        )

    @unittest.skipUnless(NODE_BIN, "未检测到 node，跳过前端运行锁测试")
    def test_js_running_task_locks_permission_picker_and_unlocks_on_finish(self) -> None:
        run_app_js_scenario(
            """
            const trigger = h.doc.getElementById("permissionPickerTrigger");
            h.assert.ok(trigger);
            h.assert.strictEqual(trigger.disabled, true, "任务运行中必须锁定权限选择器");

            h.emitSse({
              task_id: "task_perm_lock",
              type: "task.completed",
              data: { status: "completed", content: "done" },
              timestamp: "2026-01-01T00:00:03Z",
            });
            h.assert.strictEqual(trigger.disabled, false, "任务完成后必须解锁权限选择器");
            """,
            initial_state={
                "permission_mode": "auto",
                "default_permission_mode": "auto",
                "task": {
                    "task_id": "task_perm_lock",
                    "status": "running",
                    "prompt": "执行中任务",
                    "created_at": "2026-01-01T00:00:00Z",
                    "started_at": "2026-01-01T00:00:00Z",
                },
                "session": {
                    "id": "sess_perm_lock",
                    "title": "锁定测试",
                    "has_content": True,
                    "workspace": "C:/demo/workspace",
                    "permission_mode": "auto",
                    "transcript": [],
                },
            },
        )

    @unittest.skipUnless(NODE_BIN, "未检测到 node，跳过前端设置默认权限测试")
    def test_js_settings_default_permission_requires_confirm_for_bypass_and_syncs(self) -> None:
        run_app_js_scenario(
            """
            const openSettingsBtn = h.doc.getElementById("openToolsBtn");
            const autoBtn = h.doc.getElementById("defaultPermAutoBtn");
            const bypassBtn = h.doc.getElementById("defaultPermBypassBtn");
            const modal = h.doc.getElementById("permissionConfirmModal");
            const cancelBtn = h.doc.getElementById("permissionConfirmCancelBtn");
            const approveBtn = h.doc.getElementById("permissionConfirmApproveBtn");

            const isBtnActive = (btn) => (
              btn.classList.contains("active")
              || btn.getAttribute("aria-pressed") === "true"
              || btn.getAttribute("aria-checked") === "true"
            );

            const putCalls = [];
            h.setRoute("PUT /api/permissions/default", (_url, options) => {
              const body = JSON.parse((options && options.body) || "{}");
              putCalls.push(body);
              return { default_permission_mode: body.default_permission_mode };
            });

            h.clickElement(openSettingsBtn);
            h.assert.strictEqual(isBtnActive(autoBtn), true);
            h.assert.strictEqual(isBtnActive(bypassBtn), false);

            // 设置默认 Bypass 必须先弹二次确认框
            h.clickElement(bypassBtn);
            h.assert.strictEqual(modal.hidden, false);
            h.assert.strictEqual(putCalls.length, 0);

            h.clickElement(cancelBtn);
            h.assert.strictEqual(modal.hidden, true);
            h.assert.strictEqual(putCalls.length, 0);
            h.assert.strictEqual(isBtnActive(autoBtn), true);
            h.assert.strictEqual(isBtnActive(bypassBtn), false);

            // 确认后发送 PUT /api/permissions/default
            h.clickElement(bypassBtn);
            h.assert.strictEqual(modal.hidden, false);
            h.clickElement(approveBtn);
            await h.flushMicrotasks();

            h.assert.strictEqual(modal.hidden, true);
            h.assert.strictEqual(putCalls.length, 1);
            h.assert.deepStrictEqual(putCalls[0], { default_permission_mode: "bypass", confirmed: true });
            h.assert.strictEqual(isBtnActive(bypassBtn), true);
            h.assert.strictEqual(isBtnActive(autoBtn), false);

            // 切回默认 Auto 无需二次确认
            h.clickElement(autoBtn);
            h.assert.strictEqual(modal.hidden, true);
            await h.flushMicrotasks();
            h.assert.strictEqual(putCalls.length, 2);
            h.assert.strictEqual(putCalls[1].default_permission_mode, "auto");
            h.assert.strictEqual(isBtnActive(autoBtn), true);
            h.assert.strictEqual(isBtnActive(bypassBtn), false);
            """,
            initial_state={
                "permission_mode": "auto",
                "default_permission_mode": "auto",
                "session": {
                    "id": "sess_settings_perm",
                    "title": "默认偏好测试",
                    "has_content": True,
                    "workspace": "C:/demo/workspace",
                    "permission_mode": "auto",
                    "transcript": [],
                },
            },
        )

    @unittest.skipUnless(NODE_BIN, "未检测到 node，跳过前端会话切换权限同步测试")
    def test_js_session_switch_and_new_session_sync_permission_ui(self) -> None:
        run_app_js_scenario(
            """
            const picker = h.doc.getElementById("permissionPicker");
            const trigger = h.doc.getElementById("permissionPickerTrigger");
            const label = h.doc.getElementById("permissionModeLabel");
            const detail = h.doc.getElementById("permissionModeDetail");
            const securityNote = h.doc.getElementById("securityNote");
            const hasBypassClass = () => (
              picker.classList.contains("is-bypass") || trigger.classList.contains("is-bypass")
            );

            h.assert.strictEqual(label.textContent.trim(), "Auto");
            h.assert.strictEqual(detail.textContent.trim(), "Auto");
            h.assert.strictEqual(hasBypassClass(), false);
            const autoNote = securityNote.textContent;

            h.setRoute("POST /api/sessions/sess_bypass_hist/select", () => h.makeBaseState({
              permission_mode: "bypass",
              default_permission_mode: "auto",
              session: {
                id: "sess_bypass_hist",
                title: "历史 Bypass 会话",
                has_content: true,
                workspace: "C:/demo/workspace",
                permission_mode: "bypass",
                transcript: [
                  { kind: "user", content: "bypass", timestamp: "2026-01-01T00:00:00Z" },
                ],
              },
            }));

            const bypassRow = h.doc.querySelector('.session-item[data-session-id="sess_bypass_hist"]');
            h.assert.ok(bypassRow);
            h.clickElement(bypassRow);
            await h.flushMicrotasks();

            h.assert.ok(/bypass/i.test(label.textContent));
            h.assert.strictEqual(detail.textContent.trim(), "Bypass Permission");
            h.assert.strictEqual(hasBypassClass(), true);
            h.assert.notStrictEqual(securityNote.textContent, autoNote);

            // 新开会话继承服务端返回的 default_permission_mode
            h.setRoute("POST /api/session/new", () => ({
              ok: true,
              ...h.makeBaseState({
                permission_mode: "bypass",
                default_permission_mode: "bypass",
                session: {
                  id: "sess_new_bypass_draft",
                  title: "新会话",
                  has_content: false,
                  workspace: "C:/demo/workspace",
                  permission_mode: "bypass",
                  transcript: [],
                },
              }),
            }));

            h.clickElement(h.doc.getElementById("newTask"));
            await h.flushMicrotasks();
            h.assert.ok(/bypass/i.test(label.textContent));
            h.assert.strictEqual(detail.textContent.trim(), "Bypass Permission");
            h.assert.strictEqual(hasBypassClass(), true);
            """,
            initial_state={
                "permission_mode": "auto",
                "default_permission_mode": "auto",
                "workspace_groups": [
                    {
                        "workspace_key": "c:\\demo\\workspace",
                        "workspace": "C:/demo/workspace",
                        "label": "workspace",
                        "sessions": [
                            {"id": "sess_auto_hist", "title": "历史 Auto 会话", "workspace": "C:/demo/workspace"},
                            {"id": "sess_bypass_hist", "title": "历史 Bypass 会话", "workspace": "C:/demo/workspace"},
                        ],
                    }
                ],
                "session": {
                    "id": "sess_auto_hist",
                    "title": "历史 Auto 会话",
                    "has_content": True,
                    "workspace": "C:/demo/workspace",
                    "permission_mode": "auto",
                    "transcript": [
                        {"kind": "user", "content": "auto", "timestamp": "2026-01-01T00:00:00Z"},
                    ],
                },
            },
        )


if __name__ == "__main__":
    unittest.main()

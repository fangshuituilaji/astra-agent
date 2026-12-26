"""Skills 技能加载（v0.8.0）防退化测试：扫描隔离、渐进式披露、安全边界、子 Agent 隔离、API 与前端交互。"""

from __future__ import annotations

import asyncio
import copy
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from app.agent import AgentRunner
from app.config import Settings
from app.main import create_app
from app.model import ModelReply
from app.schemas import TaskState, ToolCallRequest
from app.sessions import SessionStore
from app.subagents import SubAgentManager
from app.tasks import TaskManager
from app.thinking import ThinkingConfig
from app.tools.base import ToolContext
from app.tools.registry import build_default_registry, build_subagent_registry


WORKTREE_ROOT = Path(__file__).resolve().parents[1]
INDEX_HTML = WORKTREE_ROOT / "static" / "index.html"
STYLES_CSS = WORKTREE_ROOT / "static" / "styles.css"
MARKDOWN_JS = WORKTREE_ROOT / "static" / "markdown.js"
APP_JS = WORKTREE_ROOT / "static" / "app.js"
NODE_BIN = shutil.which("node")
MAX_SKILL_RESOURCE_BYTES = 256 * 1024
TERMINAL_TASK_STATES = {"completed", "failed", "stopped"}

HTML_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)


def _write_skill(
    root_dir: Path,
    dir_name: str,
    *,
    name: str | None = None,
    description: str | None = "默认技能描述",
    body: str = "# Skill Instructions\n请按说明执行任务。",
    extra_frontmatter: str = "",
    resources: dict[str, str | bytes] | None = None,
    raw_skill_md: str | None = None,
) -> Path:
    """在指定目录内创建测试技能文件夹，绝不触碰用户真实 ~/.agents/skills。"""
    skill_dir = root_dir / dir_name
    skill_dir.mkdir(parents=True, exist_ok=True)
    if raw_skill_md is not None:
        (skill_dir / "SKILL.md").write_text(raw_skill_md, encoding="utf-8")
    else:
        fm_lines: list[str] = ["---"]
        if name is not None:
            fm_lines.append(f"name: {name}")
        if description is not None:
            fm_lines.append(f"description: {description}")
        if extra_frontmatter.strip():
            fm_lines.append(extra_frontmatter.strip())
        fm_lines.append("---")
        content = "\n".join(fm_lines) + "\n\n" + body.lstrip("\n")
        (skill_dir / "SKILL.md").write_text(content, encoding="utf-8")

    for rel_path, file_content in (resources or {}).items():
        target = skill_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(file_content, bytes):
            target.write_bytes(file_content)
        else:
            target.write_text(file_content, encoding="utf-8")
    return skill_dir


def _create_dir_link(link_path: Path, target_dir: Path, test_case: unittest.TestCase) -> None:
    """创建目录符号链接或 Windows 目录联接（失败时跳过测试）。"""
    link_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(target_dir, link_path, target_is_directory=True)
        return
    except (OSError, NotImplementedError) as sym_exc:
        if os.name != "nt":
            test_case.skipTest(f"当前系统无法创建目录符号链接：{sym_exc}")
    result = subprocess.run(
        ["cmd.exe", "/c", "mklink", "/J", str(link_path), str(target_dir)],
        capture_output=True,
    )
    if result.returncode != 0:
        output = (result.stderr or result.stdout).decode("utf-8", errors="replace")
        test_case.skipTest(f"当前 Windows 环境无法创建目录联接：{output}")


class ScriptedSkillModel:
    """记录每次请求 messages/tools 的脚本模型，支持流式与非流式调用。"""

    def __init__(self, replies: list[ModelReply] | None = None) -> None:
        self.replies = list(replies or [])
        self.calls: list[dict] = []

    async def stream(
        self,
        messages,
        tools,
        on_reasoning_delta=None,
        on_content_delta=None,
        *,
        cache_key=None,
    ) -> ModelReply:
        self.calls.append(
            {
                "messages": copy.deepcopy(messages),
                "tools": copy.deepcopy(tools),
                "cache_key": cache_key,
            }
        )
        if not self.replies:
            return ModelReply(content="默认回复。")
        reply = self.replies.pop(0)
        if reply.reasoning_content and on_reasoning_delta is not None:
            await on_reasoning_delta(reply.reasoning_content)
        if reply.content and on_content_delta is not None:
            await on_content_delta(reply.content)
        return reply

    async def summarize(self, text: str, max_chars: int) -> str:
        return "思考摘要。"


class _IsolatedSkillsMixin:
    """为所有 Skills 测试提供临时 home/global_skills/workspace 隔离环境。"""

    def setup_isolated_env(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.myagent_home = self.root / "myagent_home"
        self.myagent_home.mkdir(parents=True, exist_ok=True)
        self.global_skills_dir = self.root / "global_skills"
        self.global_skills_dir.mkdir(parents=True, exist_ok=True)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir(parents=True, exist_ok=True)
        (self.workspace / "demo.txt").write_text("demo workspace file", encoding="utf-8")

        self.config_file = self.myagent_home / "config.json"
        self.sessions_dir = self.myagent_home / "sessions"
        self.attachments_dir = self.myagent_home / "attachments"
        self.jobs_dir = self.myagent_home / "jobs"

        self.settings = Settings(
            api_key="test-secret-key",
            base_url="http://127.0.0.1:9/v1",
            model="deepseek-chat",
            magpie_enabled=False,
        )
        env_patch = mock.patch.dict(
            os.environ,
            {
                "ASTRA_HOME": str(self.myagent_home),
                "MYAGENT_SKILLS_DIR": str(self.global_skills_dir),
            },
            clear=False,
        )
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def make_app(
        self,
        *,
        model=None,
        skill_manager=None,
        global_skills_dir: Path | str | None = None,
        default_workspace: Path | str | None = None,
    ):
        return create_app(
            settings=self.settings,
            model=model,
            default_workspace=default_workspace if default_workspace is not None else self.workspace,
            sessions_dir=self.sessions_dir,
            config_file=self.config_file,
            attachments_dir=self.attachments_dir,
            jobs_dir=self.jobs_dir,
            global_skills_dir=(
                global_skills_dir if global_skills_dir is not None else self.global_skills_dir
            ),
            skill_manager=skill_manager,
        )

    def wait_for_terminal(
        self,
        client: TestClient,
        task_id: str,
        timeout: float = 6.0,
        session_id: str | None = None,
    ) -> dict:
        params = {"session_id": session_id} if session_id else None
        deadline = time.time() + timeout
        while time.time() < deadline:
            state = client.get("/api/state", params=params).json()
            task = state.get("task")
            if task and task["task_id"] == task_id and task["status"] in TERMINAL_TASK_STATES:
                return state
            time.sleep(0.02)
        self.fail("任务未在预期时间内进入终态")


class SkillConfigAndDiscoveryTests(unittest.TestCase, _IsolatedSkillsMixin):
    def setUp(self) -> None:
        self.setup_isolated_env()

    def test_user_global_skills_dir_default_and_env_override(self) -> None:
        from app.config import user_global_skills_dir

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MYAGENT_SKILLS_DIR", None)
            self.assertEqual(
                user_global_skills_dir(),
                (Path.home() / ".agents" / "skills").resolve(),
            )

        custom_dir = self.root / "env_skills_override"
        with mock.patch.dict(
            os.environ,
            {"MYAGENT_SKILLS_DIR": str(custom_dir)},
            clear=False,
        ):
            self.assertEqual(user_global_skills_dir(), custom_dir.resolve())

    def test_scans_only_global_and_project_skills_ignores_dot_agents_and_plain_code(self) -> None:
        _write_skill(
            self.global_skills_dir,
            "global-alpha",
            name="global-alpha",
            description="全局测试技能",
            resources={"references/note.md": "global ref"},
        )
        _write_skill(
            self.workspace / "skills",
            "project-beta",
            name="project-beta",
            description="项目测试技能",
            resources={"scripts/tool.py": "print('ok')"},
        )
        # 明确反例 1：绝不扫描 <workspace>/.agents/skills/
        _write_skill(
            self.workspace / ".agents" / "skills",
            "forbidden-dot-agents",
            name="forbidden-dot-agents",
            description="不应被扫描的 .agents 项目技能",
        )
        # 明确反例 2：<workspace>/skills/ 下无 SKILL.md 的普通代码目录必须安静忽略
        plain_dir = self.workspace / "skills" / "plain-code"
        plain_dir.mkdir(parents=True)
        (plain_dir / "helper.py").write_text("def helper(): return 1\n", encoding="utf-8")
        # 明确反例 3：直接文件或更深层嵌套（非直接子目录含 SKILL.md）不误认
        (self.workspace / "skills" / "README.md").write_text("# skills folder", encoding="utf-8")
        _write_skill(
            self.workspace / "skills" / "nested",
            "deep-skill",
            name="deep-skill",
            description="深层嵌套技能",
        )

        with TestClient(self.make_app()) as client:
            resp = client.get("/api/skills", params={"workspace": str(self.workspace)})
            self.assertEqual(resp.status_code, 200)
            payload = resp.json()
            self.assertIn("skills", payload)
            self.assertIn("global_dir", payload)
            self.assertIn("project_dir", payload)
            self.assertEqual(Path(payload["global_dir"]).resolve(), self.global_skills_dir.resolve())
            self.assertEqual(
                Path(payload["project_dir"]).resolve(),
                (self.workspace / "skills").resolve(),
            )

            by_name = {item["name"]: item for item in payload["skills"]}
            self.assertEqual(set(by_name.keys()), {"global-alpha", "project-beta"})
            self.assertEqual(by_name["global-alpha"]["scope"], "global")
            self.assertEqual(by_name["project-beta"]["scope"], "project")
            self.assertTrue(by_name["global-alpha"]["enabled"])
            self.assertTrue(by_name["project-beta"]["enabled"])
            self.assertFalse(by_name["global-alpha"].get("error"))
            self.assertFalse(by_name["project-beta"].get("error"))

    def test_large_skill_resource_tree_is_capped_without_per_file_realpath(self) -> None:
        """防退化：超大技能目录（如含上万图标的技能）不得逐文件 realpath，资源清单须有上限。"""
        from app.skills import MAX_SKILL_RESOURCES, SkillManager

        total_files = MAX_SKILL_RESOURCES * 6
        skill_dir = _write_skill(
            self.global_skills_dir,
            "huge-skill",
            name="huge-skill",
            description="超大资源目录技能",
            resources={
                "references/guide.md": "GUIDE",
                "references/.env": "NESTED_DOTENV_SECRET",
                ".env": "ROOT_DOTENV_SECRET",
            },
        )
        icons_dir = skill_dir / "templates" / "icons"
        icons_dir.mkdir(parents=True)
        for index in range(total_files):
            (icons_dir / f"icon-{index:05d}.svg").write_text("<svg/>", encoding="utf-8")

        mgr = SkillManager(config_file=self.config_file, global_skills_dir=self.global_skills_dir)
        with mock.patch("app.skills.os.path.realpath", wraps=os.path.realpath) as realpath_spy:
            skills = mgr.scan(self.workspace)
        skill = next(item for item in skills if item.name == "huge-skill")
        self.assertEqual(len(skill.resources), MAX_SKILL_RESOURCES)
        self.assertEqual(
            skill.resources,
            tuple(sorted(skill.resources, key=lambda item: (item.lower(), item))),
        )
        self.assertIn("references/guide.md", skill.resources)
        self.assertNotIn(".env", skill.resources)
        self.assertNotIn("references/.env", skill.resources)
        self.assertNotIn("SKILL.md", skill.resources)
        # 旧实现会对每个资源文件调用一次 realpath（Windows 上每个约 3ms，上万文件即数十秒）
        self.assertLess(realpath_spy.call_count, 20)

        with TestClient(self.make_app(skill_manager=mgr)) as client:
            state_resp = client.get("/api/state")
            self.assertEqual(state_resp.status_code, 200)
            state_skill = next(
                item for item in state_resp.json()["skills"] if item["name"] == "huge-skill"
            )
            self.assertEqual(len(state_skill["resources"]), MAX_SKILL_RESOURCES)

    def test_project_skill_overrides_global_same_name(self) -> None:
        from app.skills import SkillManager

        _write_skill(
            self.global_skills_dir,
            "grill-me",
            name="grill-me",
            description="GLOBAL_GRILL_DESC",
            body="GLOBAL_GRILL_BODY_DO_NOT_USE",
            resources={"references/global_only.md": "global only"},
        )
        _write_skill(
            self.workspace / "skills",
            "grill-me",
            name="grill-me",
            description="PROJECT_GRILL_DESC",
            body="PROJECT_GRILL_BODY_ACTIVE",
            resources={"references/project_only.md": "project only"},
        )

        mgr = SkillManager(config_file=self.config_file, global_skills_dir=self.global_skills_dir)
        with TestClient(self.make_app(skill_manager=mgr)) as client:
            resp = client.get("/api/skills", params={"workspace": str(self.workspace)})
            self.assertEqual(resp.status_code, 200)
            matches = [item for item in resp.json()["skills"] if item["name"] == "grill-me"]
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0]["scope"], "project")
            self.assertEqual(matches[0]["description"], "PROJECT_GRILL_DESC")

        registry = build_default_registry()
        ctx = ToolContext(workspace=str(self.workspace), skill_manager=mgr)
        loaded = asyncio.run(registry.execute("load_skill", {"name": "grill-me"}, ctx))
        self.assertTrue(loaded.ok)
        self.assertIn("PROJECT_GRILL_BODY_ACTIVE", loaded.data["content"])
        self.assertNotIn("GLOBAL_GRILL_BODY_DO_NOT_USE", loaded.data["content"])
        self.assertIn("references/project_only.md", loaded.data["resources"])
        self.assertNotIn("references/global_only.md", loaded.data["resources"])

    def test_symlink_or_junction_skill_directory_is_discovered_and_readable(self) -> None:
        from app.skills import SkillManager

        external_root = self.root / "external_skill_sources"
        proj_target = _write_skill(
            external_root,
            "proj-src",
            name="linked-project-skill",
            description="软链项目技能",
            body="LINKED_PROJECT_BODY",
            resources={"references/guide.md": "LINKED_PROJECT_REF"},
        )
        global_target = _write_skill(
            external_root,
            "global-src",
            name="linked-global-skill",
            description="软链全局技能",
            body="LINKED_GLOBAL_BODY",
            resources={"scripts/check.py": "print('LINKED_GLOBAL_SCRIPT')"},
        )

        _create_dir_link(self.workspace / "skills" / "linked-project-skill", proj_target, self)
        _create_dir_link(self.global_skills_dir / "linked-global-skill", global_target, self)

        mgr = SkillManager(config_file=self.config_file, global_skills_dir=self.global_skills_dir)
        with TestClient(self.make_app(skill_manager=mgr)) as client:
            resp = client.get("/api/skills", params={"workspace": str(self.workspace)})
            self.assertEqual(resp.status_code, 200)
            names = {item["name"] for item in resp.json()["skills"]}
            self.assertIn("linked-project-skill", names)
            self.assertIn("linked-global-skill", names)

        registry = build_default_registry()
        ctx = ToolContext(workspace=str(self.workspace), skill_manager=mgr)

        load_p = asyncio.run(registry.execute("load_skill", {"name": "linked-project-skill"}, ctx))
        self.assertTrue(load_p.ok)
        self.assertIn("LINKED_PROJECT_BODY", load_p.data["content"])

        res_p = asyncio.run(
            registry.execute(
                "read_skill_resource",
                {"name": "linked-project-skill", "path": "references/guide.md"},
                ctx,
            )
        )
        self.assertTrue(res_p.ok)
        self.assertIn("LINKED_PROJECT_REF", res_p.data["content"])

        load_g = asyncio.run(registry.execute("load_skill", {"name": "linked-global-skill"}, ctx))
        self.assertTrue(load_g.ok)
        self.assertIn("LINKED_GLOBAL_BODY", load_g.data["content"])

        res_g = asyncio.run(
            registry.execute(
                "read_skill_resource",
                {"name": "linked-global-skill", "path": "scripts/check.py"},
                ctx,
            )
        )
        self.assertTrue(res_g.ok)
        self.assertIn("LINKED_GLOBAL_SCRIPT", res_g.data["content"])

    def test_frontmatter_optional_fields_name_fallback_and_broken_skills_isolated(self) -> None:
        from app.skills import SkillManager

        # 省略 name 时回退目录名，支持可选标准字段
        _write_skill(
            self.global_skills_dir,
            "dir-fallback-skill",
            name=None,
            description='"Step 1: parse; Step 2: run"',
            extra_frontmatter=(
                "license: MIT\n"
                "compatibility: python>=3.11\n"
                "allowed-tools: read_file run_command\n"
                "metadata:\n"
                "  author: test-suite"
            ),
            body="FALLBACK_BODY_TEXT",
        )
        # 缺失 description 的损坏技能
        _write_skill(
            self.global_skills_dir,
            "missing-desc-skill",
            name="missing-desc-skill",
            description=None,
            body="BROKEN_MISSING_DESC_BODY",
        )
        # YAML frontmatter 语法损坏的技能
        _write_skill(
            self.workspace / "skills",
            "corrupted-yaml-skill",
            raw_skill_md="---\nname: [unclosed\ndescription: broken\n---\n\nCORRUPTED_BODY",
        )
        # 缺少闭合 --- 的技能
        _write_skill(
            self.workspace / "skills",
            "unclosed-fm-skill",
            raw_skill_md="---\nname: unclosed-fm-skill\ndescription: no closing fence\n",
        )

        mgr = SkillManager(config_file=self.config_file, global_skills_dir=self.global_skills_dir)
        with TestClient(self.make_app(skill_manager=mgr)) as client:
            resp = client.get("/api/skills", params={"workspace": str(self.workspace)})
            self.assertEqual(resp.status_code, 200)
            by_name = {item["name"]: item for item in resp.json()["skills"]}

            self.assertIn("dir-fallback-skill", by_name)
            self.assertFalse(by_name["dir-fallback-skill"].get("error"))
            self.assertIn("Step 1: parse", by_name["dir-fallback-skill"]["description"])

            for broken_name in ("missing-desc-skill", "corrupted-yaml-skill", "unclosed-fm-skill"):
                self.assertIn(broken_name, by_name)
                self.assertTrue(
                    bool(by_name[broken_name].get("error")),
                    f"损坏技能 {broken_name} 必须记录非空 error 字段",
                )

        # 损坏技能不能通过 load_skill 读取
        registry = build_default_registry()
        ctx = ToolContext(workspace=str(self.workspace), skill_manager=mgr)
        for broken_name in ("missing-desc-skill", "corrupted-yaml-skill", "unclosed-fm-skill"):
            res = asyncio.run(registry.execute("load_skill", {"name": broken_name}, ctx))
            self.assertFalse(res.ok, f"损坏技能 {broken_name} 不得被 load_skill 加载")

        # 合法技能仍可正常加载
        ok_res = asyncio.run(registry.execute("load_skill", {"name": "dir-fallback-skill"}, ctx))
        self.assertTrue(ok_res.ok)
        self.assertIn("FALLBACK_BODY_TEXT", ok_res.data["content"])


class ProgressiveDisclosureAndPromptCacheTests(unittest.TestCase, _IsolatedSkillsMixin):
    def setUp(self) -> None:
        self.setup_isolated_env()

    def test_first_turn_system_prompt_only_injects_name_description_scope_sorted(self) -> None:
        from app.skills import SkillManager

        _write_skill(
            self.global_skills_dir,
            "zebra-skill",
            name="zebra-skill",
            description="ZEBRA_DESC_TOKEN",
            body="ZEBRA_BODY_SECRET_NEVER_IN_PROMPT",
            resources={
                "references/ref.md": "ZEBRA_REF_SECRET_NEVER_IN_PROMPT",
                "scripts/run.py": "ZEBRA_SCRIPT_SECRET_NEVER_IN_PROMPT",
                "assets/tmpl.txt": "ZEBRA_ASSET_SECRET_NEVER_IN_PROMPT",
            },
        )
        _write_skill(
            self.global_skills_dir,
            "alpha-skill",
            name="alpha-skill",
            description="ALPHA_DESC_TOKEN",
            body="ALPHA_BODY_SECRET_NEVER_IN_PROMPT",
        )
        _write_skill(
            self.global_skills_dir,
            "disabled-skill",
            name="disabled-skill",
            description="DISABLED_DESC_NEVER_IN_PROMPT",
            body="DISABLED_BODY_NEVER_IN_PROMPT",
        )
        _write_skill(
            self.global_skills_dir,
            "broken-skill",
            name="broken-skill",
            description=None,
            body="BROKEN_BODY_NEVER_IN_PROMPT",
        )
        _write_skill(
            self.workspace / "skills",
            "middle-skill",
            name="middle-skill",
            description="MIDDLE_DESC_TOKEN",
            body="MIDDLE_BODY_SECRET_NEVER_IN_PROMPT",
        )

        mgr = SkillManager(config_file=self.config_file, global_skills_dir=self.global_skills_dir)
        model = ScriptedSkillModel([ModelReply(content="首轮完成。")])
        with TestClient(self.make_app(model=model, skill_manager=mgr)) as client:
            patch_resp = client.patch("/api/skills/disabled-skill", json={"enabled": False})
            self.assertEqual(patch_resp.status_code, 200)

            task_resp = client.post(
                "/api/tasks",
                json={"prompt": "你好", "workspace": str(self.workspace)},
            )
            self.assertEqual(task_resp.status_code, 202)
            state = self.wait_for_terminal(client, task_resp.json()["task_id"])
            self.assertEqual(state["task"]["status"], "completed")

        system_prompt = model.calls[0]["messages"][0]["content"]
        self.assertEqual(model.calls[0]["messages"][0]["role"], "system")

        # 已启用技能的 name、description 与作用域必须出现在 system_prompt
        for token in (
            "alpha-skill",
            "ALPHA_DESC_TOKEN",
            "middle-skill",
            "MIDDLE_DESC_TOKEN",
            "zebra-skill",
            "ZEBRA_DESC_TOKEN",
        ):
            self.assertIn(token, system_prompt)
        self.assertTrue("全局" in system_prompt or "global" in system_prompt.lower())
        self.assertTrue("项目" in system_prompt or "project" in system_prompt.lower())

        # 按 name 升序排列
        self.assertLess(system_prompt.index("alpha-skill"), system_prompt.index("middle-skill"))
        self.assertLess(system_prompt.index("middle-skill"), system_prompt.index("zebra-skill"))

        # 渐进式披露核心红线：正文、附带资源、已禁用技能与损坏技能绝不进入 system_prompt
        for forbidden in (
            "ZEBRA_BODY_SECRET_NEVER_IN_PROMPT",
            "ZEBRA_REF_SECRET_NEVER_IN_PROMPT",
            "ZEBRA_SCRIPT_SECRET_NEVER_IN_PROMPT",
            "ZEBRA_ASSET_SECRET_NEVER_IN_PROMPT",
            "ALPHA_BODY_SECRET_NEVER_IN_PROMPT",
            "MIDDLE_BODY_SECRET_NEVER_IN_PROMPT",
            "disabled-skill",
            "DISABLED_DESC_NEVER_IN_PROMPT",
            "DISABLED_BODY_NEVER_IN_PROMPT",
            "broken-skill",
            "BROKEN_BODY_NEVER_IN_PROMPT",
        ):
            self.assertNotIn(forbidden, system_prompt)

    def test_frozen_session_system_prompt_preserved_after_toggle_refresh_and_reload(self) -> None:
        _write_skill(
            self.global_skills_dir,
            "alpha-skill",
            name="alpha-skill",
            description="ALPHA_INITIAL_DESC",
            body="ALPHA_BODY",
        )
        ws2 = self.root / "workspace_two"
        ws2.mkdir(parents=True, exist_ok=True)
        _write_skill(
            ws2 / "skills",
            "ws2-only-skill",
            name="ws2-only-skill",
            description="WS2_ONLY_DESC",
        )

        model1 = ScriptedSkillModel([ModelReply(content="第一轮完成。")])
        with TestClient(self.make_app(model=model1)) as client1:
            r1 = client1.post(
                "/api/tasks",
                json={"prompt": "第一轮任务", "workspace": str(self.workspace)},
            )
            self.assertEqual(r1.status_code, 202)
            state1 = self.wait_for_terminal(client1, r1.json()["task_id"])
            session_id = state1["session"]["id"]
            prompt_turn1 = model1.calls[0]["messages"][0]["content"]
            self.assertIn("alpha-skill", prompt_turn1)

            # 关闭 alpha-skill、新增项目技能 gamma-skill 并刷新
            self.assertEqual(
                client1.patch("/api/skills/alpha-skill", json={"enabled": False}).status_code,
                200,
            )
            _write_skill(
                self.workspace / "skills",
                "gamma-skill",
                name="gamma-skill",
                description="GAMMA_ADDED_DESC",
            )
            self.assertEqual(
                client1.post("/api/skills/refresh", params={"workspace": str(self.workspace)}).status_code,
                200,
            )

        # 模拟重启并从持久化 sessions_dir + config.json 恢复原会话续聊（同目录）
        model2 = ScriptedSkillModel(
            [
                ModelReply(content="第二轮续聊完成。"),
                ModelReply(content="新会话完成。"),
                ModelReply(content="切目录完成。"),
            ]
        )
        with TestClient(self.make_app(model=model2)) as client2:
            r2 = client2.post(
                "/api/tasks",
                json={
                    "prompt": "第二轮续聊",
                    "workspace": str(self.workspace),
                    "session_id": session_id,
                },
            )
            self.assertEqual(r2.status_code, 202)
            self.wait_for_terminal(client2, r2.json()["task_id"], session_id=session_id)
            prompt_turn2 = model2.calls[0]["messages"][0]["content"]

            # Prompt 缓存粘性：已有会话在同工作目录下严格复用首轮冻结的 system_prompt
            self.assertEqual(prompt_turn1, prompt_turn2)
            self.assertNotIn("gamma-skill", prompt_turn2)

            # 新会话应当反映最新启停与新增技能
            r3 = client2.post(
                "/api/tasks",
                json={
                    "prompt": "开启新会话",
                    "workspace": str(self.workspace),
                    "new_session": True,
                },
            )
            self.assertEqual(r3.status_code, 202)
            self.wait_for_terminal(client2, r3.json()["task_id"], session_id=r3.json()["session"]["id"])
            prompt_new_session = model2.calls[1]["messages"][0]["content"]
            self.assertNotIn("alpha-skill", prompt_new_session)
            self.assertIn("gamma-skill", prompt_new_session)
            self.assertIn("GAMMA_ADDED_DESC", prompt_new_session)

            # 原会话切换至新工作目录 ws2 时应更新 system_prompt
            r4 = client2.post(
                "/api/tasks",
                json={
                    "prompt": "切到 ws2",
                    "workspace": str(ws2),
                    "session_id": session_id,
                },
            )
            self.assertEqual(r4.status_code, 202)
            self.wait_for_terminal(client2, r4.json()["task_id"], session_id=session_id)
            prompt_ws2 = model2.calls[2]["messages"][0]["content"]
            self.assertIn("ws2-only-skill", prompt_ws2)
            self.assertIn("WS2_ONLY_DESC", prompt_ws2)


class SkillToolsAndSecurityTests(unittest.TestCase, _IsolatedSkillsMixin):
    def setUp(self) -> None:
        self.setup_isolated_env()

    def test_load_skill_reads_global_skill_outside_workspace_without_preloading_resources(self) -> None:
        from app.skills import SkillManager

        _write_skill(
            self.global_skills_dir,
            "global-docx",
            name="global-docx",
            description="全局文档技能",
            body="# Global Docx\nGLOBAL_SKILL_BODY_INSTRUCTIONS",
            resources={
                "references/ooxml.md": "REF_SECRET_CONTENT_DO_NOT_PRELOAD",
                "scripts/fix.py": "SCRIPT_SECRET_CONTENT_DO_NOT_PRELOAD",
                "assets/template.txt": "ASSET_SECRET_CONTENT_DO_NOT_PRELOAD",
                ".env": "DOTENV_SECRET_DO_NOT_LIST",
            },
        )
        _write_skill(
            self.workspace / "skills",
            "local-helper",
            name="local-helper",
            description="项目助手",
            body="LOCAL_SKILL_BODY_INSTRUCTIONS",
        )

        mgr = SkillManager(config_file=self.config_file, global_skills_dir=self.global_skills_dir)
        registry = build_default_registry()
        ctx = ToolContext(workspace=str(self.workspace), skill_manager=mgr)

        res_global = asyncio.run(registry.execute("load_skill", {"name": "global-docx"}, ctx))
        self.assertTrue(res_global.ok)
        self.assertIn("GLOBAL_SKILL_BODY_INSTRUCTIONS", res_global.data["content"])
        resources = res_global.data["resources"]
        self.assertIsInstance(resources, list)
        self.assertIn("references/ooxml.md", resources)
        self.assertIn("scripts/fix.py", resources)
        self.assertIn("assets/template.txt", resources)
        self.assertNotIn(".env", resources)
        serialized = json.dumps(res_global.data, ensure_ascii=False)
        self.assertNotIn("REF_SECRET_CONTENT_DO_NOT_PRELOAD", serialized)
        self.assertNotIn("SCRIPT_SECRET_CONTENT_DO_NOT_PRELOAD", serialized)
        self.assertNotIn("ASSET_SECRET_CONTENT_DO_NOT_PRELOAD", serialized)
        self.assertNotIn("DOTENV_SECRET_DO_NOT_LIST", serialized)

        res_local = asyncio.run(registry.execute("load_skill", {"name": "local-helper"}, ctx))
        self.assertTrue(res_local.ok)
        self.assertIn("LOCAL_SKILL_BODY_INSTRUCTIONS", res_local.data["content"])

        missing = asyncio.run(registry.execute("load_skill", {"name": "no-such-skill"}, ctx))
        self.assertFalse(missing.ok)
        self.assertTrue(missing.error and missing.error.code)

        # 禁用后 load_skill 必须拒绝并返回 ok=False
        with TestClient(self.make_app(skill_manager=mgr)) as client:
            self.assertEqual(
                client.patch("/api/skills/global-docx", json={"enabled": False}).status_code,
                200,
            )
        disabled_res = asyncio.run(registry.execute("load_skill", {"name": "global-docx"}, ctx))
        self.assertFalse(disabled_res.ok)
        self.assertNotIn(
            "GLOBAL_SKILL_BODY_INSTRUCTIONS",
            json.dumps(disabled_res.model_dump(), ensure_ascii=False),
        )

    def test_read_skill_resource_reads_references_scripts_and_truncates_over_256kb(self) -> None:
        from app.skills import SkillManager

        oversized_bytes = b"A" * (MAX_SKILL_RESOURCE_BYTES + 2048)
        _write_skill(
            self.global_skills_dir,
            "global-reader",
            name="global-reader",
            description="读取资源测试",
            resources={
                "references/guide.md": "# 参考指南\n详细规范内容。",
                "scripts/run.py": "def main():\n    return 'script ok'\n",
                "references/huge.txt": oversized_bytes,
            },
        )

        mgr = SkillManager(config_file=self.config_file, global_skills_dir=self.global_skills_dir)
        registry = build_default_registry()
        ctx = ToolContext(workspace=str(self.workspace), skill_manager=mgr)

        ref_res = asyncio.run(
            registry.execute(
                "read_skill_resource",
                {"name": "global-reader", "path": "references/guide.md"},
                ctx,
            )
        )
        self.assertTrue(ref_res.ok)
        self.assertIn("详细规范内容", ref_res.data["content"])
        self.assertFalse(ref_res.data["truncated"])

        script_res = asyncio.run(
            registry.execute(
                "read_skill_resource",
                {"name": "global-reader", "path": "scripts/run.py"},
                ctx,
            )
        )
        self.assertTrue(script_res.ok)
        self.assertIn("script ok", script_res.data["content"])
        self.assertFalse(script_res.data["truncated"])

        huge_res = asyncio.run(
            registry.execute(
                "read_skill_resource",
                {"name": "global-reader", "path": "references/huge.txt"},
                ctx,
            )
        )
        self.assertTrue(huge_res.ok)
        self.assertTrue(huge_res.data["truncated"])
        self.assertEqual(len(huge_res.data["content"].encode("utf-8")), MAX_SKILL_RESOURCE_BYTES)

    def test_read_skill_resource_blocks_traversal_absolute_symlink_escape_and_dotenv(self) -> None:
        from app.skills import SkillManager

        outside_file = self.root / "outside_secret.txt"
        outside_file.write_text("OUTSIDE_SECRET_TOKEN", encoding="utf-8")
        outside_dir = self.root / "outside_dir"
        outside_dir.mkdir()
        (outside_dir / "secret.txt").write_text("SYMLINK_ESCAPE_SECRET", encoding="utf-8")

        skill_dir = _write_skill(
            self.global_skills_dir,
            "sec-skill",
            name="sec-skill",
            description="安全边界测试",
            resources={
                "references/safe.md": "SAFE_CONTENT",
                ".env": "ROOT_DOTENV_SECRET",
                "references/.env": "NESTED_DOTENV_SECRET",
            },
        )
        _create_dir_link(skill_dir / "references" / "escape_dir", outside_dir, self)

        mgr = SkillManager(config_file=self.config_file, global_skills_dir=self.global_skills_dir)
        registry = build_default_registry()
        ctx = ToolContext(workspace=str(self.workspace), skill_manager=mgr)

        # 1. 相对路径逃逸 ../
        for traversal in ("../outside_secret.txt", "references/../../outside_secret.txt"):
            res = asyncio.run(
                registry.execute(
                    "read_skill_resource",
                    {"name": "sec-skill", "path": traversal},
                    ctx,
                )
            )
            self.assertFalse(res.ok, traversal)
            self.assertIn(res.error.code, ("path_outside_skill", "forbidden_path"))
            self.assertNotIn("OUTSIDE_SECRET_TOKEN", json.dumps(res.model_dump(), ensure_ascii=False))

        # 2. 绝对路径（无论技能外还是技能内均禁止）
        for abs_path in (str(outside_file), str(skill_dir / "references" / "safe.md")):
            res = asyncio.run(
                registry.execute(
                    "read_skill_resource",
                    {"name": "sec-skill", "path": abs_path},
                    ctx,
                )
            )
            self.assertFalse(res.ok, abs_path)
            self.assertIn(res.error.code, ("path_outside_skill", "forbidden_path", "invalid_path"))
            self.assertNotIn("OUTSIDE_SECRET_TOKEN", json.dumps(res.model_dump(), ensure_ascii=False))

        # 3. 逃逸技能根目录的符号链接/联接
        esc_res = asyncio.run(
            registry.execute(
                "read_skill_resource",
                {"name": "sec-skill", "path": "references/escape_dir/secret.txt"},
                ctx,
            )
        )
        self.assertFalse(esc_res.ok)
        self.assertIn(esc_res.error.code, ("path_outside_skill", "forbidden_path"))
        self.assertNotIn("SYMLINK_ESCAPE_SECRET", json.dumps(esc_res.model_dump(), ensure_ascii=False))

        # 4. 禁止读取 .env
        for env_path in (".env", "./.env", "references/.env"):
            env_res = asyncio.run(
                registry.execute(
                    "read_skill_resource",
                    {"name": "sec-skill", "path": env_path},
                    ctx,
                )
            )
            self.assertFalse(env_res.ok, env_path)
            self.assertIn(env_res.error.code, ("forbidden_path", "path_outside_skill"))
            dumped = json.dumps(env_res.model_dump(), ensure_ascii=False)
            self.assertNotIn("ROOT_DOTENV_SECRET", dumped)
            self.assertNotIn("NESTED_DOTENV_SECRET", dumped)

        # 5. 禁用后禁止读取合法资源
        with TestClient(self.make_app(skill_manager=mgr)) as client:
            client.patch("/api/skills/sec-skill", json={"enabled": False})
        dis_res = asyncio.run(
            registry.execute(
                "read_skill_resource",
                {"name": "sec-skill", "path": "references/safe.md"},
                ctx,
            )
        )
        self.assertFalse(dis_res.ok)
        self.assertNotIn("SAFE_CONTENT", json.dumps(dis_res.model_dump(), ensure_ascii=False))

    def test_read_file_still_rejects_global_skills_dir_outside_workspace(self) -> None:
        skill_dir = _write_skill(
            self.global_skills_dir,
            "outside-skill",
            name="outside-skill",
            description="工作区外全局技能",
            body="GLOBAL_BODY_MUST_STAY_BLOCKED_FROM_READ_FILE",
        )
        registry = build_default_registry()
        ctx = ToolContext(workspace=str(self.workspace))

        rel_to_global = os.path.relpath(skill_dir / "SKILL.md", self.workspace)
        for attempt in (rel_to_global, str(skill_dir / "SKILL.md")):
            res = asyncio.run(registry.execute("read_file", {"path": attempt}, ctx))
            self.assertFalse(res.ok, attempt)
            self.assertEqual(res.error.code, "path_outside_workspace")
            self.assertNotIn(
                "GLOBAL_BODY_MUST_STAY_BLOCKED_FROM_READ_FILE",
                json.dumps(res.model_dump(), ensure_ascii=False),
            )


class SubAgentSkillIsolationTests(unittest.IsolatedAsyncioTestCase, _IsolatedSkillsMixin):
    def setUp(self) -> None:
        self.setup_isolated_env()

    def test_build_subagent_registry_excludes_skill_tools(self) -> None:
        from app.tools.skills import LOAD_SKILL_SPEC, READ_SKILL_RESOURCE_SPEC

        self.assertEqual(LOAD_SKILL_SPEC.name, "load_skill")
        self.assertEqual(READ_SKILL_RESOURCE_SPEC.name, "read_skill_resource")

        default_reg = build_default_registry()
        self.assertIn("load_skill", default_reg.names)
        self.assertIn("read_skill_resource", default_reg.names)

        sub_reg = build_subagent_registry()
        self.assertNotIn("load_skill", sub_reg.names)
        self.assertNotIn("read_skill_resource", sub_reg.names)

    async def test_subagent_runtime_receives_no_skill_tools_or_skills_index(self) -> None:
        from app.skills import SkillManager

        _write_skill(
            self.global_skills_dir,
            "secret-main-skill",
            name="secret-main-skill",
            description="MAIN_ONLY_SKILL_DESC",
            body="MAIN_ONLY_SKILL_BODY",
        )
        mgr = SkillManager(config_file=self.config_file, global_skills_dir=self.global_skills_dir)
        sub_model = ScriptedSkillModel([ModelReply(content="子 Agent 完成。")])
        main_model = ScriptedSkillModel(
            [
                ModelReply(
                    tool_calls=[
                        ToolCallRequest(
                            id="call_sub_1",
                            name="run_subagent",
                            arguments=json.dumps({"name": "隔离检查员", "task": "检查可用工具"}),
                        )
                    ]
                ),
                ModelReply(content="主 Agent 完成。"),
            ]
        )

        task_manager = TaskManager(store=SessionStore(self.sessions_dir))
        subagent_manager = SubAgentManager()
        task = task_manager.create_task("派发子 Agent", str(self.workspace))
        runner = AgentRunner(
            task=task,
            session=task_manager.session,
            model=main_model,
            registry=build_default_registry(),
            thinking_config=ThinkingConfig(enabled=False),
            subagent_manager=subagent_manager,
            subagent_model_factory=lambda m, e: (
                sub_model,
                {
                    "model": m or "deepseek-chat",
                    "model_display": m or "deepseek-chat",
                    "model_source": "direct",
                    "reasoning_effort": e,
                },
            ),
            skill_manager=mgr,
        )
        await runner.run()
        self.assertEqual(task.state, TaskState.COMPLETED)

        main_tools = {t["function"]["name"] for t in main_model.calls[0]["tools"]}
        self.assertIn("load_skill", main_tools)
        self.assertIn("read_skill_resource", main_tools)

        sub_tools = {t["function"]["name"] for t in sub_model.calls[0]["tools"]}
        self.assertNotIn("load_skill", sub_tools)
        self.assertNotIn("read_skill_resource", sub_tools)
        sub_system_prompt = sub_model.calls[0]["messages"][0]["content"]
        self.assertNotIn("secret-main-skill", sub_system_prompt)
        self.assertNotIn("MAIN_ONLY_SKILL_DESC", sub_system_prompt)


class SkillsHttpApiAndEndToEndTests(unittest.TestCase, _IsolatedSkillsMixin):
    def setUp(self) -> None:
        self.setup_isolated_env()

    def test_skills_api_list_toggle_persistence_refresh_and_state(self) -> None:
        # 预置既有 config.json 字段，确认开关持久化不会误删其他配置
        self.config_file.write_text(
            json.dumps({"model_selection": {"main_model": "deepseek-chat"}}, ensure_ascii=False),
            encoding="utf-8",
        )
        _write_skill(
            self.global_skills_dir,
            "docx-format-fixer",
            name="docx-format-fixer",
            description="修复 Word 排版",
            resources={"references/ooxml-pitfalls.md": "ooxml tips", "scripts/fix.py": "pass"},
        )
        _write_skill(
            self.workspace / "skills",
            "project-helper",
            name="project-helper",
            description="项目助手",
        )

        with TestClient(self.make_app()) as client:
            state_resp = client.get("/api/state")
            self.assertEqual(state_resp.status_code, 200)
            state_payload = state_resp.json()
            self.assertIn("skills", state_payload)
            self.assertIsInstance(state_payload["skills"], list)
            state_names = {item["name"] for item in state_payload["skills"]}
            self.assertEqual(state_names, {"docx-format-fixer", "project-helper"})

            skills_resp = client.get("/api/skills", params={"workspace": str(self.workspace)})
            self.assertEqual(skills_resp.status_code, 200)
            skills_payload = skills_resp.json()
            self.assertEqual(
                {item["name"] for item in skills_payload["skills"]},
                {"docx-format-fixer", "project-helper"},
            )
            docx_item = next(
                item for item in skills_payload["skills"] if item["name"] == "docx-format-fixer"
            )
            res_count = (
                docx_item["resource_count"]
                if "resource_count" in docx_item
                else len(docx_item.get("resources", []))
            )
            self.assertEqual(res_count, 2)

            # 禁用技能并检查返回值与持久化
            patch_off = client.patch(
                "/api/skills/docx-format-fixer",
                params={"workspace": str(self.workspace)},
                json={"enabled": False},
            )
            self.assertEqual(patch_off.status_code, 200)
            patch_data = patch_off.json()
            self.assertIn("skill", patch_data)
            self.assertIn("skills", patch_data)
            self.assertEqual(patch_data["skill"]["name"], "docx-format-fixer")
            self.assertFalse(patch_data["skill"]["enabled"])

            # 既有配置字段必须完好保留
            saved_cfg = json.loads(self.config_file.read_text(encoding="utf-8"))
            self.assertEqual(saved_cfg.get("model_selection"), {"main_model": "deepseek-chat"})

            # 不存在的技能返回 404
            missing_patch = client.patch(
                "/api/skills/nonexistent-skill",
                json={"enabled": False},
            )
            self.assertEqual(missing_patch.status_code, 404)

        # 重建应用实例，验证开关状态从隔离 config.json 恢复，同时验证 refresh 发现新技能
        _write_skill(
            self.workspace / "skills",
            "late-added-skill",
            name="late-added-skill",
            description="后加入技能",
        )
        with TestClient(self.make_app()) as client2:
            after_restart = client2.get("/api/skills", params={"workspace": str(self.workspace)}).json()
            by_name = {item["name"]: item for item in after_restart["skills"]}
            self.assertFalse(by_name["docx-format-fixer"]["enabled"])
            self.assertTrue(by_name["project-helper"]["enabled"])

            refresh_resp = client2.post(
                "/api/skills/refresh",
                params={"workspace": str(self.workspace)},
            )
            self.assertEqual(refresh_resp.status_code, 200)
            refreshed_names = {item["name"] for item in refresh_resp.json()["skills"]}
            self.assertIn("late-added-skill", refreshed_names)

            patch_on = client2.patch(
                "/api/skills/docx-format-fixer",
                params={"workspace": str(self.workspace)},
                json={"enabled": True},
            )
            self.assertEqual(patch_on.status_code, 200)
            self.assertTrue(patch_on.json()["skill"]["enabled"])

    def test_end_to_end_task_calls_load_skill_then_read_skill_resource(self) -> None:
        _write_skill(
            self.global_skills_dir,
            "docx-format-fixer",
            name="docx-format-fixer",
            description="修复 Word 节与页码排版",
            body="# Docx Format Fixer\nBODY_STEP_READ_PITFALLS\n请查阅 references/ooxml-pitfalls.md。",
            resources={
                "references/ooxml-pitfalls.md": "PITFALL_TOKEN_CHECK_SECTPR_HEADER",
                "scripts/repair.py": "SCRIPT_TOKEN_NOT_READ_UNLESS_ASKED",
            },
        )
        _write_skill(
            self.workspace / ".agents" / "skills",
            "should-ignore",
            name="should-ignore",
            description="SHOULD_NEVER_BE_LOADED",
        )

        model = ScriptedSkillModel(
            [
                ModelReply(
                    content=None,
                    tool_calls=[
                        ToolCallRequest(
                            id="call_load_1",
                            name="load_skill",
                            arguments=json.dumps({"name": "docx-format-fixer"}),
                        )
                    ],
                ),
                ModelReply(
                    content=None,
                    tool_calls=[
                        ToolCallRequest(
                            id="call_res_2",
                            name="read_skill_resource",
                            arguments=json.dumps(
                                {
                                    "name": "docx-format-fixer",
                                    "path": "references/ooxml-pitfalls.md",
                                }
                            ),
                        )
                    ],
                ),
                ModelReply(content="已根据 docx-format-fixer 与 ooxml-pitfalls.md 完成检查。"),
            ]
        )

        with TestClient(self.make_app(model=model)) as client:
            resp = client.post(
                "/api/tasks",
                json={"prompt": "请使用 /docx-format-fixer 检查文档", "workspace": str(self.workspace)},
            )
            self.assertEqual(resp.status_code, 202)
            state = self.wait_for_terminal(client, resp.json()["task_id"])

        self.assertEqual(state["task"]["status"], "completed")
        self.assertEqual(len(model.calls), 3)

        # 第 1 轮：仅含轻量索引，绝无正文与资源内容，也不含 .agents/skills
        sys_prompt = model.calls[0]["messages"][0]["content"]
        self.assertIn("docx-format-fixer", sys_prompt)
        self.assertIn("修复 Word 节与页码排版", sys_prompt)
        self.assertNotIn("BODY_STEP_READ_PITFALLS", sys_prompt)
        self.assertNotIn("PITFALL_TOKEN_CHECK_SECTPR_HEADER", sys_prompt)
        self.assertNotIn("should-ignore", sys_prompt)

        # 第 2 轮：load_skill 返回 SKILL.md 正文与资源清单，未预读资源文件正文
        turn2_tool_msgs = [m for m in model.calls[1]["messages"] if m.get("role") == "tool"]
        self.assertEqual(len(turn2_tool_msgs), 1)
        load_payload = json.loads(turn2_tool_msgs[0]["content"])
        self.assertTrue(load_payload["ok"])
        self.assertIn("BODY_STEP_READ_PITFALLS", load_payload["data"]["content"])
        self.assertIn("references/ooxml-pitfalls.md", load_payload["data"]["resources"])
        self.assertNotIn("PITFALL_TOKEN_CHECK_SECTPR_HEADER", turn2_tool_msgs[0]["content"])

        # 第 3 轮：read_skill_resource 返回目标参考文件内容
        turn3_tool_msgs = [m for m in model.calls[2]["messages"] if m.get("role") == "tool"]
        self.assertEqual(len(turn3_tool_msgs), 2)
        res_payload = json.loads(turn3_tool_msgs[1]["content"])
        self.assertTrue(res_payload["ok"])
        self.assertIn("PITFALL_TOKEN_CHECK_SECTPR_HEADER", res_payload["data"]["content"])

        # Transcript 完整记录工具调用与最终答复
        transcript = state["session"]["transcript"]
        tool_items = [item for item in transcript if item.get("kind") == "tool"]
        self.assertEqual([item["name"] for item in tool_items], ["load_skill", "read_skill_resource"])
        self.assertTrue(all(item["status"] == "success" for item in tool_items))
        self.assertEqual(transcript[-1]["kind"], "assistant")
        self.assertIn("完成检查", transcript[-1]["content"])


# ---------------- 前端静态结构与 Node VM 交互防退化测试 ----------------


class _HtmlNodeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root: dict = {"tag": "#document", "attrs": {}, "children": []}
        self._stack: list[dict] = [self.root]
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        node = {
            "tag": tag_lower,
            "attrs": {k.lower(): ("" if v is None else v) for k, v in attrs},
            "children": [],
        }
        self._stack[-1]["children"].append(node)
        if tag_lower in ("script", "style"):
            self._skip_depth += 1
        if tag_lower not in HTML_VOID_TAGS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        node = {
            "tag": tag_lower,
            "attrs": {k.lower(): ("" if v is None else v) for k, v in attrs},
            "children": [],
        }
        self._stack[-1]["children"].append(node)

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        if tag_lower in ("script", "style") and self._skip_depth > 0:
            self._skip_depth -= 1
        for idx in range(len(self._stack) - 1, 0, -1):
            if self._stack[idx]["tag"] == tag_lower:
                del self._stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0 or not data:
            return
        self._stack[-1]["children"].append({"text": data})


def _parse_html_tree(html_text: str) -> dict:
    builder = _HtmlNodeBuilder()
    builder.feed(html_text)
    builder.close()
    return builder.root


def _walk_elements(node: dict):
    for child in node.get("children", []):
        if "tag" in child:
            yield child
            yield from _walk_elements(child)


def _node_classes(node: dict) -> list[str]:
    return [tok for tok in node.get("attrs", {}).get("class", "").split() if tok]


def _node_text(node: dict) -> str:
    parts: list[str] = []
    for child in node.get("children", []):
        if "text" in child:
            parts.append(child["text"])
        elif "tag" in child:
            parts.append(_node_text(child))
    return "".join(parts)


def _find_by_id(root: dict, element_id: str) -> dict | None:
    for el in _walk_elements(root):
        if el.get("attrs", {}).get("id") == element_id:
            return el
    return None


def _find_first_by_class(root: dict, class_name: str) -> dict | None:
    for el in _walk_elements(root):
        if class_name in _node_classes(el):
            return el
    return None


def _parse_css_blocks(css_text: str) -> list[tuple[str, dict[str, str]]]:
    cleaned = re.sub(r"/\*[\s\S]*?\*/", "", css_text)
    blocks: list[tuple[str, dict[str, str]]] = []
    for match in re.finditer(r"([^{}]+)\{([^{}]+)\}", cleaned):
        selector = " ".join(match.group(1).split())
        decls: dict[str, str] = {}
        for decl in match.group(2).split(";"):
            if ":" not in decl:
                continue
            prop, val = decl.split(":", 1)
            decls[prop.strip().lower()] = val.strip()
        blocks.append((selector, decls))
    return blocks


_SKILLS_NODE_HARNESS_JS = r"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const payload = JSON.parse(fs.readFileSync(0, "utf8"));
const HTML_VOID_TAGS = new Set([
  "area", "base", "br", "col", "embed", "hr", "img",
  "input", "link", "meta", "param", "source", "track", "wbr",
]);

function decodeEntities(str) {
  return String(str)
    .replace(/&lt;/g, "<").replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"').replace(/&#39;/g, "'")
    .replace(/&#x27;/gi, "'").replace(/&amp;/g, "&");
}
function encodeEntities(str) {
  return String(str)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}
function toKebab(camel) { return String(camel).replace(/[A-Z]/g, (m) => "-" + m.toLowerCase()); }

function splitTopLevelCommas(selectorList) {
  const parts = [];
  let cur = "", bracketDepth = 0, quote = null;
  for (let i = 0; i < selectorList.length; i += 1) {
    const ch = selectorList[i];
    if (quote) {
      cur += ch;
      if (ch === "\\" && i + 1 < selectorList.length) cur += selectorList[++i];
      else if (ch === quote) quote = null;
      continue;
    }
    if (ch === '"' || ch === "'") { quote = ch; cur += ch; }
    else if (ch === "[") { bracketDepth += 1; cur += ch; }
    else if (ch === "]") { bracketDepth = Math.max(0, bracketDepth - 1); cur += ch; }
    else if (ch === "," && bracketDepth === 0) { if (cur.trim()) parts.push(cur.trim()); cur = ""; }
    else cur += ch;
  }
  if (cur.trim()) parts.push(cur.trim());
  return parts;
}

function tokenizeComplexSelector(selector) {
  const tokens = [];
  let cur = "", bracketDepth = 0, quote = null;
  for (let i = 0; i < selector.length; i += 1) {
    const ch = selector[i];
    if (quote) {
      cur += ch;
      if (ch === "\\" && i + 1 < selector.length) cur += selector[++i];
      else if (ch === quote) quote = null;
      continue;
    }
    if (ch === '"' || ch === "'") { quote = ch; cur += ch; }
    else if (ch === "[") { bracketDepth += 1; cur += ch; }
    else if (ch === "]") { bracketDepth = Math.max(0, bracketDepth - 1); cur += ch; }
    else if (bracketDepth === 0 && (ch === ">" || /\s/.test(ch))) {
      if (cur) { tokens.push({ type: "compound", value: cur }); cur = ""; }
      if (ch === ">") {
        if (tokens.length && tokens[tokens.length - 1].type === "desc") tokens.pop();
        tokens.push({ type: "child" });
      } else if (tokens.length && tokens[tokens.length - 1].type === "compound") {
        tokens.push({ type: "desc" });
      }
    } else cur += ch;
  }
  if (cur) tokens.push({ type: "compound", value: cur });
  while (tokens.length && tokens[tokens.length - 1].type !== "compound") tokens.pop();
  return tokens;
}

function matchCompound(el, compound) {
  if (!(el instanceof Element)) return false;
  let rest = compound;
  const tagMatch = rest.match(/^[a-zA-Z0-9_-]+/);
  if (tagMatch) {
    if (el.tagName.toLowerCase() !== tagMatch[0].toLowerCase()) return false;
    rest = rest.slice(tagMatch[0].length);
  }
  while (rest.length) {
    if (rest[0] === "#") {
      const m = rest.slice(1).match(/^[a-zA-Z0-9_-]+/);
      if (!m || el.id !== m[0]) return false;
      rest = rest.slice(1 + m[0].length);
    } else if (rest[0] === ".") {
      const m = rest.slice(1).match(/^[a-zA-Z0-9_-]+/);
      if (!m || !el.classList.contains(m[0])) return false;
      rest = rest.slice(1 + m[0].length);
    } else if (rest[0] === "[") {
      const closeIdx = rest.indexOf("]");
      if (closeIdx === -1) return false;
      const expr = rest.slice(1, closeIdx);
      rest = rest.slice(closeIdx + 1);
      const eqIdx = expr.indexOf("=");
      if (eqIdx === -1) {
        if (!el.hasAttribute(expr.trim())) return false;
      } else {
        const attrName = expr.slice(0, eqIdx).trim();
        let expected = expr.slice(eqIdx + 1).trim();
        if ((expected.startsWith('"') && expected.endsWith('"')) || (expected.startsWith("'") && expected.endsWith("'"))) {
          expected = expected.slice(1, -1);
        }
        expected = expected.replace(/\\(.)/g, "$1");
        if (el.getAttribute(attrName) !== expected) return false;
      }
    } else return false;
  }
  return true;
}

function matchSingleSelector(el, selector) {
  const tokens = tokenizeComplexSelector(selector);
  if (!tokens.length) return false;
  let idx = tokens.length - 1;
  if (!matchCompound(el, tokens[idx].value)) return false;
  idx -= 1;
  let cur = el;
  while (idx >= 0) {
    const combinator = tokens[idx].type; idx -= 1;
    const targetCompound = tokens[idx].value; idx -= 1;
    if (combinator === "child") {
      cur = cur.parentNode;
      if (!cur || !matchCompound(cur, targetCompound)) return false;
    } else {
      let ancestor = cur.parentNode, matched = false;
      while (ancestor && ancestor instanceof Element) {
        if (matchCompound(ancestor, targetCompound)) { cur = ancestor; matched = true; break; }
        ancestor = ancestor.parentNode;
      }
      if (!matched) return false;
    }
  }
  return true;
}

function matchesSelector(el, selectorList) {
  return splitTopLevelCommas(selectorList).some((sel) => matchSingleSelector(el, sel));
}

class DomEvent {
  constructor(type, init = {}) {
    this.type = String(type);
    this.bubbles = Boolean(init.bubbles);
    this.cancelable = Boolean(init.cancelable);
    this.defaultPrevented = false;
    this.target = null;
    this.currentTarget = null;
    this.eventPhase = 0;
    this._stopped = false;
    this._immediateStopped = false;
    for (const [k, v] of Object.entries(init)) {
      if (!(k in this)) this[k] = v;
    }
  }
  preventDefault() { if (this.cancelable) this.defaultPrevented = true; }
  stopPropagation() { this._stopped = true; }
  stopImmediatePropagation() { this._stopped = true; this._immediateStopped = true; }
}

class EventTargetBase {
  constructor() { this._listeners = new Map(); }
  addEventListener(type, fn, options) {
    if (typeof fn !== "function") return;
    const capture = typeof options === "boolean" ? options : Boolean(options && options.capture);
    const once = Boolean(options && typeof options === "object" && options.once);
    if (!this._listeners.has(type)) this._listeners.set(type, []);
    const list = this._listeners.get(type);
    if (!list.some((item) => item.fn === fn && item.capture === capture)) {
      list.push({ fn, capture, once });
    }
  }
  removeEventListener(type, fn, options) {
    const capture = typeof options === "boolean" ? options : Boolean(options && options.capture);
    const list = this._listeners.get(type);
    if (!list) return;
    this._listeners.set(type, list.filter((item) => !(item.fn === fn && item.capture === capture)));
  }
  _invokeListeners(event, phaseFilter) {
    const list = this._listeners.get(event.type);
    if (!list || !list.length) return;
    for (const item of [...list]) {
      if (event._immediateStopped) break;
      if (phaseFilter === "capture" && !item.capture) continue;
      if (phaseFilter === "bubble" && item.capture) continue;
      if (item.once) this.removeEventListener(event.type, item.fn, item.capture);
      event.currentTarget = this;
      item.fn.call(this, event);
    }
  }
  dispatchEvent(event) {
    if (!event.target) event.target = this;
    const path = [];
    let cur = this;
    while (cur) { path.push(cur); cur = cur.parentNode || null; }
    for (let i = path.length - 1; i >= 1; i -= 1) {
      if (event._stopped) break;
      event.eventPhase = 1;
      path[i]._invokeListeners(event, "capture");
    }
    if (!event._stopped) { event.eventPhase = 2; this._invokeListeners(event, "target"); }
    if (event.bubbles) {
      for (let i = 1; i < path.length; i += 1) {
        if (event._stopped) break;
        event.eventPhase = 3;
        path[i]._invokeListeners(event, "bubble");
      }
    }
    event.currentTarget = null;
    return !event.defaultPrevented;
  }
}

class Node extends EventTargetBase {
  constructor(nodeType, ownerDocument) {
    super();
    this.nodeType = nodeType;
    this.ownerDocument = ownerDocument || null;
    this.parentNode = null;
    this.childNodes = [];
  }
  get firstChild() { return this.childNodes[0] || null; }
  get nextSibling() {
    if (!this.parentNode) return null;
    const idx = this.parentNode.childNodes.indexOf(this);
    return idx >= 0 ? this.parentNode.childNodes[idx + 1] || null : null;
  }
  contains(other) {
    let cur = other;
    while (cur) { if (cur === this) return true; cur = cur.parentNode; }
    return false;
  }
  appendChild(child) {
    if (child.parentNode) child.parentNode.removeChild(child);
    child.parentNode = this;
    this.childNodes.push(child);
    return child;
  }
  insertBefore(newNode, refNode) {
    if (!refNode) return this.appendChild(newNode);
    if (newNode.parentNode) newNode.parentNode.removeChild(newNode);
    const idx = this.childNodes.indexOf(refNode);
    if (idx === -1) return this.appendChild(newNode);
    newNode.parentNode = this;
    this.childNodes.splice(idx, 0, newNode);
    return newNode;
  }
  removeChild(child) {
    const idx = this.childNodes.indexOf(child);
    if (idx >= 0) { this.childNodes.splice(idx, 1); child.parentNode = null; }
    return child;
  }
  append(...items) {
    for (const item of items) {
      if (typeof item === "string") this.appendChild(new TextNode(item, this.ownerDocument));
      else if (item instanceof Node) this.appendChild(item);
    }
  }
  remove() { if (this.parentNode) this.parentNode.removeChild(this); }
  replaceWith(replacement) {
    if (!this.parentNode) return;
    const parent = this.parentNode;
    const node = typeof replacement === "string" ? new TextNode(replacement, this.ownerDocument) : replacement;
    const idx = parent.childNodes.indexOf(this);
    if (idx >= 0) {
      if (node.parentNode) node.parentNode.removeChild(node);
      node.parentNode = parent;
      parent.childNodes.splice(idx, 1, node);
      this.parentNode = null;
    }
  }
}

class TextNode extends Node {
  constructor(text, ownerDocument) { super(3, ownerDocument); this._data = String(text); }
  get textContent() { return this._data; }
  set textContent(v) { this._data = String(v); }
  get data() { return this._data; }
}

function parseHtmlFragment(html, ownerDocument) {
  const rootNodes = [];
  const stack = [{ childNodes: rootNodes, push(n) { this.childNodes.push(n); } }];
  const str = String(html || "");
  let pos = 0;
  const appendToCurrent = (node) => {
    const top = stack[stack.length - 1];
    if (top instanceof Element) top.appendChild(node); else top.push(node);
  };
  while (pos < str.length) {
    const lt = str.indexOf("<", pos);
    if (lt === -1) {
      const text = decodeEntities(str.slice(pos));
      if (text) appendToCurrent(new TextNode(text, ownerDocument));
      break;
    }
    if (lt > pos) {
      const text = decodeEntities(str.slice(pos, lt));
      if (text) appendToCurrent(new TextNode(text, ownerDocument));
    }
    if (str.startsWith("<!--", lt)) {
      const end = str.indexOf("-->", lt + 4);
      pos = end === -1 ? str.length : end + 3;
      continue;
    }
    const gt = str.indexOf(">", lt + 1);
    if (gt === -1) break;
    const rawTag = str.slice(lt + 1, gt).trim();
    pos = gt + 1;
    if (!rawTag) continue;
    if (rawTag[0] === "/") {
      const closeName = rawTag.slice(1).trim().toLowerCase();
      for (let i = stack.length - 1; i >= 1; i -= 1) {
        if (stack[i].tagName.toLowerCase() === closeName) { stack.length = i; break; }
      }
      continue;
    }
    const selfClosing = rawTag.endsWith("/");
    const content = selfClosing ? rawTag.slice(0, -1).trim() : rawTag;
    const nameMatch = content.match(/^([a-zA-Z0-9_-]+)/);
    if (!nameMatch) continue;
    const tagName = nameMatch[1].toLowerCase();
    const el = new Element(tagName, ownerDocument);
    let attrPos = nameMatch[0].length;
    while (attrPos < content.length) {
      while (attrPos < content.length && /\s/.test(content[attrPos])) attrPos += 1;
      if (attrPos >= content.length) break;
      const attrMatch = content.slice(attrPos).match(/^([^\s=/>]+)/);
      if (!attrMatch) break;
      const attrName = attrMatch[1].toLowerCase();
      attrPos += attrMatch[0].length;
      while (attrPos < content.length && /\s/.test(content[attrPos])) attrPos += 1;
      let attrValue = "";
      if (content[attrPos] === "=") {
        attrPos += 1;
        while (attrPos < content.length && /\s/.test(content[attrPos])) attrPos += 1;
        if (content[attrPos] === '"' || content[attrPos] === "'") {
          const q = content[attrPos++];
          const endQ = content.indexOf(q, attrPos);
          if (endQ === -1) { attrValue = decodeEntities(content.slice(attrPos)); attrPos = content.length; }
          else { attrValue = decodeEntities(content.slice(attrPos, endQ)); attrPos = endQ + 1; }
        } else {
          const valMatch = content.slice(attrPos).match(/^([^\s>]+)/);
          if (valMatch) { attrValue = decodeEntities(valMatch[1]); attrPos += valMatch[0].length; }
        }
      }
      el.setAttribute(attrName, attrValue);
    }
    appendToCurrent(el);
    if (!selfClosing && !HTML_VOID_TAGS.has(tagName)) stack.push(el);
  }
  return rootNodes;
}

class Element extends Node {
  constructor(tagName, ownerDocument) {
    super(1, ownerDocument);
    this.tagName = String(tagName).toUpperCase();
    this._attrs = new Map();
    this.style = {
      _props: new Map(),
      setProperty(k, v) { this._props.set(String(k), String(v)); },
      getPropertyValue(k) { return this._props.get(String(k)) || ""; },
      removeProperty(k) { this._props.delete(String(k)); },
    };
    this._value = "";
    this._checked = false;
    this._selectionStart = 0;
    this._selectionEnd = 0;
    this.offsetLeft = 0;
    this.offsetWidth = 60;
    this.offsetHeight = 40;
    this.scrollHeight = 40;
    this.clientHeight = 40;
    this.scrollTop = 0;
    this.files = [];

    const self = this;
    this.classList = {
      contains(tok) { return self._classTokens().includes(tok); },
      add(...toks) {
        const list = self._classTokens();
        for (const tok of toks) if (tok && !list.includes(tok)) list.push(tok);
        self._setClassTokens(list);
      },
      remove(...toks) { self._setClassTokens(self._classTokens().filter((t) => !toks.includes(t))); },
      toggle(tok, force) {
        const has = self._classTokens().includes(tok);
        const shouldHave = force !== undefined ? Boolean(force) : !has;
        if (shouldHave) this.add(tok); else this.remove(tok);
        return shouldHave;
      },
    };
    this.dataset = new Proxy({}, {
      get(_, prop) { return typeof prop === "string" ? self._attrs.get("data-" + toKebab(prop)) : undefined; },
      set(_, prop, val) { self.setAttribute("data-" + toKebab(prop), String(val)); return true; },
      deleteProperty(_, prop) { self.removeAttribute("data-" + toKebab(prop)); return true; },
    });
  }
  _classTokens() { const raw = this._attrs.get("class") || ""; return raw.trim() ? raw.trim().split(/\s+/) : []; }
  _setClassTokens(tokens) { if (tokens.length) this._attrs.set("class", tokens.join(" ")); else this._attrs.delete("class"); }
  get id() { return this._attrs.get("id") || ""; }
  set id(v) { this.setAttribute("id", String(v)); }
  get className() { return this._attrs.get("class") || ""; }
  set className(v) { const s = String(v || "").trim(); if (s) this._attrs.set("class", s); else this._attrs.delete("class"); }
  get hidden() { return this._attrs.has("hidden"); }
  set hidden(v) { if (v) this._attrs.set("hidden", ""); else this._attrs.delete("hidden"); }
  get disabled() { return this._attrs.has("disabled"); }
  set disabled(v) { if (v) this._attrs.set("disabled", ""); else this._attrs.delete("disabled"); }
  get checked() { return this._checked; }
  set checked(v) {
    this._checked = Boolean(v);
    if (this._checked) this._attrs.set("checked", ""); else this._attrs.delete("checked");
  }
  get value() { return this._value; }
  set value(v) {
    this._value = String(v ?? "");
    this._selectionStart = this._value.length;
    this._selectionEnd = this._value.length;
  }
  get selectionStart() { return Math.min(this._selectionStart, this._value.length); }
  set selectionStart(v) { this._selectionStart = Math.max(0, Number(v) || 0); }
  get selectionEnd() { return Math.min(this._selectionEnd, this._value.length); }
  set selectionEnd(v) { this._selectionEnd = Math.max(0, Number(v) || 0); }
  setSelectionRange(start, end) {
    this._selectionStart = Math.max(0, Number(start) || 0);
    this._selectionEnd = Math.max(0, Number(end) || 0);
  }
  get type() { return this._attrs.get("type") || ""; }
  set type(v) { this.setAttribute("type", String(v)); }
  get title() { return this._attrs.get("title") || ""; }
  set title(v) { this.setAttribute("title", String(v)); }
  get placeholder() { return this._attrs.get("placeholder") || ""; }
  set placeholder(v) { this.setAttribute("placeholder", String(v)); }
  get tabIndex() {
    if (this._attrs.has("tabindex")) {
      const parsed = Number.parseInt(this._attrs.get("tabindex"), 10);
      return Number.isNaN(parsed) ? -1 : parsed;
    }
    return ["button", "input", "textarea", "select", "a"].includes(this.tagName.toLowerCase()) ? 0 : -1;
  }
  set tabIndex(v) { this.setAttribute("tabindex", String(Number(v))); }
  get children() { return this.childNodes.filter((n) => n instanceof Element); }
  get childElementCount() { return this.children.length; }
  getAttribute(name) { const key = String(name).toLowerCase(); return this._attrs.has(key) ? this._attrs.get(key) : null; }
  setAttribute(name, val) {
    const key = String(name).toLowerCase();
    this._attrs.set(key, String(val));
    if (key === "value") this.value = String(val);
    if (key === "checked") this._checked = true;
  }
  removeAttribute(name) {
    const key = String(name).toLowerCase();
    this._attrs.delete(key);
    if (key === "checked") this._checked = false;
  }
  hasAttribute(name) { return this._attrs.has(String(name).toLowerCase()); }
  get textContent() { return this.childNodes.map((c) => c.textContent).join(""); }
  set textContent(v) {
    this.childNodes = [];
    const text = String(v ?? "");
    if (text) this.appendChild(new TextNode(text, this.ownerDocument));
  }
  get innerHTML() {
    return this.childNodes.map((c) => {
      if (c instanceof TextNode) return encodeEntities(c.textContent);
      const attrs = [...c._attrs.entries()].map(([k, val]) => (val === "" && k === "hidden" ? "hidden" : `${k}="${encodeEntities(val)}"`)).join(" ");
      const tag = c.tagName.toLowerCase();
      const open = attrs ? `<${tag} ${attrs}>` : `<${tag}>`;
      if (HTML_VOID_TAGS.has(tag)) return open;
      return `${open}${c.innerHTML}</${tag}>`;
    }).join("");
  }
  set innerHTML(html) {
    this.childNodes = [];
    for (const node of parseHtmlFragment(html, this.ownerDocument)) this.appendChild(node);
  }
  matches(selector) { return matchesSelector(this, selector); }
  closest(selector) {
    let cur = this;
    while (cur && cur instanceof Element) { if (cur.matches(selector)) return cur; cur = cur.parentNode; }
    return null;
  }
  querySelectorAll(selector) {
    const out = [];
    const walk = (node) => {
      for (const child of node.childNodes) {
        if (child instanceof Element) { if (child.matches(selector)) out.push(child); walk(child); }
      }
    };
    walk(this);
    return out;
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  scrollIntoView() {}
  getBoundingClientRect() { return { top: 0, left: 0, bottom: 40, right: 120, width: 120, height: 40 }; }
  focus() {
    if (this.disabled) return;
    if (this.ownerDocument) this.ownerDocument.activeElement = this;
    this.dispatchEvent(new DomEvent("focus", { bubbles: false }));
  }
  blur() {
    if (this.ownerDocument && this.ownerDocument.activeElement === this) this.ownerDocument.activeElement = this.ownerDocument.body;
    this.dispatchEvent(new DomEvent("blur", { bubbles: false }));
  }
  select() {}
  click() {
    if (this.disabled) return;
    if (this.tagName === "INPUT" && (this.type || "").toLowerCase() === "checkbox") {
      this.checked = !this.checked;
      this.dispatchEvent(new DomEvent("click", { bubbles: true, cancelable: true, button: 0 }));
      this.dispatchEvent(new DomEvent("change", { bubbles: true }));
      return;
    }
    this.dispatchEvent(new DomEvent("click", { bubbles: true, cancelable: true, button: 0 }));
  }
}

class DocumentNode extends Node {
  constructor() {
    super(9, null);
    this.ownerDocument = this;
    this.title = "Astra";
    this.hidden = false;
    this.body = null;
    this.documentElement = null;
    this.activeElement = null;
  }
  createElement(tag) { return new Element(tag, this); }
  createTextNode(text) { return new TextNode(text, this); }
  getElementById(id) {
    const walk = (node) => {
      for (const child of node.childNodes) {
        if (child instanceof Element) {
          if (child.id === id) return child;
          const found = walk(child);
          if (found) return found;
        }
      }
      return null;
    };
    return walk(this);
  }
  querySelectorAll(selector) {
    const out = [];
    const walk = (node) => {
      for (const child of node.childNodes) {
        if (child instanceof Element) { if (child.matches(selector)) out.push(child); walk(child); }
      }
    };
    walk(this);
    return out;
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  hasFocus() { return true; }
}

function buildDomFromJson(treeNode, doc) {
  if (typeof treeNode.text === "string") return new TextNode(treeNode.text, doc);
  const el = new Element(treeNode.tag, doc);
  for (const [k, v] of Object.entries(treeNode.attrs || {})) el.setAttribute(k, v);
  for (const child of treeNode.children || []) el.appendChild(buildDomFromJson(child, doc));
  return el;
}

const doc = new DocumentNode();
const htmlRoot = new Element("html", doc);
doc.documentElement = htmlRoot;
doc.appendChild(htmlRoot);

function findTagInJson(node, targetTag) {
  for (const ch of node.children || []) {
    if (ch.tag === targetTag) return ch;
    const found = findTagInJson(ch, targetTag);
    if (found) return found;
  }
  return null;
}
const bodyJson = findTagInJson(payload.domTree, "body");
const bodyEl = bodyJson ? buildDomFromJson(bodyJson, doc) : new Element("body", doc);
doc.body = bodyEl;
doc.activeElement = bodyEl;
htmlRoot.appendChild(bodyEl);

const storageMap = new Map();
const localStorageStub = {
  getItem(k) { return storageMap.has(k) ? storageMap.get(k) : null; },
  setItem(k, v) { storageMap.set(k, String(v)); },
  removeItem(k) { storageMap.delete(k); },
  clear() { storageMap.clear(); },
};

let rafSeq = 1;
const rafQueue = new Map();
function requestAnimationFrameStub(cb) { const id = rafSeq++; rafQueue.set(id, cb); return id; }
function cancelAnimationFrameStub(id) { rafQueue.delete(id); }
function flushRaf() {
  const items = [...rafQueue.entries()];
  rafQueue.clear();
  for (const [, cb] of items) cb(Date.now());
}

class ResizeObserverStub { observe() {} unobserve() {} disconnect() {} }
class EventSourceStub { constructor(url) { this.url = url; this.onmessage = null; this.onerror = null; } close() {} }
const trackedIntervals = new Set();
const trackedTimeouts = new Set();
function setIntervalStub(fn, ms, ...args) {
  const id = setInterval(fn, ms, ...args);
  if (id && typeof id.unref === "function") id.unref();
  trackedIntervals.add(id);
  return id;
}
function clearIntervalStub(id) { trackedIntervals.delete(id); clearInterval(id); }
function setTimeoutStub(fn, ms, ...args) {
  const id = setTimeout(() => { trackedTimeouts.delete(id); fn(...args); }, ms);
  if (id && typeof id.unref === "function") id.unref();
  trackedTimeouts.add(id);
  return id;
}
function clearTimeoutStub(id) { trackedTimeouts.delete(id); clearTimeout(id); }
function cleanupTimers() {
  for (const id of trackedIntervals) clearInterval(id);
  for (const id of trackedTimeouts) clearTimeout(id);
  trackedIntervals.clear();
  trackedTimeouts.clear();
}

const routeHandlers = new Map();
const fetchCalls = [];
function setRoute(methodAndPath, handlerOrPayload) { routeHandlers.set(methodAndPath, handlerOrPayload); }

async function fetchStub(url, options = {}) {
  const method = String((options && options.method) || "GET").toUpperCase();
  const path = String(url).split("?")[0];
  let parsedBody = null;
  if (options && typeof options.body === "string") {
    try { parsedBody = JSON.parse(options.body); } catch (_e) { parsedBody = options.body; }
  }
  fetchCalls.push({ method, path, url: String(url), body: parsedBody });
  const key = `${method} ${path}`;
  let data = {};
  if (routeHandlers.has(key)) {
    const h = routeHandlers.get(key);
    data = typeof h === "function" ? await h(url, options, parsedBody) : h;
  } else if (key === "GET /api/state") {
    data = payload.initialState;
  } else if (key === "GET /api/sessions") {
    data = { sessions: [], workspace_groups: [], running_sessions: [] };
  } else if (key === "GET /api/jobs") {
    data = { jobs: [] };
  } else if (key === "GET /api/subagents") {
    data = { subagents: [] };
  }
  return { ok: true, status: 200, async json() { return data; } };
}

const windowTarget = new EventTargetBase();
const consoleErrors = [];
const sandbox = {
  console: {
    log() {}, info() {},
    warn(...args) { consoleErrors.push(args.join(" ")); },
    error(...args) { consoleErrors.push(args.join(" ")); },
  },
  document: doc,
  Node, Element, Event: DomEvent, MouseEvent: DomEvent, KeyboardEvent: DomEvent, TransitionEvent: DomEvent,
  CSS: { escape(str) { return String(str).replace(/([^a-zA-Z0-9_-])/g, "\\$1"); } },
  URLSearchParams,
  localStorage: localStorageStub,
  fetch: fetchStub,
  EventSource: EventSourceStub,
  ResizeObserver: ResizeObserverStub,
  requestAnimationFrame: requestAnimationFrameStub,
  cancelAnimationFrame: cancelAnimationFrameStub,
  setTimeout: setTimeoutStub, clearTimeout: clearTimeoutStub,
  setInterval: setIntervalStub, clearInterval: clearIntervalStub,
  Date, Math, JSON, Map, Set, Array, Object, String, Number, Boolean, Promise, RegExp, Error, TypeError,
  parseInt, parseFloat, isNaN, encodeURIComponent, decodeURIComponent,
  getSelection() { return { isCollapsed: true, rangeCount: 0, removeAllRanges() {} }; },
  matchMedia() { return { matches: true, addEventListener() {}, removeEventListener() {} }; },
  scrollTo() {},
  addEventListener: windowTarget.addEventListener.bind(windowTarget),
  removeEventListener: windowTarget.removeEventListener.bind(windowTarget),
  dispatchEvent: windowTarget.dispatchEvent.bind(windowTarget),
};
sandbox.window = sandbox;
sandbox.self = sandbox;
sandbox.globalThis = sandbox;
sandbox.AstraMarkdown = require(payload.markdownPath);
vm.createContext(sandbox);

async function flushMicrotasks(rounds = 8) {
  for (let i = 0; i < rounds; i += 1) await new Promise((resolve) => setImmediate(resolve));
}
function clickElement(el) {
  assert.ok(el, "点击目标元素不存在");
  assert.ok(!el.disabled, "点击目标处于禁用状态");
  el.click();
}

const helpers = { assert, doc, DomEvent, setRoute, fetchCalls, flushMicrotasks, flushRaf, clickElement, initialState: payload.initialState };

(async () => {
  try {
    if (payload.mockRoutes) {
      for (const [k, v] of Object.entries(payload.mockRoutes)) setRoute(k, v);
    }
    const appCode = fs.readFileSync(payload.appJsPath, "utf8");
    new vm.Script(appCode, { filename: payload.appJsPath }).runInContext(sandbox);
    await flushMicrotasks();
    flushRaf();

    const fn = new Function("h", `"use strict"; return (async () => {\n${payload.scenarioCode}\n})();`);
    await fn(helpers);
    assert.deepStrictEqual(consoleErrors, [], `非预期控制台错误: ${consoleErrors.join(" | ")}`);
    process.stdout.write(JSON.stringify({ ok: true }));
  } catch (err) {
    process.stderr.write((err && err.stack) || String(err));
    process.exitCode = 1;
  } finally {
    cleanupTimers();
  }
})();
"""


def _run_skills_app_js_scenario(
    scenario_code: str,
    initial_state: dict,
    mock_routes: dict | None = None,
) -> None:
    dom_tree = _parse_html_tree(INDEX_HTML.read_text(encoding="utf-8"))
    payload = {
        "domTree": dom_tree,
        "markdownPath": str(MARKDOWN_JS),
        "appJsPath": str(APP_JS),
        "initialState": initial_state,
        "mockRoutes": mock_routes,
        "scenarioCode": scenario_code,
    }
    with tempfile.TemporaryDirectory() as tmp_dir:
        harness_path = Path(tmp_dir) / "skills_harness.js"
        harness_path.write_text(_SKILLS_NODE_HARNESS_JS, encoding="utf-8")
        proc = subprocess.run(
            [NODE_BIN, str(harness_path)],
            input=json.dumps(payload, ensure_ascii=False),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
    if proc.returncode != 0:
        raise AssertionError(
            f"Node 前端 Skills 测试失败 (exit={proc.returncode}):\n{proc.stderr or proc.stdout}"
        )


class SkillsFrontendStaticAndLogicTests(unittest.TestCase):
    def test_index_html_and_styles_preserve_layout_and_mount_skills_and_slash_menu(self) -> None:
        html_text = INDEX_HTML.read_text(encoding="utf-8")
        tree = _parse_html_tree(html_text)

        # 1. 不破坏「极简双栏工作台」顶栏右上留空与侧栏左下角单入口约束
        topbar_right = _find_first_by_class(tree, "topbar-right")
        self.assertIsNotNone(topbar_right, "index.html 缺少 .topbar-right")
        self.assertEqual(
            [el for el in _walk_elements(topbar_right)],
            [],
            "顶栏右上角 .topbar-right 必须保持留空，不能堆叠按钮或徽章",
        )
        self.assertEqual(_node_text(topbar_right).strip(), "")

        sidebar_foot = _find_first_by_class(tree, "sidebar-foot")
        self.assertIsNotNone(sidebar_foot, "index.html 缺少 .sidebar-foot")
        foot_buttons = [el for el in _walk_elements(sidebar_foot) if el["tag"] == "button"]
        self.assertEqual(len(foot_buttons), 1, "侧栏底部必须保持单一弹窗入口按钮")
        self.assertEqual(foot_buttons[0]["attrs"].get("id"), "openToolsBtn")

        # 2. #toolsModal 保留 #toolList 并包含 Skills 展示与控制区
        tools_modal = _find_by_id(tree, "toolsModal")
        self.assertIsNotNone(tools_modal, "index.html 缺少 #toolsModal")
        self.assertIsNotNone(_find_by_id(tools_modal, "toolList"), "#toolsModal 必须保留 #toolList")
        has_skills_node = any(
            "skill" in (el["attrs"].get("id", "") + " " + el["attrs"].get("class", "") + " " + el["attrs"].get("data-tab", "")).lower()
            for el in _walk_elements(tools_modal)
        )
        self.assertTrue(has_skills_node, "#toolsModal 内部必须包含 Skills 展示与开关容器")

        # 3. 输入区存在初始隐藏的向上弹出 `/` 候选菜单容器（#slashMenu 或对应容器）
        composer_wrap = _find_first_by_class(tree, "composer-wrap")
        self.assertIsNotNone(composer_wrap, "index.html 缺少 .composer-wrap")
        slash_menu = _find_by_id(composer_wrap, "slashMenu")
        if slash_menu is None:
            slash_menu = next(
                (
                    el
                    for el in _walk_elements(composer_wrap)
                    if "slash" in (el["attrs"].get("id", "") + " " + el["attrs"].get("class", "")).lower()
                    and el["tag"] in ("div", "ul", "section")
                ),
                None,
            )
        self.assertIsNotNone(slash_menu, ".composer-wrap 内必须挂载 #slashMenu（或对应斜杠候选容器）")
        self.assertIn("hidden", slash_menu["attrs"], "斜杠候选菜单初始必须处于 hidden 隐藏状态")

        # 4. styles.css 必须配置向上弹出定位样式（bottom + 足够高的 z-index）
        css_blocks = _parse_css_blocks(STYLES_CSS.read_text(encoding="utf-8"))
        slash_blocks = [
            (sel, decls)
            for sel, decls in css_blocks
            if "slash" in sel.lower()
        ]
        self.assertTrue(slash_blocks, "styles.css 缺少斜杠菜单样式规则")
        self.assertTrue(
            any("bottom" in decls for _, decls in slash_blocks),
            "斜杠菜单样式必须通过 bottom 属性实现向上弹出",
        )

    @unittest.skipUnless(NODE_BIN, "未检测到 node，跳过前端 Skills 交互测试")
    def test_app_js_tools_modal_skills_and_slash_menu_behavior(self) -> None:
        initial_state = {
            "version": "0.8.0",
            "model": "deepseek-chat",
            "model_display": "DeepSeek Chat",
            "main_source": "direct",
            "selection": {
                "main_source": "direct",
                "main_model": "deepseek-chat",
                "summary_mode": "follow",
            },
            "models": [
                {
                    "source": "direct",
                    "id": "deepseek-chat",
                    "display_name": "DeepSeek Chat",
                    "label": "DeepSeek Chat",
                    "context_window": 128000,
                    "reasoning_levels": [],
                }
            ],
            "magpie": {"enabled": False, "connected": False, "model_count": 0},
            "context_usage": {
                "context_window": 128000,
                "used_tokens": 0,
                "breakdown": {"system": 0, "history": 0, "tools": 0},
            },
            "tools": [
                {"name": "read_file", "description": "读取文件"},
                {"name": "load_skill", "description": "读取技能"},
            ],
            "skills": [
                {
                    "name": "docx-format-fixer",
                    "description": "修复 Word 节与页码排版",
                    "scope": "global",
                    "enabled": True,
                    "resource_count": 2,
                    "error": None,
                },
                {
                    "name": "project-helper",
                    "description": "项目本地发布检查",
                    "scope": "project",
                    "enabled": True,
                    "resource_count": 1,
                    "error": None,
                },
                {
                    "name": "disabled-skill",
                    "description": "已禁用的技能",
                    "scope": "global",
                    "enabled": False,
                    "resource_count": 0,
                    "error": None,
                },
                {
                    "name": "broken-skill",
                    "description": "",
                    "scope": "global",
                    "enabled": False,
                    "resource_count": 0,
                    "error": "缺少 description",
                },
            ],
            "mcp_servers": [
                {
                    "id": "deepseek_mcp",
                    "name": "Deepseek MCP",
                    "enabled": True,
                    "connected": True,
                    "status": "connected",
                    "tool_count": 2,
                    "tools": [
                        {"name": "search_docs", "enabled": True},
                        {"name": "analyze_code", "enabled": True},
                    ],
                },
                {
                    "id": "disabled_mcp",
                    "name": "Disabled MCP",
                    "enabled": False,
                    "connected": False,
                    "status": "disabled",
                    "tool_count": 1,
                    "tools": [{"name": "hidden_mcp_tool", "enabled": True}],
                },
            ],
            "jobs": [],
            "subagents": [],
            "running_sessions": [],
            "workspace_groups": [],
            "default_workspace": "C:/demo/workspace",
            "workspace": "C:/demo/workspace",
            "task": None,
            "session": {
                "id": None,
                "title": "新任务",
                "has_content": False,
                "workspace": "C:/demo/workspace",
                "transcript": [],
            },
        }

        scenario = r"""
        const openToolsBtn = h.doc.getElementById("openToolsBtn");
        const toolsModal = h.doc.getElementById("toolsModal");
        const inputEl = h.doc.getElementById("input");

        h.setRoute("GET /api/skills", {
          skills: h.initialState.skills,
          global_dir: "C:/demo/global_skills",
          project_dir: "C:/demo/workspace/skills",
        });

        h.setRoute("PATCH /api/skills/docx-format-fixer", (_url, _opts, body) => ({
          skill: {
            name: "docx-format-fixer",
            description: "修复 Word 节与页码排版",
            scope: "global",
            enabled: Boolean(body && body.enabled),
            resource_count: 2,
            error: null,
          },
          skills: [
            {
              name: "docx-format-fixer",
              description: "修复 Word 节与页码排版",
              scope: "global",
              enabled: Boolean(body && body.enabled),
              resource_count: 2,
              error: null,
            },
            {
              name: "project-helper",
              description: "项目本地发布检查",
              scope: "project",
              enabled: true,
              resource_count: 1,
              error: null,
            },
          ],
        }));

        h.setRoute("POST /api/skills/refresh", {
          skills: [
            {
              name: "docx-format-fixer",
              description: "修复 Word 节与页码排版",
              scope: "global",
              enabled: true,
              resource_count: 2,
              error: null,
            },
            {
              name: "project-helper",
              description: "项目本地发布检查",
              scope: "project",
              enabled: true,
              resource_count: 1,
              error: null,
            },
          ],
        });

        h.setRoute("POST /api/tasks", {
          task_id: "task_slash_1",
          status: "running",
          session: { id: "sess_slash_1", title: "测试" },
          attachments: [],
        });

        // 1. 打开 #toolsModal，检查 Skills 列表、异常报错、开关与刷新
        h.clickElement(openToolsBtn);
        await h.flushMicrotasks();
        h.assert.strictEqual(toolsModal.hidden, false, "#toolsModal 应打开");
        const skillsTabBtn = toolsModal.querySelectorAll("button, [role='tab']").find((el) =>
          /skills/i.test(el.textContent || "")
        );
        if (skillsTabBtn) {
          h.clickElement(skillsTabBtn);
          await h.flushMicrotasks();
        }

        const modalText = toolsModal.textContent || "";
        h.assert.ok(modalText.includes("docx-format-fixer"), "#toolsModal 必须展示全局技能 docx-format-fixer");
        h.assert.ok(modalText.includes("project-helper"), "#toolsModal 必须展示项目技能 project-helper");
        h.assert.ok(modalText.includes("broken-skill"), "#toolsModal 必须展示异常技能 broken-skill");
        h.assert.ok(modalText.includes("缺少 description"), "#toolsModal 必须展示解析错误原因");

        const docxControl = toolsModal
          .querySelectorAll('input[type="checkbox"], button[role="switch"], [data-skill-toggle], button')
          .find((el) => {
            const explicit = el.getAttribute("data-skill-name") || el.getAttribute("data-skill-toggle") || "";
            if (explicit === "docx-format-fixer") return true;
            let cur = el.parentNode;
            for (let i = 0; i < 4 && cur; i += 1) {
              if ((cur.textContent || "").includes("docx-format-fixer")) {
                return el.tagName === "INPUT" || el.getAttribute("role") === "switch";
              }
              cur = cur.parentNode;
            }
            return false;
          });
        h.assert.ok(docxControl, "#toolsModal 内必须为 docx-format-fixer 提供可交互开关控件");
        h.clickElement(docxControl);
        await h.flushMicrotasks();
        const patchCall = h.fetchCalls.find((c) => c.method === "PATCH" && c.path === "/api/skills/docx-format-fixer");
        h.assert.ok(patchCall, "切换技能开关必须调用 PATCH /api/skills/docx-format-fixer");
        h.assert.strictEqual(patchCall.body && patchCall.body.enabled, false);

        const refreshSkillsBtn = toolsModal.querySelectorAll("button").find((btn) =>
          /refresh|刷新/i.test(
            `${btn.id || ""} ${btn.className || ""} ${btn.title || ""} ${btn.getAttribute("aria-label") || ""} ${btn.textContent || ""}`
          ) && !/mcp/i.test(`${btn.id || ""} ${btn.textContent || ""}`)
        );
        h.assert.ok(refreshSkillsBtn, "#toolsModal 内必须提供 Skills 手动刷新按钮");
        h.clickElement(refreshSkillsBtn);
        await h.flushMicrotasks();
        const refreshCall = h.fetchCalls.find((c) => c.method === "POST" && c.path === "/api/skills/refresh");
        h.assert.ok(refreshCall, "点击刷新按钮必须调用 POST /api/skills/refresh");

        // 关闭弹窗
        h.clickElement(h.doc.getElementById("toolsModalClose"));
        h.assert.strictEqual(toolsModal.hidden, true);

        // 2. 验证 `/` 向上弹出菜单：分组展示全局+项目 Skills 与 Server 级 MCP
        const slashMenu =
          h.doc.getElementById("slashMenu") ||
          h.doc.querySelector(".slash-menu, [data-slash-menu]");
        h.assert.ok(slashMenu, "DOM 中必须存在 #slashMenu 或对应斜杠候选列表容器");
        h.assert.strictEqual(slashMenu.hidden, true, "未输入 `/` 前候选列表必须隐藏");

        inputEl.value = "/";
        inputEl.setSelectionRange(1, 1);
        inputEl.dispatchEvent(new h.DomEvent("input", { bubbles: true }));
        h.assert.strictEqual(slashMenu.hidden, false, "行首输入 `/` 后必须弹出斜杠候选列表");

        const fullMenuText = slashMenu.textContent || "";
        h.assert.ok(fullMenuText.includes("docx-format-fixer"), "斜杠菜单必须展示已启用全局 Skill");
        h.assert.ok(fullMenuText.includes("project-helper"), "斜杠菜单必须展示已启用项目 Skill");
        h.assert.ok(
          /全局|global/i.test(fullMenuText) && /项目|project/i.test(fullMenuText),
          "斜杠菜单应标注全局与项目作用域",
        );
        h.assert.ok(fullMenuText.includes("Deepseek MCP"), "斜杠菜单必须展示已启用 MCP Server");
        h.assert.ok(!fullMenuText.includes("disabled-skill"), "斜杠菜单不得展示已禁用 Skill");
        h.assert.ok(!fullMenuText.includes("broken-skill"), "斜杠菜单不得展示损坏 Skill");
        h.assert.ok(!fullMenuText.includes("Disabled MCP"), "斜杠菜单不得展示已禁用 MCP Server");
        h.assert.ok(!fullMenuText.includes("search_docs"), "斜杠菜单不得平铺展开单个 MCP 工具 search_docs");
        h.assert.ok(!fullMenuText.includes("analyze_code"), "斜杠菜单不得平铺展开单个 MCP 工具 analyze_code");
        h.assert.ok(!fullMenuText.includes("hidden_mcp_tool"), "斜杠菜单不得展示已禁用 MCP 的内部工具");

        // 3. 关键词过滤：输入 `/project`
        inputEl.value = "/project";
        inputEl.setSelectionRange(8, 8);
        inputEl.dispatchEvent(new h.DomEvent("input", { bubbles: true }));
        h.assert.strictEqual(slashMenu.hidden, false);
        const filteredText = slashMenu.textContent || "";
        h.assert.ok(filteredText.includes("project-helper"));
        h.assert.ok(!filteredText.includes("docx-format-fixer"));
        h.assert.ok(!filteredText.includes("Deepseek MCP"));

        // 4. 空白后输入 `/doc` 也能触发；URL 中间 `/` 不误触发
        inputEl.value = "https://example.com/foo";
        inputEl.setSelectionRange(inputEl.value.length, inputEl.value.length);
        inputEl.dispatchEvent(new h.DomEvent("input", { bubbles: true }));
        h.assert.strictEqual(slashMenu.hidden, true, "URL 中间的 `/` 不得误弹出斜杠菜单");

        inputEl.value = "请帮我用 /doc";
        inputEl.setSelectionRange(inputEl.value.length, inputEl.value.length);
        inputEl.dispatchEvent(new h.DomEvent("input", { bubbles: true }));
        h.assert.strictEqual(slashMenu.hidden, false, "空白后键入 `/doc` 应弹出过滤后的斜杠菜单");
        h.assert.ok((slashMenu.textContent || "").includes("docx-format-fixer"));

        // 5. 点击选中候选项：插入命令并关闭菜单，且不误发任务
        const tasksBeforeSelect = h.fetchCalls.filter((c) => c.method === "POST" && c.path === "/api/tasks").length;
        const docxOption = slashMenu
          .querySelectorAll('button, [role="option"], [data-slash-value], .slash-item')
          .find((el) => (el.textContent || "").includes("docx-format-fixer"));
        h.assert.ok(docxOption, "斜杠菜单内必须存在可点击的 docx-format-fixer 候选项");
        h.clickElement(docxOption);
        h.assert.strictEqual(slashMenu.hidden, true, "选中候选项后应关闭斜杠菜单");
        h.assert.ok(inputEl.value.includes("/docx-format-fixer"), "选中后输入框应包含 /docx-format-fixer");
        const tasksAfterSelect = h.fetchCalls.filter((c) => c.method === "POST" && c.path === "/api/tasks").length;
        h.assert.strictEqual(tasksAfterSelect, tasksBeforeSelect, "选中候选项不得直接提交任务");

        // 6. 键盘 ArrowDown + Enter 选中候选项，同样不得误发送任务
        inputEl.value = "/";
        inputEl.setSelectionRange(1, 1);
        inputEl.dispatchEvent(new h.DomEvent("input", { bubbles: true }));
        h.assert.strictEqual(slashMenu.hidden, false);
        inputEl.dispatchEvent(new h.DomEvent("keydown", { bubbles: true, cancelable: true, key: "ArrowDown" }));
        inputEl.dispatchEvent(new h.DomEvent("keydown", { bubbles: true, cancelable: true, key: "Enter", shiftKey: false }));
        await h.flushMicrotasks();
        h.assert.strictEqual(slashMenu.hidden, true, "按 Enter 选中斜杠候选项后必须关闭菜单");
        h.assert.ok(
          inputEl.value.includes("docx-format-fixer") ||
            inputEl.value.includes("project-helper") ||
            inputEl.value.includes("Deepseek MCP"),
          "键盘上下键 + Enter 应将选中项填入输入框",
        );
        h.assert.strictEqual(
          h.fetchCalls.filter((c) => c.method === "POST" && c.path === "/api/tasks").length,
          tasksBeforeSelect,
          "按 Enter 选中斜杠候选项不得直接提交任务",
        );

        // 7. 选中 MCP Server 级条目也能插入输入框
        inputEl.value = "/Deepseek";
        inputEl.setSelectionRange(inputEl.value.length, inputEl.value.length);
        inputEl.dispatchEvent(new h.DomEvent("input", { bubbles: true }));
        h.assert.strictEqual(slashMenu.hidden, false);
        const mcpOption = slashMenu
          .querySelectorAll('button, [role="option"], [data-slash-value], .slash-item')
          .find((el) => (el.textContent || "").includes("Deepseek MCP"));
        h.assert.ok(mcpOption, "斜杠菜单应支持筛选并选中 MCP Server 条目");
        h.clickElement(mcpOption);
        h.assert.strictEqual(slashMenu.hidden, true);
        h.assert.ok(inputEl.value.includes("Deepseek MCP"));
        h.assert.strictEqual(
          h.fetchCalls.filter((c) => c.method === "POST" && c.path === "/api/tasks").length,
          tasksBeforeSelect,
          "选中 MCP Server 不得直接提交任务",
        );

        // 8. 菜单打开时按 Escape 关闭；菜单关闭后按 Enter 正常提交任务
        inputEl.value = "/";
        inputEl.setSelectionRange(1, 1);
        inputEl.dispatchEvent(new h.DomEvent("input", { bubbles: true }));
        h.assert.strictEqual(slashMenu.hidden, false);
        inputEl.dispatchEvent(new h.DomEvent("keydown", { bubbles: true, cancelable: true, key: "Escape" }));
        h.assert.strictEqual(slashMenu.hidden, true, "按 Escape 应关闭斜杠菜单");

        inputEl.value = "请用 /docx-format-fixer 检查文档";
        inputEl.dispatchEvent(new h.DomEvent("keydown", { bubbles: true, cancelable: true, key: "Enter", shiftKey: false }));
        await h.flushMicrotasks();
        const tasksAfterEnter = h.fetchCalls.filter((c) => c.method === "POST" && c.path === "/api/tasks");
        h.assert.strictEqual(tasksAfterEnter.length, tasksBeforeSelect + 1, "斜杠菜单关闭时按 Enter 应正常提交任务");
        """
        _run_skills_app_js_scenario(scenario, initial_state)


if __name__ == "__main__":
    unittest.main()

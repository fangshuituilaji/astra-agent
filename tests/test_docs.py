"""校验四份核心文档、README、版本号与配置示例之间的一致性。"""

from __future__ import annotations

from pathlib import Path
import re
import unittest

from app import __version__


ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
AGENTS = ROOT / "AGENTS.md"
PRODUCT = ROOT / "docs" / "product-design.md"
TECHNICAL = ROOT / "docs" / "technical-design.md"
VERSION_DOC = ROOT / "docs" / "version-control.md"
TESTING_DOC = ROOT / "docs" / "testing.md"
ENV_EXAMPLE = ROOT / ".env.example"


class ReadmeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.readme = README.read_text(encoding="utf-8")

    def test_readme_documents_thinking_feature(self):
        for keyword in ("思考", "reasoning_content", "摘要"):
            self.assertIn(keyword, self.readme)

    def test_readme_lists_thinking_summary_settings(self):
        for setting in (
            "DEEPSEEK_REASONING_EFFORT",
            "THINKING_SUMMARY_ENABLED",
            "THINKING_SUMMARY_THRESHOLD",
            "THINKING_SUMMARY_CHUNK_CHARS",
            "THINKING_SUMMARY_MAX_CHARS",
            "THINKING_SUMMARY_TIMEOUT_SECONDS",
            "THINKING_SUMMARY_CONCURRENCY",
        ):
            self.assertIn(f"`{setting}`", self.readme)

    def test_readme_structure_mentions_core_modules_and_four_docs(self):
        for item in (
            "thinking.py",
            "sessions.py",
            "desktop.py",
            "markdown.js",
            "build_desktop.py",
            "build_installer.py",
            "product-design.md",
            "technical-design.md",
            "version-control.md",
            "testing.md",
        ):
            self.assertIn(item, self.readme)

    def test_readme_documents_test_command_and_desktop_installer(self):
        for snippet in (
            "unittest discover -s tests",
            "## 桌面版与安装包",
            "MyAgent.exe",
            "MyAgent-Setup.exe",
            "python -m app.desktop",
            "config.json",
            ".myagent",
            "LOCALAPPDATA",
        ):
            self.assertIn(snippet, self.readme)

    def test_readme_model_name_matches_env_example(self):
        env_text = ENV_EXAMPLE.read_text(encoding="utf-8")
        match = re.search(r"^DEEPSEEK_MODEL=(.+)$", env_text, re.MULTILINE)
        self.assertIsNotNone(match, ".env.example 缺少 DEEPSEEK_MODEL")
        model = match.group(1).strip()
        self.assertIn(model, self.readme)
        self.assertNotIn("deepseek-chat", self.readme)


class FourDocsGovernanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.product = PRODUCT.read_text(encoding="utf-8")
        cls.technical = TECHNICAL.read_text(encoding="utf-8")
        cls.version_doc = VERSION_DOC.read_text(encoding="utf-8")
        cls.testing_doc = TESTING_DOC.read_text(encoding="utf-8")
        cls.agents = AGENTS.read_text(encoding="utf-8")

    def test_all_four_documents_exist_and_drop_mvp_title(self):
        for path in (PRODUCT, TECHNICAL, VERSION_DOC, TESTING_DOC):
            self.assertTrue(path.is_file(), f"缺少文档：{path}")
        self.assertTrue(self.product.startswith("# MyAgent 产品设计文档"))
        self.assertTrue(self.technical.startswith("# MyAgent 技术文档"))
        self.assertTrue(self.version_doc.startswith("# MyAgent 版本控制文档"))
        self.assertTrue(self.testing_doc.startswith("# MyAgent 测试文档"))
        self.assertNotIn("（MVP）", self.product.splitlines()[0])
        self.assertNotIn("MVP", self.technical.splitlines()[0])

    def test_version_matches_code_across_docs(self):
        tag = f"v{__version__}"
        self.assertIn(tag, self.product)
        self.assertIn(tag, self.technical)
        self.assertIn(tag, self.version_doc)
        self.assertIn("v0.1.0", self.version_doc)

    def test_in_progress_version_is_linked_to_product_and_technical_docs(self):
        tags = re.findall(
            r"^\|\s*`(v\d+\.\d+\.\d+)`\s*\|\s*[^|]+\|\s*(?:开发中|规划中)\s*\|",
            self.version_doc,
            re.MULTILINE,
        )
        for tag in tags:
            self.assertIn(tag, self.product)
            self.assertIn(tag, self.technical)

    def test_bold_convention_for_new_features_is_documented_and_baseline_is_clean(self):
        for doc in (self.product, self.technical, self.version_doc, self.agents):
            self.assertIn("正常字重", doc)
            self.assertIn("粗体", doc)
        # 基线版本已正式发布，旧版桌面功能不再保留历史粗体标记
        for stale_bold in ("**桌面启动器**", "**桌面窗口形态**", "**工作目录选择**"):
            self.assertNotIn(stale_bold, self.product)

    def test_agents_doc_defines_end_to_end_workflow(self):
        for step in (
            "## 工作流程",
            "一次任务中连续执行",
            "`docs/` 下唯一的 `.docx` 需求文档",
            "需求清单",
            "确认后再实现",
            "仅实现清单内内容",
            "intent-first",
            "四要素卡片",
            "背景、目的、行为、验证",
            "一次性给出并附推荐方案",
            "停止等待用户确认",
            "自动连续完成第 3 至第 5 步",
            "对齐清单与版本文档联动",
            "将更新后的产品文档与四要素卡片一并提交用户确认",
            "`docs/version-control.md`",
            "`docs/product-design.md`",
            "`docs/technical-design.md`",
            "`docs/testing.md`",
            "内置浏览器",
            "agent-browser",
            "全量回归",
            "全部测试与验证在第 3 步完成并通过",
            "打包阶段仅执行构建与产物校验",
            "tools\\build_installer.py",
            "`dist/MyAgent/MyAgent.exe`",
            "`dist/MyAgent-Setup.exe`",
            "纯文档改动保留现有安装包",
            "等待用户确认结果",
            "用户确认实测通过后",
            "改为“已发布”",
            "中文 Git commit",
            "myagent-workflow",
            "删除本次已修复",
            "保留其余待办条目",
            "requirements_docx.py list",
            "requirements_docx.py remove",
            "requirements_docx.py list --doc <路径>",
            "requirements_docx.py remove --doc <路径> --ids ...",
            "省略 `--doc` 时自动读取 `docs/` 下唯一的 `.docx` 需求文档",
            "workflow_check.py status",
            "workflow_check.py check-docs",
            "workflow_check.py check-artifacts",
        ):
            self.assertIn(step, self.agents)
        self.assertNotIn("标准流程的确定性步骤使用", self.agents)
        for negative in ("不逐步", "不再", "不重复", "不重新", "不实现", "未指定", "未完成", "无法", "失败", "不修改"):
            self.assertNotIn(negative, self.agents)

    def test_testing_doc_partitions_by_feature_with_acceptance_criteria(self):
        for section in (
            "文件与命令工具",
            "Agent 主循环与思考分段摘要",
            "HTTP API、SSE 与防缓存",
            "模型输出 Markdown 渲染与前端交互",
            "持久化会话、工作目录分类与标题管理",
            "桌面启动器与 Windows 安装包",
            "文档一致性",
        ):
            self.assertIn(section, self.testing_doc)
        for module in (
            "tests.test_tools",
            "tests.test_agent",
            "tests.test_thinking",
            "tests.test_api",
            "tests.test_markdown",
            "tests.test_sessions",
            "tests.test_desktop",
            "tests.test_installer",
            "tests.test_docs",
        ):
            self.assertIn(module, self.testing_doc)
        self.assertIn("达成目标与通过标准", self.testing_doc)
        self.assertIn("内置浏览器", self.testing_doc)

    def test_documents_agree_on_key_capabilities_and_model_name(self):
        for doc in (self.product, self.technical):
            for keyword in (
                "deepseek-flash",
                "Markdown",
                "XSS",
                ".myagent",
                "MyAgent.exe",
                "MyAgent-Setup.exe",
                "标题",
            ):
                self.assertIn(keyword, doc)


if __name__ == "__main__":
    unittest.main()

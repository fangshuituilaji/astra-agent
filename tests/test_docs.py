"""校验 README、产品设计文档与配置示例之间的一致性。"""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
PRODUCT = ROOT / "docs" / "product-design.md"
TECHNICAL = ROOT / "docs" / "technical-design.md"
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

    def test_readme_structure_mentions_thinking_module(self):
        self.assertIn("thinking.py", self.readme)

    def test_readme_documents_test_command(self):
        self.assertIn("unittest discover -s tests", self.readme)

    def test_readme_model_name_matches_env_example(self):
        env_text = ENV_EXAMPLE.read_text(encoding="utf-8")
        match = re.search(r"^DEEPSEEK_MODEL=(.+)$", env_text, re.MULTILINE)
        self.assertIsNotNone(match, ".env.example 缺少 DEEPSEEK_MODEL")
        model = match.group(1).strip()
        self.assertIn(model, self.readme)
        self.assertNotIn("deepseek-chat", self.readme)


class ProductDesignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.content = PRODUCT.read_text(encoding="utf-8")

    def test_product_design_requires_automated_tests(self):
        self.assertNotIn("暂不实现自动测试", self.content)
        self.assertNotIn("自动化测试框架", self.content)
        self.assertIn("每次改动必须编写或更新自动化测试", self.content)

    def test_product_design_mentions_browser_verification(self):
        self.assertIn("内置浏览器", self.content)

    def test_documents_agree_on_model_name(self):
        technical = TECHNICAL.read_text(encoding="utf-8")
        self.assertIn("deepseek-flash", technical)
        self.assertIn("deepseek-flash", self.content)


class DesktopDocsTests(unittest.TestCase):
    def test_product_design_marks_desktop_features_bold(self):
        content = PRODUCT.read_text(encoding="utf-8")
        for marker in (
            "**桌面启动器**",
            "**桌面窗口形态**",
            "**工作目录选择**",
            "**双击启动**",
            "**原生窗口**",
        ):
            self.assertIn(marker, content)
        self.assertIn("MyAgent.exe", content)

    def test_readme_documents_desktop_usage(self):
        readme = README.read_text(encoding="utf-8")
        for snippet in (
            "## 桌面版",
            "MyAgent.exe",
            "python -m app.desktop",
            "build_desktop.py",
            "config.json",
            "LOCALAPPDATA",
        ):
            self.assertIn(snippet, readme)
        self.assertIn("desktop.py", readme)

    def test_technical_design_documents_desktop_shell(self):
        technical = TECHNICAL.read_text(encoding="utf-8")
        for snippet in (
            "## 15. 桌面启动器与打包",
            "pywebview",
            "PyInstaller",
            "create_file_dialog",
            "resource_root()",
            "data_root()",
            "config.json",
        ):
            self.assertIn(snippet, technical)


class MarkdownDocsTests(unittest.TestCase):
    def test_docs_describe_markdown_rendering(self):
        readme = README.read_text(encoding="utf-8")
        product = PRODUCT.read_text(encoding="utf-8")
        technical = TECHNICAL.read_text(encoding="utf-8")

        self.assertIn("markdown.js", readme)
        self.assertIn("Markdown", readme)
        self.assertIn("Markdown", product)
        self.assertIn("XSS", product)
        self.assertIn("markdown.js", technical)
        self.assertIn("Markdown", technical)


class SessionPersistenceAndInstallerDocsTests(unittest.TestCase):
    def test_docs_describe_persistence_titles_and_installer(self):
        readme = README.read_text(encoding="utf-8")
        product = PRODUCT.read_text(encoding="utf-8")
        technical = TECHNICAL.read_text(encoding="utf-8")

        for doc in (readme, product, technical):
            self.assertIn(".myagent", doc)
            self.assertIn("MyAgent-Setup.exe", doc)
            self.assertIn("标题", doc)
        self.assertIn("sessions.py", readme)
        self.assertIn("build_installer.py", readme)
        self.assertIn("sessions.py", technical)
        self.assertIn("/api/sessions", technical)


if __name__ == "__main__":
    unittest.main()

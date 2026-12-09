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


if __name__ == "__main__":
    unittest.main()

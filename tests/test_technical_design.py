"""校验技术文档的完整性和关键技术约束。"""

from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
DOCUMENT = ROOT / "docs" / "technical-design.md"


class TechnicalDesignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.content = DOCUMENT.read_text(encoding="utf-8")

    def test_document_has_expected_title(self):
        self.assertTrue(DOCUMENT.is_file())
        self.assertTrue(self.content.startswith("# MyAgent 技术文档"))

    def test_document_describes_agent_loop_and_thinking(self):
        for step in (
            "流式调用 DeepSeek",
            "模型请求工具",
            "本地执行工具",
            "reasoning_content",
            "THINKING_SUMMARY_CHUNK_CHARS",
        ):
            self.assertIn(step, self.content)

    def test_document_contains_confirmed_stack(self):
        for selection in (
            "Python 3.11+",
            "FastAPI",
            "Uvicorn",
            "Pydantic",
            "OpenAI Python SDK",
            "原生 HTML + CSS + JavaScript",
            "Server-Sent Events（SSE）",
            "pywebview",
            "PyInstaller",
        ):
            self.assertIn(selection, self.content)

    def test_document_defines_all_builtin_tools(self):
        for tool in ("read_file", "write_file", "list_files", "run_command"):
            self.assertIn(f"`{tool}`", self.content)

    def test_document_defines_required_api_routes_and_sse_events(self):
        for route in (
            "`/`",
            "`/api/state`",
            "`/api/tasks`",
            "`/api/tasks/{task_id}/events`",
            "`/api/tasks/{task_id}/stop`",
            "`/api/sessions`",
            "`/api/sessions/{session_id}/select`",
            "`/api/sessions/{session_id}`",
        ):
            self.assertIn(route, self.content)
        for event in (
            "task.state",
            "session.title_updated",
            "model.thinking.summary",
            "model.message",
            "tool.started",
            "tool.finished",
            "task.completed",
            "task.failed",
            "task.stopped",
        ):
            self.assertIn(f"`{event}`", self.content)

    def test_document_covers_persistence_markdown_cache_and_installer(self):
        for snippet in (
            "sessions.py",
            "generate_title",
            "markdown.js",
            "NoCacheStaticFiles",
            "Cache-Control: no-store",
            "resource_root()",
            "data_root()",
            "user_home_dir()",
            "config.json",
            "create_file_dialog",
            "MyAgent-Setup.exe",
            "Uninstall.exe",
        ):
            self.assertIn(snippet, self.content)

    def test_document_preserves_security_and_control_boundaries(self):
        for boundary in (
            "pending → running → completed",
            "停止操作幂等",
            "默认绑定 `127.0.0.1`",
            "工作目录内",
            "符号链接",
            "`DEEPSEEK_API_KEY`",
            "不进入前端、HTTP 响应、日志或安装包载荷",
        ):
            self.assertIn(boundary, self.content)


if __name__ == "__main__":
    unittest.main()

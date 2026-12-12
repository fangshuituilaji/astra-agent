"""校验 MVP 技术文档的完整性和关键约束。"""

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
        self.assertTrue(self.content.startswith("# MyAgent MVP 技术文档"))

    def test_document_describes_minimal_agent_loop(self):
        for step in ("调用 DeepSeek", "模型请求工具", "本地执行工具", "结果回传模型"):
            self.assertIn(step, self.content)

    def test_document_contains_confirmed_stack(self):
        for selection in ("Python 3.11+", "FastAPI", "Uvicorn", "Pydantic", "OpenAI Python SDK", "原生 HTML + CSS + JavaScript", "Server-Sent Events（SSE）"):
            self.assertIn(selection, self.content)

    def test_document_defines_all_mvp_tools(self):
        for tool in ("read_file", "write_file", "list_files", "run_command"):
            self.assertIn(f"`{tool}`", self.content)

    def test_document_defines_required_api_routes(self):
        for route in ("`/`", "`/api/state`", "`/api/tasks`", "`/api/tasks/{task_id}/events`", "`/api/tasks/{task_id}/stop`"):
            self.assertIn(route, self.content)

    def test_document_defines_sse_event_types(self):
        for event in ("task.state", "model.message", "tool.started", "tool.finished", "task.completed", "task.failed", "task.stopped"):
            self.assertIn(f"`{event}`", self.content)

    def test_document_includes_task_states_and_stop_control(self):
        self.assertIn("pending → running → completed", self.content)
        self.assertIn("停止操作是幂等的", self.content)
        self.assertIn("用户始终可以手动停止任务", self.content)

    def test_document_preserves_workspace_security_boundary(self):
        for boundary in ("默认绑定 `127.0.0.1`", "限制在当前工作目录内", "对符号链接进行真实路径检查", "禁止交互式命令"):
            self.assertIn(boundary, self.content)

    def test_document_keeps_api_key_in_environment(self):
        self.assertIn("`DEEPSEEK_API_KEY`", self.content)
        self.assertIn("密钥不提供默认值", self.content)
        self.assertIn("密钥不出现在前端、响应或日志中", self.content)

    def test_document_keeps_mvp_scope_limited(self):
        for deferred_feature in ("跨会话长期记忆", "上下文压缩", "中断任务恢复"):
            self.assertIn(deferred_feature, self.content)
        self.assertIn(".myagent", self.content)
        self.assertIn("MyAgent-Setup.exe", self.content)


if __name__ == "__main__":
    unittest.main()

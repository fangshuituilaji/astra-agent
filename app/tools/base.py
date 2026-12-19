"""工具基础设施：执行上下文与结构化错误。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.attachments import AttachmentStore
    from app.background_jobs import BackgroundJobManager
    from app.skills import SkillManager
    from app.subagents import SubAgentManager, SubAgentModelFactory
    from app.tasks import Session, TaskRecord


@dataclass
class ToolContext:
    """一次工具调用可访问的运行时信息。"""

    workspace: str
    task: "TaskRecord | None" = None
    session: "Session | None" = None
    tool_call_id: str = ""
    job_manager: "BackgroundJobManager | None" = None
    attachment_store: "AttachmentStore | None" = None
    subagent_manager: "SubAgentManager | None" = None
    subagent_model_factory: "SubAgentModelFactory | None" = None
    skill_manager: "SkillManager | None" = None


class ToolError(Exception):
    """可安全回传模型和界面的工具错误。"""

    def __init__(self, code: str, message: str, data: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data or {}

"""API 与工具共用的数据结构。"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


PROMPT_MAX_LENGTH = 20_000
WORKSPACE_MAX_LENGTH = 1_000
SESSION_TITLE_MAX_LENGTH = 60
MAX_TASK_ATTACHMENTS = 6

PERMISSION_MODE_AUTO = "auto"
PERMISSION_MODE_BYPASS = "bypass"
PERMISSION_MODES = (PERMISSION_MODE_AUTO, PERMISSION_MODE_BYPASS)


class TaskState(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    STOPPED = "stopped"

    @property
    def is_terminal(self) -> bool:
        return self in (TaskState.COMPLETED, TaskState.FAILED, TaskState.STOPPED)


class TaskCreateRequest(BaseModel):
    prompt: str = Field(default="", max_length=PROMPT_MAX_LENGTH)
    workspace: str = Field(min_length=1, max_length=WORKSPACE_MAX_LENGTH)
    attachments: list[str] = Field(default_factory=list, max_length=MAX_TASK_ATTACHMENTS)
    session_id: str | None = Field(default=None, max_length=64)
    new_session: bool = False

    @field_validator("prompt")
    @classmethod
    def strip_prompt(cls, value: str) -> str:
        return value.strip()

    @field_validator("session_id")
    @classmethod
    def normalize_session_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("workspace")
    @classmethod
    def workspace_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("工作目录不能为空。")
        return cleaned

    @field_validator("attachments")
    @classmethod
    def clean_attachments(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            text = str(item or "").strip()
            if text and text not in cleaned:
                cleaned.append(text)
        return cleaned

    @model_validator(mode="after")
    def require_prompt_or_attachments(self) -> "TaskCreateRequest":
        if not self.prompt and not self.attachments:
            raise ValueError("任务内容不能为空。")
        return self


class TaskSteerRequest(BaseModel):
    """任务运行中用户追加新消息（中断当前请求并保留上下文缓存继续执行）。"""

    prompt: str = Field(default="", max_length=PROMPT_MAX_LENGTH)
    attachments: list[str] = Field(default_factory=list, max_length=MAX_TASK_ATTACHMENTS)

    @field_validator("prompt")
    @classmethod
    def strip_prompt(cls, value: str) -> str:
        return value.strip()

    @field_validator("attachments")
    @classmethod
    def clean_attachments(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            text = str(item or "").strip()
            if text and text not in cleaned:
                cleaned.append(text)
        return cleaned

    @model_validator(mode="after")
    def require_prompt_or_attachments(self) -> "TaskSteerRequest":
        if not self.prompt and not self.attachments:
            raise ValueError("消息内容不能为空。")
        return self


class SessionRenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=SESSION_TITLE_MAX_LENGTH)

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("会话标题不能为空。")
        return cleaned


class ModelSelectionRequest(BaseModel):
    session_id: str | None = Field(default=None, max_length=64)
    main_model: str | None = Field(default=None, max_length=200)
    main_source: Literal["magpie", "direct"] | None = None
    reasoning_effort: str | None = Field(default=None, max_length=32)
    compaction_mode: Literal["follow", "custom"] | None = None
    compaction_model: str | None = Field(default=None, max_length=200)
    compaction_source: Literal["magpie", "direct"] | None = None
    title_mode: Literal["follow", "custom"] | None = None
    title_model: str | None = Field(default=None, max_length=200)
    title_source: Literal["magpie", "direct"] | None = None

    @field_validator("session_id")
    @classmethod
    def normalize_optional_session_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("main_model", "compaction_model", "title_model")
    @classmethod
    def strip_optional_model(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip()

    @field_validator("reasoning_effort")
    @classmethod
    def normalize_optional_effort(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip().lower()


class SkillToggleRequest(BaseModel):
    """启用或禁用指定技能的请求体。"""

    enabled: bool


class ToolCallRequest(BaseModel):
    """模型请求调用某个工具。"""

    id: str
    name: str
    arguments: str = "{}"


class ToolError(BaseModel):
    code: str
    message: str


class ToolResult(BaseModel):
    ok: bool
    data: dict[str, Any] = Field(default_factory=dict)
    error: ToolError | None = None
    duration_ms: int = 0


class McpServerPayload(BaseModel):
    """新增/更新 MCP Server 请求体（兼容标准 mcpServers 字段）。"""

    model_config = ConfigDict(extra="ignore")

    server_id: str | None = Field(default=None, max_length=128)
    transport: str | None = Field(default=None, max_length=32)
    type: str | None = Field(default=None, max_length=32)
    command: str | None = Field(default=None, max_length=1000)
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    cwd: str | None = Field(default=None, max_length=1000)
    url: str | None = Field(default=None, max_length=2000)
    headers: dict[str, str] = Field(default_factory=dict)
    enabled: bool | None = None
    disabled: bool | None = None
    disabled_tools: list[str] = Field(default_factory=list)
    timeout_seconds: float | None = Field(default=None, ge=0.1, le=600.0)

    @field_validator("server_id", "transport", "type", "command", "cwd", "url")
    @classmethod
    def strip_optional_str(cls, value: str | None, info: Any) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if info.field_name in ("command", "cwd", "url"):
            while (
                len(cleaned) >= 2
                and cleaned[0] == cleaned[-1]
                and cleaned[0] in ('"', "'")
            ):
                cleaned = cleaned[1:-1].strip()
        return cleaned or None

    @field_validator("args", "disabled_tools", mode="before")
    @classmethod
    def coerce_str_list(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("参数必须是字符串列表。")
        return [str(item) for item in value if item is not None]

    @field_validator("env", "headers", mode="before")
    @classmethod
    def coerce_str_dict(cls, value: Any) -> dict[str, str]:
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise ValueError("参数必须是键值对对象。")
        return {
            str(k).strip(): str(v)
            for k, v in value.items()
            if str(k).strip() and v is not None
        }


class McpServerToggleRequest(BaseModel):
    enabled: bool


class McpImportRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    mcpServers: dict[str, Any] | None = None
    raw_json: str | None = None
    overwrite: bool = True


class McpPromptGetRequest(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)

    @field_validator("arguments", mode="before")
    @classmethod
    def coerce_args_dict(cls, value: Any) -> dict[str, Any]:
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise ValueError("arguments 必须是对象。")
        return value


class CompactionConfigPayload(BaseModel):
    """上下文自动压缩配置请求体。"""

    model_config = ConfigDict(extra="ignore")

    enabled: bool = True
    mode: Literal["ratio", "tokens"] = "ratio"
    ratio_percent: int = Field(default=50, ge=1, le=100)
    max_tokens: int = Field(default=512000, ge=1, le=10_000_000)


class SessionCompactRequest(BaseModel):
    """手动触发上下文压缩（/compact）请求体。"""

    model_config = ConfigDict(extra="ignore")

    instructions: str | None = Field(default=None, max_length=2000)


class PermissionModeRequest(BaseModel):
    """切换指定会话的权限模式请求体。"""

    model_config = ConfigDict(extra="ignore")

    permission_mode: Literal["auto", "bypass"]
    confirmed: bool = False


class DefaultPermissionConfigRequest(BaseModel):
    """更新新会话默认权限模式请求体。"""

    model_config = ConfigDict(extra="ignore")

    default_permission_mode: Literal["auto", "bypass"]
    confirmed: bool = False

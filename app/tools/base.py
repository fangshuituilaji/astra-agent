from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.schemas import PERMISSION_MODE_AUTO, PERMISSION_MODE_BYPASS

if TYPE_CHECKING:
    from app.attachments import AttachmentStore
    from app.background_jobs import BackgroundJobManager
    from app.skills import SkillManager
    from app.subagents import SubAgentManager, SubAgentModelFactory
    from app.tasks import Session, TaskRecord
    from app.tools.registry import ToolRegistry


@dataclass
class ToolContext:
    workspace: str
    task: "TaskRecord | None" = None
    session: "Session | None" = None
    tool_call_id: str = ""
    permission_mode: str = PERMISSION_MODE_AUTO
    job_manager: "BackgroundJobManager | None" = None
    attachment_store: "AttachmentStore | None" = None
    subagent_manager: "SubAgentManager | None" = None
    subagent_model_factory: "SubAgentModelFactory | None" = None
    skill_manager: "SkillManager | None" = None
    subagent_registry: "ToolRegistry | None" = None


def is_bypass_permissions(ctx: ToolContext | None) -> bool:
    return (
        ctx is not None
        and getattr(ctx, "permission_mode", PERMISSION_MODE_AUTO) == PERMISSION_MODE_BYPASS
    )


class ToolError(Exception):
    def __init__(self, code: str, message: str, data: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data or {}


def coerce_optional_int(value: Any) -> Any:
    if isinstance(value, str) and value.strip().lower() in {"", "none", "null", "nil", "undefined"}:
        return None
    return value


def truncate_utf8_bytes(text: str, max_bytes: int) -> str:
    if max_bytes <= 0:
        return ""
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    cut = encoded[:max_bytes]
    while cut:
        try:
            return cut.decode("utf-8")
        except UnicodeDecodeError as exc:
            cut = cut[: exc.start]
    return ""


def extract_tool_images(
    tool_name: str, data: dict[str, Any] | None
) -> list[dict[str, Any]]:
    if not isinstance(data, dict):
        return []
    images: list[dict[str, Any]] = []
    if (
        tool_name == "read_file"
        and data.get("kind") == "image"
        and data.get("attachment_id")
    ):
        att_id = str(data["attachment_id"])
        images.append(
            {
                "id": att_id,
                "filename": data.get("filename") or data.get("path") or "image",
                "path": data.get("path") or "",
                "mime_type": data.get("mime_type") or "image/png",
                "size_bytes": data.get("size_bytes") or 0,
                "width": data.get("width"),
                "height": data.get("height"),
                "url": data.get("url") or f"/api/attachments/{att_id}",
            }
        )
    raw_images = data.get("images")
    if isinstance(raw_images, list):
        for item in raw_images:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            att_id = str(item["id"])
            images.append(
                {
                    "id": att_id,
                    "filename": item.get("filename") or item.get("path") or "image",
                    "path": item.get("path") or item.get("filename") or "image",
                    "mime_type": item.get("mime_type") or "image/png",
                    "size_bytes": item.get("size_bytes") or 0,
                    "width": item.get("width"),
                    "height": item.get("height"),
                    "url": item.get("url") or f"/api/attachments/{att_id}",
                }
            )
    return images

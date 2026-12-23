"""Skills 渐进式披露工具：按需读取 SKILL.md 源文件与技能根目录内附带资源。"""

from __future__ import annotations

import os
from typing import Any

from pydantic import BaseModel, Field

from app.skills import (
    MAX_SKILL_FILE_BYTES,
    SkillManager,
    read_bounded_skill_text,
    resolve_skill_resource_path,
)
from app.tools.base import ToolContext, ToolError, is_bypass_permissions
from app.tools.registry import ToolSpec


class LoadSkillArgs(BaseModel):
    name: str = Field(
        min_length=1,
        max_length=200,
        description="要加载的技能名称（对应系统提示词中列出的 Skill name）。",
    )


class ReadSkillResourceArgs(BaseModel):
    name: str = Field(
        min_length=1,
        max_length=200,
        description="目标技能名称。",
    )
    path: str = Field(
        min_length=1,
        max_length=1_000,
        description="相对该技能根目录的资源文件路径（如 references/ooxml-pitfalls.md 或 scripts/run.py）。",
    )


def _require_active_skill(params_name: str, ctx: ToolContext):
    manager = ctx.skill_manager or SkillManager()
    cleaned = (params_name or "").strip()
    if not cleaned:
        raise ToolError("invalid_arguments", "技能名称不能为空。")
    skill = manager.get_skill(cleaned, workspace=ctx.workspace)
    if skill is None:
        raise ToolError(
            "skill_not_found",
            f"未找到名为 `{cleaned}` 的技能。",
            {"name": cleaned},
        )
    if skill.error:
        raise ToolError(
            "skill_invalid",
            f"技能 `{cleaned}` 解析异常，无法使用：{skill.error}",
            {"name": cleaned},
        )
    if not skill.enabled:
        raise ToolError(
            "skill_disabled",
            f"技能 `{cleaned}` 已被禁用，无法加载。",
            {"name": cleaned},
        )
    return skill


async def load_skill(params: LoadSkillArgs, ctx: ToolContext) -> dict[str, Any]:
    skill = _require_active_skill(params.name, ctx)
    try:
        content, encoding, size_bytes, truncated = read_bounded_skill_text(
            skill.skill_md_path, max_bytes=MAX_SKILL_FILE_BYTES
        )
    except OSError as exc:
        raise ToolError(
            "io_error",
            f"读取 SKILL.md 失败：{exc.strerror or type(exc).__name__}",
            {"name": skill.name},
        ) from exc

    return {
        "name": skill.name,
        "scope": skill.scope,
        "description": skill.description,
        "content": content,
        "encoding": encoding,
        "size_bytes": size_bytes,
        "truncated": truncated,
        "resources": list(skill.resources),
    }


async def read_skill_resource(
    params: ReadSkillResourceArgs, ctx: ToolContext
) -> dict[str, Any]:
    skill = _require_active_skill(params.name, ctx)
    resolved_path, rel_display = resolve_skill_resource_path(
        skill,
        params.path,
        bypass_permissions=is_bypass_permissions(ctx),
    )

    if os.path.isdir(resolved_path):
        raise ToolError(
            "not_a_file",
            "目标路径是目录，无法按文件读取。",
            {"name": skill.name, "path": rel_display},
        )
    if not os.path.isfile(resolved_path):
        raise ToolError(
            "path_not_found",
            "技能资源文件不存在。",
            {"name": skill.name, "path": rel_display},
        )

    try:
        content, encoding, size_bytes, truncated = read_bounded_skill_text(
            resolved_path, max_bytes=MAX_SKILL_FILE_BYTES
        )
    except OSError as exc:
        raise ToolError(
            "io_error",
            f"读取技能资源失败：{exc.strerror or type(exc).__name__}",
            {"name": skill.name, "path": rel_display},
        ) from exc

    return {
        "name": skill.name,
        "scope": skill.scope,
        "path": rel_display,
        "content": content,
        "encoding": encoding,
        "size_bytes": size_bytes,
        "truncated": truncated,
    }


LOAD_SKILL_SPEC = ToolSpec(
    name="load_skill",
    description=(
        "按需读取指定已启用 Skill 的完整 SKILL.md 源文件指令与附带资源文件清单（不预读资源正文）。"
        "当任务匹配系统提示词中某技能的 description 或用户通过 `/技能名` 指定时调用。"
    ),
    args_model=LoadSkillArgs,
    handler=load_skill,
)

READ_SKILL_RESOURCE_SPEC = ToolSpec(
    name="read_skill_resource",
    description=(
        "只读读取指定已启用 Skill 根目录内的附带文本资源（如 references/、scripts/、assets/ 下的文件）；"
        "支持读取全局技能文件，严格限制在该技能根目录内并禁止访问 .env，单文件上限 "
        f"{MAX_SKILL_FILE_BYTES} 字节。"
    ),
    args_model=ReadSkillResourceArgs,
    handler=read_skill_resource,
)

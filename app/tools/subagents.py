"""子 Agent 派发与状态查询工具：仅暴露给主模型，由主模型自主定义子 Agent 模型与任务。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.model import ModelError
from app.subagents import MAX_SUBAGENT_WAIT_SECONDS, SubAgentStopped
from app.tools.base import ToolContext, ToolError
from app.tools.registry import ToolSpec


class RunSubAgentArgs(BaseModel):
    task: str = Field(
        min_length=1,
        max_length=10_000,
        description="交给子 Agent 的明确任务目标、背景上下文与期望输出。",
    )
    name: str | None = Field(
        default=None,
        max_length=60,
        description="可选：子 Agent 角色或简短名称（如“代码检索”“测试验证”），用于在「任务」视图展示进展。",
    )
    model: str | None = Field(
        default=None,
        max_length=200,
        description="可选：由主模型为该子 Agent 定义的模型 ID（从系统提示词提供的可用模型列表中选择）；留空则沿用当前主模型。",
    )
    reasoning_effort: str | None = Field(
        default=None,
        max_length=32,
        description="可选：为该子 Agent 指定的思考强度（如 none / low / medium / high / xhigh / max）；留空使用该模型默认强度。",
    )
    system_prompt: str | None = Field(
        default=None,
        max_length=4_000,
        description="可选：附加给子 Agent 的角色约束或输出规范。",
    )
    background: bool = Field(
        default=False,
        description="是否后台异步运行并立即返回 subagent_id（随后用 subagent_status 查询/等待）；默认 false 等待完成并返回结果。",
    )

    @field_validator("task")
    @classmethod
    def task_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("子 Agent 任务描述不能为空。")
        return cleaned

    @field_validator("name", "model", "reasoning_effort", "system_prompt")
    @classmethod
    def clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class SubAgentStatusArgs(BaseModel):
    subagent_id: str | None = Field(
        default=None,
        max_length=64,
        description="要查询的子 Agent ID；留空则列出当前会话全部子 Agent 状态与进展。",
    )
    wait_seconds: float = Field(
        default=0.0,
        ge=0.0,
        le=MAX_SUBAGENT_WAIT_SECONDS,
        description="可选：当指定 subagent_id 且仍在运行时，等待其结束或超时的秒数（0 表示立即返回）。",
    )


async def run_subagent_tool(args: RunSubAgentArgs, ctx: ToolContext) -> dict[str, Any]:
    manager = ctx.subagent_manager
    factory = ctx.subagent_model_factory
    if manager is None or factory is None or ctx.task is None or ctx.session is None:
        raise ToolError("subagent_unavailable", "当前运行环境不支持调用子 Agent。")

    try:
        record = manager.spawn(
            parent_task=ctx.task,
            session=ctx.session,
            tool_call_id=ctx.tool_call_id,
            name=args.name or "子 Agent",
            prompt=args.task,
            workspace=ctx.workspace,
            model_factory=factory,
            model=args.model,
            reasoning_effort=args.reasoning_effort,
            system_prompt=args.system_prompt,
            background=args.background,
            registry=ctx.subagent_registry,
        )
    except ValueError as exc:
        raise ToolError("invalid_subagent_model", str(exc)) from exc
    except ModelError as exc:
        raise ToolError("subagent_model_error", exc.message) from exc
    except SubAgentStopped as exc:
        raise ToolError("stopped", str(exc) or "任务已停止。") from exc
    except RuntimeError as exc:
        raise ToolError("subagent_limit", str(exc)) from exc

    if args.background:
        return {
            "subagent_id": record.subagent_id,
            "name": record.name,
            "model": record.model,
            "model_display": record.model_display,
            "reasoning_effort": record.reasoning_effort,
            "background": True,
            "status": record.status,
            "current_step": record.current_step,
            "uses_summary_model": False,
            "user_modifiable": False,
            "note": "子 Agent 已在后台启动，用户可在「任务」视图实时查看进展；请使用 subagent_status 查询或等待其最终结果。",
        }

    await manager.wait(record.subagent_id, wait_seconds=None)
    snapshot = record.detail_snapshot()
    if record.status == "failed":
        raise ToolError(
            "subagent_failed",
            record.error or "子 Agent 执行失败。",
            data={
                "subagent_id": record.subagent_id,
                "name": record.name,
                "model": record.model,
                "model_display": record.model_display,
                "reasoning_effort": record.reasoning_effort,
                "status": record.status,
                "tool_count": record.tool_count,
                "turns": record.turns,
                "elapsed_seconds": record.elapsed_seconds,
            },
        )
    if record.status == "stopped":
        raise ToolError(
            "stopped",
            record.error or "子 Agent 已停止。",
            data={
                "subagent_id": record.subagent_id,
                "name": record.name,
                "model": record.model,
                "model_display": record.model_display,
                "status": record.status,
            },
        )
    return {
        "subagent_id": snapshot["subagent_id"],
        "name": snapshot["name"],
        "model": snapshot["model"],
        "model_display": snapshot["model_display"],
        "reasoning_effort": snapshot["reasoning_effort"],
        "background": False,
        "status": snapshot["status"],
        "result": snapshot["result"],
        "turns": snapshot["turns"],
        "tool_count": snapshot["tool_count"],
        "elapsed_seconds": snapshot["elapsed_seconds"],
        "uses_summary_model": False,
        "user_modifiable": False,
    }


async def subagent_status_tool(
    args: SubAgentStatusArgs, ctx: ToolContext
) -> dict[str, Any]:
    manager = ctx.subagent_manager
    if manager is None:
        raise ToolError("subagent_unavailable", "当前运行环境不支持查询子 Agent。")

    if not args.subagent_id:
        items = manager.list_for_session(ctx.session, max_finished_age_seconds=None)
        return {
            "subagents": items,
            "total": len(items),
            "running": sum(
                1 for item in items if item.get("status") in ("pending", "running")
            ),
        }

    if args.wait_seconds > 0:
        await manager.wait(args.subagent_id, wait_seconds=args.wait_seconds)
    detail = manager.get_detail(args.subagent_id, session=ctx.session)
    if detail is None:
        raise ToolError("subagent_not_found", f"子 Agent 不存在：{args.subagent_id}")

    recent_tools = [
        {
            "name": entry.get("name"),
            "status": entry.get("status"),
            "duration_ms": entry.get("duration_ms"),
        }
        for entry in (detail.get("transcript") or [])
        if entry.get("kind") == "tool"
    ][-10:]
    return {
        "subagent_id": detail["subagent_id"],
        "name": detail["name"],
        "model": detail["model"],
        "model_display": detail["model_display"],
        "reasoning_effort": detail.get("reasoning_effort"),
        "status": detail["status"],
        "current_step": detail.get("current_step") or "",
        "turns": detail.get("turns", 0),
        "tool_count": detail.get("tool_count", 0),
        "elapsed_seconds": detail.get("elapsed_seconds", 0.0),
        "result": detail.get("result") or "",
        "error": detail.get("error"),
        "recent_tools": recent_tools,
        "uses_summary_model": False,
        "user_modifiable": False,
    }


RUN_SUBAGENT_SPEC = ToolSpec(
    name="run_subagent",
    description=(
        "自主派发一个独立的子 Agent 完成指定子任务。你可以为其自由定义使用的模型（model）与思考强度（reasoning_effort）；"
        "子 Agent 拥有与主 Agent 相同的本地文件与命令工具能力，执行过程实时展示在「任务」视图中（对用户只读、不可修改，且不使用思考摘要模型）。"
        "可同步等待结果，或设 background=true 后台运行并通过 subagent_status 查询。"
    ),
    args_model=RunSubAgentArgs,
    handler=run_subagent_tool,
)

SUBAGENT_STATUS_SPEC = ToolSpec(
    name="subagent_status",
    description="查询当前会话中子 Agent 的实时状态、执行步骤、工具统计与最终结果；传入 subagent_id 与 wait_seconds 可等待后台子 Agent 完成。",
    args_model=SubAgentStatusArgs,
    handler=subagent_status_tool,
)

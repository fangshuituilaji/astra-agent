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
        description="是否后台异步运行并立即返回 subagent_id（完成后会自动通知/唤醒主 Agent 汇总，无需反复轮询）；默认 false 等待完成并返回结果。",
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


class StopSubAgentArgs(BaseModel):
    subagent_id: str | None = Field(
        default=None,
        max_length=64,
        description="要停止的子 Agent ID（例如 sub_xxxxxxxxxx）；留空或填 all 则停止当前会话中全部运行中的子 Agent。",
    )

    @field_validator("subagent_id")
    @classmethod
    def clean_subagent_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned or cleaned.lower() in ("all", "*"):
            return None
        return cleaned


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
            permission_mode=ctx.permission_mode,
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
            "permission_mode": record.permission_mode,
            "status": record.status,
            "current_step": record.current_step,
            "uses_summary_model": False,
            "user_modifiable": False,
            "note": (
                "子 Agent 已在后台启动，用户可在「任务」视图实时查看进展。"
                "执行完成后系统会自动将结果通知并唤醒主 Agent，你无需循环轮询 subagent_status，"
                "可先向用户简要说明当前派发情况并直接结束本轮回复；仅当需要查看即时进展或取消时，"
                "再调用 subagent_status 或 stop_subagent。"
            ),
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
        running_count = sum(
            1 for item in items if item.get("status") in ("pending", "running")
        )
        payload: dict[str, Any] = {
            "subagents": items,
            "total": len(items),
            "running": running_count,
        }
        if running_count > 0:
            payload["note"] = (
                "仍有后台子 Agent 正在运行；完成后系统会自动通知主 Agent，"
                "无需高频重复轮询。若不再需要其继续，请调用 stop_subagent。"
            )
        return payload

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
    result_payload: dict[str, Any] = {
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
    if detail["status"] in ("pending", "running"):
        result_payload["note"] = (
            "该子 Agent 仍在后台执行中；完成后系统会自动唤醒并通知主 Agent，"
            "不必一直轮询。如需中止请调用 stop_subagent。"
        )
    return result_payload


async def stop_subagent_tool(
    args: StopSubAgentArgs, ctx: ToolContext
) -> dict[str, Any]:
    manager = ctx.subagent_manager
    if manager is None:
        raise ToolError("subagent_unavailable", "当前运行环境不支持停止子 Agent。")

    reason = "子 Agent 已被主 Agent 停止。"
    if args.subagent_id:
        detail = manager.get_detail(args.subagent_id, session=ctx.session)
        if detail is None:
            raise ToolError("subagent_not_found", f"子 Agent 不存在：{args.subagent_id}")
        if detail.get("status") in ("completed", "failed", "stopped"):
            has_running_jobs = manager.has_running_jobs(detail["subagent_id"])
            stopped_jobs = (
                await manager.stop_remaining_jobs(detail["subagent_id"])
                if has_running_jobs
                else []
            )
            items = manager.list_for_session(ctx.session, max_finished_age_seconds=None)
            running_remaining = sum(
                1 for item in items if item.get("status") in ("pending", "running")
            )
            return {
                "stopped_ids": [],
                "stopped_names": [],
                "stopped_job_ids": stopped_jobs,
                "already_terminal": [detail["subagent_id"]],
                "stopped_count": 0,
                "running": running_remaining,
                "message": (
                    f"子 Agent {detail['name']}（{detail['subagent_id']}）已处于终态，已停止其残留后台任务。"
                    if stopped_jobs
                    else f"子 Agent {detail['name']}（{detail['subagent_id']}）已处于终态（{detail['status']}），无需重复停止。"
                ),
            }
        stopped = await manager.stop_subagent(
            args.subagent_id, reason=reason, stop_jobs=True
        )
        items = manager.list_for_session(ctx.session, max_finished_age_seconds=None)
        running_remaining = sum(
            1 for item in items if item.get("status") in ("pending", "running")
        )
        stopped_jobs = list(stopped._stopped_job_ids) if stopped is not None else []
        return {
            "stopped_ids": [stopped.subagent_id] if stopped is not None else [],
            "stopped_names": [stopped.name] if stopped is not None else [],
            "stopped_job_ids": stopped_jobs,
            "already_terminal": [],
            "stopped_count": 1 if stopped is not None else 0,
            "running": running_remaining,
            "status": stopped.status if stopped is not None else "stopped",
            "message": (
                f"已停止子 Agent {stopped.name}（{stopped.subagent_id}）。"
                if stopped is not None
                else "子 Agent 已停止。"
            ),
        }

    session_id = ctx.session.id if ctx.session is not None else ""
    active_ids_before = {
        item["subagent_id"]
        for item in manager.list_for_session(ctx.session, max_finished_age_seconds=None)
        if item.get("status") in ("pending", "running")
    }
    if session_id:
        stopped_records = await manager.stop_for_session(
            session_id, reason=reason, stop_jobs=True
        )
    else:
        await manager.stop_all()
        stopped_records = []
    active_stopped = [
        item for item in stopped_records if item.subagent_id in active_ids_before
    ]
    stopped_ids = [item.subagent_id for item in active_stopped]
    stopped_names = [item.name for item in active_stopped]
    stopped_job_ids: list[str] = []
    for item in stopped_records:
        for jid in item._stopped_job_ids:
            if jid not in stopped_job_ids:
                stopped_job_ids.append(jid)
    running_left = sum(
        1
        for item in manager.list_for_session(ctx.session, max_finished_age_seconds=None)
        if item.get("status") in ("pending", "running")
    )
    return {
        "stopped_ids": stopped_ids,
        "stopped_names": stopped_names,
        "stopped_job_ids": stopped_job_ids,
        "already_terminal": [],
        "stopped_count": len(stopped_ids),
        "running": running_left,
        "message": (
            f"已停止当前会话全部 {len(stopped_ids)} 个运行中的子 Agent。"
            if stopped_ids
            else (
                f"已清理 {len(stopped_job_ids)} 个遗留后台任务，当前无运行中的子 Agent。"
                if stopped_job_ids
                else "当前会话没有正在运行的子 Agent。"
            )
        ),
    }


RUN_SUBAGENT_SPEC = ToolSpec(
    name="run_subagent",
    description=(
        "自主派发一个独立的子 Agent 完成指定子任务。你可以为其自由定义使用的模型（model）与思考强度（reasoning_effort）；"
        "子 Agent 拥有与主 Agent 相同的本地文件与命令工具能力，执行过程实时展示在「任务」视图中（对用户只读、不可修改，且不调用压缩或标题辅助模型）。"
        "可同步等待结果，或设 background=true 后台运行（完成后会自动通知唤醒主 Agent，也可随时用 subagent_status 查询或 stop_subagent 停止）。"
    ),
    args_model=RunSubAgentArgs,
    handler=run_subagent_tool,
)

SUBAGENT_STATUS_SPEC = ToolSpec(
    name="subagent_status",
    description="查询当前会话中子 Agent 的实时状态、执行步骤、工具统计与最终结果；传入 subagent_id 与 wait_seconds 可短暂等待后台子 Agent。",
    args_model=SubAgentStatusArgs,
    handler=subagent_status_tool,
)

STOP_SUBAGENT_SPEC = ToolSpec(
    name="stop_subagent",
    description="立即停止指定或当前会话中全部正在运行的子 Agent（含其正在执行的工具进程与关联后台命令），并清理已结束子 Agent 遗留的后台任务。",
    args_model=StopSubAgentArgs,
    handler=stop_subagent_tool,
)

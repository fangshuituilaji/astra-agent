"""子 Agent 运行引擎与进展管理：由主模型自主定义模型与任务，只读观测、不调用思考摘要模型。"""

from __future__ import annotations

import asyncio
import contextlib
import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone
import inspect
import json
import logging
import time
from typing import TYPE_CHECKING, Any, Awaitable, Callable, TypeVar
from uuid import uuid4

from app.config import normalize_permission_mode
from app.events import utc_now_iso
from app.model import ModelClient, ModelError
from app.schemas import PERMISSION_MODE_AUTO, PERMISSION_MODE_BYPASS, PERMISSION_MODES, ToolCallRequest
from app.tools.base import ToolContext, extract_tool_images
from app.tools.commands import terminate_process
from app.tools.registry import ToolRegistry, build_subagent_registry

if TYPE_CHECKING:
    from app.attachments import AttachmentStore
    from app.background_jobs import BackgroundJobManager
    from app.mcp import McpManager
    from app.tasks import Session, TaskRecord


logger = logging.getLogger("myagent.subagents")

T = TypeVar("T")
MAX_CONCURRENT_SUBAGENTS = 8
MAX_SUBAGENT_WAIT_SECONDS = 60.0
STREAM_PUBLISH_INTERVAL_SECONDS = 0.25
SUBAGENT_PERSIST_INTERVAL_SECONDS = 2.0
SUBAGENT_FINISHED_TTL_SECONDS = 300.0

SubAgentModelFactory = Callable[
    [str | None, str | None], tuple[ModelClient, dict[str, Any]]
]


class SubAgentStopped(Exception):
    """子 Agent 已被停止（随主任务停止或服务关闭）。"""


def build_subagent_system_prompt(
    workspace: str,
    custom_prompt: str | None = None,
    permission_mode: str = PERMISSION_MODE_AUTO,
) -> str:
    mode = normalize_permission_mode(permission_mode)
    boundary_rule = (
        "2. 当前继承主会话的 Bypass Permission（无限制）权限模式：read_file、write_file、list_files "
        "可访问当前工作目录外的本地绝对/父级路径，run_command 可通过可选 cwd 参数在任意已存在目录中执行命令。\n"
        if mode == PERMISSION_MODE_BYPASS
        else "2. 文件路径优先使用相对工作目录的路径；所有操作都限制在当前工作目录内。\n"
    )
    base = (
        "你是 Astra 派发的子 Agent，负责在指定工作目录内独立完成主 Agent 分配的子任务。\n"
        f"当前工作目录：{workspace}\n\n"
        "工作规则：\n"
        "1. 使用提供的工具读取文件（支持文本与常见图片）、写入文件、列出目录或执行命令，不要编造工具结果。\n"
        f"{boundary_rule}"
        "3. 普通短命令直接调用 run_command 执行；长耗时命令可使用 run_command(background=true) 并用 command_status / stop_command 管理；不要执行需要交互输入的命令。\n"
        "4. 每次工具调用后根据返回结果决定下一步，直至完成任务目标。\n"
        "5. 工具失败时说明可读原因并调整方案或如实汇报。\n"
        "6. 完成后直接用简洁、结构化的中文汇报结果、关键发现与产物路径，方便主 Agent 汇总。"
    )
    extra = (custom_prompt or "").strip()
    if extra:
        return f"{base}\n\n附加角色与约束：\n{extra}"
    return base


def _truncate(text: str, limit: int = 80) -> str:
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def _tool_step_label(name: str, arguments: Any) -> str:
    detail = ""
    if isinstance(arguments, dict):
        if name == "run_command":
            prefix = "[后台] " if arguments.get("background") else ""
            detail = _truncate(prefix + str(arguments.get("command") or ""), 48)
        elif name in ("command_status", "stop_command"):
            detail = _truncate(str(arguments.get("job_id") or "全部后台任务"), 48)
        elif arguments.get("path"):
            detail = _truncate(str(arguments.get("path") or ""), 48)
    return f"正在执行 {name}（{detail}）" if detail else f"正在执行 {name}"


def _parse_iso_timestamp(value: str | None) -> float | None:
    if not value or not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def _is_subagent_expired(
    item: dict[str, Any],
    *,
    now_ts: float,
    max_finished_age_seconds: float,
) -> bool:
    if item.get("status") in ("pending", "running"):
        return False
    ts = (
        _parse_iso_timestamp(item.get("finished_at"))
        or _parse_iso_timestamp(item.get("started_at"))
        or _parse_iso_timestamp(item.get("created_at"))
    )
    if ts is None:
        return False
    return (now_ts - ts) > max_finished_age_seconds


def sanitize_loaded_subagents(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """加载历史会话时清理上次异常退出遗留的子 Agent 运行态。"""
    cleaned: list[dict[str, Any]] = []
    for raw in records:
        if not isinstance(raw, dict):
            continue
        item = copy.deepcopy(raw)
        if not item.get("subagent_id"):
            continue
        if item.get("status") in ("pending", "running"):
            item["status"] = "stopped"
            item["current_step"] = "上次运行已中断"
            item["error"] = item.get("error") or "上次运行已中断。"
            item["finished_at"] = (
                item.get("finished_at")
                or item.get("started_at")
                or item.get("created_at")
                or utc_now_iso()
            )
        transcript = item.get("transcript")
        if isinstance(transcript, list):
            fixed_transcript: list[dict[str, Any]] = []
            for entry in transcript:
                if not isinstance(entry, dict):
                    continue
                if entry.get("kind") == "tool" and entry.get("status") == "running":
                    entry["status"] = "stopped"
                    entry["error"] = {"code": "stopped", "message": "上次运行已中断。"}
                elif entry.get("kind") == "thinking" and entry.get("status") == "streaming":
                    entry["status"] = "stopped"
                fixed_transcript.append(entry)
            item["transcript"] = fixed_transcript
        else:
            item["transcript"] = []
        item["user_modifiable"] = False
        item["uses_summary_model"] = False
        if item.get("permission_mode") not in PERMISSION_MODES:
            item["permission_mode"] = PERMISSION_MODE_AUTO
        cleaned.append(item)
    return cleaned


@dataclass
class _SubAgentToolTask:
    """为子 Agent 工具调用提供独立的前台子进程、后台任务登记与停止信号。"""

    id: str
    workspace: str
    stop_event: asyncio.Event
    current_process: asyncio.subprocess.Process | None = None
    background_job_ids: list[str] = field(default_factory=list)

    def register_background_job(self, job_id: str) -> None:
        cleaned = (job_id or "").strip()
        if cleaned and cleaned not in self.background_job_ids:
            self.background_job_ids.append(cleaned)


@dataclass
class SubAgentRecord:
    """单个子 Agent 的不可变配置、运行状态与只读进展时间线。"""

    subagent_id: str
    parent_task_id: str
    session_id: str
    tool_call_id: str
    name: str
    prompt: str
    workspace: str
    model: str
    model_display: str
    model_source: str = "direct"
    reasoning_effort: str | None = None
    system_prompt: str | None = None
    background: bool = False
    permission_mode: str = PERMISSION_MODE_AUTO
    status: str = "pending"
    created_at: str = field(default_factory=utc_now_iso)
    started_at: str | None = None
    finished_at: str | None = None
    turns: int = 0
    tool_count: int = 0
    current_step: str = "等待启动"
    result: str = ""
    error: str | None = None
    transcript: list[dict[str, Any]] = field(default_factory=list)
    _started_monotonic: float = field(default_factory=time.monotonic, repr=False)
    _finished_monotonic: float | None = field(default=None, repr=False)
    _stop_event: asyncio.Event = field(default_factory=asyncio.Event, repr=False)
    _done_event: asyncio.Event = field(default_factory=asyncio.Event, repr=False)
    _runner_task: asyncio.Task[None] | None = field(default=None, repr=False)
    _tool_task: _SubAgentToolTask | None = field(default=None, repr=False)
    _registry: ToolRegistry | None = field(default=None, repr=False)
    _stop_reason: str | None = field(default=None, repr=False)
    _last_persisted_monotonic: float = field(default=0.0, repr=False)
    _stopped_job_ids: list[str] = field(default_factory=list, repr=False)

    @property
    def is_terminal(self) -> bool:
        return self.status in ("completed", "failed", "stopped")

    @property
    def stop_requested(self) -> bool:
        return self._stop_event.is_set()

    @property
    def elapsed_seconds(self) -> float:
        end = (
            self._finished_monotonic
            if self._finished_monotonic is not None
            else time.monotonic()
        )
        return round(max(0.0, end - self._started_monotonic), 1)

    def request_stop(self, reason: str | None = None) -> None:
        if reason and not self._stop_reason:
            self._stop_reason = reason
        self._stop_event.set()

    def summary_snapshot(self) -> dict[str, Any]:
        return {
            "subagent_id": self.subagent_id,
            "parent_task_id": self.parent_task_id,
            "session_id": self.session_id,
            "tool_call_id": self.tool_call_id,
            "name": self.name,
            "prompt": self.prompt,
            "prompt_preview": _truncate(self.prompt, 120),
            "workspace": self.workspace,
            "model": self.model,
            "model_display": self.model_display,
            "model_source": self.model_source,
            "reasoning_effort": self.reasoning_effort,
            "background": self.background,
            "permission_mode": self.permission_mode,
            "status": self.status,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "elapsed_seconds": self.elapsed_seconds,
            "turns": self.turns,
            "tool_count": self.tool_count,
            "current_step": self.current_step,
            "result_preview": _truncate(self.result, 180) if self.result else "",
            "error": self.error,
            "transcript_count": len(self.transcript),
            "user_modifiable": False,
            "uses_summary_model": False,
        }

    def detail_snapshot(self) -> dict[str, Any]:
        data = self.summary_snapshot()
        data.update(
            {
                "system_prompt": self.system_prompt,
                "result": self.result,
                "transcript": copy.deepcopy(self.transcript),
            }
        )
        return data

    def to_persisted_dict(self) -> dict[str, Any]:
        return self.detail_snapshot()


class SubAgentManager:
    """管理所有由主模型派发的子 Agent：复用主循环工具能力、零摘要模型调用、对用户完全只读。"""

    def __init__(
        self,
        *,
        base_registry: ToolRegistry | None = None,
        job_manager: "BackgroundJobManager | None" = None,
        attachment_store: "AttachmentStore | None" = None,
        mcp_manager: "McpManager | None" = None,
    ) -> None:
        self.base_registry = base_registry or build_subagent_registry()
        self.job_manager = job_manager
        self.attachment_store = attachment_store
        self.mcp_manager = mcp_manager
        self._records: dict[str, SubAgentRecord] = {}
        self.background_finished_handler: (
            Callable[[SubAgentRecord, "TaskRecord", "Session"], Awaitable[None]] | None
        ) = None

    def build_registry(self, registry_override: ToolRegistry | None = None) -> ToolRegistry:
        """构建子 Agent 本次运行使用的工具快照（禁止递归、停用控制及 Skills 读取工具）。"""
        forbidden = (
            "run_subagent",
            "subagent_status",
            "stop_subagent",
            "load_skill",
            "read_skill_resource",
        )
        if registry_override is not None:
            return registry_override.clone(exclude_names=forbidden)
        if self.mcp_manager is not None:
            return self.mcp_manager.augment_registry(
                self.base_registry, exclude_names=forbidden
            )
        return self.base_registry.clone(exclude_names=forbidden)

    def _persist_subagent(
        self,
        session: "Session",
        record: SubAgentRecord,
        *,
        force: bool = False,
    ) -> None:
        """写入内存会话快照，并按节流间隔或关键状态切换落盘，减少大历史会话卡顿。"""
        now = time.monotonic()
        should_persist = force or (
            (now - record._last_persisted_monotonic) >= SUBAGENT_PERSIST_INTERVAL_SECONDS
        )
        session.upsert_subagent(record.to_persisted_dict(), persist=should_persist)
        if should_persist:
            record._last_persisted_monotonic = now

    def _running_count(self) -> int:
        return sum(
            1
            for item in self._records.values()
            if item.status in ("pending", "running")
        )

    @staticmethod
    def _supports_stream_param(stream_fn: Any, param_name: str) -> bool:
        try:
            params = inspect.signature(stream_fn).parameters
        except (TypeError, ValueError):
            return False
        if param_name in params:
            return True
        return any(
            param.kind == inspect.Parameter.VAR_KEYWORD for param in params.values()
        )

    def _hydrate_message_for_api(self, raw: dict[str, Any]) -> dict[str, Any]:
        """与主 Agent 保持一致：将 read_file 读取的图片附件展开为多模态 image_url。"""
        attachments = raw.get("attachments")
        if not attachments or not isinstance(attachments, list):
            return raw
        cleaned = {k: v for k, v in raw.items() if k != "attachments"}
        text = str(cleaned.get("content") or "")
        parts: list[dict[str, Any]] = []
        if text:
            parts.append({"type": "text", "text": text})
        image_count = 0
        if self.attachment_store is not None:
            for item in attachments:
                att_id = str((item or {}).get("id") or "")
                if not att_id:
                    continue
                data_uri = self.attachment_store.to_data_uri(att_id)
                if data_uri:
                    parts.append(
                        {"type": "image_url", "image_url": {"url": data_uri}}
                    )
                    image_count += 1
        if image_count == 0:
            cleaned["content"] = text or "（附带的图片暂不可用）"
            return cleaned
        cleaned["content"] = parts
        return cleaned

    def spawn(
        self,
        *,
        parent_task: "TaskRecord",
        session: "Session",
        tool_call_id: str,
        name: str,
        prompt: str,
        workspace: str,
        model_factory: SubAgentModelFactory,
        model: str | None = None,
        reasoning_effort: str | None = None,
        system_prompt: str | None = None,
        background: bool = False,
        permission_mode: str = PERMISSION_MODE_AUTO,
        registry: ToolRegistry | None = None,
    ) -> SubAgentRecord:
        if self._running_count() >= MAX_CONCURRENT_SUBAGENTS:
            raise RuntimeError(
                f"运行中的子 Agent 已达到并发上限（{MAX_CONCURRENT_SUBAGENTS} 个），请等待部分子 Agent 完成后再派发。"
            )
        if parent_task.stop_requested:
            raise SubAgentStopped("主任务已停止。")

        client, meta = model_factory(model, reasoning_effort)
        subagent_id = f"sub_{uuid4().hex[:10]}"
        resolved_name = (name or "").strip() or "子 Agent"
        resolved_model = str(meta.get("model") or model or "unknown")
        resolved_display = str(meta.get("model_display") or resolved_model)
        resolved_source = str(meta.get("model_source") or "direct")
        resolved_effort = meta.get("reasoning_effort")
        resolved_permission_mode = normalize_permission_mode(permission_mode)

        record = SubAgentRecord(
            subagent_id=subagent_id,
            parent_task_id=parent_task.id,
            session_id=session.id,
            tool_call_id=tool_call_id,
            name=resolved_name,
            prompt=prompt,
            system_prompt=(system_prompt or "").strip() or None,
            workspace=workspace,
            model=resolved_model,
            model_display=resolved_display,
            model_source=resolved_source,
            reasoning_effort=resolved_effort,
            background=bool(background),
            permission_mode=resolved_permission_mode,
            status="pending",
            current_step="准备启动",
        )
        record._tool_task = _SubAgentToolTask(
            id=subagent_id,
            workspace=workspace,
            stop_event=record._stop_event,
        )
        record._registry = self.build_registry(registry)
        self._records[subagent_id] = record
        try:
            self._persist_subagent(session, record, force=True)
        except Exception as exc:
            # 初始化落盘失败时撤销占位，避免留下永不结束的 pending 记录耗尽并发槽位。
            self._records.pop(subagent_id, None)
            session.subagents = [
                item
                for item in session.subagents
                if str(item.get("subagent_id") or "") != subagent_id
            ]
            record.status = "failed"
            record.error = f"子 Agent 初始化保存失败：{type(exc).__name__}"
            record.current_step = "初始化失败"
            record.finished_at = utc_now_iso()
            record._done_event.set()
            raise
        record._runner_task = asyncio.create_task(
            self._run_subagent(record, parent_task, session, client),
            name=f"myagent-subagent-{subagent_id}",
        )

        def _finalize_unstarted_runner(finished: asyncio.Task[None]) -> None:
            if record._done_event.is_set():
                return
            # 协程在首次调度前就被取消或启动失败时，补写终态以释放并发槽位。
            if finished.cancelled():
                record.status = "stopped"
                record.error = "子 Agent 在启动前已停止。"
                record.current_step = "启动前已停止"
            else:
                exc = finished.exception()
                record.status = "failed"
                record.error = (
                    f"子 Agent 启动异常：{type(exc).__name__ if exc else 'UnknownError'}"
                )
                record.current_step = "启动失败"
            record.finished_at = utc_now_iso()
            record._finished_monotonic = time.monotonic()
            record._done_event.set()
            logger.info(
                "子 Agent 启动器已收口 id=%s status=%s", record.subagent_id, record.status
            )

        record._runner_task.add_done_callback(_finalize_unstarted_runner)
        logger.info(
            "子 Agent 已创建 id=%s parent_task=%s name=%s model=%s effort=%s bg=%s",
            subagent_id,
            parent_task.id,
            resolved_name,
            resolved_model,
            resolved_effort,
            background,
        )
        return record

    async def wait(
        self, subagent_id: str, wait_seconds: float | None = None
    ) -> SubAgentRecord | None:
        record = self._records.get((subagent_id or "").strip())
        if record is None:
            return None
        if record.is_terminal:
            return record
        if wait_seconds is None:
            await record._done_event.wait()
            return record
        clamped = max(0.0, min(float(wait_seconds), MAX_SUBAGENT_WAIT_SECONDS))
        if clamped > 0:
            try:
                await asyncio.wait_for(record._done_event.wait(), timeout=clamped)
            except asyncio.TimeoutError:
                pass
        return record

    async def stop_subagent(
        self,
        subagent_id: str,
        *,
        reason: str | None = None,
        stop_jobs: bool = True,
    ) -> SubAgentRecord | None:
        record = self._records.get((subagent_id or "").strip())
        if record is None:
            return None
        if record.is_terminal:
            return record
        record.request_stop(reason=reason)
        if (
            record._tool_task is not None
            and record._tool_task.current_process is not None
            and record._tool_task.current_process.returncode is None
        ):
            with contextlib.suppress(Exception):
                await terminate_process(record._tool_task.current_process)
            record._tool_task.current_process = None
        runner = record._runner_task
        if runner is not None and not runner.done():
            try:
                await asyncio.wait_for(asyncio.shield(runner), timeout=3.0)
            except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
                runner.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await runner
        if (
            stop_jobs
            and self.job_manager is not None
            and record._tool_task is not None
            and record._tool_task.background_job_ids
        ):
            for job_id in list(record._tool_task.background_job_ids):
                job = self.job_manager.get(job_id)
                if job is None or job.status != "running":
                    continue
                with contextlib.suppress(Exception):
                    stopped_job = await self.job_manager.stop(job_id)
                    if (
                        stopped_job.status != "running"
                        and job_id not in record._stopped_job_ids
                    ):
                        record._stopped_job_ids.append(job_id)
        return record

    async def stop_for_task(
        self,
        parent_task_id: str,
        *,
        reason: str | None = "子 Agent 已随主任务停止。",
        stop_jobs: bool = True,
    ) -> None:
        targets = [
            item.subagent_id
            for item in self._records.values()
            if item.parent_task_id == parent_task_id and not item.is_terminal
        ]
        if not targets:
            return
        await asyncio.gather(
            *(
                self.stop_subagent(sub_id, reason=reason, stop_jobs=stop_jobs)
                for sub_id in targets
            ),
            return_exceptions=True,
        )

    async def stop_for_session(
        self,
        session_id: str,
        *,
        reason: str | None = "子 Agent 已停止。",
        stop_jobs: bool = True,
    ) -> list[SubAgentRecord]:
        cleaned = (session_id or "").strip()
        if not cleaned:
            return []
        targets = [
            item.subagent_id
            for item in self._records.values()
            if item.session_id == cleaned and not item.is_terminal
        ]
        if not targets:
            return []
        results = await asyncio.gather(
            *(
                self.stop_subagent(sub_id, reason=reason, stop_jobs=stop_jobs)
                for sub_id in targets
            ),
            return_exceptions=True,
        )
        return [item for item in results if isinstance(item, SubAgentRecord)]

    async def stop_all(self) -> None:
        targets = [
            item.subagent_id
            for item in self._records.values()
            if not item.is_terminal
        ]
        if not targets:
            return
        await asyncio.gather(
            *(self.stop_subagent(sub_id, stop_jobs=True) for sub_id in targets),
            return_exceptions=True,
        )

    def get_record(self, subagent_id: str) -> SubAgentRecord | None:
        return self._records.get((subagent_id or "").strip())

    def list_for_session(
        self,
        session: "Session | None",
        *,
        max_finished_age_seconds: float | None = SUBAGENT_FINISHED_TTL_SECONDS,
        now_ts: float | None = None,
    ) -> list[dict[str, Any]]:
        """返回指定会话下的子 Agent 只读摘要（默认过滤已结束超 5 分钟的任务）。"""
        merged: dict[str, dict[str, Any]] = {}
        if session is not None:
            for raw in session.subagents:
                if not isinstance(raw, dict):
                    continue
                sid = str(raw.get("subagent_id") or "")
                if not sid:
                    continue
                summary = {k: v for k, v in raw.items() if k != "transcript"}
                summary["transcript_count"] = len(raw.get("transcript") or [])
                summary["prompt_preview"] = raw.get("prompt_preview") or _truncate(
                    str(raw.get("prompt") or ""), 120
                )
                summary["result_preview"] = raw.get("result_preview") or _truncate(
                    str(raw.get("result") or ""), 180
                )
                summary["user_modifiable"] = False
                summary["uses_summary_model"] = False
                merged[sid] = summary

        session_id = session.id if session is not None else None
        for record in self._records.values():
            if session_id and record.session_id != session_id:
                continue
            merged[record.subagent_id] = record.summary_snapshot()

        items = list(merged.values())
        if max_finished_age_seconds is not None:
            current_ts = now_ts if now_ts is not None else time.time()
            items = [
                item
                for item in items
                if not _is_subagent_expired(
                    item,
                    now_ts=current_ts,
                    max_finished_age_seconds=max_finished_age_seconds,
                )
            ]

        ordered = sorted(
            items,
            key=lambda item: str(item.get("created_at") or ""),
            reverse=True,
        )
        return ordered

    def get_detail(
        self, subagent_id: str, session: "Session | None" = None
    ) -> dict[str, Any] | None:
        cleaned = (subagent_id or "").strip()
        if not cleaned:
            return None
        live = self._records.get(cleaned)
        if live is not None:
            return live.detail_snapshot()
        if session is not None:
            for raw in session.subagents:
                if isinstance(raw, dict) and raw.get("subagent_id") == cleaned:
                    detail = copy.deepcopy(raw)
                    detail["user_modifiable"] = False
                    detail["uses_summary_model"] = False
                    return detail
        return None

    async def _publish_update(
        self,
        parent_task: "TaskRecord",
        record: SubAgentRecord,
        event_type: str,
    ) -> None:
        if parent_task.terminal_event_sent:
            return
        with contextlib.suppress(Exception):
            await parent_task.publish(event_type, record.summary_snapshot())

    async def _notify_background_finished(
        self,
        record: SubAgentRecord,
        parent_task: "TaskRecord",
        session: "Session",
    ) -> None:
        handler = self.background_finished_handler
        if (
            handler is None
            or not record.background
            or record.status not in ("completed", "failed")
        ):
            return
        try:
            await handler(record, parent_task, session)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 回调失败不影响子 Agent 终态落盘
            logger.warning(
                "后台子 Agent 完成回调失败 id=%s",
                record.subagent_id,
                exc_info=True,
            )

    async def _await_or_stop(
        self,
        record: SubAgentRecord,
        parent_task: "TaskRecord",
        awaitable: Awaitable[T],
    ) -> T:
        if record.stop_requested or parent_task.stop_requested:
            raise SubAgentStopped()
        future = asyncio.ensure_future(awaitable)
        sub_stop = asyncio.ensure_future(record._stop_event.wait())
        parent_stop = asyncio.ensure_future(parent_task.stop_event.wait())
        try:
            done, pending = await asyncio.wait(
                {future, sub_stop, parent_stop},
                return_when=asyncio.FIRST_COMPLETED,
            )
        except asyncio.CancelledError:
            for item in (future, sub_stop, parent_stop):
                item.cancel()
            await asyncio.gather(future, sub_stop, parent_stop, return_exceptions=True)
            raise

        for item in pending:
            item.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

        if future in done:
            return future.result()

        if parent_stop in done:
            record.request_stop(reason="子 Agent 已随主任务停止。")
        else:
            record.request_stop()
        raise SubAgentStopped()

    def _close_running_entries(self, record: SubAgentRecord, reason: str) -> None:
        for entry in record.transcript:
            if entry.get("kind") == "tool" and entry.get("status") == "running":
                entry["status"] = "stopped"
                entry["error"] = {"code": "stopped", "message": reason}
            elif entry.get("kind") == "thinking" and entry.get("status") == "streaming":
                entry["status"] = "stopped"

    async def _run_subagent(
        self,
        record: SubAgentRecord,
        parent_task: "TaskRecord",
        session: "Session",
        client: ModelClient,
    ) -> None:
        record.status = "running"
        record.started_at = utc_now_iso()
        record._started_monotonic = time.monotonic()
        record.current_step = "正在分析子任务…"
        try:
            self._persist_subagent(session, record, force=False)
            await self._publish_update(parent_task, record, "subagent.started")
        except asyncio.CancelledError:
            record.status = "stopped"
            record.current_step = "初始化已停止"
            record.error = "子 Agent 在初始化阶段已停止。"
            record.finished_at = utc_now_iso()
            record._finished_monotonic = time.monotonic()
            record._done_event.set()
            raise
        except Exception as exc:  # noqa: BLE001
            message = f"子 Agent 初始化异常：{type(exc).__name__}"
            record.status = "failed"
            record.current_step = "初始化失败"
            record.error = message
            record.finished_at = utc_now_iso()
            record._finished_monotonic = time.monotonic()
            record._done_event.set()
            logger.warning("子 Agent 初始化失败 id=%s type=%s", record.subagent_id, type(exc).__name__)
            return

        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": build_subagent_system_prompt(
                    record.workspace,
                    record.system_prompt,
                    permission_mode=record.permission_mode,
                ),
            },
            {"role": "user", "content": record.prompt},
        ]

        try:
            while True:
                if record.stop_requested or parent_task.stop_requested:
                    raise SubAgentStopped()

                record.turns += 1
                turn_index = record.turns
                thinking_entry: dict[str, Any] | None = None
                streaming_entry: dict[str, Any] | None = None
                last_push = 0.0

                async def on_reasoning_delta(delta: str) -> None:
                    nonlocal thinking_entry, last_push
                    if not delta or record.stop_requested or parent_task.stop_requested:
                        return
                    if thinking_entry is None:
                        thinking_entry = {
                            "kind": "thinking",
                            "turn": turn_index,
                            "content": "",
                            "status": "streaming",
                            "timestamp": utc_now_iso(),
                        }
                        record.transcript.append(thinking_entry)
                    # 子 Agent 不调用思考摘要模型，直接记录思考原文。
                    thinking_entry["content"] += delta
                    record.current_step = f"第 {turn_index} 轮思考中…"
                    now = time.monotonic()
                    if now - last_push >= STREAM_PUBLISH_INTERVAL_SECONDS:
                        last_push = now
                        await self._publish_update(
                            parent_task, record, "subagent.updated"
                        )

                async def on_content_delta(delta: str) -> None:
                    nonlocal streaming_entry, last_push
                    if not delta or record.stop_requested or parent_task.stop_requested:
                        return
                    if thinking_entry is not None and thinking_entry["status"] == "streaming":
                        thinking_entry["status"] = "completed"
                    if streaming_entry is None:
                        streaming_entry = {
                            "kind": "assistant",
                            "turn": turn_index,
                            "content": "",
                            "final": False,
                            "timestamp": utc_now_iso(),
                        }
                        record.transcript.append(streaming_entry)
                    streaming_entry["content"] += delta
                    record.result = streaming_entry["content"]
                    record.current_step = f"第 {turn_index} 轮生成回复中…"
                    now = time.monotonic()
                    if now - last_push >= STREAM_PUBLISH_INTERVAL_SECONDS:
                        last_push = now
                        await self._publish_update(
                            parent_task, record, "subagent.updated"
                        )

                hydrated = [self._hydrate_message_for_api(msg) for msg in messages]
                active_registry = record._registry or self.base_registry
                tool_definitions = active_registry.definitions()
                stream_kwargs: dict[str, Any] = {}
                if self._supports_stream_param(client.stream, "cache_key"):
                    stream_kwargs["cache_key"] = f"myagent-sub-{record.subagent_id}"
                if self._supports_stream_param(client.stream, "on_content_delta"):
                    stream_coro = client.stream(
                        hydrated,
                        tool_definitions,
                        on_reasoning_delta,
                        on_content_delta,
                        **stream_kwargs,
                    )
                else:
                    stream_coro = client.stream(
                        hydrated,
                        tool_definitions,
                        on_reasoning_delta,
                        **stream_kwargs,
                    )

                reply = await self._await_or_stop(record, parent_task, stream_coro)
                if thinking_entry is not None:
                    thinking_entry["status"] = "completed"
                elif reply.reasoning_content:
                    record.transcript.append(
                        {
                            "kind": "thinking",
                            "turn": turn_index,
                            "content": reply.reasoning_content,
                            "status": "completed",
                            "timestamp": utc_now_iso(),
                        }
                    )

                if record.stop_requested or parent_task.stop_requested:
                    raise SubAgentStopped()

                if reply.tool_calls:
                    if reply.content and reply.content.strip():
                        if streaming_entry is None:
                            record.transcript.append(
                                {
                                    "kind": "assistant",
                                    "turn": turn_index,
                                    "content": reply.content.strip(),
                                    "final": False,
                                    "timestamp": utc_now_iso(),
                                }
                            )
                        else:
                            streaming_entry["content"] = reply.content.strip()

                    assistant_message: dict[str, Any] = {
                        "role": "assistant",
                        "content": reply.content,
                        "tool_calls": [
                            {
                                "id": call.id,
                                "type": "function",
                                "function": {
                                    "name": call.name,
                                    "arguments": call.arguments,
                                },
                            }
                            for call in reply.tool_calls
                        ],
                    }
                    if reply.reasoning_content is not None:
                        assistant_message["reasoning_content"] = reply.reasoning_content
                    messages.append(assistant_message)

                    read_images: list[dict[str, Any]] = []
                    for call in reply.tool_calls:
                        if record.stop_requested or parent_task.stop_requested:
                            raise SubAgentStopped()
                        extracted_images = await self._execute_subagent_tool(
                            record, parent_task, session, messages, call
                        )
                        if extracted_images:
                            read_images.extend(extracted_images)

                    if read_images:
                        paths = "、".join(
                            str(item.get("path") or item.get("filename") or "图片")
                            for item in read_images
                        )
                        messages.append(
                            {
                                "role": "user",
                                "content": f"以下是刚通过工具获取的图片（{paths}），请结合图片视觉内容继续完成任务。",
                                "attachments": read_images,
                            }
                        )
                    continue

                content = (reply.content or "").strip()
                if not content:
                    raise ModelError("子 Agent 模型既没有返回文本，也没有请求工具。")
                if streaming_entry is not None:
                    streaming_entry["content"] = content
                    streaming_entry["final"] = True
                else:
                    record.transcript.append(
                        {
                            "kind": "assistant",
                            "turn": turn_index,
                            "content": content,
                            "final": True,
                            "timestamp": utc_now_iso(),
                        }
                    )
                record.result = content
                record.status = "completed"
                record.current_step = "已完成"
                record.finished_at = utc_now_iso()
                record._finished_monotonic = time.monotonic()
                self._persist_subagent(session, record, force=True)
                await self._notify_background_finished(record, parent_task, session)
                await self._publish_update(parent_task, record, "subagent.finished")
                return
        except (SubAgentStopped, asyncio.CancelledError):
            stop_message = (
                record._stop_reason
                or (
                    "子 Agent 已随主任务停止。"
                    if parent_task.stop_requested
                    else "子 Agent 已停止。"
                )
            )
            self._close_running_entries(record, stop_message)
            record.status = "stopped"
            record.current_step = "已停止"
            record.error = stop_message
            record.finished_at = utc_now_iso()
            record._finished_monotonic = time.monotonic()
            record.transcript.append(
                {
                    "kind": "notice",
                    "status": "stopped",
                    "message": stop_message,
                    "timestamp": utc_now_iso(),
                }
            )
            self._persist_subagent(session, record, force=True)
            await self._notify_background_finished(record, parent_task, session)
            await self._publish_update(parent_task, record, "subagent.finished")
        except ModelError as exc:
            self._close_running_entries(record, exc.message)
            record.status = "failed"
            record.current_step = "执行失败"
            record.error = exc.message
            record.finished_at = utc_now_iso()
            record._finished_monotonic = time.monotonic()
            record.transcript.append(
                {
                    "kind": "notice",
                    "status": "failed",
                    "message": exc.message,
                    "timestamp": utc_now_iso(),
                }
            )
            self._persist_subagent(session, record, force=True)
            await self._notify_background_finished(record, parent_task, session)
            await self._publish_update(parent_task, record, "subagent.finished")
        except Exception as exc:  # noqa: BLE001 - 子 Agent 边界兜底，绝不拖垮主进程
            logger.warning(
                "子 Agent 异常 id=%s type=%s", record.subagent_id, type(exc).__name__
            )
            message = f"子 Agent 执行异常：{type(exc).__name__}"
            self._close_running_entries(record, message)
            record.status = "failed"
            record.current_step = "执行异常"
            record.error = message
            record.finished_at = utc_now_iso()
            record._finished_monotonic = time.monotonic()
            record.transcript.append(
                {
                    "kind": "notice",
                    "status": "failed",
                    "message": message,
                    "timestamp": utc_now_iso(),
                }
            )
            self._persist_subagent(session, record, force=True)
            await self._notify_background_finished(record, parent_task, session)
            await self._publish_update(parent_task, record, "subagent.finished")
        finally:
            if (
                record._tool_task is not None
                and record._tool_task.current_process is not None
                and record._tool_task.current_process.returncode is None
            ):
                with contextlib.suppress(Exception):
                    await terminate_process(record._tool_task.current_process)
                record._tool_task.current_process = None
            record._done_event.set()
            logger.info(
                "子 Agent 结束 id=%s status=%s model=%s tools=%s",
                record.subagent_id,
                record.status,
                record.model,
                record.tool_count,
            )

    async def _execute_subagent_tool(
        self,
        record: SubAgentRecord,
        parent_task: "TaskRecord",
        session: "Session",
        messages: list[dict[str, Any]],
        call: ToolCallRequest,
    ) -> list[dict[str, Any]]:
        display_arguments: Any
        try:
            display_arguments = json.loads(call.arguments) if call.arguments.strip() else {}
        except json.JSONDecodeError:
            display_arguments = call.arguments

        entry: dict[str, Any] = {
            "kind": "tool",
            "tool_call_id": call.id,
            "name": call.name,
            "arguments": display_arguments,
            "status": "running",
            "data": {},
            "error": None,
            "duration_ms": None,
            "timestamp": utc_now_iso(),
        }
        record.transcript.append(entry)
        record.tool_count += 1
        record.current_step = _tool_step_label(call.name, display_arguments)
        self._persist_subagent(session, record, force=False)
        await self._publish_update(parent_task, record, "subagent.updated")

        active_registry = record._registry or self.base_registry
        result = await self._await_or_stop(
            record,
            parent_task,
            active_registry.execute(
                call.name,
                call.arguments,
                ToolContext(
                    workspace=record.workspace,
                    task=record._tool_task,  # type: ignore[arg-type]
                    permission_mode=record.permission_mode,
                    job_manager=self.job_manager,
                    attachment_store=self.attachment_store,
                ),
            ),
        )
        error = result.error.model_dump() if result.error else None
        entry["status"] = "success" if result.ok else "error"
        entry["data"] = result.data
        entry["error"] = error
        entry["duration_ms"] = result.duration_ms
        entry["timestamp"] = utc_now_iso()
        record.current_step = (
            f"已完成 {call.name}" if result.ok else f"{call.name} 执行失败"
        )
        self._persist_subagent(session, record, force=False)
        await self._publish_update(parent_task, record, "subagent.updated")

        messages.append(
            {
                "role": "tool",
                "tool_call_id": call.id,
                "content": json.dumps(
                    result.model_dump(mode="json"), ensure_ascii=False
                ),
            }
        )
        if result.ok:
            return extract_tool_images(call.name, result.data)
        return []

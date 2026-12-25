"""当前任务、停止状态与持久化多会话管理。"""

from __future__ import annotations

import asyncio
import copy
from pathlib import Path
import threading
from dataclasses import dataclass, field
from typing import Any, Callable
from uuid import uuid4

from app.events import Event, utc_now_iso
from app.schemas import PERMISSION_MODE_AUTO, PERMISSION_MODES, TaskState
from app.projects import ProjectNotFoundError, ProjectStore
from app.sessions import (
    SessionStore,
    fallback_session_title,
    group_sessions_by_workspace,
    merge_projects_with_groups,
    normalize_workspace_key,
    repair_unclosed_tool_calls,
    sanitize_loaded_messages,
    sanitize_loaded_transcript,
)


MAX_CONCURRENT_SESSIONS = 16
MAX_RETAINED_TASKS = 200


class TaskConflictError(Exception):
    """当前会话已有任务运行、达到并发上限或尝试删除运行中会话。"""


class TaskAlreadyFinishedError(TaskConflictError):
    """尝试向已进入终态的任务中途插话。"""


class TaskNotFoundError(Exception):
    """任务 ID 不存在。"""


class SessionNotFoundError(Exception):
    """会话 ID 不存在。"""


@dataclass
class Session:
    """单个会话的模型上下文、界面展示记录与标题/目录元数据。"""

    id: str = field(default_factory=lambda: uuid4().hex)
    title: str = "新会话"
    title_source: str = "draft"
    workspace: str = ""
    system_prompt: str | None = None
    system_prompt_workspace: str = ""
    system_prompt_permission_mode: str = ""
    permission_mode: str = PERMISSION_MODE_AUTO
    model_selection: dict[str, Any] | None = None
    messages: list[dict[str, Any]] = field(default_factory=list)
    transcript: list[dict[str, Any]] = field(default_factory=list)
    subagents: list[dict[str, Any]] = field(default_factory=list)
    last_usage: dict[str, Any] | None = None
    tool_count: int = 0
    compaction_epoch: int = 0
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)
    _on_change: Callable[[Session], None] | None = field(
        default=None, repr=False, compare=False
    )
    _permission_overridden: bool = field(
        default=False, repr=False, compare=False
    )

    @property
    def has_content(self) -> bool:
        return bool(self.messages or self.transcript)

    def save(self) -> None:
        """更新时间戳并在已绑定持久化回调时落盘。"""
        self.updated_at = utc_now_iso()
        if self._on_change is not None and self.has_content:
            self._on_change(self)

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "title_source": self.title_source,
            "workspace": self.workspace,
            "permission_mode": self.permission_mode,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "tool_count": self.tool_count,
            "message_count": len(self.transcript),
        }

    def to_dict(self, *, deepcopy_fields: bool = True) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "title": self.title,
            "title_source": self.title_source,
            "workspace": self.workspace,
            "permission_mode": self.permission_mode,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "tool_count": self.tool_count,
            "messages": copy.deepcopy(self.messages) if deepcopy_fields else self.messages,
            "transcript": copy.deepcopy(self.transcript) if deepcopy_fields else self.transcript,
            "subagents": copy.deepcopy(self.subagents) if deepcopy_fields else self.subagents,
        }
        if self.system_prompt:
            payload["system_prompt"] = self.system_prompt
            payload["system_prompt_workspace"] = self.system_prompt_workspace
            if self.system_prompt_permission_mode:
                payload["system_prompt_permission_mode"] = (
                    self.system_prompt_permission_mode
                )
        if self.model_selection:
            payload["model_selection"] = (
                copy.deepcopy(self.model_selection)
                if deepcopy_fields
                else self.model_selection
            )
        if self.last_usage:
            payload["last_usage"] = (
                copy.deepcopy(self.last_usage) if deepcopy_fields else self.last_usage
            )
        if self.compaction_epoch > 0:
            payload["compaction_epoch"] = int(self.compaction_epoch)
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Session:
        from app.subagents import sanitize_loaded_subagents

        transcript = sanitize_loaded_transcript(list(data.get("transcript") or []))
        subagents = sanitize_loaded_subagents(list(data.get("subagents") or []))
        created_at = str(data.get("created_at") or utc_now_iso())
        updated_at = str(data.get("updated_at") or created_at)
        tool_count = data.get("tool_count")
        if not isinstance(tool_count, int) or tool_count < 0:
            tool_count = sum(1 for item in transcript if item.get("kind") == "tool")
        title = str(data.get("title") or "").strip() or "新会话"
        title_source = str(data.get("title_source") or "fallback")
        raw_system_prompt = data.get("system_prompt")
        system_prompt = (
            raw_system_prompt
            if isinstance(raw_system_prompt, str) and raw_system_prompt.strip()
            else None
        )
        system_prompt_workspace = str(data.get("system_prompt_workspace") or "")
        raw_permission_mode = data.get("permission_mode")
        permission_mode = (
            raw_permission_mode
            if isinstance(raw_permission_mode, str)
            and raw_permission_mode in PERMISSION_MODES
            else PERMISSION_MODE_AUTO
        )
        raw_sp_perm = data.get("system_prompt_permission_mode")
        system_prompt_permission_mode = (
            raw_sp_perm
            if isinstance(raw_sp_perm, str) and raw_sp_perm in PERMISSION_MODES
            else ""
        )
        raw_last_usage = data.get("last_usage")
        last_usage = (
            copy.deepcopy(raw_last_usage)
            if isinstance(raw_last_usage, dict)
            else None
        )
        raw_model_selection = data.get("model_selection")
        model_selection = (
            copy.deepcopy(raw_model_selection)
            if isinstance(raw_model_selection, dict)
            else None
        )
        raw_epoch = data.get("compaction_epoch")
        compaction_epoch = (
            raw_epoch
            if isinstance(raw_epoch, int) and not isinstance(raw_epoch, bool) and raw_epoch >= 0
            else 0
        )
        return cls(
            id=str(data.get("id") or uuid4().hex),
            title=title,
            title_source=title_source,
            workspace=str(data.get("workspace") or ""),
            system_prompt=system_prompt,
            system_prompt_workspace=system_prompt_workspace,
            system_prompt_permission_mode=system_prompt_permission_mode,
            permission_mode=permission_mode,
            model_selection=model_selection,
            messages=sanitize_loaded_messages(list(data.get("messages") or [])),
            transcript=transcript,
            subagents=subagents,
            last_usage=last_usage,
            tool_count=tool_count,
            compaction_epoch=compaction_epoch,
            created_at=created_at,
            updated_at=updated_at,
        )

    def reset(self, default_permission_mode: str = PERMISSION_MODE_AUTO) -> None:
        self.id = uuid4().hex
        self.title = "新会话"
        self.title_source = "draft"
        self.workspace = ""
        self.system_prompt = None
        self.system_prompt_workspace = ""
        self.system_prompt_permission_mode = ""
        self.permission_mode = (
            default_permission_mode
            if isinstance(default_permission_mode, str)
            and default_permission_mode in PERMISSION_MODES
            else PERMISSION_MODE_AUTO
        )
        self._permission_overridden = False
        self.model_selection = None
        self.messages.clear()
        self.transcript.clear()
        self.subagents.clear()
        self.last_usage = None
        self.tool_count = 0
        self.compaction_epoch = 0
        now = utc_now_iso()
        self.created_at = now
        self.updated_at = now

    def record_usage(
        self,
        usage: dict[str, Any] | None,
        *,
        model: str = "",
        persist: bool = True,
    ) -> None:
        """持久化最近一轮模型返回的 Token 与缓存命中统计。"""
        if not isinstance(usage, dict):
            return

        def _non_neg_int(key: str) -> int:
            raw = usage.get(key)
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                return max(0, int(raw))
            return 0

        prompt_int = _non_neg_int("prompt_tokens")
        completion_int = _non_neg_int("completion_tokens")
        total_int = _non_neg_int("total_tokens") or (prompt_int + completion_int)
        if total_int <= 0 and prompt_int <= 0:
            return
        cached_int = _non_neg_int("cached_tokens")
        raw_rate = usage.get("cache_hit_rate")
        if isinstance(raw_rate, (int, float)) and not isinstance(raw_rate, bool):
            hit_rate = max(0.0, float(raw_rate))
        elif prompt_int > 0 and cached_int > 0:
            hit_rate = round(cached_int / prompt_int, 4)
        else:
            hit_rate = 0.0

        self.last_usage = {
            "prompt_tokens": prompt_int,
            "completion_tokens": completion_int,
            "total_tokens": total_int,
            "cached_tokens": cached_int,
            "cache_hit_rate": hit_rate,
            "model": model or "",
            "message_count": len(self.messages),
        }
        if persist:
            self.save()

    def upsert_subagent(
        self, record: dict[str, Any], *, persist: bool = True
    ) -> None:
        subagent_id = str(record.get("subagent_id") or "")
        if not subagent_id:
            return
        copied = copy.deepcopy(record)
        for index, existing in enumerate(self.subagents):
            if existing.get("subagent_id") == subagent_id:
                self.subagents[index] = copied
                if persist:
                    self.save()
                return
        self.subagents.append(copied)
        if persist:
            self.save()

    def record_user(
        self,
        task_id: str,
        content: str,
        attachments: list[dict[str, Any]] | None = None,
        steer_id: str | None = None,
    ) -> None:
        record: dict[str, Any] = {
            "kind": "user",
            "task_id": task_id,
            "content": content,
            "timestamp": utc_now_iso(),
        }
        if attachments:
            record["attachments"] = copy.deepcopy(attachments)
        if steer_id:
            record["steer_id"] = steer_id
        self.transcript.append(record)
        self.save()

    def record_assistant(
        self,
        task_id: str,
        content: str,
        image_snapshots: dict[str, str] | None = None,
    ) -> None:
        record: dict[str, Any] = {
            "kind": "assistant",
            "task_id": task_id,
            "content": content,
            "timestamp": utc_now_iso(),
        }
        if image_snapshots:
            record["image_snapshots"] = dict(image_snapshots)
        self.transcript.append(record)
        self.save()

    def record_thinking_started(self, task_id: str, thinking_id: str) -> None:
        self.transcript.append(
            {
                "kind": "thinking",
                "task_id": task_id,
                "thinking_id": thinking_id,
                "content": "",
                "length": 0,
                "status": "streaming",
                "timestamp": utc_now_iso(),
            }
        )
        self.save()

    def _find_thinking(self, thinking_id: str) -> dict[str, Any] | None:
        for item in reversed(self.transcript):
            if item.get("kind") == "thinking" and item.get("thinking_id") == thinking_id:
                return item
        return None

    def update_thinking_content(
        self, thinking_id: str, content: str, length: int
    ) -> None:
        item = self._find_thinking(thinking_id)
        if item is None:
            return
        item["content"] = content
        item["length"] = length

    def finish_thinking(
        self,
        thinking_id: str,
        content: str,
        length: int,
        status: str = "completed",
    ) -> None:
        item = self._find_thinking(thinking_id)
        if item is None:
            return
        item["content"] = content
        item["length"] = length
        item.pop("summaries", None)
        item.pop("summary_status", None)
        item["status"] = status
        self.save()

    def record_notice(self, task_id: str, status: str, message: str) -> None:
        self.transcript.append(
            {
                "kind": "notice",
                "task_id": task_id,
                "status": status,
                "message": message,
                "timestamp": utc_now_iso(),
            }
        )
        self.save()

    def record_compaction(
        self,
        *,
        task_id: str | None = None,
        before_tokens: int,
        after_tokens: int,
        freed_percent: float,
        compressed_message_count: int,
        summary: str,
        summary_model: str = "",
        trigger: str = "auto",
        before_task_id: str | None = None,
    ) -> dict[str, Any]:
        record: dict[str, Any] = {
            "kind": "compaction",
            "task_id": task_id or "",
            "trigger": trigger,
            "before_tokens": int(before_tokens),
            "after_tokens": int(after_tokens),
            "freed_percent": float(freed_percent),
            "compressed_message_count": int(compressed_message_count),
            "summary": summary,
            "summary_model": summary_model or "",
            "epoch": int(self.compaction_epoch),
            "timestamp": utc_now_iso(),
        }
        if before_task_id:
            insert_at = len(self.transcript)
            for idx, item in enumerate(self.transcript):
                if item.get("kind") == "user" and item.get("task_id") == before_task_id:
                    insert_at = idx
                    break
            self.transcript.insert(insert_at, record)
        else:
            self.transcript.append(record)
        self.save()
        return record

    def record_tool_started(
        self,
        task_id: str,
        tool_call_id: str,
        name: str,
        arguments: Any,
    ) -> None:
        self.tool_count += 1
        self.transcript.append(
            {
                "kind": "tool",
                "task_id": task_id,
                "tool_call_id": tool_call_id,
                "name": name,
                "arguments": arguments,
                "status": "running",
                "data": {},
                "error": None,
                "duration_ms": None,
                "timestamp": utc_now_iso(),
            }
        )
        self.save()

    def close_running_tools(
        self,
        message: str = "任务已停止。",
        code: str = "stopped",
    ) -> None:
        changed = False
        for item in self.transcript:
            if item.get("kind") == "tool" and item.get("status") == "running":
                item["status"] = "stopped"
                item["error"] = {"code": code, "message": message}
                changed = True
        repaired, msg_changed = repair_unclosed_tool_calls(
            self.messages,
            code=code,
            message=message,
        )
        if msg_changed:
            self.messages = repaired
            changed = True
        if changed:
            self.save()

    def record_tool_finished(
        self,
        task_id: str,
        tool_call_id: str,
        name: str,
        arguments: Any,
        ok: bool,
        data: dict[str, Any],
        error: dict[str, str] | None,
        duration_ms: int,
        *,
        persist: bool = True,
    ) -> None:
        record = {
            "kind": "tool",
            "task_id": task_id,
            "tool_call_id": tool_call_id,
            "name": name,
            "arguments": arguments,
            "status": "success" if ok else "error",
            "data": data,
            "error": error,
            "duration_ms": duration_ms,
            "timestamp": utc_now_iso(),
        }
        for index in range(len(self.transcript) - 1, -1, -1):
            item = self.transcript[index]
            if item.get("kind") == "tool" and item.get("tool_call_id") == tool_call_id:
                self.transcript[index] = record
                if persist:
                    self.save()
                return
        self.transcript.append(record)
        if persist:
            self.save()


@dataclass
class SteerMessage:
    """运行过程中用户发送的中途插话消息。"""

    id: str
    prompt: str
    attachments: list[dict[str, Any]] = field(default_factory=list)
    timestamp: str = field(default_factory=utc_now_iso)


@dataclass
class TaskRecord:
    """单个任务的运行状态、事件历史和 SSE 通知条件。"""

    prompt: str
    workspace: str
    attachments: list[dict[str, Any]] = field(default_factory=list)
    session_id: str = ""
    is_first_turn: bool = False
    internal: bool = False
    id: str = field(default_factory=lambda: uuid4().hex)
    state: TaskState = TaskState.PENDING
    created_at: str = field(default_factory=utc_now_iso)
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    tool_count: int = 0
    events: list[Event] = field(default_factory=list)
    stop_event: asyncio.Event = field(default_factory=asyncio.Event)
    steer_event: asyncio.Event = field(default_factory=asyncio.Event)
    pending_steers: list[SteerMessage] = field(default_factory=list)
    pending_notifications: list[str] = field(default_factory=list)
    condition: asyncio.Condition = field(default_factory=asyncio.Condition)
    runner: asyncio.Task[None] | None = None
    current_process: asyncio.subprocess.Process | None = None

    async def publish(self, event_type: str, data: dict[str, Any] | None = None) -> Event:
        async with self.condition:
            event = Event(
                index=len(self.events),
                type=event_type,
                task_id=self.id,
                timestamp=utc_now_iso(),
                data=data or {},
            )
            self.events.append(event)
            self.condition.notify_all()
            return event

    async def set_state(self, state: TaskState) -> None:
        self.state = state
        if state == TaskState.RUNNING and self.started_at is None:
            self.started_at = utc_now_iso()
        if state.is_terminal:
            self.finished_at = utc_now_iso()
        await self.publish(
            "task.state",
            {
                "status": state.value,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "tool_count": self.tool_count,
            },
        )

    def request_stop(self) -> None:
        self.stop_event.set()

    @property
    def stop_requested(self) -> bool:
        return self.stop_event.is_set()

    def enqueue_steer(
        self,
        prompt: str,
        attachments: list[dict[str, Any]] | None = None,
    ) -> SteerMessage:
        message = SteerMessage(
            id=uuid4().hex,
            prompt=prompt,
            attachments=copy.deepcopy(list(attachments or [])),
        )
        self.pending_steers.append(message)
        self.steer_event.set()
        return message

    @property
    def steer_requested(self) -> bool:
        return bool(self.pending_steers) or self.steer_event.is_set()

    def pop_steers(self) -> list[SteerMessage]:
        items = list(self.pending_steers)
        self.pending_steers.clear()
        self.steer_event.clear()
        return items

    def enqueue_notification(self, content: str) -> None:
        cleaned = (content or "").strip()
        if cleaned:
            self.pending_notifications.append(cleaned)

    @property
    def has_pending_notifications(self) -> bool:
        return bool(self.pending_notifications)

    def pop_notifications(self) -> list[str]:
        items = list(self.pending_notifications)
        self.pending_notifications.clear()
        return items

    @property
    def terminal_event_sent(self) -> bool:
        return any(
            event.type in ("task.completed", "task.failed", "task.stopped")
            for event in self.events
        )

    def snapshot(self) -> dict[str, Any]:
        return {
            "task_id": self.id,
            "session_id": self.session_id,
            "prompt": self.prompt,
            "attachments": copy.deepcopy(self.attachments),
            "workspace": self.workspace,
            "status": self.state.value,
            "internal": self.internal,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "error": self.error,
            "tool_count": self.tool_count,
            "event_count": len(self.events),
        }


class TaskManager:
    """管理多会话并发运行任务与持久化多会话（同一会话内互斥，跨会话可并行）。"""

    def __init__(
        self,
        store: SessionStore | None = None,
        *,
        default_permission_provider: Callable[[], str] | None = None,
        project_store: ProjectStore | None = None,
    ) -> None:
        self.store = store
        if project_store is None and store is not None:
            sessions_dir = getattr(store, "sessions_dir", None)
            if sessions_dir is not None:
                project_store = ProjectStore(Path(sessions_dir).parent / "projects.json")
        self.project_store = project_store
        self.active_project_key: str | None = None
        self._default_permission_provider = default_permission_provider
        self._memory_records: dict[str, dict[str, Any]] = {}
        self._summaries: dict[str, dict[str, Any]] = {}
        self._live_sessions: dict[str, Session] = {}
        self._tasks_by_id: dict[str, TaskRecord] = {}
        self._session_tasks: dict[str, TaskRecord] = {}
        self._compacting_sessions: set[str] = set()
        self._persistence_lock = threading.Lock()
        self.session = self._new_draft_session()
        self.workspace: str | None = None
        if self.store is not None:
            self._load_existing_summaries()

    def _resolve_default_permission_mode(self) -> str:
        if self._default_permission_provider is not None:
            try:
                raw = self._default_permission_provider()
            except Exception:  # noqa: BLE001
                return PERMISSION_MODE_AUTO
            if isinstance(raw, str) and raw in PERMISSION_MODES:
                return raw
        return PERMISSION_MODE_AUTO

    def _new_draft_session(self, workspace: str | None = None) -> Session:
        session = Session(
            workspace=(workspace or "").strip(),
            permission_mode=self._resolve_default_permission_mode(),
        )
        session._on_change = self.persist_session
        return session

    def _load_existing_summaries(self) -> None:
        assert self.store is not None
        for summary in self.store.list_summaries():
            session_id = str(summary.get("id") or "")
            if session_id:
                self._summaries[session_id] = summary

    def persist_session(self, session: Session | None = None) -> None:
        target = session or self.session
        if not target.has_content:
            return
        with self._persistence_lock:
            # 落盘到 JSON 字符串时不修改对象，跳过千万级字段 deepcopy；纯内存快照仍保留深拷贝隔离。
            record = target.to_dict(deepcopy_fields=(self.store is None))
            self._summaries[target.id] = target.summary()
            if self.store is not None:
                self.store.save_record(record)
            else:
                self._memory_records[target.id] = record

    def has_pending_persistence(self) -> bool:
        return self._persistence_lock.locked()

    def _load_stored_record(self, session_id: str) -> dict[str, Any] | None:
        if self.store is not None:
            return self.store.load_record(session_id)
        record = self._memory_records.get(session_id)
        return copy.deepcopy(record) if record is not None else None

    @property
    def current_task(self) -> TaskRecord | None:
        """返回当前激活视图会话的最近任务（无任务时为 None）。"""
        return self._session_tasks.get(self.session.id)

    def get_session_task(self, session_id: str) -> TaskRecord | None:
        return self._session_tasks.get(session_id)

    def is_session_running(self, session_id: str) -> bool:
        task = self._session_tasks.get(session_id)
        return task is not None and task.state in (TaskState.PENDING, TaskState.RUNNING)

    def is_session_compacting(self, session_id: str) -> bool:
        return bool(session_id) and session_id in self._compacting_sessions

    def begin_session_compaction(self, session_id: str) -> bool:
        """为手动压缩占用会话，防止压缩等待期间被新任务或删除操作改写历史。"""
        if not session_id or session_id in self._compacting_sessions:
            return False
        if self.is_session_running(session_id):
            return False
        self._compacting_sessions.add(session_id)
        return True

    def end_session_compaction(self, session_id: str) -> None:
        self._compacting_sessions.discard(session_id)

    @property
    def is_running(self) -> bool:
        """当前激活视图会话是否处于运行中。"""
        return self.is_session_running(self.session.id)

    @property
    def running_tasks(self) -> list[TaskRecord]:
        """返回所有处于待处理或运行中的并发任务（按创建时间倒序）。"""
        active = [
            task
            for task in self._session_tasks.values()
            if task.state in (TaskState.PENDING, TaskState.RUNNING)
        ]
        active.sort(key=lambda item: item.created_at, reverse=True)
        return active

    @property
    def has_any_running(self) -> bool:
        return bool(self.running_tasks)

    def get_task_session(self, task: TaskRecord) -> Session:
        """获取指定任务关联的实时内存 Session 实例。"""
        if task.session_id == self.session.id:
            return self.session
        live = self._live_sessions.get(task.session_id)
        if live is not None:
            return live
        loaded = self.get_session_by_id(task.session_id)
        if loaded is not None:
            return loaded
        return self.session

    def get_session_by_id(self, session_id: str) -> Session | None:
        """按 ID 获取实时或持久化的 Session 对象；不存在时返回 None。"""
        cleaned = (session_id or "").strip()
        if not cleaned:
            return None
        if self.session.id == cleaned:
            return self.session
        live = self._live_sessions.get(cleaned)
        if live is not None:
            return live
        record = self._load_stored_record(cleaned)
        if record is None:
            return None
        loaded = Session.from_dict(record)
        loaded._on_change = self.persist_session
        return loaded

    def running_sessions_payload(self) -> list[dict[str, Any]]:
        """返回所有运行中会话的概要列表，供侧栏与「任务」视图统一渲染。"""
        items: list[dict[str, Any]] = []
        for task in self.running_tasks:
            session_obj = self._live_sessions.get(task.session_id)
            if session_obj is None and self.session.id == task.session_id:
                session_obj = self.session
            title = (
                session_obj.title
                if session_obj is not None
                else str(self._summaries.get(task.session_id, {}).get("title") or "运行中会话")
            )
            workspace = (
                session_obj.workspace
                if session_obj is not None and session_obj.workspace
                else task.workspace
            )
            items.append(
                {
                    "session_id": task.session_id,
                    "task_id": task.id,
                    "title": title,
                    "workspace": workspace,
                    "status": task.state.value,
                    "created_at": task.created_at,
                    "started_at": task.started_at,
                    "tool_count": task.tool_count,
                    "prompt": task.prompt,
                }
            )
        return items

    def _prune_inactive_cache(self) -> None:
        """清理已结束且非当前激活会话的内存缓存，控制长期运行内存占用。"""
        stale_sessions = [
            sid
            for sid in list(self._live_sessions)
            if sid != self.session.id and not self.is_session_running(sid)
        ]
        for sid in stale_sessions:
            self._live_sessions.pop(sid, None)

        if len(self._tasks_by_id) > MAX_RETAINED_TASKS:
            referenced = {task.id for task in self._session_tasks.values()}
            removable = [
                tid
                for tid, task in self._tasks_by_id.items()
                if task.state.is_terminal and tid not in referenced
            ]
            overflow = len(self._tasks_by_id) - MAX_RETAINED_TASKS
            for tid in removable[:overflow]:
                self._tasks_by_id.pop(tid, None)

    def peek_target_session(
        self,
        *,
        session_id: str | None = None,
        create_new_session: bool = False,
    ) -> Session | None:
        """只读定位任务将关联的已有会话；若需新开草稿则返回 None。"""
        if session_id:
            found = self.get_session_by_id(session_id)
            if found is None:
                raise SessionNotFoundError(f"会话不存在：{session_id}")
            return found
        if create_new_session:
            if not self.session.has_content and not self.is_session_running(self.session.id):
                return self.session
            return None
        return self.session

    def set_session_model_selection(
        self,
        session_id: str | None,
        selection: dict[str, Any],
    ) -> Session:
        """将模型配置绑定到指定会话（或当前激活草稿/会话），存在内容时立即持久化。"""
        target_session_id = session_id or self.session.id
        if self.is_session_compacting(target_session_id):
            raise TaskConflictError("该会话正在压缩上下文，请稍候再切换模型。")
        cleaned_selection = copy.deepcopy(selection)
        if not session_id or session_id == self.session.id:
            self.session.model_selection = cleaned_selection
            if self.session.has_content:
                self.session.save()
            return self.session
        live = self._live_sessions.get(session_id)
        if live is not None:
            live.model_selection = cleaned_selection
            if live.has_content:
                live.save()
            return live
        record = self._load_stored_record(session_id)
        if record is None:
            raise SessionNotFoundError(f"会话不存在：{session_id}")
        loaded = Session.from_dict(record)
        loaded._on_change = self.persist_session
        loaded.model_selection = cleaned_selection
        if loaded.has_content:
            loaded.save()
        return loaded

    def set_session_permission_mode(
        self,
        session_id: str | None,
        mode: str,
    ) -> Session:
        """为单个会话设置并持久化权限模式（不影响其他会话与全局默认值）。"""
        if not isinstance(mode, str) or mode not in PERMISSION_MODES:
            raise ValueError("不支持的权限模式，仅允许 auto 或 bypass。")
        target_session_id = session_id or self.session.id
        if self.is_session_running(target_session_id):
            raise TaskConflictError("当前会话正在运行任务，暂不支持切换权限模式。")
        if self.is_session_compacting(target_session_id):
            raise TaskConflictError("该会话正在压缩上下文，请稍候再切换权限模式。")

        if not session_id or session_id == self.session.id:
            target = self.session
        elif session_id in self._live_sessions:
            target = self._live_sessions[session_id]
        else:
            record = self._load_stored_record(session_id)
            if record is None:
                raise SessionNotFoundError(f"会话不存在：{session_id}")
            target = Session.from_dict(record)
            target._on_change = self.persist_session

        target.permission_mode = mode
        target._permission_overridden = True
        if target.has_content:
            target.save()
        return target

    def sync_untouched_draft_permission(self, default_mode: str) -> None:
        """更新全局默认权限模式时，若当前是尚未手动改写且为空的草稿，则同步刷新之。"""
        if (
            not self.session.has_content
            and not self.session._permission_overridden
            and not self.is_session_running(self.session.id)
            and isinstance(default_mode, str)
            and default_mode in PERMISSION_MODES
        ):
            self.session.permission_mode = default_mode

    def _resolve_target_session(
        self,
        *,
        session_id: str | None = None,
        create_new_session: bool = False,
    ) -> Session:
        if session_id:
            if self.session.id == session_id:
                return self.session
            live = self._live_sessions.get(session_id)
            if live is not None:
                return live
            record = self._load_stored_record(session_id)
            if record is None:
                raise SessionNotFoundError(f"会话不存在：{session_id}")
            loaded = Session.from_dict(record)
            loaded._on_change = self.persist_session
            return loaded
        if create_new_session:
            if not self.session.has_content and not self.is_session_running(self.session.id):
                if not self.session._permission_overridden:
                    self.session.permission_mode = self._resolve_default_permission_mode()
                return self.session
            if self.session.has_content:
                self.persist_session(self.session)
                if self.is_session_running(self.session.id):
                    self._live_sessions[self.session.id] = self.session
            fresh = self._new_draft_session()
            self.session = fresh
            return fresh
        return self.session

    def create_task(
        self,
        prompt: str,
        workspace: str,
        attachments: list[dict[str, Any]] | None = None,
        *,
        session_id: str | None = None,
        create_new_session: bool = False,
        internal: bool = False,
    ) -> TaskRecord:
        target = self._resolve_target_session(
            session_id=session_id,
            create_new_session=create_new_session,
        )
        if self.is_session_running(target.id):
            raise TaskConflictError(
                "当前会话已有任务正在运行，请直接发送消息插话或等待任务结束。"
            )
        if target.id in self._compacting_sessions:
            raise TaskConflictError("当前会话正在压缩上下文，请稍候再提交任务。")
        if len(self.running_tasks) >= MAX_CONCURRENT_SESSIONS:
            raise TaskConflictError(
                f"同时运行的会话数已达上限（{MAX_CONCURRENT_SESSIONS} 个），请先等待或停止部分会话。"
            )

        att_list = copy.deepcopy(list(attachments or []))
        is_first_turn = not target.has_content and not internal
        target.workspace = workspace
        if is_first_turn and target.title_source == "draft":
            title_seed = prompt or (
                f"查看图片 {att_list[0].get('filename') or ''}".strip()
                if att_list
                else "新会话"
            )
            target.title = fallback_session_title(title_seed)
            target.title_source = "pending"
        task = TaskRecord(
            prompt=prompt,
            workspace=workspace,
            attachments=att_list,
            session_id=target.id,
            is_first_turn=is_first_turn,
            internal=internal,
        )
        self._live_sessions[target.id] = target
        self._tasks_by_id[task.id] = task
        self._session_tasks[target.id] = task
        if target is self.session:
            self.workspace = workspace
            self.active_project_key = normalize_workspace_key(workspace)
        if not internal:
            target.record_user(task.id, prompt, attachments=att_list or None)
        return task

    def get_task(self, task_id: str) -> TaskRecord:
        task = self._tasks_by_id.get(task_id)
        if task is None:
            raise TaskNotFoundError(f"任务不存在：{task_id}")
        return task

    def start_runner(self, task: TaskRecord, coroutine: Any) -> None:
        runner_task = asyncio.create_task(coroutine, name=f"myagent-task-{task.id}")
        task.runner = runner_task

        def _on_done(_finished: asyncio.Task[None]) -> None:
            session_obj = self._live_sessions.get(task.session_id)
            if session_obj is not None and session_obj.has_content:
                self.persist_session(session_obj)
            self._prune_inactive_cache()

        runner_task.add_done_callback(_on_done)

    async def stop_task(self, task_id: str) -> TaskRecord:
        task = self.get_task(task_id)
        if task.state.is_terminal:
            return task
        task.request_stop()
        await self.terminate_process(task)
        return task

    async def stop_all_tasks(self, timeout: float = 3.0) -> None:
        """应用关闭时统一终止全部运行中的并发任务。"""
        active = self.running_tasks
        if not active:
            return
        runners: list[asyncio.Task[None]] = []
        for task in active:
            task.request_stop()
            await self.terminate_process(task)
            if task.runner is not None and not task.runner.done():
                runners.append(task.runner)
        if runners:
            try:
                await asyncio.wait_for(
                    asyncio.gather(*runners, return_exceptions=True),
                    timeout=timeout,
                )
            except asyncio.TimeoutError:
                for runner in runners:
                    if not runner.done():
                        runner.cancel()
                await asyncio.gather(*runners, return_exceptions=True)

    async def steer_task(
        self,
        task_id: str,
        prompt: str,
        attachments: list[dict[str, Any]] | None = None,
    ) -> tuple[TaskRecord, SteerMessage]:
        """在任务运行过程中插入用户新消息：立即中断当前请求/前台进程，供主循环追加上下文继续。"""
        task = self.get_task(task_id)
        if task.state.is_terminal or task.stop_requested:
            raise TaskAlreadyFinishedError("当前任务已结束，请直接发起新一轮对话。")
        steer = task.enqueue_steer(prompt, attachments=attachments)
        await self.terminate_process(task)
        return task, steer

    async def terminate_process(self, task: TaskRecord) -> None:
        process = task.current_process
        if process is None or process.returncode is not None:
            return
        from app.tools.commands import terminate_process

        await terminate_process(process)
        if task.current_process is process:
            task.current_process = None

    def reset_session(self, workspace: str | None = None) -> None:
        """开启新的空白草稿会话；已有运行中会话继续在后台执行。"""
        if self.session.has_content:
            self.persist_session(self.session)
            if self.is_session_running(self.session.id):
                self._live_sessions[self.session.id] = self.session
        self.session = self._new_draft_session(workspace=workspace)
        if self.session.workspace:
            self.workspace = self.session.workspace
            self.active_project_key = normalize_workspace_key(self.session.workspace)
        self._prune_inactive_cache()

    def select_project(
        self,
        *,
        workspace_key: str | None = None,
        workspace: str | None = None,
    ) -> dict[str, Any]:
        """选择已有项目（持久化 ∪ 历史推导）并创建绑定该目录的空草稿。"""
        key = normalize_workspace_key(workspace_key or "") or normalize_workspace_key(
            workspace or ""
        )
        if not key:
            raise ValueError("项目工作目录不能为空。")
        for project in self.list_projects_payload()["projects"]:
            if project["workspace_key"] == key:
                self.active_project_key = key
                self.reset_session(workspace=project["workspace"])
                self.active_project_key = key
                return project
        raise ProjectNotFoundError(f"项目不存在：{workspace_key or workspace}")

    def select_session(self, session_id: str) -> Session:
        """切换到指定历史或运行中会话，不影响其他并发运行会话。"""
        if self.is_session_compacting(session_id):
            raise TaskConflictError("该会话正在压缩上下文，请稍候再切换。")
        if self.session.id == session_id and (
            self.session.has_content or self.is_session_running(session_id)
        ):
            return self.session
        live = self._live_sessions.get(session_id)
        if live is not None:
            loaded = live
        else:
            record = self._load_stored_record(session_id)
            if record is None:
                raise SessionNotFoundError(f"会话不存在：{session_id}")
            loaded = Session.from_dict(record)
            loaded._on_change = self.persist_session
        if self.session.has_content:
            self.persist_session(self.session)
            if self.is_session_running(self.session.id):
                self._live_sessions[self.session.id] = self.session
        self.session = loaded
        if self.is_session_running(loaded.id):
            self._live_sessions[loaded.id] = loaded
        if loaded.workspace:
            self.workspace = loaded.workspace
            self.active_project_key = normalize_workspace_key(loaded.workspace)
        self._summaries[loaded.id] = loaded.summary()
        self._prune_inactive_cache()
        return loaded

    def rename_session(self, session_id: str, title: str) -> dict[str, Any]:
        if self.is_session_compacting(session_id):
            raise TaskConflictError("该会话正在压缩上下文，请稍候再重命名。")
        cleaned = " ".join((title or "").split())
        if not cleaned:
            raise ValueError("会话标题不能为空。")
        target: Session | None = None
        if self.session.id == session_id and self.session.has_content:
            target = self.session
        elif session_id in self._live_sessions:
            target = self._live_sessions[session_id]
        if target is not None:
            target.title = cleaned
            target.title_source = "user"
            target.save()
            return target.summary()
        record = self._load_stored_record(session_id)
        if record is None:
            raise SessionNotFoundError(f"会话不存在：{session_id}")
        session = Session.from_dict(record)
        session.title = cleaned
        session.title_source = "user"
        session.updated_at = utc_now_iso()
        self.persist_session(session)
        return session.summary()

    def apply_auto_title(
        self,
        session_id: str,
        title: str,
        source: str = "auto",
    ) -> dict[str, Any] | None:
        """写入自动生成的标题；若用户已手动改名则不覆盖。"""
        if self.is_session_compacting(session_id):
            return None
        target: Session | None = None
        if self.session.id == session_id and self.session.has_content:
            target = self.session
        elif session_id in self._live_sessions:
            target = self._live_sessions[session_id]
        if target is not None:
            if target.title_source == "user":
                return None
            if source == "auto" and title.strip():
                target.title = title.strip()
            target.title_source = source
            target.save()
            return target.summary()

        record = self._load_stored_record(session_id)
        if record is None:
            return None
        session = Session.from_dict(record)
        if session.title_source == "user":
            return None
        if source == "auto" and title.strip():
            session.title = title.strip()
        session.title_source = source
        session.updated_at = utc_now_iso()
        self.persist_session(session)
        return session.summary()

    def delete_session(self, session_id: str) -> None:
        if self.is_session_running(session_id):
            raise TaskConflictError("该会话有任务正在运行，请先停止后再删除。")
        if self.is_session_compacting(session_id):
            raise TaskConflictError("该会话正在压缩上下文，请稍候再删除。")
        existed = session_id in self._summaries
        if self.store is not None:
            existed = self.store.delete_record(session_id) or existed
        else:
            existed = (self._memory_records.pop(session_id, None) is not None) or existed
        self._summaries.pop(session_id, None)
        self._live_sessions.pop(session_id, None)
        self._session_tasks.pop(session_id, None)
        if not existed and self.session.id != session_id:
            raise SessionNotFoundError(f"会话不存在：{session_id}")
        if self.session.id == session_id:
            self.session = self._new_draft_session()

    def list_sessions_payload(self) -> dict[str, Any]:
        enriched: list[dict[str, Any]] = []
        for raw_summary in self._summaries.values():
            sid = str(raw_summary.get("id") or "")
            task = self._session_tasks.get(sid)
            is_run = task is not None and task.state in (
                TaskState.PENDING,
                TaskState.RUNNING,
            )
            entry = dict(raw_summary)
            entry["running"] = is_run
            entry["task_id"] = task.id if is_run else None
            entry["status"] = task.state.value if is_run else (task.state.value if task else "idle")
            enriched.append(entry)

        summaries = sorted(
            enriched,
            key=lambda item: (
                str(item.get("updated_at") or ""),
                str(item.get("created_at") or ""),
            ),
            reverse=True,
        )
        running_sessions = self.running_sessions_payload()
        persisted = (
            self.project_store.list_projects()
            if self.project_store is not None
            else []
        )
        return {
            "active_session_id": self.session.id if self.session.has_content else None,
            "sessions": summaries,
            "workspace_groups": group_sessions_by_workspace(summaries),
            "projects": merge_projects_with_groups(persisted, summaries),
            "active_project_key": self.active_project_key,
            "running_sessions": running_sessions,
            "running_count": len(running_sessions),
        }

    def list_projects_payload(self) -> dict[str, Any]:
        listing = self.list_sessions_payload()
        return {
            "projects": listing["projects"],
            "active_project_key": listing["active_project_key"],
        }

    def state_payload(self, session_id: str | None = None) -> dict[str, Any]:
        if session_id:
            target = self.get_session_by_id(session_id)
            if target is None:
                raise SessionNotFoundError(f"会话不存在：{session_id}")
        else:
            target = self.session
        listing = self.list_sessions_payload()
        task = self._session_tasks.get(target.id)
        running = self.is_session_running(target.id)
        workspace = target.workspace or (self.workspace if target is self.session else None)
        return {
            "session": {
                "id": target.id,
                "title": target.title,
                "title_source": target.title_source,
                "workspace": target.workspace,
                "permission_mode": target.permission_mode,
                "created_at": target.created_at,
                "updated_at": target.updated_at,
                "tool_count": target.tool_count,
                "has_content": target.has_content,
                "transcript": list(target.transcript),
            },
            "permission_mode": target.permission_mode,
            "default_permission_mode": self._resolve_default_permission_mode(),
            "sessions": listing["sessions"],
            "workspace_groups": listing["workspace_groups"],
            "projects": listing["projects"],
            "active_project_key": listing["active_project_key"],
            "running_sessions": listing["running_sessions"],
            "running_count": listing["running_count"],
            "any_running": listing["running_count"] > 0,
            "task": task.snapshot() if task else None,
            "workspace": workspace,
            "running": running,
        }

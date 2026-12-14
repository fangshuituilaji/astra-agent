"""当前任务、停止状态与持久化多会话管理。"""

from __future__ import annotations

import asyncio
import copy
from dataclasses import dataclass, field
from typing import Any, Callable
from uuid import uuid4

from app.events import Event, utc_now_iso
from app.schemas import TaskState
from app.sessions import (
    SessionStore,
    fallback_session_title,
    group_sessions_by_workspace,
    sanitize_loaded_transcript,
)


class TaskConflictError(Exception):
    """已有任务运行时又提交了新任务或尝试切换会话。"""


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
    messages: list[dict[str, Any]] = field(default_factory=list)
    transcript: list[dict[str, Any]] = field(default_factory=list)
    subagents: list[dict[str, Any]] = field(default_factory=list)
    last_usage: dict[str, Any] | None = None
    tool_count: int = 0
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)
    _on_change: Callable[[Session], None] | None = field(
        default=None, repr=False, compare=False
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
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "tool_count": self.tool_count,
            "message_count": len(self.transcript),
        }

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": self.id,
            "title": self.title,
            "title_source": self.title_source,
            "workspace": self.workspace,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "tool_count": self.tool_count,
            "messages": copy.deepcopy(self.messages),
            "transcript": copy.deepcopy(self.transcript),
            "subagents": copy.deepcopy(self.subagents),
        }
        if self.system_prompt:
            payload["system_prompt"] = self.system_prompt
            payload["system_prompt_workspace"] = self.system_prompt_workspace
        if self.last_usage:
            payload["last_usage"] = copy.deepcopy(self.last_usage)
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
        raw_last_usage = data.get("last_usage")
        last_usage = (
            copy.deepcopy(raw_last_usage)
            if isinstance(raw_last_usage, dict)
            else None
        )
        return cls(
            id=str(data.get("id") or uuid4().hex),
            title=title,
            title_source=title_source,
            workspace=str(data.get("workspace") or ""),
            system_prompt=system_prompt,
            system_prompt_workspace=system_prompt_workspace,
            messages=copy.deepcopy(list(data.get("messages") or [])),
            transcript=transcript,
            subagents=subagents,
            last_usage=last_usage,
            tool_count=tool_count,
            created_at=created_at,
            updated_at=updated_at,
        )

    def reset(self) -> None:
        self.id = uuid4().hex
        self.title = "新会话"
        self.title_source = "draft"
        self.workspace = ""
        self.system_prompt = None
        self.system_prompt_workspace = ""
        self.messages.clear()
        self.transcript.clear()
        self.subagents.clear()
        self.last_usage = None
        self.tool_count = 0
        now = utc_now_iso()
        self.created_at = now
        self.updated_at = now

    def record_usage(
        self,
        usage: dict[str, Any] | None,
        *,
        model: str = "",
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
        self.save()

    def upsert_subagent(self, record: dict[str, Any]) -> None:
        subagent_id = str(record.get("subagent_id") or "")
        if not subagent_id:
            return
        copied = copy.deepcopy(record)
        for index, existing in enumerate(self.subagents):
            if existing.get("subagent_id") == subagent_id:
                self.subagents[index] = copied
                self.save()
                return
        self.subagents.append(copied)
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

    def record_assistant(self, task_id: str, content: str) -> None:
        self.transcript.append(
            {
                "kind": "assistant",
                "task_id": task_id,
                "content": content,
                "timestamp": utc_now_iso(),
            }
        )
        self.save()

    def record_thinking_started(self, task_id: str, thinking_id: str) -> None:
        self.transcript.append(
            {
                "kind": "thinking",
                "task_id": task_id,
                "thinking_id": thinking_id,
                "content": "",
                "length": 0,
                "summaries": [],
                "summary_status": "streaming",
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

    def update_thinking_summary(
        self,
        thinking_id: str,
        index: int,
        summary: str,
        status: str,
    ) -> None:
        item = self._find_thinking(thinking_id)
        if item is None:
            return
        summaries = item.setdefault("summaries", [])
        for record in summaries:
            if record.get("index") == index:
                record["summary"] = summary
                record["status"] = status
                self.save()
                return
        summaries.append({"index": index, "summary": summary, "status": status})
        summaries.sort(key=lambda record: record.get("index", 0))
        self.save()

    def finish_thinking(
        self,
        thinking_id: str,
        content: str,
        length: int,
        summaries: list[dict[str, Any]],
        summary_status: str,
    ) -> None:
        item = self._find_thinking(thinking_id)
        if item is None:
            return
        item["content"] = content
        item["length"] = length
        item["summaries"] = list(summaries)
        item["summary_status"] = summary_status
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

    def close_running_tools(self, message: str = "任务已停止。") -> None:
        changed = False
        for item in self.transcript:
            if item.get("kind") == "tool" and item.get("status") == "running":
                item["status"] = "stopped"
                item["error"] = {"code": "stopped", "message": message}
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
                self.save()
                return
        self.transcript.append(record)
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
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "error": self.error,
            "tool_count": self.tool_count,
            "event_count": len(self.events),
        }


class TaskManager:
    """管理当前运行任务与持久化多会话（同一时间只运行一个任务）。"""

    def __init__(self, store: SessionStore | None = None) -> None:
        self.store = store
        self._memory_records: dict[str, dict[str, Any]] = {}
        self._summaries: dict[str, dict[str, Any]] = {}
        self.session = self._new_draft_session()
        self.current_task: TaskRecord | None = None
        self.workspace: str | None = None
        if self.store is not None:
            self._load_existing_summaries()

    def _new_draft_session(self) -> Session:
        session = Session()
        session._on_change = self.persist_session
        return session

    def _load_existing_summaries(self) -> None:
        assert self.store is not None
        for record in self.store.list_records():
            session = Session.from_dict(record)
            self._summaries[session.id] = session.summary()

    def persist_session(self, session: Session | None = None) -> None:
        target = session or self.session
        if not target.has_content:
            return
        record = target.to_dict()
        self._summaries[target.id] = target.summary()
        if self.store is not None:
            self.store.save_record(record)
        else:
            self._memory_records[target.id] = record

    def _load_stored_record(self, session_id: str) -> dict[str, Any] | None:
        if self.store is not None:
            return self.store.load_record(session_id)
        record = self._memory_records.get(session_id)
        return copy.deepcopy(record) if record is not None else None

    @property
    def is_running(self) -> bool:
        task = self.current_task
        return task is not None and task.state in (TaskState.PENDING, TaskState.RUNNING)

    def create_task(
        self,
        prompt: str,
        workspace: str,
        attachments: list[dict[str, Any]] | None = None,
    ) -> TaskRecord:
        if self.is_running:
            raise TaskConflictError("已有任务正在运行，请先停止或等待任务结束。")
        att_list = copy.deepcopy(list(attachments or []))
        is_first_turn = not self.session.has_content
        self.session.workspace = workspace
        if is_first_turn and self.session.title_source == "draft":
            title_seed = prompt or (
                f"查看图片 {att_list[0].get('filename') or ''}".strip()
                if att_list
                else "新会话"
            )
            self.session.title = fallback_session_title(title_seed)
            self.session.title_source = "pending"
        task = TaskRecord(
            prompt=prompt,
            workspace=workspace,
            attachments=att_list,
            session_id=self.session.id,
            is_first_turn=is_first_turn,
        )
        self.current_task = task
        self.workspace = workspace
        self.session.record_user(task.id, prompt, attachments=att_list or None)
        return task

    def get_task(self, task_id: str) -> TaskRecord:
        task = self.current_task
        if task is None or task.id != task_id:
            raise TaskNotFoundError(f"任务不存在：{task_id}")
        return task

    def start_runner(self, task: TaskRecord, coroutine: Any) -> None:
        task.runner = asyncio.create_task(coroutine, name=f"myagent-task-{task.id}")

    async def stop_task(self, task_id: str) -> TaskRecord:
        task = self.get_task(task_id)
        if task.state.is_terminal:
            return task
        task.request_stop()
        await self.terminate_process(task)
        return task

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

    def reset_session(self) -> None:
        """开启新的空白草稿会话，同时保留已持久化的历史会话。"""
        if self.is_running:
            raise TaskConflictError("任务运行中，无法新建会话。请先停止当前任务。")
        if self.session.has_content:
            self.persist_session(self.session)
        self.session = self._new_draft_session()
        self.current_task = None

    def select_session(self, session_id: str) -> Session:
        if self.is_running:
            raise TaskConflictError("任务运行中，无法切换会话。请先停止当前任务。")
        if self.session.id == session_id and self.session.has_content:
            return self.session
        record = self._load_stored_record(session_id)
        if record is None:
            raise SessionNotFoundError(f"会话不存在：{session_id}")
        if self.session.has_content:
            self.persist_session(self.session)
        loaded = Session.from_dict(record)
        loaded._on_change = self.persist_session
        self.session = loaded
        self.current_task = None
        if loaded.workspace:
            self.workspace = loaded.workspace
        self._summaries[loaded.id] = loaded.summary()
        return loaded

    def rename_session(self, session_id: str, title: str) -> dict[str, Any]:
        cleaned = " ".join((title or "").split())
        if not cleaned:
            raise ValueError("会话标题不能为空。")
        if self.session.id == session_id and self.session.has_content:
            self.session.title = cleaned
            self.session.title_source = "user"
            self.session.save()
            return self.session.summary()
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
        if self.session.id == session_id and self.session.has_content:
            if self.session.title_source == "user":
                return None
            if source == "auto" and title.strip():
                self.session.title = title.strip()
            self.session.title_source = source
            self.session.save()
            return self.session.summary()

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
        if self.is_running and self.session.id == session_id:
            raise TaskConflictError("当前会话有任务正在运行，请先停止后再删除。")
        existed = session_id in self._summaries
        if self.store is not None:
            existed = self.store.delete_record(session_id) or existed
        else:
            existed = (self._memory_records.pop(session_id, None) is not None) or existed
        self._summaries.pop(session_id, None)
        if not existed and self.session.id != session_id:
            raise SessionNotFoundError(f"会话不存在：{session_id}")
        if self.session.id == session_id:
            self.session = self._new_draft_session()
            self.current_task = None

    def list_sessions_payload(self) -> dict[str, Any]:
        summaries = sorted(
            self._summaries.values(),
            key=lambda item: (
                str(item.get("updated_at") or ""),
                str(item.get("created_at") or ""),
            ),
            reverse=True,
        )
        return {
            "active_session_id": self.session.id if self.session.has_content else None,
            "sessions": summaries,
            "workspace_groups": group_sessions_by_workspace(summaries),
        }

    def state_payload(self) -> dict[str, Any]:
        listing = self.list_sessions_payload()
        return {
            "session": {
                "id": self.session.id,
                "title": self.session.title,
                "title_source": self.session.title_source,
                "workspace": self.session.workspace,
                "created_at": self.session.created_at,
                "updated_at": self.session.updated_at,
                "tool_count": self.session.tool_count,
                "has_content": self.session.has_content,
                "transcript": list(self.session.transcript),
            },
            "sessions": listing["sessions"],
            "workspace_groups": listing["workspace_groups"],
            "task": self.current_task.snapshot() if self.current_task else None,
            "workspace": self.workspace,
            "running": self.is_running,
        }

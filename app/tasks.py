"""当前任务、停止状态和当前会话记录。"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from app.events import Event, utc_now_iso
from app.schemas import TaskState


class TaskConflictError(Exception):
    """已有任务运行时又提交了新任务。"""


class TaskNotFoundError(Exception):
    """任务 ID 不存在。"""


@dataclass
class Session:
    """当前进程内的唯一会话，保存模型上下文与界面展示记录。"""

    messages: list[dict[str, Any]] = field(default_factory=list)
    transcript: list[dict[str, Any]] = field(default_factory=list)
    tool_count: int = 0
    created_at: str = field(default_factory=utc_now_iso)

    def reset(self) -> None:
        self.messages.clear()
        self.transcript.clear()
        self.tool_count = 0
        self.created_at = utc_now_iso()

    def record_user(self, task_id: str, content: str) -> None:
        self.transcript.append(
            {
                "kind": "user",
                "task_id": task_id,
                "content": content,
                "timestamp": utc_now_iso(),
            }
        )

    def record_assistant(self, task_id: str, content: str) -> None:
        self.transcript.append(
            {
                "kind": "assistant",
                "task_id": task_id,
                "content": content,
                "timestamp": utc_now_iso(),
            }
        )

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
                return
        summaries.append({"index": index, "summary": summary, "status": status})
        summaries.sort(key=lambda record: record.get("index", 0))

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

    def close_running_tools(self, message: str = "任务已停止。") -> None:
        for item in self.transcript:
            if item.get("kind") == "tool" and item.get("status") == "running":
                item["status"] = "stopped"
                item["error"] = {"code": "stopped", "message": message}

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
                return
        self.transcript.append(record)


@dataclass
class TaskRecord:
    """单个任务的运行状态、事件历史和 SSE 通知条件。"""

    prompt: str
    workspace: str
    id: str = field(default_factory=lambda: uuid4().hex)
    state: TaskState = TaskState.PENDING
    created_at: str = field(default_factory=utc_now_iso)
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    tool_count: int = 0
    events: list[Event] = field(default_factory=list)
    stop_event: asyncio.Event = field(default_factory=asyncio.Event)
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

    @property
    def terminal_event_sent(self) -> bool:
        return any(
            event.type in ("task.completed", "task.failed", "task.stopped")
            for event in self.events
        )

    def snapshot(self) -> dict[str, Any]:
        return {
            "task_id": self.id,
            "prompt": self.prompt,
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
    """MVP 同一时间只维护一个任务和一个会话。"""

    def __init__(self) -> None:
        self.session = Session()
        self.current_task: TaskRecord | None = None
        self.workspace: str | None = None

    @property
    def is_running(self) -> bool:
        task = self.current_task
        return task is not None and task.state in (TaskState.PENDING, TaskState.RUNNING)

    def create_task(self, prompt: str, workspace: str) -> TaskRecord:
        if self.is_running:
            raise TaskConflictError("已有任务正在运行，请先停止或等待任务结束。")
        task = TaskRecord(prompt=prompt, workspace=workspace)
        self.current_task = task
        self.workspace = workspace
        self.session.record_user(task.id, prompt)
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

    async def terminate_process(self, task: TaskRecord) -> None:
        process = task.current_process
        if process is None or process.returncode is not None:
            return
        from app.tools.commands import terminate_process

        await terminate_process(process)
        if task.current_process is process:
            task.current_process = None

    def reset_session(self) -> None:
        if self.is_running:
            raise TaskConflictError("任务运行中，无法新建会话。请先停止当前任务。")
        self.session.reset()
        self.current_task = None

    def state_payload(self) -> dict[str, Any]:
        return {
            "session": {
                "created_at": self.session.created_at,
                "tool_count": self.session.tool_count,
                "transcript": list(self.session.transcript),
            },
            "task": self.current_task.snapshot() if self.current_task else None,
            "workspace": self.workspace,
            "running": self.is_running,
        }

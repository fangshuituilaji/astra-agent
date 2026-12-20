"""思考原文累积与展示事件。"""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import uuid4

from app.config import Settings
from app.tasks import Session, TaskRecord


@dataclass(frozen=True)
class ThinkingConfig:
    enabled: bool = True
    threshold: int = field(default=100, repr=False, compare=False)
    chunk_chars: int = field(default=600, repr=False, compare=False)
    max_chars: int = field(default=40, repr=False, compare=False)
    timeout_seconds: float = field(default=30.0, repr=False, compare=False)
    concurrency: int = field(default=3, repr=False, compare=False)

    @classmethod
    def from_settings(cls, settings: Settings) -> "ThinkingConfig":
        return cls(enabled=settings.thinking_summary_enabled)


class ThinkingTracker:
    """管理一轮模型思考的原文累积、展示和取消。"""

    def __init__(
        self,
        task: TaskRecord,
        session: Session,
        config: ThinkingConfig | None = None,
    ) -> None:
        self.task = task
        self.session = session
        self.config = config or ThinkingConfig()
        self.thinking_id = uuid4().hex
        self.buffer = ""
        self.started = False
        self.finished = False
        self.cancelled = False

    async def on_reasoning_delta(self, delta: str) -> None:
        if not self.config.enabled or not delta or self.finished or self.cancelled:
            return

        before = len(self.buffer)
        self.buffer += delta
        if not self.started:
            self.started = True
            self.session.record_thinking_started(self.task.id, self.thinking_id)
            await self.task.publish(
                "model.thinking.started",
                {"thinking_id": self.thinking_id, "length": 0},
            )

        await self.task.publish(
            "model.thinking.delta",
            {
                "thinking_id": self.thinking_id,
                "delta": delta,
                "length": before + len(delta),
            },
        )

        self.session.update_thinking_content(
            self.thinking_id, self.buffer, len(self.buffer)
        )

    def flush_tail(self) -> None:
        """原文已实时累积，正文开始时无需额外结算。"""

    async def finish(self) -> None:
        if not self.started or self.finished:
            return
        self.finished = True

        status = (
            "stopped"
            if self.task.stop_requested or self.task.steer_requested
            else "completed"
        )
        self.session.finish_thinking(
            self.thinking_id,
            self.buffer,
            len(self.buffer),
            status,
        )
        await self.task.publish(
            "model.thinking.finished",
            {
                "thinking_id": self.thinking_id,
                "content": self.buffer,
                "length": len(self.buffer),
                "status": status,
            },
        )

    async def cancel(self) -> None:
        if not self.started or self.finished:
            return
        self.cancelled = True
        self.finished = True
        self.session.finish_thinking(
            self.thinking_id,
            self.buffer,
            len(self.buffer),
            "stopped",
        )
        await self.task.publish(
            "model.thinking.finished",
            {
                "thinking_id": self.thinking_id,
                "content": self.buffer,
                "length": len(self.buffer),
                "status": "stopped",
            },
        )

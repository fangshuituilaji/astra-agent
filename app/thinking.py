"""思考内容累积、按标点分块与摘要任务。"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from app.config import Settings
from app.model import ModelClient
from app.tasks import Session, TaskRecord


logger = logging.getLogger("myagent.thinking")

BOUNDARY_LOOKBACK = 100
FINISH_WAIT_SECONDS = 10.0
STOP_POLL_SECONDS = 0.2


@dataclass(frozen=True)
class ThinkingConfig:
    enabled: bool = True
    threshold: int = 100
    chunk_chars: int = 600
    max_chars: int = 40
    timeout_seconds: float = 30.0
    concurrency: int = 3

    @classmethod
    def from_settings(cls, settings: Settings) -> "ThinkingConfig":
        return cls(
            enabled=settings.thinking_summary_enabled,
            threshold=settings.thinking_summary_threshold,
            chunk_chars=settings.thinking_summary_chunk_chars,
            max_chars=settings.thinking_summary_max_chars,
            timeout_seconds=settings.thinking_summary_timeout_seconds,
            concurrency=settings.thinking_summary_concurrency,
        )


def find_chunk_cut(
    text: str,
    start: int,
    target: int,
    lookback: int = BOUNDARY_LOOKBACK,
) -> int:
    """在 target 之前的回看窗口内寻找最近的句号或换行。

    找到时返回分界符之后的位置，保证切分不截断句子；
    找不到时返回 target，由调用方硬切。
    """
    window_start = max(start, target - lookback)
    for index in range(target - 1, window_start - 1, -1):
        char = text[index]
        if char in ("\n", "。"):
            return index + 1
        if char == "." and index + 1 < len(text) and text[index + 1].isspace():
            return index + 1
    return target


class ThinkingTracker:
    """管理一轮模型思考的展示、分块摘要、降级和取消。"""

    def __init__(
        self,
        task: TaskRecord,
        session: Session,
        model: ModelClient,
        config: ThinkingConfig | None = None,
    ) -> None:
        self.task = task
        self.session = session
        self.model = model
        self.config = config or ThinkingConfig()
        self.thinking_id = uuid4().hex
        self.buffer = ""
        self.summarized_upto = 0
        self.next_index = 0
        self.summaries: dict[int, dict[str, Any]] = {}
        self.started = False
        self.finished = False
        self.cancelled = False
        self._tasks: dict[asyncio.Task[None], int] = {}
        self._semaphore = asyncio.Semaphore(max(1, self.config.concurrency))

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

        # 短思考直接流式展示：只推送不超过阈值的部分，超过后切换为摘要模式。
        if before < self.config.threshold:
            visible = delta[: self.config.threshold - before]
            if visible:
                await self.task.publish(
                    "model.thinking.delta",
                    {
                        "thinking_id": self.thinking_id,
                        "delta": visible,
                        "length": before + len(visible),
                    },
                )

        self.session.update_thinking_content(
            self.thinking_id, self.buffer, len(self.buffer)
        )

        while len(self.buffer) - self.summarized_upto >= self.config.chunk_chars:
            target = self.summarized_upto + self.config.chunk_chars
            cut = find_chunk_cut(self.buffer, self.summarized_upto, target)
            chunk = self.buffer[self.summarized_upto:cut]
            self.summarized_upto = cut
            self._queue_summary(chunk)

    def flush_tail(self) -> None:
        """正文开始流式输出时提前提交剩余思考尾巴的摘要任务（不阻塞正文流）。"""
        if not self.started or self.finished or self.cancelled:
            return
        tail = self.buffer[self.summarized_upto:]
        if not tail:
            return
        self.summarized_upto = len(self.buffer)
        self._queue_summary(tail)

    async def finish(self) -> None:
        if not self.started or self.finished:
            return
        self.finished = True

        tail = self.buffer[self.summarized_upto:]
        self.summarized_upto = len(self.buffer)
        self._queue_summary(tail)
        stopped = self.task.stop_requested or self.task.steer_requested
        await self._wait_pending(stopped)
        if self.cancelled:
            return
        stopped = stopped or self.task.stop_requested or self.task.steer_requested

        statuses = [record["status"] for record in self.summaries.values()]
        if stopped:
            summary_status = "stopped"
        elif not statuses:
            summary_status = "skipped"
        elif all(status == "ready" for status in statuses):
            summary_status = "completed"
        elif all(status == "failed" for status in statuses):
            summary_status = "failed"
        else:
            summary_status = "partial"

        ordered = [self.summaries[index] for index in sorted(self.summaries)]
        self.session.finish_thinking(
            self.thinking_id,
            self.buffer,
            len(self.buffer),
            ordered,
            summary_status,
        )
        await self.task.publish(
            "model.thinking.finished",
            {
                "thinking_id": self.thinking_id,
                "content": self.buffer,
                "length": len(self.buffer),
                "total_chunks": len(ordered),
                "summary_status": summary_status,
            },
        )

    async def cancel(self) -> None:
        if not self.started or self.finished:
            return
        self.cancelled = True
        self.finished = True
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        for index in list(self.summaries):
            if self.summaries[index]["status"] == "pending":
                self._set_summary(index, "", "failed")

        ordered = [self.summaries[index] for index in sorted(self.summaries)]
        self.session.finish_thinking(
            self.thinking_id,
            self.buffer,
            len(self.buffer),
            ordered,
            "stopped",
        )
        await self.task.publish(
            "model.thinking.finished",
            {
                "thinking_id": self.thinking_id,
                "content": self.buffer,
                "length": len(self.buffer),
                "total_chunks": len(ordered),
                "summary_status": "stopped",
            },
        )

    def _queue_summary(self, chunk: str) -> None:
        if len(chunk.strip()) <= self.config.threshold:
            return
        index = self.next_index
        self.next_index += 1
        self.summaries[index] = {
            "index": index,
            "summary": "",
            "status": "pending",
        }
        self.session.update_thinking_summary(
            self.thinking_id, index, "", "pending", persist=False
        )
        task = asyncio.create_task(
            self._run_summary(index, chunk),
            name=f"summary-{self.thinking_id}-{index}",
        )
        self._tasks[task] = index

    async def _run_summary(self, index: int, chunk: str) -> None:
        async with self._semaphore:
            if self.cancelled:
                self._set_summary(index, "", "failed")
                return
            try:
                summary = await asyncio.wait_for(
                    self.model.summarize(chunk, self.config.max_chars),
                    timeout=self.config.timeout_seconds,
                )
                status = "ready"
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - 单段失败必须降级
                logger.warning(
                    "思考摘要失败 thinking=%s chunk=%s type=%s",
                    self.thinking_id,
                    index,
                    type(exc).__name__,
                )
                summary = ""
                status = "failed"

        if self.cancelled:
            return
        self._set_summary(index, summary, status)
        await self.task.publish(
            "model.thinking.summary",
            {
                "thinking_id": self.thinking_id,
                "chunk_index": index,
                "summary": summary,
                "status": status,
            },
        )

    def _set_summary(self, index: int, summary: str, status: str) -> None:
        self.summaries[index] = {
            "index": index,
            "summary": summary,
            "status": status,
        }
        self.session.update_thinking_summary(
            self.thinking_id, index, summary, status
        )

    async def _wait_pending(self, stopped: bool) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + FINISH_WAIT_SECONDS
        while self._tasks:
            if stopped or self.task.stop_requested or self.task.steer_requested:
                break
            remaining = deadline - loop.time()
            if remaining <= 0:
                break
            pending = list(self._tasks)
            done, _ = await asyncio.wait(
                pending,
                timeout=min(STOP_POLL_SECONDS, remaining),
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in done:
                self._tasks.pop(task, None)

        cancelled_tasks: list[asyncio.Task[None]] = []
        for task, index in list(self._tasks.items()):
            self._tasks.pop(task, None)
            if task.done():
                continue
            task.cancel()
            cancelled_tasks.append(task)
            self._set_summary(index, "", "failed")
        if cancelled_tasks:
            await asyncio.gather(*cancelled_tasks, return_exceptions=True)

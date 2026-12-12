"""Agent 主循环：串联模型响应、工具调用和观察结果。"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
from typing import Any, Awaitable, Callable, TypeVar
from uuid import uuid4

from app.model import ModelClient, ModelError
from app.schemas import TaskState, ToolCallRequest
from app.tasks import Session, TaskRecord
from app.thinking import ThinkingConfig, ThinkingTracker
from app.tools.base import ToolContext
from app.tools.registry import ToolRegistry


logger = logging.getLogger("myagent.agent")

T = TypeVar("T")
TITLE_WAIT_GRACE_SECONDS = 2.5
TitleUpdateHandler = Callable[[str, str, str], dict[str, Any] | None]


class TaskStopped(Exception):
    """任务已被用户停止。"""


def build_system_prompt(workspace: str) -> str:
    return (
        "你是 MyAgent，一个在用户本地工作目录中执行任务的个人 Agent。\n"
        f"当前工作目录：{workspace}\n\n"
        "工作规则：\n"
        "1. 使用提供的工具读取文件、写入文件、列出目录或执行命令，不要编造工具结果。\n"
        "2. 文件路径优先使用相对工作目录的路径；所有操作都限制在当前工作目录内。\n"
        "3. 命令必须是能在非交互环境下结束的命令；不要启动需要持续运行或等待输入的程序。\n"
        "4. 每次工具调用后，根据返回结果决定下一步：继续调用工具，或给出最终回复。\n"
        "5. 工具失败时说明可读原因，并根据错误决定重试、调整方案或结束任务。\n"
        "6. 任务完成后，用简洁的中文总结你做了什么、结果如何；不要输出与任务无关的内容。"
    )


class AgentRunner:
    def __init__(
        self,
        task: TaskRecord,
        session: Session,
        model: ModelClient,
        registry: ToolRegistry,
        thinking_config: ThinkingConfig | None = None,
        on_auto_title: TitleUpdateHandler | None = None,
    ) -> None:
        self.task = task
        self.session = session
        self.model = model
        self.registry = registry
        self.thinking_config = thinking_config or ThinkingConfig()
        self._on_auto_title = on_auto_title
        self._thinking: ThinkingTracker | None = None
        self._title_task: asyncio.Task[None] | None = None
        self._active_stream: tuple[str, list[str]] | None = None
        self._finished = False

    @staticmethod
    def _supports_content_delta(stream_fn: Any) -> bool:
        try:
            params = inspect.signature(stream_fn).parameters
        except (TypeError, ValueError):
            return False
        if "on_content_delta" in params:
            return True
        return any(
            param.kind == inspect.Parameter.VAR_KEYWORD for param in params.values()
        )

    async def run(self) -> None:
        task = self.task
        logger.info("任务开始 task=%s workspace=%s", task.id, task.workspace)
        await task.set_state(TaskState.RUNNING)
        self.session.messages.append({"role": "user", "content": task.prompt})
        self.session.save()
        self._maybe_start_title_generation()
        try:
            while True:
                self._raise_if_stopped()
                tracker = ThinkingTracker(
                    task, self.session, self.model, self.thinking_config
                )
                self._thinking = tracker
                stream_message_id: str | None = None
                stream_parts: list[str] = []
                self._active_stream = None

                async def on_content_delta(delta: str) -> None:
                    nonlocal stream_message_id
                    if not delta or self.task.stop_requested:
                        return
                    if stream_message_id is None:
                        tracker.flush_tail()
                        stream_message_id = uuid4().hex
                        self._active_stream = (stream_message_id, stream_parts)
                        await task.publish(
                            "model.message.started",
                            {"message_id": stream_message_id},
                        )
                    stream_parts.append(delta)
                    await task.publish(
                        "model.message.delta",
                        {"message_id": stream_message_id, "delta": delta},
                    )

                if self._supports_content_delta(self.model.stream):
                    stream_coro = self.model.stream(
                        self._chat_messages(),
                        self.registry.definitions(),
                        tracker.on_reasoning_delta,
                        on_content_delta,
                    )
                else:
                    stream_coro = self.model.stream(
                        self._chat_messages(),
                        self.registry.definitions(),
                        tracker.on_reasoning_delta,
                    )
                reply = await self._await_or_stop(stream_coro)
                await tracker.finish()
                self._raise_if_stopped()

                if reply.tool_calls:
                    self._active_stream = None
                    await self._handle_tool_calls(
                        reply.tool_calls,
                        reply.content,
                        reply.reasoning_content,
                        message_id=stream_message_id,
                    )
                    continue

                self._active_stream = None
                content = (reply.content or "").strip()
                if not content:
                    raise ModelError("模型既没有返回文本，也没有请求工具。")
                assistant_message: dict[str, Any] = {
                    "role": "assistant",
                    "content": content,
                }
                if reply.reasoning_content is not None:
                    assistant_message["reasoning_content"] = reply.reasoning_content
                self.session.messages.append(assistant_message)
                self.session.record_assistant(task.id, content)
                message_payload: dict[str, Any] = {"content": content, "final": True}
                if stream_message_id is not None:
                    message_payload["message_id"] = stream_message_id
                await task.publish("model.message", message_payload)
                await self._await_title_gracefully()
                await self._finish(
                    TaskState.COMPLETED,
                    "task.completed",
                    {"message": "任务已完成。", "content": content},
                )
                return
        except TaskStopped:
            await self._finalize_partial_stream()
            await self._safe_cancel_thinking()
            await self._safe_cancel_title()
            self.session.close_running_tools()
            self.session.record_notice(task.id, "stopped", "任务已停止。")
            await self._finish(
                TaskState.STOPPED,
                "task.stopped",
                {"message": "任务已停止。"},
            )
        except ModelError as exc:
            await self._finalize_partial_stream()
            await self._safe_cancel_thinking()
            await self._safe_cancel_title()
            task.error = exc.message
            self.session.close_running_tools()
            self.session.record_notice(task.id, "failed", exc.message)
            await self._finish(
                TaskState.FAILED,
                "task.failed",
                {"message": exc.message},
            )
        except asyncio.CancelledError:
            await self._finalize_partial_stream()
            await self._safe_cancel_thinking()
            await self._safe_cancel_title()
            self.session.close_running_tools()
            task.error = "任务已停止。"
            self.session.record_notice(task.id, "stopped", "任务已停止。")
            await self._finish(
                TaskState.STOPPED,
                "task.stopped",
                {"message": "任务已停止。"},
            )
            raise
        except Exception as exc:  # noqa: BLE001 - 任务边界必须兜底，服务不能退出
            logger.warning("任务异常 task=%s type=%s", task.id, type(exc).__name__)
            await self._finalize_partial_stream()
            await self._safe_cancel_thinking()
            await self._safe_cancel_title()
            message = f"任务执行异常：{type(exc).__name__}"
            task.error = message
            self.session.close_running_tools()
            self.session.record_notice(task.id, "failed", message)
            await self._finish(
                TaskState.FAILED,
                "task.failed",
                {"message": message},
            )
        finally:
            task.current_process = None
            logger.info(
                "任务结束 task=%s state=%s tools=%s",
                task.id,
                task.state.value,
                task.tool_count,
            )

    def _chat_messages(self) -> list[dict[str, Any]]:
        return [
            {"role": "system", "content": build_system_prompt(self.task.workspace)},
            *self.session.messages,
        ]

    async def _finalize_partial_stream(self) -> None:
        """若在正文流式输出中途被停止或出错，保留已输出内容到记录并通知前端收尾。"""
        active = self._active_stream
        self._active_stream = None
        if active is None:
            return
        message_id, parts = active
        partial = "".join(parts).strip()
        if not partial:
            return
        self.session.record_assistant(self.task.id, partial)
        try:
            await self.task.publish(
                "model.message",
                {
                    "message_id": message_id,
                    "content": partial,
                    "final": False,
                    "stopped": True,
                },
            )
        except Exception:  # noqa: BLE001
            pass

    async def _handle_tool_calls(
        self,
        tool_calls: list[ToolCallRequest],
        content: str | None,
        reasoning_content: str | None,
        message_id: str | None = None,
    ) -> None:
        task = self.task
        if content and content.strip():
            text = content.strip()
            self.session.record_assistant(task.id, text)
            message_payload: dict[str, Any] = {"content": text, "final": False}
            if message_id is not None:
                message_payload["message_id"] = message_id
            await task.publish("model.message", message_payload)

        assistant_message: dict[str, Any] = {
            "role": "assistant",
            "content": content,
            "tool_calls": [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {"name": call.name, "arguments": call.arguments},
                }
                for call in tool_calls
            ],
        }
        if reasoning_content is not None:
            assistant_message["reasoning_content"] = reasoning_content
        self.session.messages.append(assistant_message)
        self.session.save()

        for call in tool_calls:
            self._raise_if_stopped()
            await self._execute_tool(call)

    async def _execute_tool(self, call: ToolCallRequest) -> None:
        task = self.task
        display_arguments: Any
        try:
            parsed = json.loads(call.arguments) if call.arguments.strip() else {}
            display_arguments = parsed
        except json.JSONDecodeError:
            display_arguments = call.arguments

        await task.publish(
            "tool.started",
            {
                "tool_call_id": call.id,
                "name": call.name,
                "arguments": display_arguments,
            },
        )
        self.session.record_tool_started(
            task.id, call.id, call.name, display_arguments
        )
        task.tool_count += 1

        result = await self._await_or_stop(
            self.registry.execute(
                call.name,
                call.arguments,
                ToolContext(workspace=task.workspace, task=task),
            )
        )
        error = result.error.model_dump() if result.error else None
        logger.info(
            "工具完成 task=%s tool=%s ok=%s duration_ms=%s",
            task.id,
            call.name,
            result.ok,
            result.duration_ms,
        )
        self.session.record_tool_finished(
            task.id,
            call.id,
            call.name,
            display_arguments,
            result.ok,
            result.data,
            error,
            result.duration_ms,
        )
        await task.publish(
            "tool.finished",
            {
                "tool_call_id": call.id,
                "name": call.name,
                "arguments": display_arguments,
                "ok": result.ok,
                "data": result.data,
                "error": error,
                "duration_ms": result.duration_ms,
            },
        )
        self.session.messages.append(
            {
                "role": "tool",
                "tool_call_id": call.id,
                "content": json.dumps(
                    result.model_dump(mode="json"), ensure_ascii=False
                ),
            }
        )
        self.session.save()

    def _maybe_start_title_generation(self) -> None:
        if not self.task.is_first_turn or self.session.title_source != "pending":
            return
        generator = getattr(self.model, "generate_title", None)
        if not callable(generator):
            self._apply_title_update("", "fallback")
            return
        self._title_task = asyncio.create_task(
            self._generate_title_async(generator, self.task.prompt, self.session.id),
            name=f"myagent-title-{self.session.id}",
        )

    def _apply_title_update(self, title: str, source: str) -> dict[str, Any] | None:
        if self._on_auto_title is not None:
            return self._on_auto_title(self.session.id, title, source)
        if self.session.title_source == "user":
            return None
        if source == "auto" and title.strip():
            self.session.title = title.strip()
        self.session.title_source = source
        self.session.save()
        return self.session.summary()

    async def _generate_title_async(
        self,
        generator: Callable[[str], Awaitable[str]],
        prompt: str,
        session_id: str,
    ) -> None:
        try:
            title = await generator(prompt)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - 标题生成失败不影响主任务
            logger.warning(
                "自动生成会话标题失败 session=%s type=%s",
                session_id,
                type(exc).__name__,
            )
            self._apply_title_update("", "fallback")
            return

        updated = self._apply_title_update(title, "auto")
        if updated is not None:
            await self.task.publish(
                "session.title_updated",
                {
                    "session_id": updated["id"],
                    "title": updated["title"],
                    "title_source": updated["title_source"],
                    "workspace": updated["workspace"],
                },
            )

    async def _await_title_gracefully(self) -> None:
        title_task = self._title_task
        if title_task is None or title_task.done():
            return
        try:
            await asyncio.wait_for(
                asyncio.shield(title_task), timeout=TITLE_WAIT_GRACE_SECONDS
            )
        except asyncio.TimeoutError:
            logger.debug("会话标题仍在后台生成，先结束主任务。")
        except Exception:  # noqa: BLE001 - 标题异常不影响主任务终态
            pass

    async def _await_or_stop(self, awaitable: Awaitable[T]) -> T:
        """等待模型或工具完成，同时响应用户停止。"""
        if self.task.stop_requested:
            raise TaskStopped()

        future = asyncio.ensure_future(awaitable)
        stop_waiter = asyncio.ensure_future(self.task.stop_event.wait())
        try:
            done, _ = await asyncio.wait(
                {future, stop_waiter}, return_when=asyncio.FIRST_COMPLETED
            )
        except asyncio.CancelledError:
            future.cancel()
            stop_waiter.cancel()
            await asyncio.gather(future, stop_waiter, return_exceptions=True)
            raise

        if future in done:
            stop_waiter.cancel()
            await asyncio.gather(stop_waiter, return_exceptions=True)
            return future.result()

        future.cancel()
        await asyncio.gather(future, return_exceptions=True)
        raise TaskStopped()

    def _raise_if_stopped(self) -> None:
        if self.task.stop_requested:
            raise TaskStopped()

    async def _safe_cancel_thinking(self) -> None:
        tracker = self._thinking
        if tracker is None:
            return
        try:
            await tracker.cancel()
        except asyncio.CancelledError:
            pass

    async def _safe_cancel_title(self) -> None:
        title_task = self._title_task
        if title_task is None or title_task.done():
            return
        title_task.cancel()
        try:
            await title_task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        self._apply_title_update("", "fallback")

    async def _finish(
        self,
        state: TaskState,
        event_type: str,
        data: dict[str, Any],
    ) -> None:
        if self._finished:
            return
        self._finished = True
        await self.task.set_state(state)
        await self.task.publish(
            event_type,
            {
                "status": state.value,
                "error": self.task.error,
                **data,
            },
        )

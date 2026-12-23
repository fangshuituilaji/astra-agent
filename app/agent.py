"""Agent 主循环：串联模型响应、工具调用和观察结果。"""

from __future__ import annotations

import asyncio
import copy
import inspect
import json
import logging
from typing import TYPE_CHECKING, Any, Awaitable, Callable, TypeVar
from uuid import uuid4

from app.attachments import snapshot_markdown_workspace_images
from app.compaction import (
    build_handover_messages,
    compute_compaction_metrics,
    is_handover_prefix_only,
    normalize_compaction_config,
    serialize_history_for_compaction,
    should_compact_context,
)
from app.config import normalize_permission_mode
from app.context_usage import DEFAULT_CONTEXT_WINDOW, build_context_usage_snapshot
from app.model import ModelClient, ModelError
from app.schemas import PERMISSION_MODE_AUTO, PERMISSION_MODE_BYPASS, TaskState, ToolCallRequest
from app.sessions import normalize_workspace_key
from app.tasks import Session, TaskRecord
from app.thinking import ThinkingConfig, ThinkingTracker
from app.tools.base import ToolContext, extract_tool_images
from app.tools.registry import ToolRegistry

if TYPE_CHECKING:
    from app.attachments import AttachmentStore
    from app.background_jobs import BackgroundJobManager
    from app.skills import SkillManager
    from app.subagents import SubAgentManager, SubAgentModelFactory


logger = logging.getLogger("myagent.agent")

T = TypeVar("T")
TITLE_WAIT_GRACE_SECONDS = 2.5
TitleUpdateHandler = Callable[[str, str, str], dict[str, Any] | None]


class TaskStopped(Exception):
    """任务已被用户停止。"""


class TaskSteered(Exception):
    """任务运行中被用户新消息中途打断，需在保留上下文缓存的前提下追加新消息继续。"""

    def __init__(self, extra_images: list[dict[str, Any]] | None = None) -> None:
        super().__init__("task steered")
        self.extra_images = list(extra_images or [])


def build_system_prompt(
    workspace: str,
    available_models: list[dict[str, Any]] | None = None,
    available_skills: list[dict[str, Any]] | None = None,
    permission_mode: str = PERMISSION_MODE_AUTO,
) -> str:
    mode = normalize_permission_mode(permission_mode)
    boundary_rule = (
        "2. 当前处于 Bypass Permission（无限制）权限模式：read_file、write_file、list_files 与 "
        "read_skill_resource 可访问当前工作目录外的本地绝对/父级路径及 .env 敏感文件；"
        "run_command 可通过可选 cwd 参数在任意已存在目录中执行命令；请务必确认操作安全性。\n"
        if mode == PERMISSION_MODE_BYPASS
        else "2. 文件路径优先使用相对工作目录的路径；所有操作都限制在当前工作目录内。\n"
    )
    prompt = (
        "你是 Astra，一个在用户本地工作目录中执行任务的个人 Agent。\n"
        f"当前工作目录：{workspace}\n\n"
        "工作规则：\n"
        "1. 使用提供的工具读取文件（支持文本与常见图片）、写入文件、列出目录或执行命令，不要编造工具结果。\n"
        f"{boundary_rule}"
        "3. 普通短命令直接调用 run_command 执行；对于模型训练、长编译、持续构建等长时间运行的指令，"
        "使用 run_command(background=true) 在后台启动，并用 command_status 追踪日志进度或用 stop_command 终止；不要执行需要交互输入的命令。\n"
        "4. 当任务可以拆分、并行调研或需要不同专长模型协作时，你可以自主调用 run_subagent 派发子 Agent，"
        "并按需通过 model 和 reasoning_effort 参数为子 Agent 定义模型（留空则沿用当前主模型），"
        "用 subagent_status 查询后台子 Agent 进展，用 stop_subagent 立即停止指定或全部运行中的子 Agent。"
        "设 background=true 派发后，子 Agent 会在完成或失败时自动通过通知唤醒主 Agent 汇总结果，无需循环轮询 subagent_status（若无其他即时步骤可先简洁回复并结束本轮）。"
        "子 Agent 具备与你相同的本地文件/命令工具能力，其进展会实时显示在「任务」视图中（只读不可被用户修改，也不调用压缩或标题辅助模型）。\n"
        "5. 每次工具调用后，根据返回结果决定下一步：继续调用工具，或给出最终回复。\n"
        "6. 工具失败时说明可读原因，并根据错误决定重试、调整方案或结束任务。\n"
        "7. 任务完成后，用简洁的中文总结你做了什么、结果如何；不要输出与任务无关的内容。"
    )
    if available_models:
        lines = ["\n\n可用于定义子 Agent 的已注册模型列表（传入 run_subagent 的 model 参数）："]
        for item in available_models:
            model_id = str(item.get("id") or "").strip()
            if not model_id:
                continue
            display = str(item.get("display_name") or item.get("label") or model_id)
            levels = item.get("reasoning_levels") or []
            effort_part = f"；支持思考强度：{', '.join(levels)}" if levels else ""
            lines.append(f"- `{model_id}`（{display}{effort_part}）")
        if len(lines) > 1:
            prompt += "\n".join(lines)
    if available_skills:
        skill_lines = [
            "\n\n可用 Skills（渐进式披露：仅当任务匹配下列 description 或用户通过 `/技能名` 指定时，"
            "先调用 load_skill(name) 读取完整 SKILL.md 源文件，需要参考文件、模板或脚本时再调用 read_skill_resource(name, path)）："
        ]
        ordered_skills = sorted(
            (item for item in available_skills if isinstance(item, dict)),
            key=lambda item: (
                str(item.get("name") or "").lower(),
                str(item.get("name") or ""),
            ),
        )
        for item in ordered_skills:
            if item.get("enabled") is False or item.get("error"):
                continue
            skill_name = str(item.get("name") or "").strip()
            skill_desc = " ".join(str(item.get("description") or "").split())
            if not skill_name or not skill_desc:
                continue
            scope = str(item.get("scope") or "global").strip().lower()
            scope_label = "项目" if scope == "project" else "全局"
            skill_lines.append(f"- `{skill_name}`（{scope_label}）：{skill_desc}")
        if len(skill_lines) > 1:
            prompt += "\n".join(skill_lines)
    return prompt


class AgentRunner:
    def __init__(
        self,
        task: TaskRecord,
        session: Session,
        model: ModelClient,
        registry: ToolRegistry,
        thinking_config: ThinkingConfig | None = None,
        on_auto_title: TitleUpdateHandler | None = None,
        job_manager: "BackgroundJobManager | None" = None,
        attachment_store: "AttachmentStore | None" = None,
        subagent_manager: "SubAgentManager | None" = None,
        subagent_model_factory: "SubAgentModelFactory | None" = None,
        skill_manager: "SkillManager | None" = None,
        subagent_registry: ToolRegistry | None = None,
        available_models: list[dict[str, Any]] | None = None,
        context_window: int | None = None,
        context_window_source: str = "default",
        model_label: str = "",
        model_display: str = "",
        compaction_config: dict[str, Any] | None = None,
        summary_model_display: str = "",
        permission_mode: str | None = None,
    ) -> None:
        self.task = task
        self.session = session
        self.model = model
        self.registry = registry
        self.thinking_config = thinking_config or ThinkingConfig()
        self._on_auto_title = on_auto_title
        self.job_manager = job_manager
        self.attachment_store = attachment_store
        self.subagent_manager = subagent_manager
        self.subagent_model_factory = subagent_model_factory
        self.skill_manager = skill_manager
        self.subagent_registry = subagent_registry
        self.permission_mode = normalize_permission_mode(
            permission_mode
            if permission_mode is not None
            else getattr(session, "permission_mode", PERMISSION_MODE_AUTO)
        )
        self._available_models = copy.deepcopy(available_models) if available_models else None
        self._context_window = (
            int(context_window)
            if isinstance(context_window, int) and context_window >= 1024
            else DEFAULT_CONTEXT_WINDOW
        )
        self._context_window_source = context_window_source or "default"
        self._model_label = model_label or ""
        self._model_display = model_display or model_label or ""
        self._compaction_config = normalize_compaction_config(compaction_config)
        self._summary_model_display = summary_model_display or ""
        self._thinking: ThinkingTracker | None = None
        self._needs_compact_check = False
        self._title_task: asyncio.Task[None] | None = None
        self._active_stream: tuple[str, list[str]] | None = None
        self._finished = False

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

    @classmethod
    def _supports_content_delta(cls, stream_fn: Any) -> bool:
        return cls._supports_stream_param(stream_fn, "on_content_delta")

    def _current_cache_key(self) -> str:
        epoch = int(getattr(self.session, "compaction_epoch", 0) or 0)
        return (
            f"myagent-{self.session.id}-c{epoch}"
            if epoch > 0
            else f"myagent-{self.session.id}"
        )

    async def _maybe_compact(
        self,
        *,
        pending_user_message: dict[str, Any] | None = None,
        continue_mode: bool = False,
    ) -> bool:
        """若当前上下文已达到阈值，则用独立压缩模型全量压缩并在同会话无缝接力。"""
        prior_messages = list(self.session.messages)
        if not prior_messages or is_handover_prefix_only(prior_messages):
            return False

        system_prompt = self.session.system_prompt or self._resolve_system_prompt()
        tool_defs = self.registry.definitions()
        probe_messages = (
            prior_messages + [pending_user_message]
            if pending_user_message is not None
            else prior_messages
        )
        snap = build_context_usage_snapshot(
            messages=probe_messages,
            system_prompt=system_prompt,
            tool_definitions=tool_defs,
            last_usage=self.session.last_usage,
            context_window=self._context_window,
            context_window_source=self._context_window_source,
            model=self._model_label,
            model_display=self._model_display,
            streaming=True,
        )
        triggered, threshold = should_compact_context(
            int(snap.get("used_tokens") or 0),
            self._context_window,
            self._compaction_config,
        )
        if not triggered:
            return False

        compact_fn = getattr(self.model, "compact_history", None)
        if not callable(compact_fn):
            raise ModelError("当前模型客户端不支持上下文自动压缩。")

        payload_text = serialize_history_for_compaction(prior_messages)
        if not payload_text:
            return False

        logger.info(
            "触发上下文全量压缩 task=%s session=%s used=%s threshold=%s",
            self.task.id,
            self.session.id,
            snap.get("used_tokens"),
            threshold,
        )
        summary_text = await self._await_or_stop(compact_fn(payload_text))
        handover = build_handover_messages(summary_text, continue_mode=continue_mode)
        new_messages = (
            handover + [pending_user_message]
            if pending_user_message is not None
            else handover
        )
        meta, _after_snap = compute_compaction_metrics(
            before_messages=prior_messages,
            after_messages=new_messages,
            system_prompt=system_prompt,
            tool_definitions=tool_defs,
            before_last_usage=self.session.last_usage,
            context_window=self._context_window,
            context_window_source=self._context_window_source,
            model=self._model_label,
            model_display=self._model_display,
            summary_text=summary_text,
        )
        self.session.messages = new_messages
        self.session.last_usage = None
        self.session.compaction_epoch = (
            int(getattr(self.session, "compaction_epoch", 0) or 0) + 1
        )
        comp_record = self.session.record_compaction(
            task_id=self.task.id,
            before_tokens=meta["before_tokens"],
            after_tokens=meta["after_tokens"],
            freed_percent=meta["freed_percent"],
            compressed_message_count=meta["compressed_message_count"],
            summary=summary_text,
            summary_model=self._summary_model_display,
            trigger="auto",
            before_task_id=self.task.id if pending_user_message is not None else None,
        )
        event_payload = dict(comp_record)
        if pending_user_message is not None:
            event_payload["before_task_id"] = self.task.id
        await self.task.publish("context.compacted", event_payload)
        await self._publish_context_usage(streaming=True)
        return True

    async def run(self) -> None:
        task = self.task
        logger.info("任务开始 task=%s workspace=%s", task.id, task.workspace)
        await task.set_state(TaskState.RUNNING)
        user_message: dict[str, Any] = {
            "role": "user",
            "content": task.prompt or "请查看附带的图片。",
        }
        if task.attachments:
            user_message["attachments"] = copy.deepcopy(task.attachments)
        self._maybe_start_title_generation()
        try:
            self._raise_if_stopped()
            compacted_pre_turn = False
            try:
                compacted_pre_turn = await self._maybe_compact(
                    pending_user_message=user_message,
                    continue_mode=False,
                )
            except TaskSteered:
                self.session.messages.append(user_message)
                self.session.save()
                await self._apply_pending_steers()
                compacted_pre_turn = True
            if not compacted_pre_turn:
                if self.session.messages and self.session.messages[-1].get("role") == "user":
                    # 上一轮在模型回复前被停止/失败时可能留下悬空 user，先补助手占位保持协议合法。
                    self.session.messages.append(
                        {
                            "role": "assistant",
                            "content": "（上一轮回复在生成前已中断。）",
                            "reasoning_content": "",
                        }
                    )
                self.session.messages.append(user_message)
                self.session.save()
                await self._publish_context_usage(streaming=True)
            while True:
                self._raise_if_stopped()
                if self.task.steer_requested:
                    await self._apply_pending_steers()
                await self._apply_pending_notifications()
                if self._needs_compact_check:
                    self._needs_compact_check = False
                    try:
                        await self._maybe_compact(
                            pending_user_message=None,
                            continue_mode=True,
                        )
                    except TaskSteered:
                        await self._apply_pending_steers()
                        continue
                tracker = ThinkingTracker(
                    task, self.session, self.thinking_config
                )
                self._thinking = tracker
                stream_message_id: str | None = None
                stream_parts: list[str] = []
                self._active_stream = None

                async def on_content_delta(delta: str) -> None:
                    nonlocal stream_message_id
                    if (
                        not delta
                        or self.task.stop_requested
                        or self.task.steer_requested
                    ):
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

                stream_kwargs: dict[str, Any] = {}
                if self._supports_stream_param(self.model.stream, "cache_key"):
                    stream_kwargs["cache_key"] = self._current_cache_key()
                if self._supports_content_delta(self.model.stream):
                    stream_coro = self.model.stream(
                        self._chat_messages(),
                        self.registry.definitions(),
                        tracker.on_reasoning_delta,
                        on_content_delta,
                        **stream_kwargs,
                    )
                else:
                    stream_coro = self.model.stream(
                        self._chat_messages(),
                        self.registry.definitions(),
                        tracker.on_reasoning_delta,
                        **stream_kwargs,
                    )
                try:
                    reply = await self._await_or_stop(stream_coro)
                    await tracker.finish()
                except TaskSteered:
                    await self._handle_stream_steered(tracker.buffer)
                    continue

                self._raise_if_stopped()
                if self.task.steer_requested:
                    await self._handle_stream_steered(
                        reply.reasoning_content
                        if reply.reasoning_content is not None
                        else tracker.buffer,
                        fallback_content=reply.content,
                    )
                    continue

                if reply.tool_calls:
                    self._active_stream = None
                    try:
                        await self._handle_tool_calls(
                            reply.tool_calls,
                            reply.content,
                            reply.reasoning_content,
                            message_id=stream_message_id,
                            usage=reply.usage,
                        )
                    except TaskSteered as steered:
                        await self._apply_pending_steers(
                            extra_images=steered.extra_images
                        )
                        continue
                    self._raise_if_stopped()
                    if self.task.steer_requested:
                        await self._apply_pending_steers()
                        continue
                    try:
                        await self._maybe_compact(
                            pending_user_message=None,
                            continue_mode=True,
                        )
                    except TaskSteered:
                        await self._apply_pending_steers()
                        continue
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
                self.session.record_usage(reply.usage, model=self._model_label)
                image_snapshots = self._snapshot_reply_images(content)
                self.session.record_assistant(
                    task.id,
                    content,
                    image_snapshots=image_snapshots or None,
                )
                message_payload: dict[str, Any] = {"content": content, "final": True}
                if image_snapshots:
                    message_payload["image_snapshots"] = image_snapshots
                if stream_message_id is not None:
                    message_payload["message_id"] = stream_message_id
                await task.publish("model.message", message_payload)
                await self._publish_context_usage(streaming=False)
                if self.task.steer_requested:
                    await self._apply_pending_steers()
                    continue
                await self._await_title_gracefully()
                self._raise_if_stopped()
                if self.task.steer_requested:
                    await self._apply_pending_steers()
                    continue
                if self.task.has_pending_notifications:
                    await self._apply_pending_notifications()
                    continue
                await self._finish(
                    TaskState.COMPLETED,
                    "task.completed",
                    {"message": "任务已完成。", "content": content},
                )
                return
        except TaskStopped:
            await self._safe_stop_subagents(stop_session=True)
            await self._finalize_partial_stream()
            await self._safe_cancel_thinking()
            await self._safe_cancel_title()
            self.session.close_running_tools(
                message="任务已停止，工具调用未完成。",
                code="stopped",
            )
            self.session.record_notice(task.id, "stopped", "任务已停止。")
            await self._publish_context_usage(streaming=False)
            await self._finish(
                TaskState.STOPPED,
                "task.stopped",
                {"message": "任务已停止。"},
            )
        except ModelError as exc:
            await self._safe_stop_subagents()
            await self._finalize_partial_stream()
            await self._safe_cancel_thinking()
            await self._safe_cancel_title()
            task.error = exc.message
            self.session.close_running_tools(
                message=exc.message or "模型请求失败，工具调用未完成。",
                code="failed",
            )
            self.session.record_notice(task.id, "failed", exc.message)
            await self._publish_context_usage(streaming=False)
            await self._finish(
                TaskState.FAILED,
                "task.failed",
                {"message": exc.message},
            )
        except asyncio.CancelledError:
            await self._safe_stop_subagents(stop_session=True)
            await self._finalize_partial_stream()
            await self._safe_cancel_thinking()
            await self._safe_cancel_title()
            self.session.close_running_tools(
                message="任务已停止，工具调用未完成。",
                code="stopped",
            )
            task.error = "任务已停止。"
            self.session.record_notice(task.id, "stopped", "任务已停止。")
            await self._publish_context_usage(streaming=False)
            await self._finish(
                TaskState.STOPPED,
                "task.stopped",
                {"message": "任务已停止。"},
            )
            raise
        except Exception as exc:  # noqa: BLE001 - 任务边界必须兜底，服务不能退出
            logger.warning(
                "任务异常 task=%s type=%s",
                task.id,
                type(exc).__name__,
                exc_info=True,
            )
            await self._safe_stop_subagents()
            await self._finalize_partial_stream()
            await self._safe_cancel_thinking()
            await self._safe_cancel_title()
            message = f"任务执行异常：{type(exc).__name__}"
            task.error = message
            self.session.close_running_tools(
                message=message,
                code="failed",
            )
            self.session.record_notice(task.id, "failed", message)
            await self._publish_context_usage(streaming=False)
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

    def _hydrate_message_for_api(self, raw: dict[str, Any]) -> dict[str, Any]:
        """将持久化消息中的轻量图片附件元数据按需展开为 OpenAI 多模态 content。"""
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

    def _resolve_system_prompt(self) -> str:
        """按会话（及当前权限模式）冻结系统提示词，避免列表波动破坏已有会话前缀缓存。"""
        current_ws_key = normalize_workspace_key(self.task.workspace)
        cached_perm = (
            getattr(self.session, "system_prompt_permission_mode", "")
            or PERMISSION_MODE_AUTO
        )
        if (
            self.session.system_prompt
            and normalize_workspace_key(self.session.system_prompt_workspace) == current_ws_key
            and cached_perm == self.permission_mode
        ):
            return self.session.system_prompt
        available_skills = (
            self.skill_manager.prompt_index(self.task.workspace)
            if self.skill_manager is not None
            else None
        )
        prompt = build_system_prompt(
            self.task.workspace,
            self._available_models,
            available_skills=available_skills,
            permission_mode=self.permission_mode,
        )
        self.session.system_prompt = prompt
        self.session.system_prompt_workspace = self.task.workspace
        self.session.system_prompt_permission_mode = self.permission_mode
        self.session.save()
        return prompt

    async def _publish_context_usage(self, *, streaming: bool) -> None:
        """构建当前会话的上下文窗口占用快照并推送 context.usage SSE 事件。"""
        try:
            snapshot = build_context_usage_snapshot(
                messages=self.session.messages,
                system_prompt=self.session.system_prompt or self._resolve_system_prompt(),
                tool_definitions=self.registry.definitions(),
                last_usage=self.session.last_usage,
                context_window=self._context_window,
                context_window_source=self._context_window_source,
                model=self._model_label,
                model_display=self._model_display,
                streaming=streaming,
            )
            await self.task.publish("context.usage", snapshot)
        except Exception:  # noqa: BLE001
            logger.debug("发布 context.usage 事件失败", exc_info=True)

    def _chat_messages(self) -> list[dict[str, Any]]:
        hydrated = [
            self._hydrate_message_for_api(msg) for msg in self.session.messages
        ]
        return [
            {
                "role": "system",
                "content": self._resolve_system_prompt(),
            },
            *hydrated,
        ]

    def _snapshot_reply_images(self, content: str) -> dict[str, str]:
        """为助手回复中引用的工作区（或 Bypass 模式外部）图片保存不可变快照，防止后续轮次覆盖破坏历史显示。"""
        if not content or self.attachment_store is None:
            return {}
        return snapshot_markdown_workspace_images(
            content,
            self.task.workspace,
            self.attachment_store,
            allow_outside_workspace=(self.permission_mode == PERMISSION_MODE_BYPASS),
        )

    async def _finalize_partial_stream(self, *, append_to_messages: bool = True) -> str:
        """若在正文流式输出中途被停止、打断或出错，保留已输出内容到记录并通知前端收尾。"""
        active = self._active_stream
        self._active_stream = None
        if active is None:
            return ""
        message_id, parts = active
        partial = "".join(parts).strip()
        if not partial:
            return ""
        if append_to_messages:
            tracker = self._thinking
            reasoning_content = (
                tracker.buffer
                if tracker is not None and getattr(tracker, "buffer", "")
                else ""
            )
            self.session.messages.append(
                {
                    "role": "assistant",
                    "content": partial,
                    "reasoning_content": reasoning_content,
                }
            )
        image_snapshots = self._snapshot_reply_images(partial)
        self.session.record_assistant(
            self.task.id,
            partial,
            image_snapshots=image_snapshots or None,
        )
        try:
            payload: dict[str, Any] = {
                "message_id": message_id,
                "content": partial,
                "final": False,
                "stopped": True,
            }
            if image_snapshots:
                payload["image_snapshots"] = image_snapshots
            await self.task.publish("model.message", payload)
        except Exception:  # noqa: BLE001
            pass
        return partial

    async def _handle_stream_steered(
        self,
        partial_reasoning: str = "",
        fallback_content: str | None = None,
    ) -> None:
        """模型流式生成阶段被用户新消息打断：保持前缀严格只增不改并追加新消息。"""
        partial_text = await self._finalize_partial_stream(append_to_messages=False)
        if not partial_text and fallback_content and fallback_content.strip():
            partial_text = fallback_content.strip()
            image_snapshots = self._snapshot_reply_images(partial_text)
            self.session.record_assistant(
                self.task.id,
                partial_text,
                image_snapshots=image_snapshots or None,
            )
            payload: dict[str, Any] = {
                "content": partial_text,
                "final": False,
                "stopped": True,
            }
            if image_snapshots:
                payload["image_snapshots"] = image_snapshots
            await self.task.publish("model.message", payload)
        await self._safe_cancel_thinking()

        # 严禁修改或删除此前任何 session.messages，保证 Prompt 前缀缓存 100% 命中。
        last_role = (
            self.session.messages[-1].get("role") if self.session.messages else None
        )
        if partial_text:
            self.session.messages.append(
                {
                    "role": "assistant",
                    "content": partial_text,
                    "reasoning_content": partial_reasoning or "",
                }
            )
        elif last_role == "user":
            # DeepSeek 等严格交替模型要求 user 之间必须存在 assistant 消息，追加占位保持前缀不动。
            self.session.messages.append(
                {
                    "role": "assistant",
                    "content": "（当前回复已由用户新消息中断）",
                    "reasoning_content": partial_reasoning or "",
                }
            )
        await self._apply_pending_steers()

    async def _apply_pending_steers(
        self,
        extra_images: list[dict[str, Any]] | None = None,
    ) -> None:
        """将队列中的用户中途消息追加至上下文与展示记录，并广播 task.steered 事件。"""
        steers = self.task.pop_steers()
        if not steers and not extra_images:
            return
        prompt_parts: list[str] = []
        merged_attachments: list[dict[str, Any]] = list(extra_images or [])
        for steer in steers:
            self.session.record_user(
                self.task.id,
                steer.prompt,
                attachments=steer.attachments or None,
                steer_id=steer.id,
            )
            await self.task.publish(
                "task.steered",
                {
                    "steer_id": steer.id,
                    "prompt": steer.prompt,
                    "attachments": copy.deepcopy(steer.attachments),
                    "timestamp": steer.timestamp,
                },
            )
            if steer.prompt:
                prompt_parts.append(steer.prompt)
            if steer.attachments:
                merged_attachments.extend(copy.deepcopy(steer.attachments))

        combined_prompt = "\n\n".join(prompt_parts)
        if extra_images:
            paths = "、".join(
                str(item.get("path") or item.get("filename") or "图片")
                for item in extra_images
            )
            image_note = f"（附带此前刚通过工具获取的图片：{paths}）"
            combined_prompt = (
                f"{image_note}\n\n{combined_prompt}" if combined_prompt else image_note
            )

        user_message: dict[str, Any] = {
            "role": "user",
            "content": combined_prompt or "请查看附带的图片。",
        }
        if merged_attachments:
            user_message["attachments"] = merged_attachments
        if self.session.messages and self.session.messages[-1].get("role") == "user":
            # 自动压缩后的单条接力起点等场景下，补一条助手占位以维持 user/assistant 交替。
            self.session.messages.append(
                {
                    "role": "assistant",
                    "content": "（已收到用户补充消息，将承接当前上下文继续处理。）",
                    "reasoning_content": "",
                }
            )
        self.session.messages.append(user_message)
        self._needs_compact_check = True
        self.session.save()
        await self._publish_context_usage(streaming=True)
        logger.info(
            "任务中途已并入用户新消息 task=%s count=%s",
            self.task.id,
            len(steers),
        )

    async def _apply_pending_notifications(self) -> None:
        """将后台子 Agent 完成结果作为内部上下文注入主 Agent，不产生用户气泡。"""
        if not self.task.has_pending_notifications:
            return
        if self.session.messages and self.session.messages[-1].get("role") == "user":
            return
        items = self.task.pop_notifications()
        self.session.messages.append(
            {"role": "user", "content": "\n\n".join(items)}
        )
        self._needs_compact_check = True
        self.session.save()
        await self._publish_context_usage(streaming=True)
        logger.info(
            "主 Agent 已并入后台子 Agent 通知 task=%s count=%s",
            self.task.id,
            len(items),
        )

    async def _handle_tool_calls(
        self,
        tool_calls: list[ToolCallRequest],
        content: str | None,
        reasoning_content: str | None,
        message_id: str | None = None,
        usage: dict[str, Any] | None = None,
    ) -> None:
        task = self.task
        if content and content.strip():
            text = content.strip()
            image_snapshots = self._snapshot_reply_images(text)
            self.session.record_assistant(
                task.id,
                text,
                image_snapshots=image_snapshots or None,
            )
            message_payload: dict[str, Any] = {"content": text, "final": False}
            if image_snapshots:
                message_payload["image_snapshots"] = image_snapshots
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
        self.session.record_usage(usage, model=self._model_label, persist=False)
        self.session.save()
        await self._publish_context_usage(streaming=True)

        read_images: list[dict[str, Any]] = []
        if len(tool_calls) > 1 and all(
            call.name == "run_subagent" for call in tool_calls
        ):
            await self._execute_parallel_subagent_tools(tool_calls)
        else:
            completed_ids: set[str] = set()
            try:
                for call in tool_calls:
                    self._raise_if_stopped()
                    if self.task.steer_requested:
                        raise TaskSteered()
                    extracted_images = await self._execute_tool(call)
                    completed_ids.add(call.id)
                    if extracted_images:
                        read_images.extend(extracted_images)
            except TaskSteered:
                # 补齐本轮所有尚未写入 role="tool" 的 tool_call_id，确保上下文协议完整且不改动已有前缀。
                skipped_payload = json.dumps(
                    {
                        "ok": False,
                        "data": {},
                        "error": {
                            "code": "interrupted_by_user",
                            "message": "因用户中途发送新消息，跳过未执行的工具调用。",
                        },
                        "duration_ms": 0,
                    },
                    ensure_ascii=False,
                )
                for rem_call in tool_calls:
                    if rem_call.id in completed_ids:
                        continue
                    already_recorded = any(
                        msg.get("role") == "tool"
                        and msg.get("tool_call_id") == rem_call.id
                        for msg in self.session.messages[-len(tool_calls) :]
                    )
                    if not already_recorded:
                        self.session.messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": rem_call.id,
                                "content": skipped_payload,
                            }
                        )
                self.session.save()
                raise TaskSteered(extra_images=read_images)

        if read_images:
            paths = "、".join(
                str(item.get("path") or item.get("filename") or "图片")
                for item in read_images
            )
            self.session.messages.append(
                {
                    "role": "user",
                    "content": f"以下是刚通过工具获取的图片（{paths}），请结合图片视觉内容继续完成任务。",
                    "attachments": read_images,
                }
            )
            self.session.save()
        await self._publish_context_usage(streaming=True)

    def _build_tool_context(self, tool_call_id: str) -> ToolContext:
        return ToolContext(
            workspace=self.task.workspace,
            task=self.task,
            session=self.session,
            tool_call_id=tool_call_id,
            permission_mode=self.permission_mode,
            job_manager=self.job_manager,
            attachment_store=self.attachment_store,
            subagent_manager=self.subagent_manager,
            subagent_model_factory=self.subagent_model_factory,
            skill_manager=self.skill_manager,
            subagent_registry=self.subagent_registry,
        )

    @staticmethod
    def _parse_display_arguments(raw: str) -> Any:
        try:
            return json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            return raw

    async def _execute_parallel_subagent_tools(
        self, tool_calls: list[ToolCallRequest]
    ) -> None:
        """同轮发起多个 run_subagent 时并行执行，并按原始调用顺序回填结果。"""
        task = self.task
        display_args_list: list[Any] = []
        for call in tool_calls:
            self._raise_if_stopped()
            display_arguments = self._parse_display_arguments(call.arguments)
            display_args_list.append(display_arguments)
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

        try:
            results = await self._await_or_stop(
                asyncio.gather(
                    *(
                        self.registry.execute(
                            call.name,
                            call.arguments,
                            self._build_tool_context(call.id),
                        )
                        for call in tool_calls
                    )
                )
            )
        except TaskSteered:
            await self._safe_stop_subagents()
            interrupted_error = {
                "code": "interrupted_by_user",
                "message": "用户中途发送了新消息，已中断当前子 Agent 执行。",
            }
            for call, display_arguments in zip(tool_calls, display_args_list):
                self._mark_tool_interrupted(
                    call, display_arguments, interrupted_error
                )
                await task.publish(
                    "tool.finished",
                    {
                        "tool_call_id": call.id,
                        "name": call.name,
                        "arguments": display_arguments,
                        "ok": False,
                        "stopped": True,
                        "data": {},
                        "error": interrupted_error,
                        "duration_ms": 0,
                    },
                )
            self.session.save()
            raise
        for call, display_arguments, result in zip(
            tool_calls, display_args_list, results
        ):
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
                persist=False,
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

    async def _execute_tool(self, call: ToolCallRequest) -> list[dict[str, Any]]:
        task = self.task
        display_arguments = self._parse_display_arguments(call.arguments)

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

        try:
            result = await self._await_or_stop(
                self.registry.execute(
                    call.name,
                    call.arguments,
                    self._build_tool_context(call.id),
                )
            )
        except TaskSteered:
            await self._terminate_current_process()
            if call.name in ("run_subagent", "subagent_status"):
                await self._safe_stop_subagents()
            interrupted_error = {
                "code": "interrupted_by_user",
                "message": "用户中途发送了新消息，已中断当前工具执行。",
            }
            self._mark_tool_interrupted(
                call, display_arguments, interrupted_error
            )
            await task.publish(
                "tool.finished",
                {
                    "tool_call_id": call.id,
                    "name": call.name,
                    "arguments": display_arguments,
                    "ok": False,
                    "stopped": True,
                    "data": {},
                    "error": interrupted_error,
                    "duration_ms": 0,
                },
            )
            self.session.save()
            raise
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
            persist=False,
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
        if result.ok:
            return extract_tool_images(call.name, result.data)
        return []

    def _maybe_start_title_generation(self) -> None:
        if not self.task.is_first_turn or self.session.title_source != "pending":
            return
        generator = getattr(self.model, "generate_title", None)
        if not callable(generator):
            self._apply_title_update("", "fallback")
            return
        title_input = self.task.prompt
        if not title_input and self.task.attachments:
            names = "、".join(
                str(item.get("filename") or "图片") for item in self.task.attachments
            )
            title_input = f"用户发送了图片：{names}"
        self._title_task = asyncio.create_task(
            self._generate_title_async(generator, title_input, self.session.id),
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
        title_wait = asyncio.ensure_future(asyncio.shield(title_task))
        stop_wait = asyncio.create_task(self.task.stop_event.wait())
        steer_wait = asyncio.create_task(self.task.steer_event.wait())
        waiters = {title_wait, stop_wait, steer_wait}
        try:
            done, pending = await asyncio.wait(
                waiters,
                timeout=TITLE_WAIT_GRACE_SECONDS,
                return_when=asyncio.FIRST_COMPLETED,
            )
            for waiter in pending:
                waiter.cancel()
            if title_wait in pending and not done - {stop_wait, steer_wait}:
                logger.debug("会话标题仍在后台生成，先结束主任务。")
        except asyncio.CancelledError:
            for waiter in waiters:
                if not waiter.done():
                    waiter.cancel()
            raise
        except Exception:  # noqa: BLE001 - 标题异常不影响主任务终态
            for waiter in waiters:
                if not waiter.done():
                    waiter.cancel()

    def _mark_tool_interrupted(
        self,
        call: ToolCallRequest,
        display_arguments: Any,
        error: dict[str, str],
    ) -> None:
        """将中途被新消息打断的工具在展示记录中标为 stopped，并补齐闭合的 role="tool" 上下文消息。"""
        for index in range(len(self.session.transcript) - 1, -1, -1):
            item = self.session.transcript[index]
            if (
                item.get("kind") == "tool"
                and item.get("tool_call_id") == call.id
            ):
                item["status"] = "stopped"
                item["error"] = dict(error)
                item["duration_ms"] = 0
                break
        self.session.messages.append(
            {
                "role": "tool",
                "tool_call_id": call.id,
                "content": json.dumps(
                    {
                        "ok": False,
                        "data": {},
                        "error": error,
                        "duration_ms": 0,
                    },
                    ensure_ascii=False,
                ),
            }
        )

    async def _terminate_current_process(self) -> None:
        process = self.task.current_process
        if process is None or process.returncode is not None:
            self.task.current_process = None
            return
        from app.tools.commands import terminate_process

        try:
            await terminate_process(process)
        except Exception:  # noqa: BLE001
            pass
        if self.task.current_process is process:
            self.task.current_process = None

    async def _await_or_stop(self, awaitable: Awaitable[T]) -> T:
        """等待模型或工具完成，同时响应用户停止或中途新消息打断。"""
        if self.task.stop_requested:
            raise TaskStopped()
        if self.task.steer_requested:
            raise TaskSteered()

        future = asyncio.ensure_future(awaitable)
        stop_waiter = asyncio.ensure_future(self.task.stop_event.wait())
        steer_waiter = asyncio.ensure_future(self.task.steer_event.wait())
        try:
            done, pending = await asyncio.wait(
                {future, stop_waiter, steer_waiter},
                return_when=asyncio.FIRST_COMPLETED,
            )
        except asyncio.CancelledError:
            for item in (future, stop_waiter, steer_waiter):
                item.cancel()
            await asyncio.gather(
                future, stop_waiter, steer_waiter, return_exceptions=True
            )
            raise

        for item in pending:
            item.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

        if self.task.stop_requested or stop_waiter in done:
            raise TaskStopped()
        if future in done and not self.task.steer_requested:
            return future.result()
        raise TaskSteered()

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

    async def _safe_stop_subagents(self, *, stop_session: bool = False) -> None:
        manager = self.subagent_manager
        if manager is None:
            return
        try:
            if stop_session and self.session.id:
                await manager.stop_for_session(self.session.id)
            else:
                await manager.stop_for_task(self.task.id)
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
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

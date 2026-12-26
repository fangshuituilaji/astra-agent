from __future__ import annotations

import asyncio
import copy
import json
import os
import time
import tempfile
import unittest
from pathlib import Path
from typing import Any

from app.agent import AgentRunner
from app.model import ModelError, ModelReply
from app.schemas import TaskState, ToolCallRequest
from app.tasks import TaskManager, TaskRecord
from app.tools.registry import build_default_registry


class ScriptedModel:
    def __init__(self, replies: list[ModelReply]) -> None:
        self.replies = list(replies)
        self.calls: list[dict[str, Any]] = []
        self.summary_calls: list[str] = []

    async def stream(self, messages, tools, on_reasoning_delta=None):
        self.calls.append(
            {"messages": copy.deepcopy(messages), "tools": copy.deepcopy(tools)}
        )
        if not self.replies:
            raise AssertionError("模型脚本已耗尽")
        reply = self.replies.pop(0)
        if reply.reasoning_content and on_reasoning_delta is not None:
            chunk = reply.reasoning_content
            for index in range(0, len(chunk), 20):
                await on_reasoning_delta(chunk[index:index + 20])
        return reply

    async def summarize(self, text, max_chars):
        self.summary_calls.append(text)
        return "思考摘要。"


class TitleScriptedModel(ScriptedModel):
    def __init__(self, replies, title_result="独立标题模型生成的标题", title_delay=0.0):
        super().__init__(replies)
        self.title_result = title_result
        self.title_delay = title_delay
        self.title_calls: list[str] = []
        self.title_started = asyncio.Event()

    async def generate_title(self, first_prompt: str) -> str:
        self.title_calls.append(first_prompt)
        self.title_started.set()
        if self.title_delay:
            await asyncio.sleep(self.title_delay)
        if isinstance(self.title_result, Exception):
            raise self.title_result
        return self.title_result


class BlockingModel:
    def __init__(self) -> None:
        self.started = asyncio.Event()

    async def stream(self, messages, tools, on_reasoning_delta=None):
        self.started.set()
        await asyncio.Event().wait()

    async def summarize(self, text, max_chars):
        return "思考摘要。"


class FailingModel:
    async def stream(self, messages, tools, on_reasoning_delta=None):
        raise ModelError("模型认证失败，请检查 DEEPSEEK_API_KEY 是否正确。")

    async def summarize(self, text, max_chars):
        raise ModelError("摘要失败。")


class FailingSummaryModel(ScriptedModel):
    async def summarize(self, text, max_chars):
        raise ModelError("摘要失败。")


class BlockingSummaryModel(ScriptedModel):
    def __init__(self, replies):
        super().__init__(replies)
        self.summary_started = asyncio.Event()

    async def summarize(self, text, max_chars):
        self.summary_calls.append(text)
        self.summary_started.set()
        await asyncio.Event().wait()


def tool_reply(call_id: str, name: str, arguments: dict[str, Any]) -> ModelReply:
    return ModelReply(
        content=None,
        tool_calls=[
            ToolCallRequest(
                id=call_id,
                name=name,
                arguments=json.dumps(arguments, ensure_ascii=False),
            )
        ],
    )


class AgentTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.workspace = str(Path(self._tmp.name).resolve())
        self.manager = TaskManager()
        self.registry = build_default_registry()

    def tearDown(self):
        self._tmp.cleanup()

    def make_task(self, prompt: str = "执行任务") -> tuple[TaskRecord, AgentRunner]:
        task = self.manager.create_task(prompt, self.workspace)
        return task, AgentRunner(
            task=task,
            session=self.manager.session,
            model=ScriptedModel([]),
            registry=self.registry,
        )

    async def run_with(self, replies, prompt: str = "执行任务"):
        task, runner = self.make_task(prompt)
        model = ScriptedModel(replies)
        runner.model = model
        await runner.run()
        return task, model

    async def test_slow_title_does_not_block_main_reply(self):
        task = self.manager.create_task("甲" * 1000 + "尾部", self.workspace)
        model = TitleScriptedModel(
            [ModelReply(content="主任务先完成。")],
            title_result="独立标题检查",
            title_delay=4.0,
        )
        runner = AgentRunner(
            task=task,
            session=self.manager.session,
            model=model,
            registry=self.registry,
            on_auto_title=self.manager.apply_auto_title,
        )

        started_at = time.monotonic()
        running = asyncio.create_task(runner.run())
        await asyncio.wait_for(model.title_started.wait(), timeout=0.5)
        await asyncio.wait_for(running, timeout=3)
        self.assertLess(time.monotonic() - started_at, 3.5)
        self.assertFalse(runner._title_task.done())

        self.assertEqual(task.state, TaskState.COMPLETED)
        self.assertIn("主任务先完成。", self.manager.session.messages[-1]["content"])
        self.assertEqual(model.title_calls, ["甲" * 1000 + "尾部"])
        self.assertEqual(self.manager.session.title_source, "pending")
        self.assertFalse(self.manager.session.messages[-1]["content"].startswith("标题："))
        self.assertEqual(
            "session.title_updated" in [event.type for event in task.events],
            False,
        )
        await asyncio.wait_for(runner._title_task, timeout=2)
        self.assertEqual(self.manager.session.title, "独立标题检查")
        self.assertEqual(self.manager.session.title_source, "auto")

    async def test_title_failure_keeps_main_task_and_fallback_title(self):
        task = self.manager.create_task("检查标题失败降级", self.workspace)
        model = TitleScriptedModel(
            [ModelReply(content="主任务正常完成。")],
            title_result=ModelError("标题端点不可用"),
        )
        runner = AgentRunner(
            task=task,
            session=self.manager.session,
            model=model,
            registry=self.registry,
            on_auto_title=self.manager.apply_auto_title,
        )

        await asyncio.wait_for(runner.run(), timeout=1)

        self.assertEqual(task.state, TaskState.COMPLETED)
        self.assertEqual(model.title_calls, ["检查标题失败降级"])
        self.assertEqual(self.manager.session.title_source, "fallback")
        self.assertIn("检查标题失败降级", self.manager.session.title)

    async def test_simple_text_reply_completes_task(self):
        task, model = await self.run_with([ModelReply(content="你好，我是 MyAgent。")])

        self.assertEqual(task.state, TaskState.COMPLETED)
        self.assertIsNotNone(task.started_at)
        self.assertIsNotNone(task.finished_at)
        self.assertEqual(task.tool_count, 0)
        self.assertEqual(model.calls[0]["messages"][0]["role"], "system")
        self.assertIn(self.workspace, model.calls[0]["messages"][0]["content"])
        self.assertEqual(
            [tool["function"]["name"] for tool in model.calls[0]["tools"]],
            [
                "read_file",
                "write_file",
                "list_files",
                "run_command",
                "command_status",
                "stop_command",
                "run_subagent",
                "subagent_status",
                "stop_subagent",
                "load_skill",
                "read_skill_resource",
                "web_search",
                "fetch_url",
                "grep",
                "glob",
                "patch_file",
            ],
        )
        event_types = [event.type for event in task.events]
        self.assertIn("task.state", event_types)
        self.assertIn("model.message", event_types)
        self.assertEqual(event_types[-1], "task.completed")
        self.assertEqual(self.manager.session.transcript[-1]["kind"], "assistant")
        self.assertEqual(self.manager.session.transcript[-1]["content"], "你好，我是 MyAgent。")

    async def test_tool_result_is_fed_back_to_model(self):
        (Path(self.workspace) / "hello.txt").write_text("hello world", encoding="utf-8")
        task, model = await self.run_with(
            [
                tool_reply("call_1", "read_file", {"path": "hello.txt"}),
                ModelReply(content="文件内容已经读取完成。"),
            ]
        )

        self.assertEqual(task.state, TaskState.COMPLETED)
        self.assertEqual(task.tool_count, 1)
        self.assertEqual(len(model.calls), 2)
        second_messages = model.calls[1]["messages"]
        tool_messages = [message for message in second_messages if message["role"] == "tool"]
        self.assertEqual(len(tool_messages), 1)
        self.assertEqual(tool_messages[0]["tool_call_id"], "call_1")
        payload = json.loads(tool_messages[0]["content"])
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["data"]["content"], "hello world")

        event_types = [event.type for event in task.events]
        self.assertIn("tool.started", event_types)
        self.assertIn("tool.finished", event_types)
        self.assertEqual(event_types[-1], "task.completed")

        transcript_tools = [
            item for item in self.manager.session.transcript if item["kind"] == "tool"
        ]
        self.assertEqual(len(transcript_tools), 1)
        self.assertEqual(transcript_tools[0]["status"], "success")

    async def test_multiple_tool_calls_in_one_turn(self):
        (Path(self.workspace) / "a.txt").write_text("A", encoding="utf-8")
        (Path(self.workspace) / "b.txt").write_text("B", encoding="utf-8")
        reply = ModelReply(
            content=None,
            tool_calls=[
                ToolCallRequest(id="call_a", name="read_file", arguments='{"path":"a.txt"}'),
                ToolCallRequest(id="call_b", name="read_file", arguments='{"path":"b.txt"}'),
            ],
        )
        task, model = await self.run_with([reply, ModelReply(content="都读完了。")])

        self.assertEqual(task.state, TaskState.COMPLETED)
        self.assertEqual(task.tool_count, 2)
        tool_messages = [
            message for message in model.calls[1]["messages"] if message["role"] == "tool"
        ]
        self.assertEqual([message["tool_call_id"] for message in tool_messages], ["call_a", "call_b"])

    async def test_tool_failure_is_returned_and_model_can_continue(self):
        task, model = await self.run_with(
            [
                tool_reply("call_missing", "read_file", {"path": "missing.txt"}),
                ModelReply(content="目标文件不存在，请确认路径。"),
            ]
        )

        self.assertEqual(task.state, TaskState.COMPLETED)
        tool_messages = [
            message for message in model.calls[1]["messages"] if message["role"] == "tool"
        ]
        payload = json.loads(tool_messages[0]["content"])
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "path_not_found")
        finished = [event for event in task.events if event.type == "tool.finished"]
        self.assertFalse(finished[0].data["ok"])

    async def test_invalid_tool_arguments_are_returned_to_model(self):
        bad_reply = ModelReply(
            content=None,
            tool_calls=[
                ToolCallRequest(id="call_bad", name="read_file", arguments="{not json")
            ],
        )
        task, model = await self.run_with(
            [bad_reply, ModelReply(content="参数格式有误，已停止重试。")]
        )

        self.assertEqual(task.state, TaskState.COMPLETED)
        tool_messages = [
            message for message in model.calls[1]["messages"] if message["role"] == "tool"
        ]
        payload = json.loads(tool_messages[0]["content"])
        self.assertEqual(payload["error"]["code"], "invalid_arguments")

    async def test_model_error_fails_task_without_raising(self):
        task, runner = self.make_task()
        runner.model = FailingModel()
        await runner.run()

        self.assertEqual(task.state, TaskState.FAILED)
        self.assertIn("DEEPSEEK_API_KEY", task.error)
        self.assertEqual(task.events[-1].type, "task.failed")
        self.assertEqual(self.manager.session.transcript[-1]["kind"], "notice")

    async def test_stop_interrupts_waiting_model(self):
        task, runner = self.make_task()
        model = BlockingModel()
        runner.model = model
        running = asyncio.create_task(runner.run())

        await asyncio.wait_for(model.started.wait(), timeout=2)
        task.request_stop()
        await asyncio.wait_for(running, timeout=3)

        self.assertEqual(task.state, TaskState.STOPPED)
        self.assertEqual(task.events[-1].type, "task.stopped")
        self.assertEqual(self.manager.session.transcript[-1]["kind"], "notice")
        self.assertEqual(self.manager.session.transcript[-1]["status"], "stopped")

    async def test_stop_terminates_running_command(self):
        task, runner = self.make_task()
        runner.model = ScriptedModel(
            [
                tool_reply(
                    "call_slow",
                    "run_command",
                    {
                        "command": "ping -n 30 127.0.0.1" if os.name == "nt" else "sleep 30",
                        "timeout_seconds": 60,
                    },
                )
            ]
        )
        running = asyncio.create_task(runner.run())

        for _ in range(100):
            if task.current_process is not None:
                break
            await asyncio.sleep(0.05)
        self.assertIsNotNone(task.current_process)
        task.request_stop()
        await asyncio.wait_for(running, timeout=8)

        self.assertEqual(task.state, TaskState.STOPPED)
        self.assertIsNone(task.current_process)
        self.assertEqual(task.tool_count, 1)
        self.assertEqual(task.events[-1].type, "task.stopped")
        stopped_tools = [
            item
            for item in self.manager.session.transcript
            if item["kind"] == "tool" and item["status"] == "stopped"
        ]
        self.assertEqual(len(stopped_tools), 1)
        tool_replies = [
            msg for msg in self.manager.session.messages if msg.get("role") == "tool"
        ]
        self.assertEqual(len(tool_replies), 1)
        self.assertEqual(tool_replies[0]["tool_call_id"], "call_slow")
        payload = json.loads(tool_replies[0]["content"])
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"]["code"], "stopped")

        task2, runner2 = self.make_task("继续下一轮")
        model2 = ScriptedModel([ModelReply(content="第二轮已完成。")])
        runner2.model = model2
        await runner2.run()
        self.assertEqual(task2.state, TaskState.COMPLETED)
        sent_messages = model2.calls[0]["messages"]
        call_idx = next(
            i for i, m in enumerate(sent_messages)
            if m.get("role") == "assistant" and m.get("tool_calls")
        )
        self.assertEqual(sent_messages[call_idx + 1]["role"], "tool")
        self.assertEqual(sent_messages[call_idx + 1]["tool_call_id"], "call_slow")

    async def test_cancelled_task_during_multi_tool_closes_all_tool_call_ids(self):
        task, runner = self.make_task()
        runner.model = ScriptedModel(
            [
                ModelReply(
                    content=None,
                    tool_calls=[
                        ToolCallRequest(
                            id="call_slow_1",
                            name="run_command",
                            arguments=json.dumps(
                                {
                                    "command": "ping -n 30 127.0.0.1" if os.name == "nt" else "sleep 30",
                                    "timeout_seconds": 60,
                                }
                            ),
                        ),
                        ToolCallRequest(
                            id="call_pending_2",
                            name="list_files",
                            arguments='{"path":"."}',
                        ),
                    ],
                )
            ]
        )
        running = asyncio.create_task(runner.run())
        for _ in range(100):
            if task.current_process is not None:
                break
            await asyncio.sleep(0.05)
        self.assertIsNotNone(task.current_process)
        running.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await running
        tool_ids = [
            msg.get("tool_call_id")
            for msg in self.manager.session.messages
            if msg.get("role") == "tool"
        ]
        self.assertEqual(tool_ids, ["call_slow_1", "call_pending_2"])

    async def test_long_reasoning_is_streamed_without_summary(self):
        reasoning = "我先检查目录结构，确认可以读取的文件。" * 40
        (Path(self.workspace) / "hello.txt").write_text("hello", encoding="utf-8")
        task, model = await self.run_with(
            [
                ModelReply(
                    content=None,
                    reasoning_content=reasoning,
                    tool_calls=[
                        ToolCallRequest(
                            id="call_read",
                            name="read_file",
                            arguments='{"path":"hello.txt"}',
                        )
                    ],
                ),
                ModelReply(content="文件内容已经读取完成。"),
            ]
        )

        self.assertEqual(task.state, TaskState.COMPLETED)
        self.assertEqual(model.summary_calls, [])
        event_types = [event.type for event in task.events]
        for event_type in (
            "model.thinking.started",
            "model.thinking.delta",
            "model.thinking.finished",
        ):
            self.assertIn(event_type, event_types)
        self.assertNotIn("model.thinking.summary", event_types)

        thinkings = [
            item
            for item in self.manager.session.transcript
            if item["kind"] == "thinking"
        ]
        self.assertEqual(len(thinkings), 1)
        self.assertEqual(thinkings[0]["content"], reasoning)
        self.assertEqual(thinkings[0]["length"], len(reasoning))
        deltas = "".join(
            event.data["delta"]
            for event in task.events
            if event.type == "model.thinking.delta"
        )
        self.assertEqual(deltas, reasoning)

        second_messages = model.calls[1]["messages"]
        assistants = [
            message for message in second_messages if message["role"] == "assistant"
        ]
        self.assertEqual(assistants[0]["reasoning_content"], reasoning)

    async def test_short_reasoning_is_streamed_as_original_without_summary(self):
        reasoning = "目录结构已经确认，接下来读取说明文件。"
        task, model = await self.run_with(
            [ModelReply(content="完成。", reasoning_content=reasoning)]
        )

        self.assertEqual(task.state, TaskState.COMPLETED)
        self.assertEqual(model.summary_calls, [])
        thinkings = [
            item
            for item in self.manager.session.transcript
            if item["kind"] == "thinking"
        ]
        self.assertEqual(len(thinkings), 1)
        self.assertEqual(thinkings[0]["length"], len(reasoning))
        self.assertEqual(thinkings[0]["content"], reasoning)

        event_types = [event.type for event in task.events]
        self.assertIn("model.thinking.delta", event_types)
        self.assertNotIn("model.thinking.summary", event_types)
        deltas = "".join(
            event.data["delta"]
            for event in task.events
            if event.type == "model.thinking.delta"
        )
        self.assertEqual(deltas, reasoning)

    async def test_empty_reasoning_content_is_still_returned(self):
        (Path(self.workspace) / "hello.txt").write_text("hello", encoding="utf-8")
        task, model = await self.run_with(
            [
                ModelReply(
                    content=None,
                    reasoning_content="",
                    tool_calls=[
                        ToolCallRequest(
                            id="call_read",
                            name="read_file",
                            arguments='{"path":"hello.txt"}',
                        )
                    ],
                ),
                ModelReply(content="完成。"),
            ]
        )

        self.assertEqual(task.state, TaskState.COMPLETED)
        assistants = [
            message
            for message in model.calls[1]["messages"]
            if message["role"] == "assistant"
        ]
        self.assertIn("reasoning_content", assistants[0])
        self.assertEqual(assistants[0]["reasoning_content"], "")

    async def test_long_reasoning_finishes_without_summary_failure_path(self):
        task, runner = self.make_task()
        reasoning = "我先检查目录结构，确认可以读取的文件。" * 40
        runner.model = FailingSummaryModel(
            [ModelReply(content="完成。", reasoning_content=reasoning)]
        )
        await runner.run()

        self.assertEqual(task.state, TaskState.COMPLETED)
        self.assertEqual(runner.model.summary_calls, [])
        thinkings = [
            item
            for item in self.manager.session.transcript
            if item["kind"] == "thinking"
        ]
        self.assertEqual(thinkings[0]["content"], reasoning)
        event_types = [event.type for event in task.events]
        self.assertNotIn("model.thinking.summary", event_types)
        self.assertEqual(
            "".join(
                event.data["delta"]
                for event in task.events
                if event.type == "model.thinking.delta"
            ),
            reasoning,
        )
        self.assertEqual(task.events[-1].type, "task.completed")

    async def test_task_completion_does_not_wait_for_summary_work(self):
        first_task, first_runner = self.make_task()
        reasoning = "不应等待摘要完成的思考原文。" * 80
        model = BlockingSummaryModel(
            [ModelReply(content="正文先完成。", reasoning_content=reasoning)]
        )
        first_runner.model = model
        running = asyncio.create_task(first_runner.run())
        try:
            await asyncio.wait_for(running, timeout=2)
        finally:
            if not running.done():
                running.cancel()
                await asyncio.gather(running, return_exceptions=True)
            try:
                await asyncio.wait_for(model.summary_started.wait(), timeout=0.5)
            except asyncio.TimeoutError:
                pass

        self.assertFalse(
            model.summary_started.is_set(), "新实现不得启动任何摘要后台任务"
        )
        self.assertEqual(first_task.state, TaskState.COMPLETED)
        self.assertEqual(first_task.events[-1].type, "task.completed")
        finished_thinking = next(
            event for event in first_task.events if event.type == "model.thinking.finished"
        )
        self.assertEqual(finished_thinking.data["status"], "completed")
        self.assertEqual(model.summary_calls, [])
        self.assertNotIn(
            "model.thinking.summary", [event.type for event in first_task.events]
        )
        thinking = next(
            item for item in self.manager.session.transcript if item["kind"] == "thinking"
        )
        self.assertEqual(thinking["content"], reasoning)

        second_task, second_runner = self.make_task("继续正文")
        second_runner.model = ScriptedModel([ModelReply(content="第二轮完成。")])
        await second_runner.run()
        self.assertEqual(second_task.state, TaskState.COMPLETED)
        self.assertEqual(second_task.events[-1].type, "task.completed")

    async def test_summary_task_cannot_delay_a_later_turn(self):
        task, runner = self.make_task()
        reasoning = "不应等待摘要完成的思考原文。" * 80
        model = BlockingSummaryModel(
            [
                ModelReply(content="正文先完成。", reasoning_content=reasoning),
                ModelReply(content="第二轮完成。"),
            ]
        )
        runner.model = model
        running = asyncio.create_task(runner.run())
        try:
            await asyncio.wait_for(running, timeout=2)
        finally:
            if not running.done():
                running.cancel()
                await asyncio.gather(running, return_exceptions=True)
            try:
                await asyncio.wait_for(model.summary_started.wait(), timeout=0.5)
            except asyncio.TimeoutError:
                pass

        self.assertEqual(task.state, TaskState.COMPLETED)
        self.assertEqual(task.events[-1].type, "task.completed")
        finished_thinking = next(
            event for event in task.events if event.type == "model.thinking.finished"
        )
        self.assertEqual(finished_thinking.data["status"], "completed")
        self.assertEqual(model.summary_calls, [])
        self.assertNotIn("model.thinking.summary", [event.type for event in task.events])
        self.assertEqual(len(model.calls), 1)
        thinking = next(
            item for item in self.manager.session.transcript if item["kind"] == "thinking"
        )
        self.assertEqual(thinking["content"], reasoning)


class TaskManagerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.workspace = str(Path(self._tmp.name).resolve())
        self.manager = TaskManager()

    def tearDown(self):
        self._tmp.cleanup()

    def test_conflict_and_reset(self):
        from app.tasks import TaskConflictError

        task = self.manager.create_task("第一个任务", self.workspace)
        first_session_id = self.manager.session.id
        task.state = TaskState.RUNNING
        with self.assertRaises(TaskConflictError):
            self.manager.create_task("第二个任务", self.workspace)

        self.manager.reset_session()
        self.assertIsNone(self.manager.current_task)
        self.assertEqual(self.manager.session.transcript, [])
        self.assertTrue(self.manager.is_session_running(first_session_id))

        second_task = self.manager.create_task("并发第二个任务", self.workspace)
        second_task.state = TaskState.RUNNING
        self.assertEqual(len(self.manager.running_tasks), 2)

        task.state = TaskState.COMPLETED
        second_task.state = TaskState.COMPLETED
        self.manager.reset_session()
        self.assertIsNone(self.manager.current_task)
        self.assertEqual(self.manager.session.transcript, [])

    def test_snapshot_contains_status_fields(self):
        task = self.manager.create_task("任务", self.workspace)
        snapshot = task.snapshot()
        for key in (
            "task_id",
            "prompt",
            "workspace",
            "status",
            "created_at",
            "started_at",
            "finished_at",
            "tool_count",
        ):
            self.assertIn(key, snapshot)


if __name__ == "__main__":
    unittest.main()

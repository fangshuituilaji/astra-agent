"""Agent 主循环测试：工具闭环、错误回传与停止控制。"""

from __future__ import annotations

import asyncio
import copy
import json
import os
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

    async def complete(self, messages, tools):
        self.calls.append(
            {"messages": copy.deepcopy(messages), "tools": copy.deepcopy(tools)}
        )
        if not self.replies:
            raise AssertionError("模型脚本已耗尽")
        return self.replies.pop(0)


class BlockingModel:
    def __init__(self) -> None:
        self.started = asyncio.Event()

    async def complete(self, messages, tools):
        self.started.set()
        await asyncio.Event().wait()


class FailingModel:
    async def complete(self, messages, tools):
        raise ModelError("模型认证失败，请检查 DEEPSEEK_API_KEY 是否正确。")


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
            ["read_file", "write_file", "list_files", "run_command"],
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
        task.state = TaskState.RUNNING
        with self.assertRaises(TaskConflictError):
            self.manager.create_task("第二个任务", self.workspace)
        with self.assertRaises(TaskConflictError):
            self.manager.reset_session()

        task.state = TaskState.COMPLETED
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

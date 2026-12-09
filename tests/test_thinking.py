"""思考分块、阈值、摘要降级与取消测试。"""

from __future__ import annotations

import asyncio
import unittest

from app.model import ModelError
from app.tasks import Session, TaskRecord
from app.thinking import ThinkingConfig, ThinkingTracker, find_chunk_cut


class FakeModel:
    def __init__(self, summary: str = "思考摘要。", fail: bool = False, delay: float = 0.0) -> None:
        self.summary = summary
        self.fail = fail
        self.delay = delay
        self.calls: list[str] = []

    async def stream(self, messages, tools, on_reasoning_delta=None):
        raise AssertionError("思考测试不应调用 stream")

    async def summarize(self, text: str, max_chars: int) -> str:
        self.calls.append(text)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise ModelError("摘要失败。")
        return self.summary


class FlakyModel(FakeModel):
    def __init__(self, fail_on: int) -> None:
        super().__init__()
        self.fail_on = fail_on
        self.count = 0

    async def summarize(self, text: str, max_chars: int) -> str:
        self.count += 1
        if self.count == self.fail_on:
            raise ModelError("摘要失败。")
        return "思考摘要。"


class ChunkBoundaryTests(unittest.TestCase):
    def test_cut_at_chinese_period(self):
        text = "甲" * 500 + "。" + "乙" * 99
        self.assertEqual(find_chunk_cut(text, 0, 600), 501)

    def test_cut_at_newline(self):
        text = "甲" * 550 + "\n" + "乙" * 49
        self.assertEqual(find_chunk_cut(text, 0, 600), 551)

    def test_hard_cut_without_boundary(self):
        text = "甲" * 700
        self.assertEqual(find_chunk_cut(text, 0, 600), 600)

    def test_cut_at_english_period_before_space(self):
        text = "a" * 580 + ". " + "b" * 18
        self.assertEqual(find_chunk_cut(text, 0, 600), 581)

    def test_ignore_english_period_inside_word(self):
        text = "a" * 580 + ".b" + "c" * 18
        self.assertEqual(find_chunk_cut(text, 0, 600), 600)

    def test_lookback_keeps_cut_inside_window(self):
        text = "甲" * 550 + "。" + "乙" * 150
        self.assertEqual(find_chunk_cut(text, 0, 600), 551)


class ThinkingTrackerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.task = TaskRecord(prompt="任务", workspace=".")
        self.session = Session()
        self.model = FakeModel()

    def make_tracker(self, **overrides) -> ThinkingTracker:
        return ThinkingTracker(
            self.task,
            self.session,
            self.model,
            ThinkingConfig(**overrides),
        )

    async def feed(self, tracker: ThinkingTracker, text: str, size: int = 20) -> None:
        for index in range(0, len(text), size):
            await tracker.on_reasoning_delta(text[index:index + size])

    def event_types(self) -> list[str]:
        return [event.type for event in self.task.events]

    async def test_short_thinking_skips_summary_and_streams_original(self):
        tracker = self.make_tracker()
        text = "短文" * 20
        await self.feed(tracker, text)
        await tracker.finish()

        self.assertEqual(self.model.calls, [])
        record = self.session.transcript[0]
        self.assertEqual(record["kind"], "thinking")
        self.assertEqual(record["summary_status"], "skipped")
        self.assertEqual(record["content"], text)
        types = self.event_types()
        self.assertIn("model.thinking.started", types)
        self.assertIn("model.thinking.delta", types)
        self.assertIn("model.thinking.finished", types)
        self.assertNotIn("model.thinking.summary", types)
        deltas = "".join(
            event.data["delta"]
            for event in self.task.events
            if event.type == "model.thinking.delta"
        )
        self.assertEqual(deltas, text)

    async def test_exactly_100_chars_skips_summary(self):
        tracker = self.make_tracker()
        await self.feed(tracker, "字" * 100)
        await tracker.finish()
        self.assertEqual(self.model.calls, [])

    async def test_101_chars_triggers_one_summary(self):
        tracker = self.make_tracker()
        await self.feed(tracker, "字" * 101)
        await tracker.finish()
        self.assertEqual(len(self.model.calls), 1)
        record = self.session.transcript[0]
        self.assertEqual(record["summary_status"], "completed")
        self.assertEqual(len(record["summaries"]), 1)

    async def test_delta_is_limited_to_threshold(self):
        tracker = self.make_tracker()
        text = "甲" * 200
        await self.feed(tracker, text, size=10)
        deltas = "".join(
            event.data["delta"]
            for event in self.task.events
            if event.type == "model.thinking.delta"
        )
        self.assertEqual(len(deltas), 100)
        self.assertEqual(deltas, text[:100])

    async def test_long_thinking_produces_multiple_chunks(self):
        tracker = self.make_tracker()
        text = "我先检查目录结构，确认可以读取的文件。" * 40
        await self.feed(tracker, text)
        await tracker.finish()

        record = self.session.transcript[0]
        self.assertGreaterEqual(len(self.model.calls), 2)
        self.assertGreaterEqual(len(record["summaries"]), 2)
        self.assertEqual(record["summary_status"], "completed")
        finished = [
            event for event in self.task.events if event.type == "model.thinking.finished"
        ][-1]
        self.assertEqual(finished.data["length"], len(text))
        self.assertEqual(finished.data["total_chunks"], len(record["summaries"]))

    async def test_summary_failure_degrades_to_failed(self):
        self.model = FakeModel(fail=True)
        tracker = self.make_tracker()
        await self.feed(tracker, "我先检查目录结构，确认可以读取的文件。" * 40)
        await tracker.finish()

        record = self.session.transcript[0]
        self.assertEqual(record["summary_status"], "failed")
        self.assertTrue(
            all(item["status"] == "failed" for item in record["summaries"])
        )

    async def test_partial_failure_is_reported(self):
        self.model = FlakyModel(fail_on=2)
        tracker = self.make_tracker()
        await self.feed(tracker, "我先检查目录结构，确认可以读取的文件。" * 40)
        await tracker.finish()

        record = self.session.transcript[0]
        self.assertEqual(record["summary_status"], "partial")
        self.assertIn("ready", [item["status"] for item in record["summaries"]])
        self.assertIn("failed", [item["status"] for item in record["summaries"]])

    async def test_summary_timeout_is_degraded(self):
        self.model = FakeModel(delay=5.0)
        tracker = self.make_tracker(timeout_seconds=0.05)
        await self.feed(tracker, "我先检查目录结构，确认可以读取的文件。" * 40)
        await tracker.finish()

        record = self.session.transcript[0]
        self.assertEqual(record["summary_status"], "failed")

    async def test_stop_cancels_pending_summaries(self):
        self.model = FakeModel(delay=5.0)
        tracker = self.make_tracker()
        await self.feed(tracker, "我先检查目录结构，确认可以读取的文件。" * 40)
        self.task.request_stop()
        await tracker.finish()

        record = self.session.transcript[0]
        self.assertEqual(record["summary_status"], "stopped")

    async def test_cancel_marks_thinking_stopped(self):
        self.model = FakeModel(delay=5.0)
        tracker = self.make_tracker()
        await self.feed(tracker, "我先检查目录结构，确认可以读取的文件。" * 40)
        self.task.request_stop()
        await tracker.cancel()

        record = self.session.transcript[0]
        self.assertEqual(record["summary_status"], "stopped")
        self.assertEqual(tracker._tasks, {})

    async def test_disabled_summary_emits_nothing(self):
        tracker = self.make_tracker(enabled=False)
        await self.feed(tracker, "我先检查目录结构，确认可以读取的文件。" * 40)
        await tracker.finish()

        self.assertEqual(self.model.calls, [])
        self.assertEqual(self.task.events, [])
        self.assertEqual(self.session.transcript, [])


if __name__ == "__main__":
    unittest.main()

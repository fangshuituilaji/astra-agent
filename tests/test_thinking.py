"""Thinking 原文累积与零摘要防回归测试。"""

from __future__ import annotations

import asyncio
import unittest

from app.tasks import Session, TaskRecord
from app.thinking import ThinkingTracker


class ThinkingTrackerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.task = TaskRecord(prompt="任务", workspace=".")
        self.session = Session()

    def make_tracker(self) -> ThinkingTracker:
        return ThinkingTracker(self.task, self.session)

    async def feed(self, tracker: ThinkingTracker, text: str, size: int = 20) -> None:
        for index in range(0, len(text), size):
            await tracker.on_reasoning_delta(text[index:index + size])

    def event_types(self) -> list[str]:
        return [event.type for event in self.task.events]

    def assert_zero_summary(self, tracker: ThinkingTracker) -> None:
        self.assertNotIn("model.thinking.summary", self.event_types())
        self.assertFalse(hasattr(tracker, "summaries"))
        self.assertFalse(hasattr(tracker, "_tasks"))

    def assert_original_preserved(self, text: str) -> None:
        thinkings = [
            item for item in self.session.transcript if item["kind"] == "thinking"
        ]
        self.assertEqual(len(thinkings), 1)
        self.assertEqual(thinkings[0]["content"], text)
        self.assertEqual(thinkings[0]["length"], len(text))
        deltas = "".join(
            event.data["delta"]
            for event in self.task.events
            if event.type == "model.thinking.delta"
        )
        self.assertEqual(deltas, text)

    async def test_short_thinking_streams_complete_original_without_summary(self):
        tracker = self.make_tracker()
        text = "短文" * 20
        await self.feed(tracker, text)
        await tracker.finish()

        self.assert_zero_summary(tracker)
        self.assert_original_preserved(text)
        self.assertIn("model.thinking.started", self.event_types())
        self.assertIn("model.thinking.finished", self.event_types())

    async def test_thinking_at_and_above_old_thresholds_never_summarizes(self):
        for text in ("字" * 100, "字" * 101, "字" * 600, "字" * 601):
            with self.subTest(length=len(text)):
                self.task = TaskRecord(prompt="任务", workspace=".")
                self.session = Session()
                tracker = self.make_tracker()
                await self.feed(tracker, text)
                await tracker.finish()

                self.assert_zero_summary(tracker)
                self.assert_original_preserved(text)

    async def test_long_thinking_keeps_every_delta_and_has_no_background_task(self):
        tracker = self.make_tracker()
        text = "我先检查目录结构，确认可以读取的文件。" * 40
        await self.feed(tracker, text)

        self.assert_zero_summary(tracker)
        self.assert_original_preserved(text)
        self.assertGreater(len(self.task.events), 2)

    async def test_flush_tail_and_finish_do_not_create_summary_work(self):
        tracker = self.make_tracker()
        text = "先检查目录，再读取文件。" * 30
        await self.feed(tracker, text)
        tracker.flush_tail()
        await tracker.finish()

        self.assert_zero_summary(tracker)
        self.assert_original_preserved(text)
        self.assertTrue(tracker.finished)

    async def test_empty_and_post_finish_deltas_are_ignored(self):
        tracker = self.make_tracker()
        await self.feed(tracker, "完整原文")
        await tracker.finish()
        event_count = len(self.task.events)
        await tracker.on_reasoning_delta("")
        await tracker.on_reasoning_delta("迟到增量")
        await tracker.finish()

        self.assert_zero_summary(tracker)
        self.assert_original_preserved("完整原文")
        self.assertEqual(len(self.task.events), event_count)

    async def test_cancel_preserves_original_and_finishes_without_waiting(self):
        tracker = self.make_tracker()
        text = "已经接收到的思考原文。" * 80
        await self.feed(tracker, text)
        await asyncio.wait_for(tracker.cancel(), timeout=1)

        self.assert_zero_summary(tracker)
        self.assert_original_preserved(text)
        self.assertTrue(tracker.cancelled)
        self.assertEqual(self.event_types()[-1], "model.thinking.finished")


if __name__ == "__main__":
    unittest.main()

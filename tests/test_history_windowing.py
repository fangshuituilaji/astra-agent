"""长会话首屏窗口、上翻补渲染与阅读锚点防退化测试。"""

from __future__ import annotations

import unittest

from tests.test_scroll_bottom import run_app_js_scenario


def transcript_records(count: int, prefix: str = "history") -> list[dict]:
    records = []
    for index in range(count):
        records.append(
            {
                "kind": "user" if index % 2 == 0 else "assistant",
                "content": f"{prefix}-{index:04d} " + "内容" * 6,
                "timestamp": "2026-01-01T00:00:00Z",
            }
        )
    return records


def history_state(count: int = 75, prefix: str = "history", session_id: str = "sess_history") -> dict:
    return {
        "session": {
            "id": session_id,
            "title": prefix,
            "has_content": True,
            "workspace": "/tmp/astra-history",
            "transcript": transcript_records(count, prefix),
        },
    }


class HistoryWindowingStateMachineTests(unittest.TestCase):
    def test_initial_load_renders_only_latest_thirty_records(self):
        run_app_js_scenario(
            """
            const text = h.messagesEl.textContent;
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 30);
            h.assert.ok(h.doc.querySelector(".history-top-sentinel"), "应存在无视觉高度的历史锚点");
            h.assert.ok(text.includes("history-0045"), "应渲染第 45 条历史记录");
            h.assert.ok(text.includes("history-0074"), "应渲染最新一条历史记录");
            h.assert.ok(!text.includes("history-0044"), "更早历史不得在首屏创建 DOM");
            h.assert.strictEqual(h.distanceToBottom(), 0, "首屏应定位最新底部");
            """,
            initial_state=history_state(),
        )

    def test_short_history_renders_completely(self):
        run_app_js_scenario(
            """
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 12);
            h.assert.ok(h.messagesEl.textContent.includes("history-0000"));
            h.assert.ok(h.messagesEl.textContent.includes("history-0011"));
            h.scrollMessagesTo(0);
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 12);
            """,
            initial_state=history_state(12),
        )

    def test_prepend_starts_at_exact_threshold_not_above_it(self):
        run_app_js_scenario(
            """
            const maxTop = h.messagesEl.scrollHeight - h.messagesEl.clientHeight;
            h.scrollMessagesTo(maxTop - 100);
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 30, "scrollTop 大于 120px 时不得补渲染");
            h.scrollMessagesTo(120);
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 50, "sentinel 进入 120px 阈值内应补入一批");
            """,
            initial_state=history_state(),
        )

    def test_scrolling_up_prepends_batches_in_order_and_preserves_anchor(self):
        run_app_js_scenario(
            """
            h.scrollMessagesTo(200);
            const anchor = h.doc.querySelector(".history-top-sentinel");
            h.messagesEl._scrollTop = 0;
            const anchorTopBefore = anchor.getBoundingClientRect().top;
            const scrollBefore = h.messagesEl.scrollTop;
            h.messagesEl.dispatchEvent(new h.DomEvent("scroll", { bubbles: false }));
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 50);
            h.assert.ok(h.messagesEl.textContent.includes("history-0025"), "首批应补到第 25 条");
            h.assert.ok(!h.messagesEl.textContent.includes("history-0024"), "第二段更早历史仍未渲染");
            h.assert.strictEqual(h.messagesEl.children[20], anchor, "原锚点节点必须保留在补入 20 条之后");
            const anchorTopAfter = anchor.getBoundingClientRect().top;
            h.assert.strictEqual(
              anchorTopAfter - anchorTopBefore,
              0,
              "补渲染前后锚点的视口位置必须保持不变",
            );
            h.assert.ok(h.messagesEl.scrollTop > scrollBefore, "补渲染必须前移 scrollTop 以保持阅读位置");
            h.assert.ok(!h.doc.getElementById("mainStage").classList.contains("hero-mode"));
            """,
            initial_state=history_state(),
        )

    def test_repeated_scrolling_reaches_oldest_record_without_duplicates(self):
        run_app_js_scenario(
            """
            h.scrollMessagesTo(0);
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 50);
            h.scrollMessagesTo(0);
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 70);
            h.scrollMessagesTo(0);
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 75);
            const text = h.messagesEl.textContent;
            h.assert.ok(text.includes("history-0000"));
            h.assert.ok(text.includes("history-0074"));
            h.assert.strictEqual((text.match(/history-0000/g) || []).length, 1);
            h.assert.strictEqual((text.match(/history-0074/g) || []).length, 1);
            const children = Array.from(h.messagesEl.children);
            h.scrollMessagesTo(0);
            h.assert.deepStrictEqual(Array.from(h.messagesEl.children), children);
            """,
            initial_state=history_state(),
        )

    def test_prepending_does_not_restore_auto_follow_after_user_scrolls_up(self):
        run_app_js_scenario(
            """
            h.scrollMessagesTo(200);
            h.assert.ok(h.distanceToBottom() > 0);
            const before = h.messagesEl.scrollTop;
            h.scrollMessagesTo(0);
            h.assert.ok(h.messagesEl.scrollTop > before, "补渲染后仍应保持上翻阅读位置");
            h.assert.ok(h.distanceToBottom() > 0, "不得被补渲染拽回最新底部");
            """,
            initial_state=history_state(),
        )

    def test_running_session_appends_live_events_to_recent_window(self):
        run_app_js_scenario(
            """
            const renderedMessages = Array.from(h.messagesEl.querySelectorAll(".message"))
              .filter((node) => !node.querySelector(".typing"));
            h.assert.strictEqual(renderedMessages.length, 31, "30 条历史窗口加当前任务用户消息");
            h.assert.strictEqual(h.doc.getElementById("toolCount").textContent, "4", "工具计数必须来自完整会话数据");
            h.assert.ok(!h.messagesEl.textContent.includes("history-0000"));
            h.emitSse({
              task_id: "task_live_history",
              type: "model.message.started",
              data: { message_id: "msg_live_history" },
              timestamp: "2026-01-01T00:00:01Z",
            });
            h.emitSse({
              task_id: "task_live_history",
              type: "model.message.delta",
              data: { message_id: "msg_live_history", delta: "实时追加消息" },
              timestamp: "2026-01-01T00:00:02Z",
            });
            h.flushRaf();
            h.emitSse({
              task_id: "task_live_history",
              type: "model.message",
              data: { message_id: "msg_live_history", content: "实时追加消息" },
              timestamp: "2026-01-01T00:00:03Z",
            });
            h.assert.ok(h.messagesEl.textContent.includes("实时追加消息"));
            h.assert.ok(!h.messagesEl.textContent.includes("history-0000"));
            h.assert.ok(h.messagesEl.textContent.includes("history-0074"));
            h.assert.strictEqual(h.doc.getElementById("toolCount").textContent, "4", "工具计数必须取完整会话快照而非已渲染 DOM");
            """,
            initial_state={
                **history_state(75),
                "session": {
                    **history_state(75)["session"],
                    "tool_count": 4,
                },
                "task": {
                    "task_id": "task_live_history",
                    "status": "running",
                    "prompt": "实时任务",
                    "created_at": "2026-01-01T00:00:00Z",
                },
            },
        )

    def test_fast_session_switches_keep_render_windows_isolated(self):
        run_app_js_scenario(
            """
            const alpha = h.makeBaseState({
              session: {
                id: "sess_alpha", title: "alpha", has_content: true,
                workspace: "/tmp/alpha", transcript: h.makeLongTranscript(38),
              },
              workspace_groups: [
                { workspace: "/tmp/alpha", label: "alpha", sessions: [{ id: "sess_alpha", title: "alpha", workspace: "/tmp/alpha" }] },
                { workspace: "/tmp/beta", label: "beta", sessions: [{ id: "sess_beta", title: "beta", workspace: "/tmp/beta" }] },
              ],
            });
            const beta = h.makeBaseState({
              session: {
                id: "sess_beta", title: "beta", has_content: true,
                workspace: "/tmp/beta", transcript: h.makeLongTranscript(23),
              },
              workspace_groups: [
                { workspace: "/tmp/alpha", label: "alpha", sessions: [{ id: "sess_alpha", title: "alpha", workspace: "/tmp/alpha" }] },
                { workspace: "/tmp/beta", label: "beta", sessions: [{ id: "sess_beta", title: "beta", workspace: "/tmp/beta" }] },
              ],
            });
            h.setRoute("POST /api/sessions/sess_alpha/select", alpha);
            h.setRoute("POST /api/sessions/sess_beta/select", beta);
            h.setRoute("GET /api/sessions", {
              sessions: [alpha.session, beta.session],
              workspace_groups: [
                { workspace: "/tmp/alpha", label: "alpha", sessions: [alpha.session] },
                { workspace: "/tmp/beta", label: "beta", sessions: [beta.session] },
              ],
              running_sessions: [],
            });
            h.clickElement(h.doc.getElementById("viewTabTasks"));
            await h.flushMicrotasks();
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_alpha"]'));
            await h.flushMicrotasks();
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 30);
            h.assert.ok(h.messagesEl.textContent.includes("第 38 轮"), h.messagesEl.textContent.slice(0, 500));
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_beta"]'));
            await h.flushMicrotasks();
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 30);
            h.assert.ok(h.messagesEl.textContent.includes("第 23 轮"));
            h.assert.ok(!h.messagesEl.textContent.includes("第 38 轮"));
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_alpha"]'));
            await h.flushMicrotasks();
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 30);
            h.assert.ok(h.messagesEl.textContent.includes("第 38 轮"));
            """,
            initial_state={
                **history_state(75, "alpha", "sess_initial"),
                "workspace_groups": [
                    {
                        "workspace": "/tmp/alpha",
                        "label": "alpha",
                        "sessions": [{
                            "id": "sess_alpha", "title": "alpha",
                            "workspace": "/tmp/alpha", "transcript": [],
                        }],
                    },
                    {
                        "workspace": "/tmp/beta",
                        "label": "beta",
                        "sessions": [{
                            "id": "sess_beta", "title": "beta",
                            "workspace": "/tmp/beta", "transcript": [],
                        }],
                    },
                ],
            },
        )

    def test_tool_count_falls_back_to_full_transcript_not_rendered_dom(self):
        records = transcript_records(35)
        records[0] = {
            "kind": "tool",
            "tool_call_id": "call_old_tool",
            "name": "read_file",
            "arguments": {"path": "old.txt"},
            "status": "success",
            "data": {"content": "old"},
            "timestamp": "2026-01-01T00:00:00Z",
        }
        run_app_js_scenario(
            """
            h.assert.strictEqual(h.doc.getElementById("toolCount").textContent, "1");
            h.assert.ok(!h.messagesEl.textContent.includes("old.txt"), "更早工具不应创建 DOM");
            """,
            initial_state={
                "session": {
                    "id": "sess_tool_count",
                    "title": "完整工具计数",
                    "has_content": True,
                    "workspace": "/tmp/astra-history",
                    "transcript": records,
                },
            },
        )


if __name__ == "__main__":
    unittest.main()

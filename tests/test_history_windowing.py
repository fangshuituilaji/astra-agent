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
            h.assert.strictEqual(
              h.messagesEl.scrollTop,
              h.messagesEl.scrollHeight - h.messagesEl.clientHeight,
              "首屏不得停留在最近 30 条窗口顶部",
            );
            h.assert.ok(h.messagesEl.__scrollTopAssignments.length > 0, "窗口插入后必须主动执行置底");
            h.assert.strictEqual(
              h.messagesEl.__scrollTopAssignments[h.messagesEl.__scrollTopAssignments.length - 1],
              h.messagesEl.scrollHeight,
              "必须在同一初始化任务内置底，不能等待之后的 scroll/resize 事件",
            );
            h.assert.ok(!h.messagesEl.classList.contains("history-initializing"), "完成首屏布局后应恢复屏外渲染优化");
            h.assert.strictEqual(h.distanceToBottom(), 0, "恢复屏外渲染优化后仍须保持最新底部");
            h.scrollMessagesTo(0);
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 50, "初始化结束后用户上翻仍应正常补渲染");
            h.assert.ok(h.distanceToBottom() > 0, "用户上翻后不得被初始化回调拽回底部");
            """,
            initial_state=history_state(),
        )

    def test_programmatic_scroll_and_resize_after_initial_load_keep_latest_bottom(self):
        run_app_js_scenario(
            """
            const assignmentsBeforeEvents = h.messagesEl.__scrollTopAssignments.slice();
            h.messagesEl.dispatchEvent(new h.DomEvent("scroll", { bubbles: false }));
            h.assert.strictEqual(h.distanceToBottom(), 0, "首屏置底后的程序滚动事件不得移动视口");
            h.messagesEl._clientHeight = 480;
            h.triggerResize(h.messagesEl);
            h.assert.strictEqual(h.distanceToBottom(), 0, "首屏布局高度变化后应继续保持最新底部");
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 30, "程序滚动不得补渲染更早历史");
            h.assertBtnHidden("首屏布局变化后仍应隐藏回到底部按钮");
            h.assert.ok(
              assignmentsBeforeEvents.length > 0,
              "在浏览器可能派发 scroll/resize 之前，初始化任务内已经主动置底",
            );
            """,
            initial_state=history_state(),
        )

    def test_restoring_offscreen_rendering_rechecks_bottom_after_height_shrinks(self):
        run_app_js_scenario(
            """
            const target = h.makeBaseState({
              workspace_groups: [{
                workspace: "/tmp/target",
                label: "target",
                sessions: [{ id: "sess_target", title: "target", workspace: "/tmp/target" }],
              }],
              session: {
                id: "sess_target", title: "target", has_content: true,
                workspace: "/tmp/target", transcript: h.makeLongTranscript(40),
              },
            });
            h.setRoute("POST /api/sessions/sess_target/select", target);
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_target"]'));
            await h.flushMicrotasks();
            h.assert.ok(h.messagesEl.classList.contains("history-initializing"), "切换长会话应先开启真实布局");
            h.assert.strictEqual(h.distanceToBottom(), 0, "真实布局阶段应已位于最新底部");
            const assignmentsBeforeRestore = h.messagesEl.__scrollTopAssignments.length;
            const originalRemove = h.messagesEl.classList.remove.bind(h.messagesEl.classList);
            let restored = false;
            h.messagesEl.classList.remove = (...tokens) => {
              originalRemove(...tokens);
              if (tokens.includes("history-initializing") && !restored) {
                restored = true;
                h.messagesEl._minScrollHeight = 0;
                h.messagesEl._extraHeight = -h.messagesEl.scrollHeight;
                h.messagesEl._scrollTop = h.messagesEl.scrollHeight + 1200;
                h.messagesEl._extraHeight = 0;
                h.assert.ok(h.distanceToBottom() > 0, "屏外高度缩回应复现视口漂移");
              }
            };
            h.flushRaf();
            h.assert.ok(restored, "首帧应恢复屏外渲染优化");
            h.assert.strictEqual(h.messagesEl.__scrollTopAssignments.length, assignmentsBeforeRestore + 1, "高度缩回后必须在同一帧重新置底");
            h.assert.strictEqual(h.distanceToBottom(), 0, "恢复优化造成高度变化后仍须直达最新底部");
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 30, "重新置底不得补渲染更早历史");
            h.assertBtnHidden("最终位置在底部时不应显示回到底部按钮");
            """,
            initial_state={
                **history_state(),
                "workspace_groups": [{
                    "workspace": "/tmp/target",
                    "label": "target",
                    "sessions": [{
                        "id": "sess_target", "title": "target", "workspace": "/tmp/target",
                    }],
                }],
            },
        )

    def test_switching_to_idle_long_session_starts_at_latest_bottom(self):
        run_app_js_scenario(
            """
            const groups = [{
              workspace: "/tmp/alpha",
              label: "alpha",
              sessions: [
                { id: "sess_alpha", title: "alpha", workspace: "/tmp/alpha" },
                { id: "sess_beta", title: "beta", workspace: "/tmp/alpha" },
              ],
            }];
            const alpha = h.makeBaseState({
              workspace_groups: groups,
              session: {
                id: "sess_alpha", title: "alpha", has_content: true,
                workspace: "/tmp/alpha", transcript: h.makeLongTranscript(19),
              },
            });
            const beta = h.makeBaseState({
              workspace_groups: groups,
              session: {
                id: "sess_beta", title: "beta", has_content: true,
                workspace: "/tmp/alpha", transcript: h.makeLongTranscript(19),
              },
            });
            h.setRoute("POST /api/sessions/sess_alpha/select", alpha);
            h.setRoute("POST /api/sessions/sess_beta/select", beta);
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_alpha"]'));
            await h.flushMicrotasks();
            h.scrollMessagesTo(120);
            h.assertBtnVisible("原会话已主动上翻");
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_beta"]'));
            await h.flushMicrotasks();
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 30);
            h.assert.ok(h.messagesEl.textContent.includes("第 19 轮"));
            h.assert.ok(!h.messagesEl.textContent.includes("alpha-0018"), "切换后不得残留 alpha 的第 18 条消息");
            h.assert.strictEqual(h.distanceToBottom(), 0, "切回空闲长会话必须直接显示最新底部");
            h.assertBtnHidden("空闲长会话首屏不应残留原会话的回到底部按钮");
            """,
            initial_state={
                **history_state(75, "initial", "sess_initial"),
                "workspace_groups": [{
                    "workspace": "/tmp/alpha",
                    "label": "alpha",
                    "sessions": [
                        { "id": "sess_alpha", "title": "alpha", "workspace": "/tmp/alpha" },
                        { "id": "sess_beta", "title": "beta", "workspace": "/tmp/alpha" },
                    ],
                }],
            },
        )

    def test_switching_to_running_long_session_starts_at_latest_bottom_and_follows_sse(self):
        run_app_js_scenario(
            """
            const groups = [{
              workspace: "/tmp/alpha",
              label: "alpha",
              sessions: [
                { id: "sess_alpha", title: "alpha", workspace: "/tmp/alpha" },
                { id: "sess_beta", title: "beta", workspace: "/tmp/alpha", running: true },
              ],
            }];
            const alpha = h.makeBaseState({
              workspace_groups: groups,
              session: {
                id: "sess_alpha", title: "alpha", has_content: true,
                workspace: "/tmp/alpha", transcript: h.makeLongTranscript(20),
              },
            });
            const betaTranscript = h.makeLongTranscript(24);
            betaTranscript.push({
              kind: "user", task_id: "task_beta_live",
              content: "beta 当前任务", timestamp: "2026-01-01T00:01:00Z",
            });
            const beta = h.makeBaseState({
              workspace_groups: groups,
              session: {
                id: "sess_beta", title: "beta", has_content: true,
                workspace: "/tmp/alpha", transcript: betaTranscript,
              },
              task: {
                task_id: "task_beta_live", status: "running",
                prompt: "beta 当前任务", created_at: "2026-01-01T00:01:00Z",
              },
              running_sessions: [{
                session_id: "sess_beta", task_id: "task_beta_live",
                title: "beta", status: "running", workspace: "/tmp/alpha",
              }],
            });
            h.setRoute("POST /api/sessions/sess_alpha/select", alpha);
            h.setRoute("POST /api/sessions/sess_beta/select", beta);
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_alpha"]'));
            await h.flushMicrotasks();
            h.scrollMessagesTo(120);
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_beta"]'));
            await h.flushMicrotasks();
            h.assert.strictEqual(
              Array.from(h.messagesEl.querySelectorAll(".message"))
                .filter((node) => !node.querySelector(".typing")).length,
              31,
              "运行中长会话应显示 30 条历史窗口与当前任务用户消息",
            );
            h.assert.strictEqual(h.distanceToBottom(), 0, "切入运行中长会话必须直接显示最新底部");
            h.assertBtnHidden("运行中长会话首屏不应显示回到底部按钮");
            h.emitSse({
              task_id: "task_beta_live", type: "model.message.started",
              data: { message_id: "msg_beta_live" }, timestamp: "2026-01-01T00:01:01Z",
            });
            h.emitSse({
              task_id: "task_beta_live", type: "model.message.delta",
              data: { message_id: "msg_beta_live", delta: "beta 实时输出".repeat(30) },
              timestamp: "2026-01-01T00:01:02Z",
            });
            h.flushRaf();
            h.assert.ok(h.messagesEl.textContent.includes("beta 实时输出"));
            h.assert.strictEqual(h.distanceToBottom(), 0, "首屏置底后 SSE 增量应继续自动跟底");
            """,
            initial_state={
                **history_state(75, "initial", "sess_initial"),
                "workspace_groups": [{
                    "workspace": "/tmp/alpha",
                    "label": "alpha",
                    "sessions": [
                        { "id": "sess_alpha", "title": "alpha", "workspace": "/tmp/alpha" },
                        { "id": "sess_beta", "title": "beta", "workspace": "/tmp/alpha", "running": True },
                    ],
                }],
            },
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
            h.assert.strictEqual(h.distanceToBottom(), 0, "快速切到 alpha 长会话应位于最新底部");
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_beta"]'));
            await h.flushMicrotasks();
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 30);
            h.assert.ok(h.messagesEl.textContent.includes("第 23 轮"));
            h.assert.ok(!h.messagesEl.textContent.includes("第 38 轮"));
            h.assert.strictEqual(h.distanceToBottom(), 0, "快速切到 beta 长会话应位于最新底部");
            h.clickElement(h.doc.querySelector('.session-item[data-session-id="sess_alpha"]'));
            await h.flushMicrotasks();
            h.assert.strictEqual(h.messagesEl.querySelectorAll(".message").length, 30);
            h.assert.ok(h.messagesEl.textContent.includes("第 38 轮"));
            h.assert.strictEqual(h.distanceToBottom(), 0, "快速切回 alpha 长会话仍应位于最新底部");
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

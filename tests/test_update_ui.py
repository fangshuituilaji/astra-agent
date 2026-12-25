"""桌面在线更新设置页、首次提醒与更新操作的前端防回归测试。"""

from __future__ import annotations

import json
import unittest

from tests.test_scroll_bottom import (
    INDEX_HTML,
    _find_by_id,
    _node_classes,
    _parse_html_tree,
    _walk_elements,
    run_app_js_scenario,
)


AVAILABLE_UPDATE = {
    "update_capable": True,
    "status": "available",
    "available": True,
    "reminder_visible": True,
    "current_version": "0.11.0",
    "latest_version": "0.11.1",
    "asset_name": "Astra-macOS-arm64.dmg",
    "sha256": "a" * 64,
    "asset_size": 25123893,
    "release_notes": "修复与改进",
    "published_at": "2026-12-22T00:00:00Z",
    "progress": 0,
    "error": "",
    "restart_required": False,
}


class UpdateUiStaticTests(unittest.TestCase):
    def test_settings_has_about_tab_and_update_controls(self):
        tree = _parse_html_tree(INDEX_HTML.read_text(encoding="utf-8"))
        tabs = _find_by_id(tree, "toolsModalTabs")
        self.assertIsNotNone(tabs)
        about_button = _find_by_id(tree, "toolsTabBtnAbout")
        self.assertIsNotNone(about_button)
        self.assertEqual(about_button["attrs"].get("data-tools-tab"), "about")
        self.assertIn("关于与更新", json.dumps(about_button, ensure_ascii=False))

        panel = _find_by_id(tree, "toolsTabAbout")
        self.assertIsNotNone(panel)
        self.assertEqual(panel["attrs"].get("data-tools-panel"), "about")
        self.assertIsNotNone(_find_by_id(panel, "updateCurrentVersion"))
        self.assertIsNotNone(_find_by_id(panel, "updateStatusText"))
        self.assertIsNotNone(_find_by_id(panel, "updateLatestVersion"))
        self.assertIsNotNone(_find_by_id(panel, "updateReleaseNotes"))
        self.assertIsNotNone(_find_by_id(panel, "updateCheckBtn"))
        self.assertIsNotNone(_find_by_id(panel, "updateInstallBtn"))
        self.assertIsNotNone(_find_by_id(tree, "updateBadge"))
        self.assertIsNotNone(_find_by_id(panel, "updatePublishedAt"))
        self.assertIsNotNone(_find_by_id(panel, "updateAssetInfo"))

    def test_update_reminder_dialog_has_later_and_update_actions(self):
        tree = _parse_html_tree(INDEX_HTML.read_text(encoding="utf-8"))
        dialog = _find_by_id(tree, "updateNotifyDialog")
        self.assertIsNotNone(dialog)
        self.assertEqual(dialog["attrs"].get("role"), "dialog")
        self.assertIn("有新版本", json.dumps(dialog, ensure_ascii=False))
        later = _find_by_id(dialog, "updateNotifyLaterBtn")
        install = _find_by_id(dialog, "updateNotifyInstallBtn")
        self.assertIsNotNone(later)
        self.assertIsNotNone(install)
        self.assertEqual(later["tag"], "button")
        self.assertEqual(install["tag"], "button")
        self.assertTrue(any("update-notify" in name for name in _node_classes(dialog)))


class UpdateUiStateMachineTests(unittest.TestCase):
    def test_web_about_falls_back_to_state_version(self):
        run_app_js_scenario(
            """
            h.clickElement(h.doc.getElementById("openToolsBtn"));
            h.clickElement(h.doc.getElementById("toolsTabBtnAbout"));
            h.assert.ok(h.doc.getElementById("updateCurrentVersion").textContent.includes("0.11.0"));
            """,
            initial_state={
                "version": "0.11.0",
                "update_capable": False,
                "update_state": {"update_capable": False, "status": "unsupported"},
            },
        )

    def test_asset_missing_shows_explicit_message_without_update_badge(self):
        run_app_js_scenario(
            """
            h.clickElement(h.doc.getElementById("openToolsBtn"));
            h.clickElement(h.doc.getElementById("toolsTabBtnAbout"));
            h.assert.ok(h.doc.getElementById("updateStatusText").textContent.includes("缺少"));
            h.assert.strictEqual(h.doc.getElementById("updateBadge").hidden, true);
            h.assert.strictEqual(h.doc.getElementById("updateInstallBtn").disabled, true);
            """,
            initial_state={
                "version": "0.11.0",
                "update_capable": True,
                "update_state": {
                    **AVAILABLE_UPDATE,
                    "status": "asset_missing",
                    "available": False,
                    "asset_name": "",
                    "asset_size": 0,
                    "reminder_visible": False,
                },
            },
            desktop_notifications=True,
            desktop_update_state={
                **AVAILABLE_UPDATE,
                "status": "asset_missing",
                "available": False,
                "asset_name": "",
                "asset_size": 0,
                "reminder_visible": False,
            },
        )

    def test_stale_running_count_snapshot_does_not_lock_update(self):
        run_app_js_scenario(
            """
            h.clickElement(h.doc.getElementById("openToolsBtn"));
            h.clickElement(h.doc.getElementById("toolsTabBtnAbout"));
            h.assert.strictEqual(h.doc.getElementById("updateInstallBtn").disabled, false, "旧running_count不得锁定无任务的更新按钮");
            """,
            initial_state={
                "version": "0.11.0",
                "update_capable": True,
                "update_state": {**AVAILABLE_UPDATE, "running_count": 1, "reminder_visible": False},
            },
            desktop_notifications=True,
            desktop_update_state={**AVAILABLE_UPDATE, "running_count": 1, "reminder_visible": False},
        )

    def test_background_job_and_subagent_activity_disable_update_immediately(self):
        for source in ("jobs", "subagents"):
            with self.subTest(source=source):
                if source == "jobs":
                    initial_jobs = [{"job_id": "job_live", "status": "running"}]
                    initial_subagents = []
                else:
                    initial_jobs = []
                    initial_subagents = [{"subagent_id": "sub_live", "status": "running"}]
                run_app_js_scenario(
                    """
                    h.clickElement(h.doc.getElementById("openToolsBtn"));
                    h.clickElement(h.doc.getElementById("toolsTabBtnAbout"));
                    h.assert.strictEqual(h.doc.getElementById("updateInstallBtn").disabled, true, "后台任务运行时应立即禁用更新");
                    """,
                    initial_state={
                        "version": "0.11.0",
                        "update_capable": True,
                        "jobs": initial_jobs,
                        "subagents": initial_subagents,
                    },
                    desktop_notifications=True,
                    desktop_update_state={**AVAILABLE_UPDATE, "reminder_visible": False},
                    update_activity_source=source,
                )

    def test_update_details_show_release_time_and_asset_size(self):
        run_app_js_scenario(
            """
            h.clickElement(h.doc.getElementById("openToolsBtn"));
            h.clickElement(h.doc.getElementById("toolsTabBtnAbout"));
            h.assert.ok(h.doc.getElementById("updatePublishedAt").textContent.includes("2026-12-22"));
            h.assert.ok(h.doc.getElementById("updateAssetInfo").textContent.includes("Astra-macOS-arm64.dmg"));
            h.assert.ok(h.doc.getElementById("updateAssetInfo").textContent.includes("24.0 MB"));
            """,
            initial_state={"version": "0.11.0", "update_capable": True},
            desktop_notifications=True,
            desktop_update_state={**AVAILABLE_UPDATE, "reminder_visible": False},
        )

    def test_update_button_refreshes_immediately_when_running_state_changes(self):
        run_app_js_scenario(
            """
            h.clickElement(h.doc.getElementById("openToolsBtn"));
            h.clickElement(h.doc.getElementById("toolsTabBtnAbout"));
            h.assert.strictEqual(h.doc.getElementById("updateInstallBtn").disabled, false);
            h.setRoute("POST /api/tasks", {
              task_id: "task_update_guard",
              status: "pending",
              session: { id: "sess_update_guard", title: "运行中任务", has_content: true, workspace: "/tmp/update", transcript: [] },
            });
            h.doc.getElementById("input").value = "运行中任务";
            h.doc.getElementById("input").dispatchEvent(new h.DomEvent("input", { bubbles: true }));
            h.clickElement(h.doc.getElementById("send"));
            await h.flushMicrotasks();
            h.assert.strictEqual(h.doc.getElementById("updateInstallBtn").disabled, true, "任务开始后应立即禁用更新");
            h.emitSse({
              task_id: "task_update_guard",
              type: "task.completed",
              data: { status: "completed", finished_at: "2026-12-22T00:00:01Z" },
              timestamp: "2026-12-22T00:00:01Z",
            });
            h.assert.strictEqual(h.doc.getElementById("updateInstallBtn").disabled, false, "任务结束后应立即恢复更新");
            """,
            initial_state={"version": "0.11.0", "update_capable": True},
            desktop_notifications=True,
            desktop_update_state={**AVAILABLE_UPDATE, "reminder_visible": False},
        )

    def test_web_runtime_shows_update_unavailable_without_calling_desktop_api(self):
        run_app_js_scenario(
            """
            h.clickElement(h.doc.getElementById("openToolsBtn"));
            h.clickElement(h.doc.getElementById("toolsTabBtnAbout"));
            h.assert.strictEqual(h.doc.getElementById("toolsTabAbout").hidden, false);
            h.assert.ok(h.doc.getElementById("updateStatusText").textContent.includes("不可用"));
            h.assert.strictEqual(h.doc.getElementById("updateInstallBtn").disabled, true);
            h.assert.strictEqual(h.doc.getElementById("updateNotifyDialog").hidden, true);
            """,
            initial_state={"update_capable": False, "version": "0.11.0"},
        )

    def test_startup_reminder_shows_once_and_dismiss_keeps_settings_badge(self):
        run_app_js_scenario(
            """
            const dialog = h.doc.getElementById("updateNotifyDialog");
            h.assert.strictEqual(dialog.hidden, false, "首次启动发现新版本应弹出提醒");
            h.assert.ok(dialog.textContent.includes("0.11.1"));
            h.assert.ok(!h.doc.getElementById("updateBadge").hidden, "关闭提醒后设置入口仍应有更新标记");
            h.clickElement(h.doc.getElementById("updateNotifyLaterBtn"));
            h.assert.strictEqual(dialog.hidden, true);
            h.assert.ok(!h.doc.getElementById("updateBadge").hidden);
            h.clickElement(h.doc.getElementById("openToolsBtn"));
            h.clickElement(h.doc.getElementById("toolsTabBtnAbout"));
            h.assert.ok(h.doc.getElementById("updateLatestVersion").textContent.includes("0.11.1"));
            h.assert.strictEqual(h.doc.getElementById("updateInstallBtn").disabled, false);
            h.assert.ok(h.doc.getElementById("updateReleaseNotes").textContent.includes("修复与改进"));
            """,
            initial_state={"version": "0.11.0", "update_capable": True},
            desktop_notifications=True,
            desktop_update_state={**AVAILABLE_UPDATE, "reminder_visible": False},
            desktop_check_result={**AVAILABLE_UPDATE, "reminder_visible": True},
        )

    def test_desktop_startup_state_without_reminder_still_shows_badge_and_update(self):
        run_app_js_scenario(
            """
            h.assert.strictEqual(h.doc.getElementById("updateNotifyDialog").hidden, true);
            h.assert.ok(!h.doc.getElementById("updateBadge").hidden);
            h.clickElement(h.doc.getElementById("openToolsBtn"));
            h.clickElement(h.doc.getElementById("toolsTabBtnAbout"));
            h.assert.strictEqual(h.doc.getElementById("updateInstallBtn").disabled, false);
            """,
            initial_state={"version": "0.11.0", "update_capable": True},
            desktop_notifications=True,
            desktop_update_state={**AVAILABLE_UPDATE, "reminder_visible": False},
        )

    def test_busy_update_states_hide_reminder_dialog_even_when_reminder_visible_true(self):
        expected_messages = {
            "checking": "检查",
            "downloading": "下载",
            "installing": "安装",
        }
        for status, message_keyword in expected_messages.items():
            with self.subTest(status=status):
                state = {
                    **AVAILABLE_UPDATE,
                    "status": status,
                    "available": True,
                    "reminder_visible": True,
                }
                run_app_js_scenario(
                    f"""
                    const dialog = h.doc.getElementById("updateNotifyDialog");
                    h.assert.strictEqual(dialog.hidden, true, "{status} 状态不得显示更新提醒弹窗");
                    h.assert.ok(h.doc.getElementById("updateStatusText").textContent.includes("{message_keyword}"));
                    h.assert.strictEqual(h.doc.getElementById("updateBadge").hidden, false);
                    """,
                    initial_state={"version": "0.11.0", "update_capable": True},
                    desktop_notifications=True,
                    desktop_update_state=state,
                    desktop_check_result=state,
                )

    def test_polling_stale_reminder_visible_during_install_never_reopens_reminder_dialog(self):
        run_app_js_scenario(
            """
            const dialog = h.doc.getElementById("updateNotifyDialog");
            h.assert.strictEqual(dialog.hidden, false, "首次启动应弹出更新提醒");
            h.clickElement(h.doc.getElementById("updateNotifyLaterBtn"));
            h.assert.strictEqual(dialog.hidden, true, "点击稍后应关闭提醒");

            const api = h.sandbox.pywebview.api;
            const staleState = api.get_update_state();
            let phase = "downloading";
            let pollCount = 0;
            api.install_update = () => new Promise(() => {});
            api.get_update_state = () => {
              pollCount += 1;
              return { ...staleState, status: phase, available: true, reminder_visible: true };
            };
            async function waitForPoll(target) {
              const deadline = Date.now() + 3000;
              while (pollCount < target && Date.now() < deadline) {
                await new Promise((resolve) => setTimeout(resolve, 50));
              }
              h.assert.ok(pollCount >= target, `等待更新轮询超时（目标 ${target}）`);
              await h.flushMicrotasks();
            }

            h.clickElement(h.doc.getElementById("openToolsBtn"));
            h.clickElement(h.doc.getElementById("toolsTabBtnAbout"));
            h.clickElement(h.doc.getElementById("updateInstallBtn"));
            h.assert.strictEqual(dialog.hidden, true, "开始下载后提醒应立即隐藏");

            await waitForPoll(1);
            h.assert.strictEqual(dialog.hidden, true, "下载中轮询返回 reminder_visible=true 不得重新弹出提醒");
            h.assert.ok(h.doc.getElementById("updateStatusText").textContent.includes("下载"));

            phase = "installing";
            await waitForPoll(2);
            h.assert.strictEqual(dialog.hidden, true, "安装中轮询返回 reminder_visible=true 不得重新弹出提醒");
            h.assert.ok(h.doc.getElementById("updateStatusText").textContent.includes("安装"));
            """,
            initial_state={"version": "0.11.0", "update_capable": True},
            desktop_notifications=True,
            desktop_update_state=AVAILABLE_UPDATE,
            desktop_check_result=AVAILABLE_UPDATE,
        )

    def test_click_update_invokes_desktop_installer_and_shows_progress_state(self):
        run_app_js_scenario(
            """
            h.clickElement(h.doc.getElementById("openToolsBtn"));
            h.clickElement(h.doc.getElementById("toolsTabBtnAbout"));
            h.clickElement(h.doc.getElementById("updateInstallBtn"));
            await h.flushMicrotasks();
            const installCalls = h.desktopUpdateCalls.filter((call) => call[0] === "install_update");
            h.assert.strictEqual(installCalls.length, 1, "点击更新应调用桌面安装能力");
            h.assert.ok(h.doc.getElementById("updateStatusText").textContent.includes("重启"));
            h.assert.ok(!h.doc.getElementById("updateBadge").hidden);
            """,
            initial_state={"version": "0.11.0", "update_capable": True},
            desktop_notifications=True,
            desktop_update_state={**AVAILABLE_UPDATE, "reminder_visible": False},
            desktop_install_result={
                **AVAILABLE_UPDATE,
                "status": "restart_required",
                "restart_required": True,
                "reminder_visible": False,
            },
        )

    def test_running_task_disables_install_and_check_failure_is_visible(self):
        run_app_js_scenario(
            """
            h.clickElement(h.doc.getElementById("openToolsBtn"));
            h.clickElement(h.doc.getElementById("toolsTabBtnAbout"));
            h.assert.strictEqual(h.doc.getElementById("updateInstallBtn").disabled, true);
            h.assert.ok(h.doc.getElementById("updateStatusText").textContent.includes("运行"));
            """,
            initial_state={
                "version": "0.11.0",
                "update_capable": True,
                "running": True,
                "task": {
                    "task_id": "task_running_update_guard",
                    "status": "running",
                    "prompt": "运行中任务",
                    "created_at": "2026-12-22T00:00:00Z",
                },
                "update_state": {
                    **AVAILABLE_UPDATE,
                    "status": "task_running",
                    "reminder_visible": False,
                    "error": "请先等待任务结束",
                },
            },
            desktop_notifications=True,
            desktop_update_state={
                **AVAILABLE_UPDATE,
                "status": "task_running",
                "reminder_visible": False,
                "error": "请先等待任务结束",
            },
            desktop_check_result={
                **AVAILABLE_UPDATE,
                "status": "task_running",
                "reminder_visible": False,
                "error": "请先等待任务结束",
            },
        )

    def test_update_error_keeps_retry_available(self):
        run_app_js_scenario(
            """
            h.clickElement(h.doc.getElementById("openToolsBtn"));
            h.clickElement(h.doc.getElementById("toolsTabBtnAbout"));
            h.assert.ok(h.doc.getElementById("updateStatusText").textContent.includes("失败"));
            h.assert.strictEqual(h.doc.getElementById("updateInstallBtn").disabled, false);
            """,
            initial_state={"version": "0.11.0", "update_capable": True},
            desktop_notifications=True,
            desktop_update_state={
                **AVAILABLE_UPDATE,
                "status": "error",
                "reminder_visible": False,
                "error": "下载失败",
            },
        )


if __name__ == "__main__":
    unittest.main()

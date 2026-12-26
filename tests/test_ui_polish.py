from __future__ import annotations

import json
import re
import unittest

from tests.test_scroll_bottom import (
    INDEX_HTML,
    ROOT,
    STYLES_CSS,
    _find_by_id,
    _find_first_by_class,
    _node_classes,
    _parse_html_tree,
    _walk_elements,
    run_app_js_scenario,
)


STYLES = STYLES_CSS.read_text(encoding="utf-8")


class UiPolishStaticTests(unittest.TestCase):
    def test_permission_trigger_chip_text_has_descender_space_and_no_clipping(self):
        rules = css_rules()

        def merged_rule(*selectors):
            merged = {}
            for target in selectors:
                for selector, declarations in rules.items():
                    if any(part.strip() == target for part in selector.split(",")):
                        merged.update(declarations)
            return merged

        trigger_rule = merged_rule(".composer-chip", ".permission-picker-trigger")
        label_rule = merged_rule(".chip-text", ".permission-picker-trigger .chip-text")
        raw_line_height = label_rule.get("line-height") or trigger_rule.get("line-height")
        self.assertIsNotNone(raw_line_height, "权限触发器或其文字必须声明行高")
        line_height = float(raw_line_height)
        self.assertGreaterEqual(line_height, 1.2, "权限文字行高至少 1.2，给 y 下伸笔画留出空间")
        self.assertEqual(label_rule.get("overflow"), "visible", "权限标签不得再用 overflow:hidden 裁切下伸笔画")
        self.assertEqual(label_rule.get("white-space"), "nowrap")

    def test_permission_trigger_labels_colors_icons_and_spacing_preserved(self):
        rules = css_rules()
        tree = _parse_html_tree(INDEX_HTML.read_text(encoding="utf-8"))
        trigger = _find_by_id(tree, "permissionPickerTrigger")
        self.assertIsNotNone(trigger)
        label = _find_by_id(trigger, "permissionModeLabel")
        self.assertEqual(label["children"], [{"text": "Auto"}])
        self.assertIn("chip-text", _node_classes(label))
        self.assertEqual(svg_use_hrefs(trigger), ["#shieldCheck", "#chevronDown"])

        trigger_rule = rules[".permission-picker-trigger"]
        self.assertEqual(trigger_rule["gap"], "5px")
        self.assertEqual(trigger_rule["color"].lower(), "#3c5a87")
        self.assertEqual(trigger_rule["font-size"], "12.8px")
        icon_rule = rules[".permission-picker-trigger .chip-icon"]
        self.assertEqual((icon_rule["width"], icon_rule["height"]), ("15px", "15px"))
        self.assertEqual(icon_rule["color"].lower(), "#4a78d4")
        caret_rule = rules[".permission-picker-trigger .chip-caret"]
        self.assertEqual((caret_rule["width"], caret_rule["height"]), ("11px", "11px"))
        self.assertEqual(caret_rule["color"].lower(), "#92a5c2")
        self.assertEqual(caret_rule["margin-left"], "1px")

        bypass_selector = ".permission-picker.is-bypass .permission-picker-trigger,\n.permission-picker-trigger.is-bypass"
        bypass_rule = rules.get(" ".join(bypass_selector.split()), {})
        self.assertEqual(bypass_rule.get("color", "").lower(), "#a95745")
        bypass_icon = rules.get(".permission-picker.is-bypass .permission-picker-trigger .chip-icon, .permission-picker-trigger.is-bypass .chip-icon", {})
        self.assertEqual(bypass_icon.get("color", "").lower(), "#a95745")

    def test_workspace_header_drops_legacy_blue_pill_surface(self):
        rules = css_rules()
        for sel in (".ws-group-head", ".ws-group-head:hover", ".ws-group-head.current"):
            bg = rules.get(sel, {}).get("background", "")
            for legacy in ("#eef0fb", "#e4e8fa", "#e5e9fb"):
                self.assertNotIn(legacy, bg.lower(), f"{sel} 不得再用蓝紫胶囊底")
        current_shadow = rules.get(".ws-group-head.current", {}).get("box-shadow", "")
        self.assertNotIn("#c7d2f7", current_shadow.lower())
        self.assertNotIn("background", rules[".session-item"], "基础会话行选择器保持无底衬，由 hover/active 状态给底")

    def test_settings_label_replaces_legacy_tools_entry_everywhere(self):
        html = INDEX_HTML.read_text(encoding="utf-8")
        tree = _parse_html_tree(html)
        entry = _find_by_id(tree, "openToolsBtn")
        modal = _find_by_id(tree, "toolsModal")
        self.assertIsNotNone(entry)
        self.assertIsNotNone(modal)
        self.assertIn("设置", json_text(entry))
        self.assertEqual(entry["attrs"].get("aria-controls"), "toolsModal")
        self.assertEqual(modal["attrs"].get("aria-label"), "设置")
        self.assertEqual(_find_by_id(modal, "toolsModalTabs")["attrs"].get("aria-label"), "设置分类")
        modal_title = _find_first_by_class(modal, "tools-modal-title")
        self.assertEqual(modal_title["children"], [{"text": "设置"}])
        close_button = _find_by_id(modal, "toolsModalClose")
        self.assertEqual(close_button["attrs"].get("aria-label"), "关闭设置")
        self.assertIn("关闭设置", json_text(modal))
        self.assertNotIn("内置工具与环境", html)

    def test_highlighted_action_icons_have_refined_geometry(self):
        tree = _parse_html_tree(INDEX_HTML.read_text(encoding="utf-8"))
        expected_paths = {
            "edit": "M13.75 6.75 17.25 10.25M4 20l4.25-1 10.5-10.5a2.12 2.12 0 0 0-3-3L5.25 16 4 20Z",
            "trash": "M4 7h16M9 7V4.5h6V7M6.5 7l.8 12.1h9.4L17.5 7M10 10.5v5.5M14 10.5v5.5",
            "chat": "M5 5h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H9l-5 3v-3H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2Z",
        }
        for symbol_id, expected in expected_paths.items():
            symbol = _find_by_id(tree, symbol_id)
            self.assertIsNotNone(symbol)
            paths = [node for node in _walk_elements(symbol) if node["tag"] == "path"]
            path_data = [node["attrs"].get("d", "") for node in paths]
            self.assertEqual(path_data, [expected])
            for node in paths:
                self.assertEqual(node["attrs"].get("stroke-width"), "1.8")
                self.assertEqual(node["attrs"].get("stroke-linejoin"), "round")

        crumb_icon = _find_by_id(tree, "crumbWrap")
        self.assertEqual(svg_use_hrefs(crumb_icon), ["#edit"])

        entry_icon = _find_by_id(tree, "newTask")
        self.assertIsNotNone(entry_icon)
        self.assertEqual(svg_use_hrefs(entry_icon), ["#circlePlus"])
        for symbol_id in ("panelLeft", "circlePlus", "lucideFolder", "shieldCheck", "settingsGear"):
            sym = _find_by_id(tree, symbol_id)
            self.assertIsNotNone(sym, f"缺少精细线性图标符号 #{symbol_id}")
            self.assertEqual(sym["attrs"].get("stroke-width"), "1.5")
            self.assertEqual(sym["attrs"].get("stroke-linejoin"), "round")
        crumb_edit = _find_by_id(tree, "editCrumbTitle")
        self.assertEqual(svg_use_hrefs(crumb_edit), ["#edit"])

        spark = _find_by_id(tree, "spark")
        spark_path = next(node for node in _walk_elements(spark) if node["tag"] == "path")
        self.assertEqual(
            spark_path["attrs"].get("d"),
            "M12 2C12.8 7.5 16.5 11.2 22 12C16.5 12.8 12.8 16.5 12 22C11.2 16.5 7.5 12.8 2 12C7.5 11.2 11.2 7.5 12 2Z",
        )
        self.assertEqual(spark_path["attrs"].get("fill"), "url(#gemSparkGrad)")
        self.assertNotIn("stroke", spark_path["attrs"])

    def test_action_icons_and_touch_targets_are_large_enough(self):
        rules = css_rules()
        self.assertEqual(rules[".session-running-spin"]["width"], "12px")
        self.assertEqual(rules[".session-running-spin"]["height"], "12px")
        self.assertEqual(rules[".session-action"]["width"], "30px")
        self.assertEqual(rules[".session-action"]["height"], "30px")
        self.assertEqual(rules[".session-action svg"]["width"], "17px")
        self.assertEqual(rules[".session-action svg"]["height"], "17px")
        self.assertEqual(rules[".ws-group-icon"]["width"], "16px")
        self.assertEqual(rules[".ws-group-icon svg"]["width"], "15px")
        self.assertEqual(rules[".crumb-edit"]["width"], "30px")
        self.assertEqual(rules[".crumb-edit"]["height"], "30px")
        self.assertEqual(rules[".crumb-edit svg"]["width"], "17px")
        self.assertEqual(rules[".crumb-edit svg"]["height"], "17px")
        self.assertEqual(rules[".new-task svg"]["width"], "16px")
        self.assertEqual(rules[".new-task svg"]["height"], "16px")

    def test_agent_brand_is_centered_and_larger_than_tool_label(self):
        rules = css_rules()
        brand = rules[".brand"]
        self.assertIn("height", brand)
        self.assertIn("26px", brand.values())
        self.assertEqual(brand.get("align-items"), "center")
        self.assertIn("14px", brand.values())
        logo = rules[".logo"]
        self.assertIn("24px", logo.values())
        self.assertEqual(logo.get("line-height"), "1")
        self.assertIn("16px", rules[".logo svg"].values())
        agent_font = parse_px(rules[".meta"]["font-size"])
        tool_font = parse_px(rules[".tool-name"]["font-size"])
        self.assertGreater(agent_font, tool_font)
        self.assertEqual(rules[".meta"].get("align-items"), "center")
        self.assertEqual(rules[".avatar"].get("place-items"), "center")

    def test_agent_brand_alignment_uses_visible_text_bounds(self):
        app_js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("function syncAgentBrandAlignment()", app_js)
        self.assertIn("range.selectNodeContents(name)", app_js)
        self.assertIn("range.getBoundingClientRect()", app_js)
        self.assertIn('canvas.getContext("2d")', app_js)
        self.assertIn("metrics.actualBoundingBoxAscent", app_js)
        self.assertIn("metrics.actualBoundingBoxDescent", app_js)
        self.assertIn("vertical-align:baseline", app_js)
        self.assertIn("probe.getBoundingClientRect().top", app_js)
        self.assertIn("baseline - (ascent - descent) / 2", app_js)
        self.assertIn("avatar.style.transform = `translateY", app_js)
        self.assertIn("document.fonts.ready.then(syncAgentBrandAlignment)", app_js)

    def test_task_return_button_is_anchored_below_scrollable_task_view(self):
        tree = _parse_html_tree(INDEX_HTML.read_text(encoding="utf-8"))
        tasks = _find_by_id(tree, "tasksView")
        self.assertIsNotNone(tasks)
        button = _find_by_id(tree, "backToChatBtn")
        self.assertIsNotNone(button)
        self.assertIsNone(_find_by_id(tasks, "backToChatBtn"), "返回按钮必须位于任务滚动区之外")
        self.assertEqual(button["tag"], "button")
        self.assertIn("task-return-btn", _node_classes(button))
        self.assertEqual(svg_use_hrefs(button), ["#arrowLeft"])
        self.assertEqual(button["attrs"].get("aria-label"), "返回会话")
        self.assertEqual(button["attrs"].get("title"), "返回会话")
        self.assertEqual(button["attrs"].get("type"), "button")
        self.assertIn("tabindex", button["attrs"])
        self.assertEqual(_find_by_id(tree, "arrowLeft")["tag"], "symbol")
        wrapper = _find_by_id(tree, "taskReturnWrap")
        self.assertEqual(wrapper["attrs"].get("id"), "taskReturnWrap")
        rules = css_rules()
        self.assertEqual(rules[".task-return-wrap"]["position"], "absolute")
        self.assertEqual(rules[".tasks-view"]["padding"], "6px 28px 76px")
        self.assertEqual(rules[".task-return-btn"]["position"], "absolute")
        self.assertEqual(rules[".task-return-btn"]["border-radius"], "50%")
        self.assertIn("36px", rules[".task-return-btn"].values())
        self.assertIn("pointer-events", rules[".task-return-wrap"])

    def test_minimal_sidebar_and_ring_only_layout(self):
        html = INDEX_HTML.read_text(encoding="utf-8")
        tree = _parse_html_tree(html)
        self.assertIsNone(_find_first_by_class(tree, "nav-label"), "侧栏不得再显示历史分类说明文字")
        self.assertNotIn("按工作目录分类 · 历史会话", html)

        entry = _find_by_id(tree, "openToolsBtn")
        self.assertIsNotNone(entry)
        self.assertIsNone(_find_first_by_class(entry, "sidebar-foot-chev"), "设置入口右侧不得再显示 > 箭头")
        self.assertIsNotNone(_find_by_id(entry, "updateBadge"), "设置入口必须保留更新徽章槽位")

        ring_trigger = _find_by_id(tree, "ctxRingTrigger")
        self.assertIsNotNone(ring_trigger)
        self.assertIsNone(_find_by_id(ring_trigger, "ctxRingPctLabel"), "输入栏圆环旁不得再渲染百分比文字节点")
        self.assertIsNone(_find_first_by_class(ring_trigger, "ring-pct-label"))

        rules = css_rules()
        self.assertEqual(rules[".ring-svg-wrap"]["width"], "20px")
        self.assertEqual(rules[".ring-svg-wrap"]["height"], "20px")
        self.assertEqual(rules[".ring-svg"]["width"], "20px")
        self.assertEqual(rules[".ring-svg"]["height"], "20px")
        self.assertNotIn(".ring-trigger.show-pct", STYLES)
        self.assertNotIn(".ring-pct-label", STYLES)
        self.assertEqual(rules[".brand"]["font-size"], "14px")


class UiPolishStateMachineTests(unittest.TestCase):
    def test_workspace_header_visual_state_preserves_current_running_and_collapsed_affordances(self):
        run_app_js_scenario(
            """
            const heads = Array.from(h.doc.querySelectorAll(".ws-group-head"));
            h.assert.strictEqual(heads.length, 2);
            h.assert.deepStrictEqual(
              heads.map((head) => head.classList.contains("current") ? "1" : "0").join(""),
              "10",
            );
            h.assert.strictEqual(heads[0].querySelector(".ws-group-caret use").getAttribute("href"), "#chevronDown");
            h.assert.strictEqual(heads[0].querySelector(".ws-group-icon use").getAttribute("href"), "#lucideFolder");
            h.assert.strictEqual(heads[0].querySelector(".ws-group-name").textContent, "alpha");
            h.assert.strictEqual(heads[0].querySelector(".ws-group-count").textContent, "2");
            h.assert.ok(heads[0].querySelector(".ws-group-running-dot"));

            const firstGroup = heads[0].closest(".ws-group");
            h.clickElement(heads[0]);
            h.assert.ok(firstGroup.classList.contains("collapsed"));
            h.assert.ok(firstGroup.classList.contains("has-running"));
            h.assert.ok(firstGroup.querySelector(".ws-group-head").classList.contains("current"));
            h.assert.ok(firstGroup.querySelector(".ws-group-running-dot"));
            h.clickElement(heads[0]);
            h.assert.ok(!firstGroup.classList.contains("collapsed"));
            h.assert.strictEqual(firstGroup.querySelectorAll(".session-item").length, 2);
            """,
            initial_state={
                "workspace": "/tmp/alpha",
                "default_workspace": "/tmp/alpha",
                "workspace_groups": [
                    {
                        "workspace_key": "/tmp/alpha",
                        "workspace": "/tmp/alpha",
                        "label": "alpha",
                        "sessions": [
                            {"id": "sess_alpha_running", "title": "运行中", "workspace": "/tmp/alpha", "running": True},
                            {"id": "sess_alpha_idle", "title": "已结束", "workspace": "/tmp/alpha"},
                        ],
                    },
                    {
                        "workspace_key": "/tmp/beta",
                        "workspace": "/tmp/beta",
                        "label": "beta",
                        "sessions": [
                            {"id": "sess_beta_idle", "title": "另一目录", "workspace": "/tmp/beta"},
                        ],
                    },
                ],
                "running_sessions": [
                    {"session_id": "sess_alpha_running", "task_id": "task_alpha", "status": "running", "title": "运行中"},
                ],
            },
        )

    def test_return_button_only_appears_in_tasks_and_restores_chat(self):
        run_app_js_scenario(
            """
            const button = h.doc.getElementById("backToChatBtn");
            const wrap = h.doc.getElementById("taskReturnWrap");
            const focusedBefore = h.doc.activeElement;
            h.assert.ok(button, "必须存在任务返回按钮");
            h.assert.ok(wrap, "必须存在任务返回按钮定位容器");
            h.assert.strictEqual(button.getAttribute("aria-hidden"), "true");
            h.assert.strictEqual(button.tabIndex, -1);
            h.assert.ok(!wrap.classList.contains("visible"));
            h.doc.getElementById("viewTabTasks").click();
            h.assert.strictEqual(h.doc.getElementById("conversationView").hidden, true);
            h.assert.strictEqual(h.doc.getElementById("tasksView").hidden, false);
            h.assert.strictEqual(button.getAttribute("aria-hidden"), "false");
            h.assert.strictEqual(button.tabIndex, 0);
            h.assert.ok(wrap.classList.contains("visible"));
            h.assert.ok(h.doc.activeElement === focusedBefore, "切入任务视图不得抢走输入焦点");
            h.doc.getElementById("viewTabChat").click();
            h.assert.strictEqual(button.getAttribute("aria-hidden"), "true");
            h.assert.strictEqual(button.tabIndex, -1);
            h.assert.ok(h.doc.activeElement === focusedBefore, "返回会话不得抢走输入焦点");
            h.assert.ok(!wrap.classList.contains("visible"));
            h.doc.getElementById("viewTabTasks").click();
            h.clickElement(button);
            h.assert.strictEqual(h.doc.getElementById("tasksView").hidden, true);
            h.assert.strictEqual(h.doc.getElementById("conversationView").hidden, false);
            h.assert.strictEqual(button.getAttribute("aria-hidden"), "true");
            h.assert.strictEqual(button.tabIndex, -1);
            """,
            initial_state={
                "session": {
                    "id": "sess_ui_return",
                    "title": "返回按钮回归",
                    "has_content": True,
                    "workspace": "/tmp/astra-ui",
                    "transcript": [
                        {"kind": "user", "content": "保留草稿", "timestamp": "2026-01-01T00:00:00Z"},
                        {"kind": "assistant", "content": "保留会话", "timestamp": "2026-01-01T00:00:01Z"},
                    ],
                },
            },
        )

    def test_return_button_click_does_not_discard_transcript_or_focus(self):
        run_app_js_scenario(
            """
            const focusedBefore = h.doc.activeElement;
            h.doc.getElementById("viewTabTasks").click();
            const button = h.doc.getElementById("backToChatBtn");
            h.clickElement(button);
            h.assert.strictEqual(h.doc.getElementById("conversationView").hidden, false);
            h.assert.ok(h.messagesEl.textContent.includes("保留会话"));
            h.assert.ok(h.messagesEl.textContent.includes("保留草稿"));
            h.assert.ok(h.doc.activeElement === focusedBefore);
            """,
            initial_state={
                "session": {
                    "id": "sess_ui_return_state",
                    "title": "返回后状态保留",
                    "has_content": True,
                    "workspace": "/tmp/astra-ui",
                    "transcript": [
                        {"kind": "user", "content": "保留草稿", "timestamp": "2026-01-01T00:00:00Z"},
                        {"kind": "assistant", "content": "保留会话", "timestamp": "2026-01-01T00:00:01Z"},
                    ],
                },
            },
        )

    def test_hero_intro_is_minimal_greeting_only(self):
        run_app_js_scenario(
            """
            const intro = h.messagesEl.querySelector(".intro");
            h.assert.ok(intro, "空会话必须展示 .intro");
            h.assert.strictEqual(intro.querySelector("h1")?.textContent.trim(), "Hi,今天想完成什么？");
            h.assert.strictEqual(intro.querySelector(".eyebrow"), null);
            h.assert.strictEqual(intro.querySelector("p"), null);
            h.assert.strictEqual(intro.querySelector(".suggestions"), null);
            """,
            initial_state={
                "session": {
                    "id": "sess_minimal_hero",
                    "title": "新任务",
                    "has_content": False,
                    "workspace": "/tmp/astra-ui",
                    "transcript": [],
                },
            },
        )

    def test_context_ring_never_expands_percentage_label(self):
        run_app_js_scenario(
            """
            const trigger = h.doc.getElementById("ctxRingTrigger");
            h.assert.ok(trigger);
            h.assert.strictEqual(h.doc.getElementById("ctxRingPctLabel"), null);
            h.assert.ok(!trigger.classList.contains("show-pct"), "高水位不得添加 show-pct 滑出文字");
            h.assert.ok(trigger.classList.contains("level-warn"), "60%-84.9% 仍需保留琥珀预警样式");
            h.assert.ok(h.doc.getElementById("ctxPctValue").textContent.includes("75"));
            """,
            initial_state={
                "session": {
                    "id": "sess_ring_only",
                    "title": "纯圆环回归",
                    "has_content": True,
                    "workspace": "/tmp/astra-ui",
                    "transcript": [
                        {"kind": "user", "content": "测试高水位", "timestamp": "2026-01-01T00:00:00Z"},
                    ],
                },
                "context_usage": {
                    "used_tokens": 96000,
                    "context_window": 128000,
                    "breakdown": {
                        "system": 12000,
                        "history": 60000,
                        "tools": 24000,
                    },
                    "cache_hit_rate": 0.5,
                    "has_cache_metrics": True,
                },
            },
        )


class ModelPickerPopoverFitTests(unittest.TestCase):
    def test_popover_max_height_never_extends_above_topbar_in_hero_mode(self):
        run_app_js_scenario(
            """
            const doc = h.doc;
            const trigger = doc.getElementById("modelPickerTrigger");
            const menu = doc.getElementById("modelPickerMenu");
            const topbar = doc.querySelector(".topbar");
            h.assert.ok(trigger && menu && topbar, "模型选择器与顶栏必须存在");
            topbar.getBoundingClientRect = () => ({ top: 0, bottom: 58, height: 58, left: 0, right: 1280, width: 1280 });
            let triggerTop = 433;
            trigger.getBoundingClientRect = () => ({
              top: triggerTop, bottom: triggerTop + 30, height: 30, left: 570, right: 785, width: 215,
            });

            h.clickElement(trigger);
            h.assert.strictEqual(menu.hidden, false, "点击后模型菜单应打开");
            const parseMax = () => parseFloat(menu.style.maxHeight);
            h.assert.ok(Number.isFinite(parseMax()), "打开时必须写入内联 maxHeight");
            h.assert.ok(parseMax() <= 357, "hero 居中时 maxHeight 不得超过触发按钮上方可用高度");
            h.assert.ok(triggerTop - 10 - parseMax() >= 66, "菜单顶部不得侵入顶栏区域");

            triggerTop = 330;
            h.sandbox.dispatchEvent(new h.DomEvent("resize"));
            h.assert.ok(parseMax() <= 254, "窗口变矮后菜单必须随 resize 收缩而不超出顶部");
            h.assert.ok(triggerTop - 10 - parseMax() >= 66, "resize 后菜单顶部仍不得侵入顶栏");

            triggerTop = 760;
            h.sandbox.dispatchEvent(new h.DomEvent("resize"));
            h.assert.strictEqual(parseMax(), 500, "底部输入态空间充足时仍保持 500px 上限");
            """,
        )


class SidebarComposerAestheticTests(unittest.TestCase):
    def test_static_positions_palette_and_capsule_geometry(self):
        from datetime import datetime, timedelta, timezone

        html = INDEX_HTML.read_text(encoding="utf-8")
        tree = _parse_html_tree(html)
        composer_left = _find_first_by_class(tree, "composer-left")
        self.assertIsNotNone(composer_left)
        left_walk = list(_walk_elements(composer_left))
        left_ids = [el["attrs"].get("id") for el in left_walk if el["attrs"].get("id")]
        self.assertIn("attachImageBtn", left_ids)
        self.assertIn("permissionPicker", left_ids)
        self.assertNotIn("modelPicker", left_ids, "模型选择器移到右侧控制簇")
        self.assertLess(left_ids.index("attachImageBtn"), left_ids.index("permissionPicker"), "权限选择器紧跟 + 右侧")

        topbar = _find_first_by_class(tree, "topbar")
        self.assertIsNotNone(_find_by_id(topbar, "workspaceChip"), "工作目录切换器迁入顶栏面包屑")
        self.assertIsNone(_find_by_id(composer_left, "workspaceChip"))

        buttons_cls = _find_first_by_class(tree, "buttons")
        btn_ids = [el["attrs"].get("id") for el in _walk_elements(buttons_cls) if el["attrs"].get("id")]
        self.assertLess(btn_ids.index("ctxRingTrigger"), btn_ids.index("modelPickerTrigger"), "上下文圆环在模型选择器左侧")
        self.assertLess(btn_ids.index("modelPickerTrigger"), btn_ids.index("send"), "模型选择器在发送键左侧")

        rules = css_rules()
        self.assertIn("#e8edf4", rules[".sidebar"]["background"])
        self.assertIn("#ced9e8", rules[".sidebar"]["border-right"])
        self.assertEqual(rules[".topbar"]["height"], "44px")
        self.assertIn("840px", rules[".composer"]["width"])
        self.assertEqual(rules[".composer"]["min-height"], "128px")
        self.assertEqual(rules[".composer"]["padding"], "18px 20px 14px")
        self.assertEqual(rules[".composer-chip"]["background"], "transparent")
        self.assertNotIn("#ffffff", rules[".mp-trigger-effort"].get("background", "#ffffff"))
        self.assertEqual(rules[".mp-trigger-effort"]["color"].lower(), "#2b6de8")
        hero_crumb = rules.get(".main.hero-mode .crumb strong", {})
        self.assertNotEqual(hero_crumb.get("opacity"), "0")

    def test_session_rows_iconless_relative_time_and_running_spin(self):
        from datetime import datetime, timedelta, timezone

        ts_7m = (datetime.now(timezone.utc) - timedelta(minutes=7, seconds=15)).strftime("%Y-%m-%dT%H:%M:%SZ")
        run_app_js_scenario(
            """
            h.assert.strictEqual(h.doc.querySelectorAll(".session-item-icon").length, 0, "会话行禁止再渲染气泡图标");
            const idle = h.doc.querySelector('.session-item[data-session-id="s_idle"]');
            const busy = h.doc.querySelector('.session-item[data-session-id="s_busy"]');
            h.assert.ok(idle && busy);
            h.assert.strictEqual(idle.querySelector(".session-time").textContent, "7m", "7 分钟前显示 7m");
            h.assert.ok(busy.querySelector(".session-meta .session-running-spin"), "运行中行在右侧元信息列渲染转环");
            h.assert.strictEqual(idle.querySelectorAll(".session-action").length, 2, "重命名/删除按钮保留");
            """,
            initial_state={
                "workspace": "/tmp/alpha",
                "default_workspace": "/tmp/alpha",
                "workspace_groups": [
                    {
                        "workspace_key": "/tmp/alpha",
                        "workspace": "/tmp/alpha",
                        "label": "alpha",
                        "sessions": [
                            {"id": "s_idle", "title": "空闲会话", "workspace": "/tmp/alpha", "updated_at": ts_7m},
                            {"id": "s_busy", "title": "运行会话", "workspace": "/tmp/alpha", "running": True},
                        ],
                    }
                ],
                "running_sessions": [
                    {"session_id": "s_busy", "task_id": "t_busy", "status": "running", "title": "运行会话"}
                ],
            },
        )

    def test_model_trigger_continuous_text_parts(self):
        run_app_js_scenario(
            """
            await h.flushMicrotasks(12);
            h.clickElement(h.doc.getElementById("refreshModels"));
            await h.flushMicrotasks(16);
            h.assert.strictEqual(h.doc.getElementById("pickerModelName").textContent, "DeepSeek V4.1 Flash");
            const src = h.doc.getElementById("pickerModelSource");
            h.assert.ok(src && !src.hidden);
            h.assert.strictEqual(src.textContent, "· OpenCode Go");
            const eff = h.doc.getElementById("pickerEffortLabel");
            h.assert.ok(eff && !eff.hidden);
            h.assert.strictEqual(eff.textContent, "· High");
            """,
            mock_routes={
                "GET /api/models": {
                    "model": "opencode-go/deepseek-v4.1-flash",
                    "model_display": "DeepSeek V4.1 Flash · OpenCode Go",
                    "reasoning_effort": "high",
                    "selection": {"main_source": "magpie", "main_model": "opencode-go/deepseek-v4.1-flash"},
                    "models": [
                        {
                            "id": "opencode-go/deepseek-v4.1-flash",
                            "label": "DeepSeek V4.1 Flash · OpenCode Go",
                            "source": "magpie",
                            "active_effort": "high",
                            "reasoning_levels": ["low", "high"],
                        }
                    ],
                }
            },
        )


class ModelPickerClaudeDesignTests(unittest.TestCase):
    def test_static_menu_uses_claude_rows_and_submenus_without_context_subtitles(self):
        tree = _parse_html_tree(INDEX_HTML.read_text(encoding="utf-8"))
        menu = _find_by_id(tree, "modelPickerMenu")
        self.assertIsNotNone(menu)
        assert menu is not None
        for node_id in (
            "modelPickerList",
            "modelEffortRow",
            "modelEffortValue",
            "modelEffortSubmenu",
            "modelEffortList",
            "compactionModelRow",
            "compactionModelValue",
            "compactionModelSubmenu",
            "compactionModelList",
            "titleModelRow",
            "titleModelValue",
            "titleModelSubmenu",
            "titleModelList",
        ):
            self.assertIsNotNone(_find_by_id(menu, node_id), f"模型菜单缺少 {node_id}")
        menu_text = json.dumps(menu, ensure_ascii=False)
        self.assertIn("Effort", menu_text)
        self.assertIn("压缩模型", menu_text)
        self.assertIn("标题模型", menu_text)
        self.assertNotIn("context window", menu_text.lower())
        self.assertNotIn("思考强度（Effort）", menu_text)
        self.assertIsNone(_find_by_id(menu, "modelEffortSeg"))
        self.assertIn("calc(100% + 10px)", STYLES)
        self.assertIn(".mp-submenu {", STYLES)
        self.assertIn(".mp-item-check svg { width: 100%; height: 100%;", STYLES)
        self.assertNotIn(".mp-effort-seg", STYLES)
        self.assertNotIn(".mp-group-label", STYLES)

    def test_runtime_effort_and_auxiliary_submenus_switch_and_save(self):
        models = [
            {
                "id": "kimi-k3.2-flash",
                "source": "magpie",
                "display_name": "Kimi K3.2 Flash · Kimi Code (China)",
                "label": "Kimi K3.2 Flash · Kimi Code (China)",
                "active_effort": "high",
                "reasoning_levels": ["low", "high", "max"],
            },
            {
                "id": "deepseek-chat",
                "source": "env",
                "display_name": "DeepSeek Chat · 直连配置",
                "label": "DeepSeek Chat · 直连配置",
                "active_effort": "",
                "reasoning_levels": [],
            },
        ]
        models_json = json.dumps(models, ensure_ascii=False)
        run_app_js_scenario(
            """
            await h.flushMicrotasks(12);
            const MODELS = __MODELS__;
            let lastEffort = "high";
            let lastCompaction = "follow";
            const pickerState = () => ({
              model: "magpie/kimi-k3.2-flash",
              model_display: "Kimi K3.2 Flash · Kimi Code (China)",
              reasoning_effort: lastEffort,
              selection: {
                main_source: "magpie",
                main_model: "kimi-k3.2-flash",
                reasoning_effort: lastEffort,
                compaction_mode: lastCompaction,
                compaction_source: lastCompaction === "custom" ? "magpie" : null,
                compaction_model: lastCompaction === "custom" ? "kimi-k3.2-flash" : null,
                title_mode: "follow",
              },
              models: MODELS.map((m) => (m.id === "kimi-k3.2-flash" ? { ...m, active_effort: lastEffort } : m)),
              compaction_follows_main: lastCompaction !== "custom",
              compaction_model_display: lastCompaction === "custom" ? "Kimi K3.2 Flash · Kimi Code (China)" : "跟随主模型",
              title_follows_main: true,
              title_model_display: "跟随主模型",
              magpie: { enabled: true, connected: true, model_count: 2 },
            });
            h.setRoute("GET /api/models", pickerState());
            const patches = [];
            h.setRoute("PATCH /api/models/selection", (_url, options) => {
              const body = JSON.parse((options && options.body) || "{}");
              patches.push(body);
              if (body.reasoning_effort) lastEffort = body.reasoning_effort;
              if (body.compaction_mode) lastCompaction = body.compaction_mode;
              return pickerState();
            });
            h.clickElement(h.doc.getElementById("refreshModels"));
            await h.flushMicrotasks(16);
            const doc = h.doc;
            h.assert.strictEqual(doc.getElementById("pickerEffortLabel").textContent, "· High");

            h.clickElement(doc.getElementById("modelPickerTrigger"));
            h.assert.strictEqual(doc.getElementById("modelPickerMenu").hidden, false);
            const rows = Array.from(doc.querySelectorAll("#modelPickerList .mp-item"));
            h.assert.strictEqual(rows.length, 2, "主模型列表应平铺全部模型");
            h.assert.ok(rows.every((row) => !row.querySelector(".mp-item-effort")), "模型行不显示副标题或行内 effort");
            h.assert.ok(rows[0].classList.contains("active") && rows[0].querySelector(".mp-item-check"), "选中模型只用勾选标识");
            h.assert.strictEqual(doc.getElementById("modelEffortValue").textContent, "High");
            h.assert.strictEqual(doc.getElementById("compactionModelValue").textContent, "跟随主模型");
            h.assert.strictEqual(doc.getElementById("titleModelValue").textContent, "跟随主模型");

            h.clickElement(doc.getElementById("modelEffortRow"));
            h.assert.strictEqual(doc.getElementById("modelEffortSubmenu").hidden, false, "点击 Effort 行展开子菜单");
            const opts = Array.from(doc.querySelectorAll("#modelEffortList .mp-subitem"));
            h.assert.deepStrictEqual(opts.map((o) => o.querySelector(".mp-item-name").textContent), ["Low", "High", "Max"]);
            h.assert.ok(opts[1].classList.contains("active"), "当前 effort 选中");
            h.assert.ok(opts[1].querySelector(".mp-recommend"), "High 带推荐标签");
            h.assert.ok(opts[0].querySelector(".mp-subitem-desc").textContent.length > 0, "档位带说明");

            h.clickElement(opts[0]);
            await h.flushMicrotasks(16);
            h.assert.strictEqual(patches.length, 1);
            h.assert.strictEqual(patches[0].reasoning_effort, "low");
            h.assert.strictEqual(doc.getElementById("modelPickerMenu").hidden, true, "选择后关闭弹层");

            h.clickElement(doc.getElementById("modelPickerTrigger"));
            h.assert.strictEqual(doc.getElementById("modelPickerMenu").hidden, false);
            h.assert.strictEqual(doc.getElementById("modelEffortValue").textContent, "Low");
            h.clickElement(doc.getElementById("compactionModelRow"));
            h.assert.strictEqual(doc.getElementById("compactionModelSubmenu").hidden, false);
            h.assert.strictEqual(doc.getElementById("modelEffortSubmenu").hidden, true, "切换子菜单时关闭其他子菜单");
            const copts = Array.from(doc.querySelectorAll("#compactionModelList .mp-item"));
            h.assert.ok(copts.some((o) => o.textContent.includes("跟随主模型")));
            h.assert.ok(copts[0].classList.contains("active"), "跟随主模型为当前选中");
            h.clickElement(copts[1]);
            await h.flushMicrotasks(16);
            h.assert.strictEqual(patches.length, 2);
            h.assert.strictEqual(patches[1].compaction_mode, "custom");
            h.assert.strictEqual(patches[1].compaction_source, "magpie");
            h.assert.strictEqual(patches[1].compaction_model, "kimi-k3.2-flash");
            """.replace("__MODELS__", models_json),
        )


class WebToolsSettingsPanelTests(unittest.TestCase):
    def test_web_tools_panel_markup_hooks_and_password_input(self):
        html = INDEX_HTML.read_text(encoding="utf-8")
        tree = _parse_html_tree(html)
        modal = _find_by_id(tree, "toolsModal")
        self.assertIsNotNone(modal)

        tab = _find_by_id(tree, "toolsTabBtnWeb")
        self.assertIsNotNone(tab, "设置弹窗必须包含联网工具导航")
        self.assertEqual(tab["attrs"].get("data-tools-tab"), "web")
        self.assertEqual(tab["attrs"].get("role"), "tab")
        self.assertEqual(tab["attrs"].get("type"), "button")
        self.assertIn("联网工具", json_text(tab))

        panel = _find_by_id(tree, "toolsTabWeb")
        self.assertIsNotNone(panel, "设置弹窗必须包含联网工具面板")
        self.assertEqual(panel["attrs"].get("data-tools-panel"), "web")
        self.assertIn("hidden", panel["attrs"])
        self.assertIn("tools-tab-panel", _node_classes(panel))

        form = _find_by_id(panel, "webToolsConfigForm")
        self.assertIsNotNone(form)
        self.assertEqual(form["tag"], "form")

        key_input = _find_by_id(panel, "webToolsApiKeyInput")
        self.assertIsNotNone(key_input)
        self.assertEqual(key_input["tag"], "input")
        self.assertEqual(key_input["attrs"].get("type"), "password")
        self.assertEqual(key_input["attrs"].get("autocomplete"), "off")
        self.assertNotIn("value", key_input["attrs"], "输入框不得预填或回填 Key")

        toggle = _find_by_id(panel, "webToolsToggleKeyBtn")
        self.assertIsNotNone(toggle)
        self.assertEqual(toggle["tag"], "button")
        self.assertEqual(toggle["attrs"].get("type"), "button")
        self.assertIn("显示", json_text(toggle))

        save = _find_by_id(panel, "webToolsSaveBtn")
        self.assertIsNotNone(save)
        self.assertEqual(save["attrs"].get("type"), "submit")
        self.assertIn("保存", json_text(save))

        clear = _find_by_id(panel, "webToolsClearBtn")
        self.assertIsNotNone(clear)
        self.assertEqual(clear["attrs"].get("type"), "button")
        self.assertIn("清除", json_text(clear))

        status = _find_by_id(panel, "webToolsStatus")
        self.assertIsNotNone(status)
        self.assertEqual(status["attrs"].get("role"), "status")

        error = _find_by_id(panel, "webToolsConfigError")
        self.assertIsNotNone(error)
        self.assertIn("hidden", error["attrs"])

        panel_text = json_text(panel)
        for token in ("web_search", "fetch_url", "DeepSeek API Key", "按成功请求次数计费"):
            self.assertIn(token, panel_text)
        self.assertNotRegex(html, r"sk-[A-Za-z0-9]{16,}", "页面源码不得硬编码 API Key")
        app_js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertNotRegex(app_js, r"sk-[A-Za-z0-9]{16,}", "前端脚本不得硬编码 API Key")
        self.assertNotIn("fonts.googleapis.com", html)
        self.assertNotIn("https://cdn", html)
        self.assertIn("/api/web-tools/config", app_js)
        self.assertIn('web_search: "网页搜索"', app_js)
        self.assertIn('fetch_url: "网页抓取"', app_js)

    def test_web_tools_panel_styles_defined(self):
        rules = css_rules()
        for selector in (
            ".web-tools-panel",
            ".web-tools-desc",
            ".web-tools-key-row",
            ".web-tools-key-row input",
            ".web-tools-actions",
            ".web-tools-status",
        ):
            self.assertIn(selector, rules, f"缺少样式 {selector}")
        self.assertEqual(rules[".web-tools-panel"].get("display"), "flex")
        self.assertEqual(rules[".web-tools-key-row"].get("display"), "flex")

    def test_web_tools_config_panel_flow_never_echoes_full_key(self):
        run_app_js_scenario(
            """
            const calls = { get: 0, put: [], del: 0 };
            let configState = { configured: false, key_preview: "", effective: false };
            h.setRoute("GET /api/web-tools/config", () => {
              calls.get += 1;
              return configState;
            });
            h.setRoute("PUT /api/web-tools/config", (_url, options) => {
              const body = JSON.parse((options && options.body) || "{}");
              calls.put.push(body);
              if (body.api_key === "sk-fail-00000000") {
                throw new Error("写入失败模拟");
              }
              configState = { configured: true, key_preview: "sk-****abcd", effective: true };
              return configState;
            });
            h.setRoute("DELETE /api/web-tools/config", () => {
              calls.del += 1;
              configState = { configured: false, key_preview: "", effective: false };
              return configState;
            });

            const modal = h.doc.getElementById("toolsModal");
            const tabBtn = h.doc.getElementById("toolsTabBtnWeb");
            const panel = h.doc.getElementById("toolsTabWeb");
            const form = h.doc.getElementById("webToolsConfigForm");
            const input = h.doc.getElementById("webToolsApiKeyInput");
            const toggle = h.doc.getElementById("webToolsToggleKeyBtn");
            const clearBtn = h.doc.getElementById("webToolsClearBtn");
            const statusEl = h.doc.getElementById("webToolsStatus");
            const errorEl = h.doc.getElementById("webToolsConfigError");
            h.assert.ok(modal && tabBtn && panel && form && input && toggle && clearBtn && statusEl && errorEl);

            h.assert.strictEqual(calls.get, 0, "页面加载阶段不得请求联网工具配置");
            h.assert.strictEqual(input.value, "", "页面加载时不得回填 Key");
            h.assert.strictEqual(input.type, "password");
            h.assert.strictEqual(modal.hidden, true);

            h.clickElement(h.doc.getElementById("openToolsBtn"));
            h.assert.strictEqual(modal.hidden, false);
            h.assert.strictEqual(calls.get, 0, "未切换到联网工具面板前无需读取配置");

            h.clickElement(tabBtn);
            await h.flushMicrotasks(16);
            h.assert.strictEqual(panel.hidden, false);
            h.assert.ok(tabBtn.classList.contains("active"));
            h.assert.strictEqual(tabBtn.getAttribute("aria-selected"), "true");
            h.assert.strictEqual(calls.get, 1);
            h.assert.ok(statusEl.textContent.includes("未配置"), statusEl.textContent);
            h.assert.ok(!statusEl.textContent.includes("已配置"));
            h.assert.strictEqual(input.value, "");

            h.clickElement(toggle);
            h.assert.strictEqual(input.type, "text");
            h.assert.strictEqual(toggle.getAttribute("aria-pressed"), "true");
            h.assert.ok(toggle.textContent.includes("隐藏"));
            h.clickElement(toggle);
            h.assert.strictEqual(input.type, "password");
            h.assert.strictEqual(toggle.getAttribute("aria-pressed"), "false");
            h.assert.ok(toggle.textContent.includes("显示"));

            const submitForm = () => form.dispatchEvent(new h.DomEvent("submit", { bubbles: true, cancelable: true }));
            input.value = "   ";
            submitForm();
            await h.flushMicrotasks(8);
            h.assert.strictEqual(calls.put.length, 0, "空输入不得发起保存请求");
            h.assert.strictEqual(errorEl.hidden, false);
            h.assert.ok(errorEl.textContent.includes("请输入"), errorEl.textContent);
            h.assert.ok(statusEl.textContent.includes("未配置"));

            input.value = "sk-fail-00000000";
            submitForm();
            await h.flushMicrotasks(16);
            h.assert.strictEqual(calls.put.length, 1);
            h.assert.strictEqual(calls.put[0].api_key, "sk-fail-00000000");
            h.assert.strictEqual(errorEl.hidden, false);
            h.assert.ok(errorEl.textContent.includes("写入失败模拟"), errorEl.textContent);
            h.assert.strictEqual(input.value, "sk-fail-00000000", "保存失败应保留输入便于重试");
            h.assert.ok(!statusEl.textContent.includes("已配置"));

            input.value = "  sk-live-secret-1234abcd  ";
            h.clickElement(toggle);
            h.assert.strictEqual(input.type, "text");
            submitForm();
            await h.flushMicrotasks(16);
            h.assert.strictEqual(calls.put.length, 2);
            h.assert.strictEqual(calls.put[1].api_key, "sk-live-secret-1234abcd", "保存前应去除首尾空白");
            h.assert.strictEqual(errorEl.hidden, true);
            h.assert.ok(errorEl.textContent === "");
            h.assert.ok(statusEl.textContent.includes("已配置"), statusEl.textContent);
            h.assert.ok(statusEl.textContent.includes("sk-****abcd"), statusEl.textContent);
            h.assert.strictEqual(input.value, "", "保存成功后应清空输入框");
            h.assert.strictEqual(input.type, "password", "保存成功后应恢复密码隐藏");
            h.assert.strictEqual(toggle.getAttribute("aria-pressed"), "false");
            h.assert.ok(!h.doc.body.textContent.includes("sk-live-secret-1234abcd"), "页面 DOM 不得出现完整 Key");

            h.clickElement(clearBtn);
            await h.flushMicrotasks(16);
            h.assert.strictEqual(calls.del, 1);
            h.assert.ok(statusEl.textContent.includes("未配置"), statusEl.textContent);
            h.assert.ok(!statusEl.textContent.includes("sk-****abcd"));
            h.assert.strictEqual(input.value, "");

            input.value = "sk-temp-typed-9999";
            h.clickElement(toggle);
            h.assert.strictEqual(input.type, "text");
            h.clickElement(h.doc.getElementById("toolsModalClose"));
            h.assert.strictEqual(modal.hidden, true);
            h.assert.strictEqual(input.value, "", "关闭设置弹窗后应清空未保存输入");
            h.assert.strictEqual(input.type, "password");
            h.assert.ok(!h.doc.body.textContent.includes("sk-temp-typed-9999"));
            """,
        )

    def test_web_tools_panel_renders_configured_mask_without_backfill(self):
        run_app_js_scenario(
            """
            h.setRoute("GET /api/web-tools/config", {
              configured: true,
              key_preview: "sk-****wxyz",
              effective: true,
            });
            const input = h.doc.getElementById("webToolsApiKeyInput");
            const statusEl = h.doc.getElementById("webToolsStatus");
            h.clickElement(h.doc.getElementById("openToolsBtn"));
            h.clickElement(h.doc.getElementById("toolsTabBtnWeb"));
            await h.flushMicrotasks(16);
            h.assert.ok(statusEl.textContent.includes("已配置"), statusEl.textContent);
            h.assert.ok(statusEl.textContent.includes("sk-****wxyz"), statusEl.textContent);
            h.assert.strictEqual(input.value, "", "已配置状态也不得回填 Key");
            h.assert.strictEqual(input.type, "password");
            h.assert.ok(!h.doc.getElementById("webToolsApiKeyInput").parentNode.textContent.includes("sk-****wxyz"), "输入行不重复展示 Key 掩码");
            """,
        )


class WebToolsTimelineRenderingTests(unittest.TestCase):
    def test_web_tool_timeline_summary_expand_and_safe_text_rendering(self):
        long_content = "长" * 5000
        transcript = [
            {
                "kind": "tool",
                "task_id": "task_web",
                "tool_call_id": "call_ws_1",
                "name": "web_search",
                "arguments": {
                    "query": 'site:example.com DeepSeek V4 "发布" 最新进展与模型能力详细评测汇总',
                    "count": 5,
                },
                "status": "success",
                "data": {
                    "query": "site:example.com",
                    "count": 5,
                    "results": [
                        {
                            "title": "Result <b>One</b>",
                            "url": "https://example.com/1?q=<script>alert(1)</script>",
                            "snippet": '片段 <img src=x onerror="window.__xss=1">',
                            "summary": "摘要内容 <i>斜体</i>",
                            "content": "正文 extends",
                            "site_name": "Example News",
                            "date": "2026-06-01T08:00:00+08:00",
                            "authority": 3,
                            "rerank_score": 2.4,
                        }
                    ],
                    "truncated": False,
                },
                "duration_ms": 412,
                "timestamp": "2026-01-01T00:00:01Z",
            },
            {
                "kind": "tool",
                "task_id": "task_web",
                "tool_call_id": "call_fu_1",
                "name": "fetch_url",
                "arguments": {"url": "https://example.com/article"},
                "status": "success",
                "data": {
                    "url": "https://example.com/article",
                    "title": "Example article",
                    "content": "# Example article\n\nArticle content. <script>window.__xss=2</script>",
                    "truncated": False,
                },
                "duration_ms": 730,
                "timestamp": "2026-01-01T00:00:02Z",
            },
            {
                "kind": "tool",
                "task_id": "task_web",
                "tool_call_id": "call_fu_no_title",
                "name": "fetch_url",
                "arguments": {"url": "https://example.com/plain"},
                "status": "success",
                "data": {
                    "url": "https://example.com/plain",
                    "title": "",
                    "content": "abc",
                    "truncated": False,
                },
                "duration_ms": 12,
                "timestamp": "2026-01-01T00:00:03Z",
            },
            {
                "kind": "tool",
                "task_id": "task_web",
                "tool_call_id": "call_fu_long",
                "name": "fetch_url",
                "arguments": {"url": "https://example.com/long"},
                "status": "success",
                "data": {
                    "url": "https://example.com/long",
                    "title": "超长文章",
                    "content": long_content,
                    "truncated": True,
                },
                "duration_ms": 55,
                "timestamp": "2026-01-01T00:00:04Z",
            },
            {
                "kind": "tool",
                "task_id": "task_web",
                "tool_call_id": "call_ws_err",
                "name": "web_search",
                "arguments": {"query": "未配置查询"},
                "status": "error",
                "data": {},
                "error": {
                    "code": "web_tools_not_configured",
                    "message": "尚未配置 DeepSeek API Key，请在 设置 → 联网工具 中填写 DeepSeek API Key。",
                },
                "duration_ms": 3,
                "timestamp": "2026-01-01T00:00:05Z",
            },
        ]
        run_app_js_scenario(
            """
            const cards = Array.from(h.messagesEl.querySelectorAll(".tool"));
            h.assert.strictEqual(cards.length, 5);
            const byCall = (id) => cards.find((card) => card.dataset.callId === id);
            const openCard = (card) => {
              h.clickElement(card.querySelector(".tool-head"));
              return card.querySelector(".tool-body");
            };

            const searchCard = byCall("call_ws_1");
            h.assert.ok(searchCard, "应渲染 web_search 工具卡片");
            h.assert.strictEqual(searchCard.querySelector(".tool-name").textContent, "web_search");
            h.assert.strictEqual(searchCard.querySelector(".tool-icon use").getAttribute("href"), "#globe");
            const searchPath = searchCard.querySelector(".tool-path").textContent;
            h.assert.ok(searchPath.includes("site:example.com"), searchPath);
            h.assert.ok(searchPath.includes("1 条结果"), searchPath);
            h.assert.ok(searchPath.includes("412ms"), searchPath);
            h.assert.ok(searchPath.length <= 140, "过长查询词在摘要行必须截断");

            const searchBody = openCard(searchCard);
            h.assert.strictEqual(searchBody.hidden, false);
            h.assert.ok(searchCard.classList.contains("open"));
            h.assert.ok(searchBody.textContent.includes("Result <b>One</b>"), "标题按纯文本展示");
            h.assert.ok(searchBody.textContent.includes("https://example.com/1?q=<script>alert(1)</script>"), "链接列表按纯文本展示");
            h.assert.ok(searchBody.textContent.includes("摘要内容 <i>斜体</i>"), "结构化摘要按纯文本展示");
            h.assert.ok(searchBody.textContent.includes("片段 <img src=x"), "片段按纯文本展示");
            h.assert.ok(searchBody.textContent.includes("正文 extends"));
            h.assert.strictEqual(searchBody.querySelectorAll("script, img, b, i").length, 0, "不得把网络原文当 HTML 注入页面");

            const fetchCard = byCall("call_fu_1");
            h.assert.ok(fetchCard, "应渲染 fetch_url 工具卡片");
            h.assert.strictEqual(fetchCard.querySelector(".tool-name").textContent, "fetch_url");
            const fetchPath = fetchCard.querySelector(".tool-path").textContent;
            h.assert.ok(fetchPath.includes("https://example.com/article"), fetchPath);
            h.assert.ok(fetchPath.includes("Example article"), fetchPath);
            const fetchBody = openCard(fetchCard);
            h.assert.ok(fetchBody.textContent.includes("# Example article"));
            h.assert.ok(fetchBody.textContent.includes("<script>window.__xss=2</script>"), "正文中的脚本标签只作为文本显示");
            h.assert.strictEqual(fetchBody.querySelectorAll("script, img").length, 0);

            const plainCard = byCall("call_fu_no_title");
            const plainPath = plainCard.querySelector(".tool-path").textContent;
            h.assert.ok(plainPath.includes("https://example.com/plain"), plainPath);
            h.assert.ok(plainPath.includes("3 字"), "无标题时显示正文字数");

            const longCard = byCall("call_fu_long");
            h.assert.ok(longCard.querySelector(".tool-path").textContent.includes("超长文章"));
            const longBody = openCard(longCard).textContent;
            h.assert.ok(longBody.includes("仅显示前"), longBody.slice(0, 200));
            h.assert.ok(longBody.includes("[内容已截断]"));
            h.assert.ok(longBody.length < 4000, "长正文需截断展示，实际 " + longBody.length);
            h.assert.ok(!longBody.includes("长".repeat(2500)), "长正文不得整段铺开");

            const errorCard = byCall("call_ws_err");
            h.assert.ok(errorCard.querySelector(".tool-path").textContent.includes("未配置查询"));
            const errorBody = openCard(errorCard);
            h.assert.ok(errorBody.classList.contains("error"));
            h.assert.ok(errorBody.textContent.includes("web_tools_not_configured"), errorBody.textContent);
            h.assert.ok(errorBody.textContent.includes("设置 → 联网工具"), errorBody.textContent);
            """,
            initial_state={
                "version": "0.14.0",
                "model": "deepseek-chat",
                "model_display": "DeepSeek Chat",
                "workspace": "C:/demo/workspace",
                "default_workspace": "C:/demo/workspace",
                "tools": [],
                "jobs": [],
                "subagents": [],
                "sessions": [],
                "workspace_groups": [],
                "running_sessions": [],
                "task": None,
                "session": {
                    "id": "sess_web_tools",
                    "title": "联网工具时间线",
                    "has_content": True,
                    "workspace": "C:/demo/workspace",
                    "transcript": transcript,
                },
            },
        )


class CodeToolsTimelineRenderingTests(unittest.TestCase):
    def test_code_tool_labels_registered_in_frontend(self):
        app_js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn('grep: "内容检索"', app_js)
        self.assertIn('glob: "文件匹配"', app_js)
        self.assertIn('patch_file: "片段替换"', app_js)

    def test_code_tool_timeline_summary_expand_truncation_and_xss_safety(self):
        long_matches = [
            {
                "path": f"src/file_{idx:03d}.py",
                "line": idx + 1,
                "text": f"needle line {idx} " + "长" * 20,
            }
            for idx in range(150)
        ]
        long_files = [f"src/file_{idx:03d}.py" for idx in range(210)]
        transcript = [
            {
                "kind": "tool",
                "task_id": "task_code",
                "tool_call_id": "call_grep_1",
                "name": "grep",
                "arguments": {
                    "pattern": "needle <b>pattern</b>",
                    "include": "*.py",
                    "context_lines": 1,
                },
                "status": "success",
                "data": {
                    "pattern": "needle <b>pattern</b>",
                    "path": ".",
                    "matches": [
                        {
                            "path": "src/a.py",
                            "line": 3,
                            "text": "needle <img src=x onerror=window.__xss=1>",
                            "before": ["before <b>tag</b>"],
                            "after": ["after <i>it</i>"],
                        },
                        {
                            "path": "src/b.py",
                            "line": 9,
                            "text": "needle two",
                            "before": [],
                            "after": [],
                        },
                    ],
                    "total_matches": 2,
                    "truncated": False,
                },
                "duration_ms": 15,
                "timestamp": "2026-01-01T00:00:01Z",
            },
            {
                "kind": "tool",
                "task_id": "task_code",
                "tool_call_id": "call_grep_long",
                "name": "grep",
                "arguments": {"pattern": "needle"},
                "status": "success",
                "data": {
                    "pattern": "needle",
                    "path": ".",
                    "matches": long_matches,
                    "total_matches": 150,
                    "truncated": True,
                },
                "duration_ms": 88,
                "timestamp": "2026-01-01T00:00:02Z",
            },
            {
                "kind": "tool",
                "task_id": "task_code",
                "tool_call_id": "call_grep_err",
                "name": "grep",
                "arguments": {"pattern": "("},
                "status": "error",
                "data": {},
                "error": {
                    "code": "invalid_arguments",
                    "message": "正则表达式无效：missing ), unterminated subpattern",
                },
                "duration_ms": 2,
                "timestamp": "2026-01-01T00:00:03Z",
            },
            {
                "kind": "tool",
                "task_id": "task_code",
                "tool_call_id": "call_glob_1",
                "name": "glob",
                "arguments": {"pattern": "**/*.py"},
                "status": "success",
                "data": {
                    "pattern": "**/*.py",
                    "path": ".",
                    "files": [
                        "src/a.py",
                        "src/<img src=x onerror=window.__xss=2>.py",
                    ],
                    "total": 2,
                    "truncated": False,
                },
                "duration_ms": 4,
                "timestamp": "2026-01-01T00:00:04Z",
            },
            {
                "kind": "tool",
                "task_id": "task_code",
                "tool_call_id": "call_glob_long",
                "name": "glob",
                "arguments": {"pattern": "*.py", "limit": 1000},
                "status": "success",
                "data": {
                    "pattern": "*.py",
                    "path": "src",
                    "files": long_files,
                    "total": 210,
                    "truncated": True,
                },
                "duration_ms": 9,
                "timestamp": "2026-01-01T00:00:05Z",
            },
            {
                "kind": "tool",
                "task_id": "task_code",
                "tool_call_id": "call_glob_empty",
                "name": "glob",
                "arguments": {"pattern": "**/*.rs"},
                "status": "success",
                "data": {
                    "pattern": "**/*.rs",
                    "path": ".",
                    "files": [],
                    "total": 0,
                    "truncated": False,
                },
                "duration_ms": 3,
                "timestamp": "2026-01-01T00:00:06Z",
            },
            {
                "kind": "tool",
                "task_id": "task_code",
                "tool_call_id": "call_patch_1",
                "name": "patch_file",
                "arguments": {
                    "path": "src/a.py",
                    "old_string": "old",
                    "new_string": "new",
                    "replace_all": True,
                },
                "status": "success",
                "data": {
                    "path": "src/a.py",
                    "replacements": 2,
                    "replace_all": True,
                    "lines_before": 10,
                    "lines_after": 11,
                    "bytes_written": 123,
                    "encoding": "gbk",
                    "line_ending": "crlf",
                },
                "duration_ms": 20,
                "timestamp": "2026-01-01T00:00:07Z",
            },
            {
                "kind": "tool",
                "task_id": "task_code",
                "tool_call_id": "call_patch_err",
                "name": "patch_file",
                "arguments": {
                    "path": "src/b.py",
                    "old_string": "foo",
                    "new_string": "bar",
                },
                "status": "error",
                "data": {
                    "path": "src/b.py",
                    "occurrences": 2,
                    "line_numbers": [3, 7],
                },
                "error": {
                    "code": "patch_target_not_unique",
                    "message": "old_string 在文件中出现 2 次（第 3、7 行），请补充更多上下文使其唯一，或设置 replace_all=true。",
                },
                "duration_ms": 5,
                "timestamp": "2026-01-01T00:00:08Z",
            },
        ]
        run_app_js_scenario(
            """
            const cards = Array.from(h.messagesEl.querySelectorAll(".tool"));
            h.assert.strictEqual(cards.length, 8);
            const byCall = (id) => cards.find((card) => card.dataset.callId === id);
            const openCard = (card) => {
              h.clickElement(card.querySelector(".tool-head"));
              return card.querySelector(".tool-body");
            };

            const grepCard = byCall("call_grep_1");
            h.assert.ok(grepCard, "应渲染 grep 工具卡片");
            h.assert.strictEqual(grepCard.querySelector(".tool-name").textContent, "grep");
            const grepPath = grepCard.querySelector(".tool-path").textContent;
            h.assert.ok(grepPath.includes("needle <b>pattern</b>"), grepPath);
            h.assert.ok(grepPath.includes("2 条命中"), grepPath);
            h.assert.ok(grepPath.includes("15ms"), grepPath);
            const grepBody = openCard(grepCard);
            h.assert.strictEqual(grepBody.hidden, false);
            h.assert.ok(grepBody.textContent.includes("src/a.py:3: needle <img src=x onerror=window.__xss=1>"), grepBody.textContent);
            h.assert.ok(grepBody.textContent.includes("before <b>tag</b>"), "上下文按纯文本展示");
            h.assert.ok(grepBody.textContent.includes("after <i>it</i>"), "上下文按纯文本展示");
            h.assert.ok(grepBody.textContent.includes("src/b.py:9: needle two"));
            h.assert.ok(grepBody.textContent.includes("共 2 条命中"));
            h.assert.strictEqual(grepBody.querySelectorAll("script, img, b, i").length, 0, "命中行与上下文不得当 HTML 注入");

            const longGrepBody = openCard(byCall("call_grep_long")).textContent;
            h.assert.ok(longGrepBody.includes("src/file_000.py:1:"), longGrepBody.slice(0, 200));
            h.assert.ok(longGrepBody.includes("仅显示前 100 条命中"));
            h.assert.ok(longGrepBody.includes("共 150 条命中（已截断）"));
            h.assert.ok(!longGrepBody.includes("src/file_149.py"), "超长命中列表需截断展示");
            h.assert.ok(longGrepBody.length < 12000, "长结果展开文本需限制长度，实际 " + longGrepBody.length);
            h.assert.ok(byCall("call_grep_long").querySelector(".tool-path").textContent.includes("150 条命中（已截断）"));

            const grepErrCard = byCall("call_grep_err");
            h.assert.ok(grepErrCard.querySelector(".tool-path").textContent.includes("("));
            const grepErrBody = openCard(grepErrCard);
            h.assert.ok(grepErrBody.classList.contains("error"));
            h.assert.ok(grepErrBody.textContent.includes("invalid_arguments"), grepErrBody.textContent);
            h.assert.ok(grepErrBody.textContent.includes("正则表达式无效"));

            const globCard = byCall("call_glob_1");
            h.assert.ok(globCard, "应渲染 glob 工具卡片");
            h.assert.strictEqual(globCard.querySelector(".tool-name").textContent, "glob");
            const globPath = globCard.querySelector(".tool-path").textContent;
            h.assert.ok(globPath.includes("**/*.py"), globPath);
            h.assert.ok(globPath.includes("2 个文件"), globPath);
            h.assert.ok(globPath.includes("4ms"), globPath);
            const globBody = openCard(globCard);
            h.assert.ok(globBody.textContent.includes("src/a.py"));
            h.assert.ok(globBody.textContent.includes("src/<img src=x onerror=window.__xss=2>.py"), "文件名按纯文本展示");
            h.assert.ok(globBody.textContent.includes("共 2 个文件"));
            h.assert.strictEqual(globBody.querySelectorAll("script, img, b, i").length, 0, "文件名不得当 HTML 注入");

            const longGlobCard = byCall("call_glob_long");
            h.assert.ok(longGlobCard.querySelector(".tool-path").textContent.includes("210 个文件（已截断）"));
            const longGlobBody = openCard(longGlobCard).textContent;
            h.assert.ok(longGlobBody.includes("src/file_000.py"));
            h.assert.ok(longGlobBody.includes("src/file_199.py"));
            h.assert.ok(!longGlobBody.includes("src/file_209.py"), "超长文件列表需截断展示");
            h.assert.ok(longGlobBody.includes("仅显示前 200 个文件"));
            h.assert.ok(longGlobBody.includes("共 210 个文件（已截断）"));
            h.assert.ok(longGlobBody.length < 12000, "长文件列表文本需限制长度，实际 " + longGlobBody.length);

            const emptyGlobBody = openCard(byCall("call_glob_empty")).textContent;
            h.assert.ok(emptyGlobBody.includes("(无匹配文件)"), emptyGlobBody);
            h.assert.ok(emptyGlobBody.includes("共 0 个文件"), emptyGlobBody);

            const patchCard = byCall("call_patch_1");
            h.assert.ok(patchCard, "应渲染 patch_file 工具卡片");
            h.assert.strictEqual(patchCard.querySelector(".tool-name").textContent, "patch_file");
            const patchPath = patchCard.querySelector(".tool-path").textContent;
            h.assert.ok(patchPath.includes("src/a.py"), patchPath);
            h.assert.ok(patchPath.includes("替换 2 处"), patchPath);
            const patchBody = openCard(patchCard).textContent;
            h.assert.ok(patchBody.includes("已修改 src/a.py：替换 2 处（全部替换）"), patchBody);
            h.assert.ok(patchBody.includes("行数：10 → 11"), patchBody);
            h.assert.ok(patchBody.includes("123 字节"), patchBody);
            h.assert.ok(patchBody.includes("gbk"), patchBody);
            h.assert.ok(patchBody.includes("CRLF"), patchBody);

            const patchErrCard = byCall("call_patch_err");
            h.assert.strictEqual(patchErrCard.querySelector(".tool-path").textContent, "src/b.py");
            const patchErrBody = openCard(patchErrCard);
            h.assert.ok(patchErrBody.classList.contains("error"));
            h.assert.ok(patchErrBody.textContent.includes("patch_target_not_unique"), patchErrBody.textContent);
            h.assert.ok(patchErrBody.textContent.includes("第 3、7 行"));
            h.assert.ok(patchErrBody.textContent.includes('"line_numbers"'));
            """,
            initial_state={
                "version": "0.14.0",
                "model": "deepseek-chat",
                "model_display": "DeepSeek Chat",
                "workspace": "C:/demo/workspace",
                "default_workspace": "C:/demo/workspace",
                "tools": [],
                "jobs": [],
                "subagents": [],
                "sessions": [],
                "workspace_groups": [],
                "running_sessions": [],
                "task": None,
                "session": {
                    "id": "sess_code_tools",
                    "title": "代码工具时间线",
                    "has_content": True,
                    "workspace": "C:/demo/workspace",
                    "transcript": transcript,
                },
            },
        )


def json_text(node) -> str:
    return json.dumps(node, ensure_ascii=False)


def svg_use_hrefs(node) -> list[str]:
    return [
        child["attrs"].get("href")
        for child in _walk_elements(node)
        if child["tag"] == "use"
    ]


def parse_px(value: str) -> float:
    match = re.fullmatch(r"([0-9.]+)px", value or "")
    if not match:
        raise AssertionError(f"无法解析像素字号：{value!r}")
    return float(match.group(1))


def css_rules() -> dict[str, dict[str, str]]:
    cleaned = re.sub(r"/\*[\s\S]*?\*/", "", STYLES)
    rules = {}
    for match in re.finditer(r"([^{}]+)\{([^{}]+)\}", cleaned):
        selector = " ".join(match.group(1).split())
        declarations = {}
        for declaration in match.group(2).split(";"):
            if ":" in declaration:
                key, value = declaration.split(":", 1)
                declarations[key.strip()] = " ".join(value.split())
        rules.setdefault(selector, {}).update(declarations)
    return rules


if __name__ == "__main__":
    unittest.main()

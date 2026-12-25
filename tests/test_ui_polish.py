"""设置入口、图标细节、品牌排版与任务返回按钮的防回归测试。"""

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
        from datetime import datetime, timedelta, timezone  # noqa: F401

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

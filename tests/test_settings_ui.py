from __future__ import annotations

import re
import unittest

from tests.test_scroll_bottom import (
    INDEX_HTML,
    STYLES_CSS,
    _find_by_id,
    _find_first_by_class,
    _node_classes,
    _parse_html_tree,
    _walk_elements,
    run_app_js_scenario,
)
from tests.test_ui_polish import svg_use_hrefs


STYLES = STYLES_CSS.read_text(encoding="utf-8")

NAV_GROUPS = [
    ("general", "通用", ["builtin", "web", "compaction"]),
    ("extensions", "扩展", ["skills", "mcp"]),
    ("app", "应用", ["about"]),
]

TAB_BUTTON_IDS = {
    "builtin": "toolsTabBtnBuiltin",
    "web": "toolsTabBtnWeb",
    "compaction": "toolsTabBtnCompaction",
    "skills": "toolsTabBtnSkills",
    "mcp": "toolsTabBtnMcp",
    "about": "toolsTabBtnAbout",
}

TAB_LABELS = {
    "builtin": "内置工具",
    "web": "联网工具",
    "compaction": "上下文压缩",
    "skills": "Skills",
    "mcp": "MCP",
    "about": "关于与更新",
}

PANEL_IDS = {
    "builtin": "toolsTabBuiltin",
    "web": "toolsTabWeb",
    "compaction": "toolsTabCompaction",
    "skills": "toolsTabSkills",
    "mcp": "toolsTabMcp",
    "about": "toolsTabAbout",
}

ALL_HOOK_IDS = [
    "toolsModal",
    "toolsModalBackdrop",
    "toolsModalClose",
    "toolsModalTabs",
    "toolsTabBtnBuiltin",
    "toolsTabBtnWeb",
    "toolsTabBtnCompaction",
    "toolsTabBtnSkills",
    "toolsTabBtnMcp",
    "toolsTabBtnAbout",
    "skillsTabCount",
    "mcpTabCount",
    "toolsTabBuiltin",
    "toolsTabWeb",
    "toolsTabCompaction",
    "toolsTabSkills",
    "toolsTabMcp",
    "toolsTabAbout",
    "defaultPermAutoBtn",
    "defaultPermBypassBtn",
    "toolList",
    "securityNote",
    "toolsModalWorkspace",
    "webToolsConfigForm",
    "webToolsApiKeyInput",
    "webToolsToggleKeyBtn",
    "webToolsSaveBtn",
    "webToolsClearBtn",
    "webToolsStatus",
    "webToolsConfigError",
    "skillsDirHint",
    "refreshSkillsBtn",
    "skillsList",
    "mcpConfigPathHint",
    "mcpAddBtn",
    "mcpImportBtn",
    "mcpReconnectAllBtn",
    "mcpEditorForm",
    "mcpEditorTitle",
    "mcpCancelEditBtn",
    "mcpFieldId",
    "mcpFieldTransport",
    "mcpStdioFields",
    "mcpFieldCommand",
    "mcpFieldCwd",
    "mcpFieldArgs",
    "mcpFieldEnv",
    "mcpHttpFields",
    "mcpFieldUrl",
    "mcpFieldHeaders",
    "mcpFieldTimeout",
    "mcpFieldEnabled",
    "mcpEditorError",
    "mcpSaveBtn",
    "mcpImportForm",
    "mcpImportCancelBtn",
    "mcpImportTextarea",
    "mcpImportError",
    "mcpImportSubmitBtn",
    "mcpEmptyHint",
    "mcpServerList",
    "updateCurrentVersion",
    "updateCheckBtn",
    "updateStatusText",
    "updateDetails",
    "updateLatestVersion",
    "updatePublishedAt",
    "updateAssetInfo",
    "updateReleaseNotes",
    "updateInstallBtn",
    "compactionConfigForm",
    "compactionEnabledInput",
    "compactionEnabledLabel",
    "compactionModeRatio",
    "compactionModeTokens",
    "compactionRatioInput",
    "compactionTokensInput",
    "compactionTokenPresets",
    "compactionPreviewText",
    "compactionConfigError",
    "compactionSaveBtn",
]


def _node_text(node) -> str:
    if "text" in node:
        return node["text"]
    return "".join(_node_text(child) for child in node.get("children", []))


def _has_ancestor(node, predicate) -> bool:
    return any(predicate(el) for el in _walk_elements(node))


def _find_rule(rules: dict, *parts: str) -> dict[str, str]:
    for selector, decls in rules.items():
        if all(part in selector for part in parts):
            return decls
    return {}


def _strip_media_queries(css: str) -> str:
    out = []
    idx = 0
    while True:
        start = css.find("@media", idx)
        if start < 0:
            out.append(css[idx:])
            break
        out.append(css[idx:start])
        brace = css.find("{", start)
        if brace < 0:
            break
        depth = 0
        end = len(css)
        for pos in range(brace, len(css)):
            if css[pos] == "{":
                depth += 1
            elif css[pos] == "}":
                depth -= 1
                if depth == 0:
                    end = pos + 1
                    break
        idx = end
    return "".join(out)


def _base_css_rules() -> dict[str, dict[str, str]]:
    cleaned = re.sub(r"/\*[\s\S]*?\*/", "", _strip_media_queries(STYLES))
    rules: dict[str, dict[str, str]] = {}
    for match in re.finditer(r"([^{}]+)\{([^{}]+)\}", cleaned):
        selector = " ".join(match.group(1).split())
        declarations: dict[str, str] = {}
        for declaration in match.group(2).split(";"):
            if ":" in declaration:
                key, value = declaration.split(":", 1)
                declarations[key.strip()] = " ".join(value.split())
        rules.setdefault(selector, {}).update(declarations)
    return rules


def _media_block(css: str, query: str) -> str:
    start = css.find(query)
    if start < 0:
        return ""
    brace = css.find("{", start)
    depth = 0
    for idx in range(brace, len(css)):
        if css[idx] == "{":
            depth += 1
        elif css[idx] == "}":
            depth -= 1
            if depth == 0:
                return css[brace + 1:idx]
    return ""


def _base_state(**overrides):
    state = {
        "version": "0.14.0",
        "model": "deepseek-chat",
        "model_display": "DeepSeek Chat",
        "workspace": "C:/demo/workspace",
        "default_workspace": "C:/demo/workspace",
        "default_permission_mode": "auto",
        "permission_mode": "auto",
        "tools": [
            {"name": "read_file", "description": "读取工作目录内的文本文件"},
            {"name": "write_file", "description": "写入或按行修改工作目录内的文本文件"},
            {"name": "web_search", "description": "通过 DeepSeek 搜索网页"},
            {"name": "fetch_url", "description": "抓取网页正文"},
            {"name": "grep", "description": "在文件中检索文本"},
            {"name": "glob", "description": "按模式匹配文件"},
            {"name": "patch_file", "description": "按片段替换修改文件"},
        ],
        "skills": [
            {"name": "docx-format-fixer", "scope": "global", "enabled": True, "description": "修复文档格式"},
            {"name": "project-helper", "scope": "project", "enabled": False, "description": "项目辅助技能"},
        ],
        "mcp_servers": [
            {
                "server_id": "Deepseek MCP",
                "enabled": True,
                "status": "connected",
                "transport": "stdio",
                "command": "python",
                "tools": [],
            },
        ],
        "compaction_config": {
            "enabled": True,
            "mode": "ratio",
            "ratio_percent": 50,
            "max_tokens": 512000,
        },
        "context_usage": {
            "context_window": 128000,
            "total_tokens": 0,
            "breakdown": {"system": 500, "history": 0, "tools": 0, "draft": 0},
        },
        "update_state": {
            "update_capable": True,
            "status": "idle",
            "available": False,
            "reminder_visible": False,
            "current_version": "0.14.0",
        },
        "session": {
            "id": "sess_settings_ui",
            "title": "设置页回归",
            "has_content": True,
            "workspace": "C:/demo/workspace",
            "permission_mode": "auto",
            "transcript": [],
        },
    }
    state.update(overrides)
    return state


class SettingsShellStaticTests(unittest.TestCase):
    def test_modal_uses_two_column_claude_shell_and_grouped_nav(self):
        html = INDEX_HTML.read_text(encoding="utf-8")
        tree = _parse_html_tree(html)
        modal = _find_by_id(tree, "toolsModal")
        self.assertIsNotNone(modal)
        self.assertEqual(modal["attrs"].get("role"), "dialog")
        self.assertEqual(modal["attrs"].get("aria-modal"), "true")
        self.assertEqual(modal["attrs"].get("aria-label"), "设置")
        self.assertIn("hidden", modal["attrs"])

        card = _find_first_by_class(modal, "tools-modal-card")
        self.assertIsNotNone(card)
        head = _find_first_by_class(card, "tools-modal-head")
        layout = _find_first_by_class(card, "tools-modal-layout")
        self.assertIsNotNone(head)
        self.assertIsNotNone(layout, "设置弹窗主体必须使用两栏布局容器 .tools-modal-layout")
        self.assertFalse(_has_ancestor(layout, lambda el: "tools-modal-head" in _node_classes(el)))
        self.assertIsNone(_find_by_id(layout, "toolsModalClose"), "关闭按钮必须位于固定头部而非滚动区")

        nav = _find_first_by_class(layout, "tools-modal-nav")
        body = _find_first_by_class(layout, "tools-modal-body")
        self.assertIsNotNone(nav, "设置弹窗缺少左导航栏 .tools-modal-nav")
        self.assertIsNotNone(body, "设置弹窗缺少右侧内容区 .tools-modal-body")

        search = _find_by_id(nav, "toolsNavSearchInput")
        self.assertIsNotNone(search, "左导航顶部必须提供搜索输入框")
        self.assertEqual(search["attrs"].get("type"), "search")
        self.assertEqual(search["attrs"].get("placeholder"), "搜索设置")
        self.assertEqual(search["attrs"].get("aria-label"), "搜索设置")
        self.assertEqual(svg_use_hrefs(_find_first_by_class(nav, "tools-nav-search")), ["#search"])
        empty_hint = _find_by_id(nav, "toolsNavEmpty")
        self.assertIsNotNone(empty_hint)
        self.assertIn("hidden", empty_hint["attrs"])
        self.assertIn("无匹配设置", _node_text(empty_hint))

        tabs = _find_by_id(nav, "toolsModalTabs")
        self.assertIsNotNone(tabs)
        self.assertEqual(tabs["attrs"].get("role"), "tablist")
        self.assertEqual(tabs["attrs"].get("aria-label"), "设置分类")
        self.assertEqual(tabs["attrs"].get("aria-orientation"), "vertical")

        groups = [el for el in _walk_elements(tabs) if "tools-nav-group" in _node_classes(el)]
        self.assertEqual(len(groups), 3, "左导航必须包含 通用/扩展/应用 三组")
        observed_groups = []
        for group in groups:
            group_key = group["attrs"].get("data-tools-group")
            title_el = _find_first_by_class(group, "tools-nav-group-title")
            buttons = [el for el in _walk_elements(group) if "tools-tab-btn" in _node_classes(el)]
            observed_groups.append((group_key, _node_text(title_el).strip(), [b["attrs"].get("data-tools-tab") for b in buttons]))
        self.assertEqual(observed_groups, NAV_GROUPS)

        for tab, button_id in TAB_BUTTON_IDS.items():
            button = _find_by_id(tabs, button_id)
            self.assertIsNotNone(button, f"缺少导航按钮 #{button_id}")
            self.assertEqual(button["tag"], "button")
            self.assertEqual(button["attrs"].get("type"), "button")
            self.assertEqual(button["attrs"].get("role"), "tab")
            self.assertEqual(button["attrs"].get("data-tools-tab"), tab)
            self.assertEqual(button["attrs"].get("aria-controls"), PANEL_IDS[tab])
            self.assertIn(button["attrs"].get("aria-selected"), ("true", "false"))
            label_el = _find_first_by_class(button, "tools-tab-label")
            self.assertIsNotNone(label_el, f"#{button_id} 必须包含 .tools-tab-label 文案节点")
            self.assertEqual(_node_text(label_el).strip(), TAB_LABELS[tab])
            hrefs = svg_use_hrefs(button)
            self.assertEqual(len(hrefs), 1, f"#{button_id} 必须有且仅有一个图标")
            self.assertTrue(hrefs[0].startswith("#"))
            self.assertIsNotNone(_find_by_id(tree, hrefs[0][1:]), f"导航图标 {hrefs[0]} 未在 sprite 中定义")

        builtin_btn = _find_by_id(tabs, "toolsTabBtnBuiltin")
        self.assertIn("active", _node_classes(builtin_btn))
        self.assertEqual(builtin_btn["attrs"].get("aria-selected"), "true")
        for tab in ("web", "compaction", "skills", "mcp", "about"):
            btn = _find_by_id(tabs, TAB_BUTTON_IDS[tab])
            self.assertNotIn("active", _node_classes(btn))
            self.assertEqual(btn["attrs"].get("aria-selected"), "false")

        skills_badge = _find_by_id(_find_by_id(tabs, "toolsTabBtnSkills"), "skillsTabCount")
        self.assertIsNotNone(skills_badge)
        self.assertIn("tools-tab-badge", _node_classes(skills_badge))
        mcp_badge = _find_by_id(_find_by_id(tabs, "toolsTabBtnMcp"), "mcpTabCount")
        self.assertIsNotNone(mcp_badge)
        self.assertIn("hidden", mcp_badge["attrs"])

        panels = [el for el in _walk_elements(body) if "tools-tab-panel" in _node_classes(el)]
        self.assertEqual({p["attrs"].get("data-tools-panel") for p in panels}, set(PANEL_IDS))
        for tab, panel_id in PANEL_IDS.items():
            panel = _find_by_id(body, panel_id)
            self.assertIsNotNone(panel)
            self.assertEqual(panel["attrs"].get("data-tools-panel"), tab)
            self.assertEqual(panel["attrs"].get("role"), "tabpanel")
            self.assertEqual(panel["attrs"].get("aria-labelledby"), TAB_BUTTON_IDS[tab])
            if tab == "builtin":
                self.assertNotIn("hidden", panel["attrs"])
            else:
                self.assertIn("hidden", panel["attrs"])

        self.assertEqual(_find_by_id(modal, "toolsModalTabs")["attrs"].get("aria-label"), "设置分类")
        modal_title = _find_first_by_class(modal, "tools-modal-title")
        self.assertEqual(_node_text(modal_title).strip(), "设置")

    def test_all_legacy_hooks_offline_assets_and_icons_are_preserved(self):
        html = INDEX_HTML.read_text(encoding="utf-8")
        tree = _parse_html_tree(html)
        modal = _find_by_id(tree, "toolsModal")
        self.assertIsNotNone(modal)
        for element_id in ALL_HOOK_IDS:
            self.assertIsNotNone(_find_by_id(tree, element_id), f"设置弹窗缺少既有钩子 #{element_id}")

        for token in ("内置工具", "联网工具", "上下文压缩", "Skills", "MCP", "关于与更新", "DeepSeek", "搜索设置", "无匹配设置"):
            self.assertTrue(token in html, f"index.html 缺少关键设置文案 {token}")
        app_js = (INDEX_HTML.parent / "app.js").read_text(encoding="utf-8")
        for tool_name in ("read_file", "write_file", "web_search", "fetch_url", "grep", "glob", "patch_file"):
            self.assertIn(tool_name, app_js, f"app.js 缺少工具标签映射 {tool_name}")

        for symbol_id in ("search", "wrench", "archive", "sparkles", "info"):
            symbol = _find_by_id(tree, symbol_id)
            self.assertIsNotNone(symbol, f"SVG sprite 缺少设置导航图标 #{symbol_id}")
            self.assertEqual(symbol["tag"], "symbol")
            self.assertEqual(symbol["attrs"].get("viewbox"), "0 0 24 24")

        defined_symbols = {
            el["attrs"].get("id")
            for el in _walk_elements(tree)
            if el["tag"] == "symbol" and el["attrs"].get("id")
        }
        for use in (el for el in _walk_elements(modal) if el["tag"] == "use"):
            href = use["attrs"].get("href") or use["attrs"].get("xlink:href") or ""
            self.assertTrue(href.startswith("#"), f"设置弹窗不得引用外链图标资源：{href}")
            self.assertIn(href[1:], defined_symbols, f"设置弹窗引用了未定义图标 {href}")

        self.assertNotIn("fonts.googleapis.com", html)
        self.assertNotIn("https://cdn", html)
        self.assertNotRegex(html, r"<script[^>]+src=[\"']https?://")
        self.assertNotRegex(html, r"<link[^>]+href=[\"']https?://")
        css = STYLES
        self.assertNotIn("@import", css)
        self.assertNotRegex(css, r"url\([\"']?https?://")

        builtin_panel = _find_by_id(modal, "toolsTabBuiltin")
        web_panel = _find_by_id(modal, "toolsTabWeb")
        compaction_panel = _find_by_id(modal, "toolsTabCompaction")
        about_panel = _find_by_id(modal, "toolsTabAbout")
        self.assertTrue(_has_ancestor(builtin_panel, lambda el: "setting-row" in _node_classes(el)))
        self.assertTrue(_has_ancestor(builtin_panel, lambda el: "settings-title" in _node_classes(el)))
        self.assertTrue(_has_ancestor(web_panel, lambda el: "settings-title" in _node_classes(el)))
        self.assertTrue(_has_ancestor(compaction_panel, lambda el: "settings-title" in _node_classes(el)))
        self.assertTrue(_has_ancestor(compaction_panel, lambda el: "setting-row" in _node_classes(el)))
        self.assertTrue(_has_ancestor(about_panel, lambda el: "settings-title" in _node_classes(el)))
        self.assertTrue(_has_ancestor(about_panel, lambda el: "setting-row" in _node_classes(el)))

        switch_input = _find_by_id(compaction_panel, "compactionEnabledInput")
        self.assertEqual(switch_input["attrs"].get("type"), "checkbox")
        self.assertIn("claude-switch", _node_classes(switch_input))
        mcp_enabled = _find_by_id(modal, "mcpFieldEnabled")
        self.assertEqual(mcp_enabled["attrs"].get("type"), "checkbox")
        self.assertIn("claude-switch", _node_classes(mcp_enabled))

    def test_claude_style_shell_rows_switches_and_narrow_layout_rules(self):
        rules = _base_css_rules()
        card = rules.get(".tools-modal-card", {})
        self.assertIn("min(1120px, 94vw)", card.get("width", ""))
        self.assertIn("min(760px, 88vh)", card.get("height", ""))
        radius_px = float(card.get("border-radius", "0px").replace("px", ""))
        self.assertGreaterEqual(radius_px, 16)
        self.assertLessEqual(radius_px, 20)

        layout = rules.get(".tools-modal-layout", {})
        self.assertEqual(layout.get("display"), "flex")
        self.assertEqual(layout.get("overflow"), "hidden")

        body = rules.get(".tools-modal-body", {})
        self.assertEqual(body.get("overflow-y"), "auto")
        self.assertEqual(body.get("min-height"), "0")

        nav = rules.get(".tools-modal-nav", {})
        self.assertEqual(nav.get("width"), "220px")
        self.assertEqual(nav.get("background"), "var(--tonal)")
        self.assertEqual(nav.get("overflow-y"), "auto")

        tabs = rules.get(".tools-modal-tabs", {})
        self.assertEqual(tabs.get("flex-direction"), "column")

        tab_btn = rules.get(".tools-tab-btn", {})
        self.assertEqual(tab_btn.get("width"), "100%")
        self.assertNotEqual(tab_btn.get("border-radius"), "999px")
        tab_active = rules.get(".tools-tab-btn.active", {})
        self.assertNotIn("var(--sky-active)", tab_active.get("background", ""))
        self.assertEqual(tab_active.get("background"), "var(--tonal-hover)")

        group_rule = _find_rule(rules, ".tools-nav-group + .tools-nav-group")
        self.assertIn("border-top", group_rule)

        search_input = rules.get(".tools-nav-search input", {})
        self.assertNotEqual(search_input.get("background"), "#ffffff")
        self.assertIn("border-radius", search_input)

        row = rules.get(".setting-row", {})
        self.assertEqual(row.get("display"), "flex")
        self.assertEqual(row.get("justify-content"), "space-between")
        self.assertIn("border-bottom", row)
        self.assertTrue(rules.get(".setting-row-label"))
        self.assertTrue(rules.get(".setting-row-desc"))
        title = rules.get(".settings-title", {})
        self.assertGreaterEqual(int(title.get("font-weight", "0")), 600)

        switch_rule = rules.get(".tools-modal .claude-switch", {})
        self.assertEqual(switch_rule.get("appearance"), "none")
        self.assertEqual(switch_rule.get("border-radius"), "999px")
        self.assertIn("width", switch_rule)
        switch_on = rules.get(".tools-modal .claude-switch:checked", {})
        self.assertEqual(switch_on.get("background"), "var(--accent)")
        switch_knob = _find_rule(rules, ".tools-modal .claude-switch:checked::after")
        self.assertIn("translateX", switch_knob.get("transform", ""))

        action_btn = rules.get(".tools-modal .mcp-action-btn", {})
        self.assertEqual(action_btn.get("border-radius"), "9px")
        action_primary = rules.get(".tools-modal .mcp-action-btn.primary", {})
        self.assertEqual(action_primary.get("background"), "var(--ink)")

        skill_card = rules.get(".skill-card", {})
        self.assertEqual(skill_card.get("border"), "0")
        self.assertEqual(skill_card.get("background"), "transparent")

        web_panel = rules.get(".web-tools-panel", {})
        self.assertEqual(web_panel.get("display"), "flex")
        web_row = rules.get(".web-tools-key-row", {})
        self.assertEqual(web_row.get("display"), "flex")
        self.assertTrue(rules.get(".web-tools-key-row input"))

        narrow = _media_block(STYLES, "@media (max-width: 820px)")
        self.assertTrue(narrow, "缺少窄窗口适配媒体查询")
        for selector in (".tools-modal-card", ".tools-modal-nav", ".tools-modal-body", ".setting-row", ".mcp-form-grid"):
            self.assertIn(selector, narrow, f"窄窗口适配缺少 {selector}")
        tiny = _media_block(STYLES, "@media (max-width: 520px)")
        self.assertTrue(tiny, "缺少超窄窗口堆叠回退规则")
        self.assertIn(".tools-modal-layout", tiny)

    def test_settings_palette_stays_aligned_with_app_theme(self):
        for warm in ("#f7f6f3", "#e5e3de", "#2563eb", "#1f1e1d", "#6b6a66", "#f2f1ee", "#3f3e3b", "#b42318"):
            self.assertNotIn(warm, STYLES, f"设置页不得残留未对齐主题的硬编码色值 {warm}")
        self.assertIn(".tools-modal-nav {", STYLES)
        rules = _base_css_rules()
        self.assertEqual(rules.get(".tools-modal-nav", {}).get("background"), "var(--tonal)")
        self.assertEqual(rules.get(".tools-tab-btn.active", {}).get("background"), "var(--tonal-hover)")
        self.assertEqual(rules.get(".tools-modal .claude-switch:checked", {}).get("background"), "var(--accent)")
        self.assertEqual(rules.get(".tools-modal .mcp-action-btn.primary", {}).get("background"), "var(--ink)")


class SettingsNavigationRuntimeTests(unittest.TestCase):
    def test_navigation_groups_switch_panels_and_preserve_unsaved_drafts(self):
        run_app_js_scenario(
            """
            const modal = h.doc.getElementById("toolsModal");
            const btn = (tab) => h.doc.querySelector(`.tools-tab-btn[data-tools-tab="${tab}"]`);
            const panel = (tab) => h.doc.querySelector(`.tools-tab-panel[data-tools-panel="${tab}"]`);
            const allButtons = () => Array.from(h.doc.querySelectorAll(".tools-tab-btn[data-tools-tab]"));
            const visibleTabs = () => allButtons().filter((el) => !el.hidden).map((el) => el.dataset.toolsTab);
            const activeTabs = () => allButtons().filter((el) => el.classList.contains("active")).map((el) => el.dataset.toolsTab);
            const visiblePanels = () => Array.from(h.doc.querySelectorAll(".tools-tab-panel[data-tools-panel]"))
              .filter((el) => !el.hidden)
              .map((el) => el.dataset.toolsPanel);

            h.assert.strictEqual(modal.hidden, true);
            h.clickElement(h.doc.getElementById("openToolsBtn"));
            await h.flushMicrotasks(12);
            h.assert.strictEqual(modal.hidden, false);
            h.assert.deepStrictEqual(visibleTabs(), ["builtin", "web", "compaction", "skills", "mcp", "about"]);
            h.assert.deepStrictEqual(activeTabs(), ["builtin"]);
            h.assert.deepStrictEqual(visiblePanels(), ["builtin"]);
            h.assert.strictEqual(h.doc.getElementById("skillsTabCount").textContent, "2");
            h.assert.strictEqual(h.doc.getElementById("mcpTabCount").textContent, "1");
            h.assert.strictEqual(h.doc.getElementById("mcpTabCount").hidden, false);
            h.assert.strictEqual(h.doc.getElementById("toolsModalWorkspace").textContent, "C:/demo/workspace");

            const toolRows = Array.from(h.doc.querySelectorAll("#toolList .tool-row"));
            h.assert.deepStrictEqual(
              toolRows.map((row) => row.querySelector("code").textContent),
              ["read_file", "write_file", "web_search", "fetch_url", "grep", "glob", "patch_file"],
            );
            h.assert.ok(toolRows[0].textContent.includes("读取文件/图片"));
            h.assert.ok(toolRows[2].textContent.includes("网页搜索"));
            h.assert.ok(toolRows[4].textContent.includes("内容检索"));
            h.assert.ok(h.doc.getElementById("securityNote").textContent.includes("127.0.0.1"));

            h.clickElement(btn("web"));
            await h.flushMicrotasks(16);
            h.assert.strictEqual(panel("web").hidden, false);
            h.assert.strictEqual(panel("builtin").hidden, true);
            h.assert.deepStrictEqual(activeTabs(), ["web"]);
            h.assert.deepStrictEqual(visiblePanels(), ["web"]);
            h.assert.strictEqual(btn("web").getAttribute("aria-selected"), "true");
            h.assert.strictEqual(btn("builtin").getAttribute("aria-selected"), "false");
            const webStatus = h.doc.getElementById("webToolsStatus").textContent;
            h.assert.ok(webStatus.includes("已配置"), webStatus);
            h.assert.ok(webStatus.includes("sk-****wxyz"), webStatus);

            const keyInput = h.doc.getElementById("webToolsApiKeyInput");
            keyInput.value = "sk-draft-key-12345678";

            h.clickElement(btn("mcp"));
            await h.flushMicrotasks(16);
            h.assert.strictEqual(panel("mcp").hidden, false);
            h.clickElement(h.doc.getElementById("mcpAddBtn"));
            h.assert.strictEqual(h.doc.getElementById("mcpEditorForm").hidden, false);
            h.doc.getElementById("mcpFieldId").value = "草稿服务";
            h.clickElement(btn("skills"));
            await h.flushMicrotasks(16);
            h.assert.strictEqual(panel("skills").hidden, false);
            h.assert.ok(h.doc.getElementById("skillsList").textContent.includes("docx-format-fixer"));
            h.assert.ok(h.doc.getElementById("skillsList").textContent.includes("project-helper"));

            h.clickElement(btn("compaction"));
            await h.flushMicrotasks(12);
            h.assert.strictEqual(panel("compaction").hidden, false);
            const previewText = h.doc.getElementById("compactionPreviewText").textContent;
            h.assert.ok(previewText.includes("当前模型"), previewText);

            h.clickElement(btn("about"));
            await h.flushMicrotasks(16);
            h.assert.strictEqual(panel("about").hidden, false);
            h.assert.ok(h.doc.getElementById("updateCurrentVersion").textContent.includes("0.14.0"));

            h.clickElement(btn("mcp"));
            await h.flushMicrotasks(16);
            h.assert.strictEqual(panel("mcp").hidden, false);
            h.assert.strictEqual(h.doc.getElementById("mcpEditorForm").hidden, false, "切换导航不得销毁未保存的 MCP 表单");
            h.assert.strictEqual(h.doc.getElementById("mcpFieldId").value, "草稿服务");

            h.clickElement(btn("web"));
            await h.flushMicrotasks(16);
            h.assert.strictEqual(keyInput.value, "sk-draft-key-12345678", "切换导航不得清空未保存的 Key 输入");
            h.assert.strictEqual(keyInput.type, "password");

            h.clickElement(btn("builtin"));
            await h.flushMicrotasks(12);
            h.assert.strictEqual(panel("builtin").hidden, false);
            h.assert.deepStrictEqual(activeTabs(), ["builtin"]);
            """,
            initial_state=_base_state(),
            mock_routes={
                "GET /api/web-tools/config": {
                    "configured": True,
                    "key_preview": "sk-****wxyz",
                    "effective": True,
                },
                "GET /api/skills": {
                    "skills": [
                        {"name": "docx-format-fixer", "scope": "global", "enabled": True, "description": "修复文档格式"},
                        {"name": "project-helper", "scope": "project", "enabled": False, "description": "项目辅助技能"},
                    ],
                    "global_dir": "~/.agents/skills",
                    "project_dir": "C:/demo/workspace/skills",
                },
                "GET /api/mcp": {
                    "servers": [
                        {
                            "server_id": "Deepseek MCP",
                            "enabled": True,
                            "status": "connected",
                            "transport": "stdio",
                            "command": "python",
                            "tools": [],
                        },
                    ],
                    "config_file": "~/.astra/mcp.json",
                },
            },
        )

    def test_nav_search_filters_groups_shows_empty_hint_and_restores_without_losing_panel_state(self):
        run_app_js_scenario(
            """
            const search = h.doc.getElementById("toolsNavSearchInput");
            const empty = h.doc.getElementById("toolsNavEmpty");
            const btn = (tab) => h.doc.querySelector(`.tools-tab-btn[data-tools-tab="${tab}"]`);
            const allButtons = () => Array.from(h.doc.querySelectorAll(".tools-tab-btn[data-tools-tab]"));
            const groups = () => Array.from(h.doc.querySelectorAll(".tools-nav-group"));
            const visibleTabs = () => allButtons().filter((el) => !el.hidden).map((el) => el.dataset.toolsTab);
            const visibleGroups = () => groups().map((el) => !el.hidden);
            const visiblePanels = () => Array.from(h.doc.querySelectorAll(".tools-tab-panel[data-tools-panel]"))
              .filter((el) => !el.hidden)
              .map((el) => el.dataset.toolsPanel);
            const typeQuery = (value) => {
              search.value = value;
              search.dispatchEvent(new h.DomEvent("input", { bubbles: true }));
            };

            h.clickElement(h.doc.getElementById("openToolsBtn"));
            await h.flushMicrotasks(12);
            h.clickElement(btn("web"));
            await h.flushMicrotasks(16);
            const keyInput = h.doc.getElementById("webToolsApiKeyInput");
            keyInput.value = "sk-draft-key-12345678";

            typeQuery("mcp");
            h.assert.deepStrictEqual(visibleTabs(), ["mcp"]);
            h.assert.deepStrictEqual(visibleGroups(), [false, true, false]);
            h.assert.strictEqual(empty.hidden, true);
            h.assert.deepStrictEqual(visiblePanels(), ["web"], "搜索过滤不得切换右侧面板");
            h.assert.ok(h.doc.querySelector(".tools-tab-btn.active").dataset.toolsTab === "web");
            h.assert.strictEqual(keyInput.value, "sk-draft-key-12345678", "搜索过滤不得清空未保存表单");

            typeQuery("通用");
            h.assert.deepStrictEqual(visibleTabs(), ["builtin", "web", "compaction"]);
            h.assert.deepStrictEqual(visibleGroups(), [true, false, false]);

            typeQuery("扩展");
            h.assert.deepStrictEqual(visibleTabs(), ["skills", "mcp"]);
            h.assert.deepStrictEqual(visibleGroups(), [false, true, false]);

            typeQuery("SKILLS");
            h.assert.deepStrictEqual(visibleTabs(), ["skills"]);

            typeQuery("zzzz-not-found");
            h.assert.deepStrictEqual(visibleTabs(), []);
            h.assert.deepStrictEqual(visibleGroups(), [false, false, false]);
            h.assert.strictEqual(empty.hidden, false);
            h.assert.ok(empty.textContent.includes("无匹配设置"));
            h.assert.deepStrictEqual(visiblePanels(), ["web"]);

            typeQuery("");
            h.assert.deepStrictEqual(visibleTabs(), ["builtin", "web", "compaction", "skills", "mcp", "about"]);
            h.assert.deepStrictEqual(visibleGroups(), [true, true, true]);
            h.assert.strictEqual(empty.hidden, true);
            h.assert.deepStrictEqual(visiblePanels(), ["web"]);
            h.assert.strictEqual(keyInput.value, "sk-draft-key-12345678");

            h.assert.strictEqual(allButtons().length, 6);
            h.assert.ok(allButtons().every((el) => el.tabIndex === 0), "导航项必须保持键盘可达");
            """,
            initial_state=_base_state(),
            mock_routes={
                "GET /api/web-tools/config": {
                    "configured": True,
                    "key_preview": "sk-****wxyz",
                    "effective": True,
                },
            },
        )

    def test_modal_escape_backdrop_and_close_keep_last_group_and_reset_search(self):
        run_app_js_scenario(
            """
            const modal = h.doc.getElementById("toolsModal");
            const search = h.doc.getElementById("toolsNavSearchInput");
            const btn = (tab) => h.doc.querySelector(`.tools-tab-btn[data-tools-tab="${tab}"]`);
            const activeTabs = () => Array.from(h.doc.querySelectorAll(".tools-tab-btn[data-tools-tab].active")).map((el) => el.dataset.toolsTab);
            const visibleTabs = () => Array.from(h.doc.querySelectorAll(".tools-tab-btn[data-tools-tab]"))
              .filter((el) => !el.hidden)
              .map((el) => el.dataset.toolsTab);

            h.clickElement(h.doc.getElementById("openToolsBtn"));
            await h.flushMicrotasks(12);
            h.clickElement(btn("skills"));
            await h.flushMicrotasks(12);
            search.value = "skills";
            search.dispatchEvent(new h.DomEvent("input", { bubbles: true }));
            h.assert.deepStrictEqual(visibleTabs(), ["skills"]);

            h.doc.dispatchEvent(new h.DomEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
            h.assert.strictEqual(modal.hidden, true, "ESC 必须关闭设置弹窗");

            h.clickElement(h.doc.getElementById("openToolsBtn"));
            await h.flushMicrotasks(12);
            h.assert.strictEqual(modal.hidden, false);
            h.assert.deepStrictEqual(activeTabs(), ["skills"], "重新打开必须恢复上次打开的分组");
            h.assert.strictEqual(h.doc.querySelector('.tools-tab-panel[data-tools-panel="skills"]').hidden, false);
            h.assert.strictEqual(search.value, "", "重新打开应清空上次搜索关键词");
            h.assert.deepStrictEqual(visibleTabs(), ["builtin", "web", "compaction", "skills", "mcp", "about"]);

            h.clickElement(btn("mcp"));
            await h.flushMicrotasks(12);
            h.clickElement(h.doc.getElementById("toolsModalBackdrop"));
            h.assert.strictEqual(modal.hidden, true, "点击遮罩必须关闭设置弹窗");

            h.clickElement(h.doc.getElementById("openToolsBtn"));
            await h.flushMicrotasks(12);
            h.assert.deepStrictEqual(activeTabs(), ["mcp"]);
            h.assert.strictEqual(h.doc.querySelector('.tools-tab-panel[data-tools-panel="mcp"]').hidden, false);

            h.clickElement(h.doc.getElementById("toolsModalClose"));
            h.assert.strictEqual(modal.hidden, true, "关闭按钮必须关闭设置弹窗");
            """,
            initial_state=_base_state(),
            mock_routes={
                "GET /api/skills": {"skills": [], "global_dir": "~/.agents/skills", "project_dir": "C:/demo/workspace/skills"},
                "GET /api/mcp": {"servers": [], "config_file": "~/.astra/mcp.json"},
            },
        )

    def test_builtin_panel_bypass_default_still_requires_confirmation(self):
        run_app_js_scenario(
            """
            const modal = h.doc.getElementById("toolsModal");
            const confirmModal = h.doc.getElementById("permissionConfirmModal");
            const autoBtn = h.doc.getElementById("defaultPermAutoBtn");
            const bypassBtn = h.doc.getElementById("defaultPermBypassBtn");
            const securityNote = h.doc.getElementById("securityNote");
            const isActive = (el) => el.classList.contains("active") || el.getAttribute("aria-pressed") === "true";
            const putCalls = [];
            h.setRoute("PUT /api/permissions/default", (_url, options) => {
              const body = JSON.parse((options && options.body) || "{}");
              putCalls.push(body);
              return { default_permission_mode: body.default_permission_mode };
            });

            h.clickElement(h.doc.getElementById("openToolsBtn"));
            await h.flushMicrotasks(12);
            h.assert.strictEqual(modal.hidden, false);
            h.assert.strictEqual(isActive(autoBtn), true);
            h.assert.strictEqual(isActive(bypassBtn), false);
            const autoNote = securityNote.textContent;
            h.assert.ok(autoNote.includes("127.0.0.1"));

            h.clickElement(bypassBtn);
            h.assert.strictEqual(confirmModal.hidden, false, "切换默认 Bypass 必须先弹二次确认");
            h.assert.strictEqual(putCalls.length, 0);
            h.clickElement(h.doc.getElementById("permissionConfirmCancelBtn"));
            h.assert.strictEqual(confirmModal.hidden, true);
            h.assert.strictEqual(isActive(autoBtn), true);
            h.assert.strictEqual(isActive(bypassBtn), false);
            h.assert.strictEqual(putCalls.length, 0);
            h.assert.strictEqual(securityNote.textContent, autoNote);

            h.clickElement(bypassBtn);
            h.assert.strictEqual(confirmModal.hidden, false);
            h.clickElement(h.doc.getElementById("permissionConfirmApproveBtn"));
            await h.flushMicrotasks(12);
            h.assert.strictEqual(confirmModal.hidden, true);
            h.assert.strictEqual(putCalls.length, 1);
            h.assert.deepStrictEqual(putCalls[0], { default_permission_mode: "bypass", confirmed: true });
            h.assert.strictEqual(isActive(bypassBtn), true);
            h.assert.strictEqual(isActive(autoBtn), false);
            h.assert.strictEqual(securityNote.textContent, autoNote, "安全提示继续展示工作目录边界说明");
            h.assert.strictEqual(securityNote.hidden, false);
            h.assert.strictEqual(h.doc.getElementById("toolsTabBuiltin").hidden, false, "确认后设置仍停留在内置工具面板");
            h.assert.strictEqual(h.doc.getElementById("toolList").children.length, 3);
            h.assert.strictEqual(h.doc.getElementById("toolsModalWorkspace").textContent, "C:/demo/workspace");

            h.clickElement(autoBtn);
            await h.flushMicrotasks(12);
            h.assert.strictEqual(putCalls.length, 2);
            h.assert.deepStrictEqual(putCalls[1], { default_permission_mode: "auto", confirmed: false });
            h.assert.strictEqual(isActive(autoBtn), true);
            """,
            initial_state=_base_state(
                tools=[
                    {"name": "read_file", "description": "读取"},
                    {"name": "write_file", "description": "写入"},
                    {"name": "web_search", "description": "搜索"},
                ],
            ),
        )

    def test_compaction_panel_toggle_modes_presets_and_preview_still_work(self):
        run_app_js_scenario(
            """
            const btn = (tab) => h.doc.querySelector(`.tools-tab-btn[data-tools-tab="${tab}"]`);
            h.clickElement(h.doc.getElementById("openToolsBtn"));
            await h.flushMicrotasks(12);
            h.clickElement(btn("compaction"));
            await h.flushMicrotasks(12);

            const enabled = h.doc.getElementById("compactionEnabledInput");
            const ratioRadio = h.doc.getElementById("compactionModeRatio");
            const tokensRadio = h.doc.getElementById("compactionModeTokens");
            const ratioInput = h.doc.getElementById("compactionRatioInput");
            const tokensInput = h.doc.getElementById("compactionTokensInput");
            const preview = h.doc.getElementById("compactionPreviewText");
            const label = h.doc.getElementById("compactionEnabledLabel");

            h.assert.strictEqual(enabled.checked, true);
            h.assert.strictEqual(ratioRadio.checked, true);
            h.assert.strictEqual(tokensRadio.checked, false);
            h.assert.strictEqual(ratioInput.value, "50");
            h.assert.strictEqual(label.textContent, "已开启");
            h.assert.ok(preview.textContent.includes("50%"), preview.textContent);

            tokensRadio.checked = true;
            ratioRadio.checked = false;
            tokensRadio.dispatchEvent(new h.DomEvent("change", { bubbles: true }));
            tokensInput.value = "128000";
            tokensInput.dispatchEvent(new h.DomEvent("input", { bubbles: true }));
            h.assert.ok(preview.textContent.includes("128K"), preview.textContent);

            const preset = h.doc.querySelector('.compaction-preset-btn[data-tokens="512000"]');
            h.clickElement(preset);
            h.assert.strictEqual(tokensRadio.checked, true);
            h.assert.strictEqual(tokensInput.value, "512000");
            h.assert.ok(preview.textContent.includes("512K"), preview.textContent);

            enabled.checked = false;
            enabled.dispatchEvent(new h.DomEvent("change", { bubbles: true }));
            h.assert.strictEqual(label.textContent, "已关闭");
            h.assert.ok(preview.textContent.includes("自动压缩已关闭"), preview.textContent);

            const putCalls = [];
            h.setRoute("PUT /api/compaction/config", (_url, options) => {
              const body = JSON.parse((options && options.body) || "{}");
              putCalls.push(body);
              return { compaction_config: { ...body } };
            });
            h.doc.getElementById("compactionConfigForm")
              .dispatchEvent(new h.DomEvent("submit", { bubbles: true, cancelable: true }));
            await h.flushMicrotasks(12);
            h.assert.strictEqual(putCalls.length, 1);
            h.assert.deepStrictEqual(putCalls[0], {
              enabled: false,
              mode: "tokens",
              ratio_percent: 50,
              max_tokens: 512000,
            });
            """,
            initial_state=_base_state(),
        )


if __name__ == "__main__":
    unittest.main()

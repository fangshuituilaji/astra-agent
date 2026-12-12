"""前端 Markdown 渲染器语法、边界条件与 XSS 安全测试。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


ROOT = Path(__file__).resolve().parents[1]
MARKDOWN_JS = ROOT / "static" / "markdown.js"
NODE_BIN = shutil.which("node")


def run_markdown_js(cases: list[str]) -> list[str]:
    """通过 Node.js 直接执行 static/markdown.js 并返回渲染结果。"""
    script = (
        "const fs = require('fs');\n"
        f"const mod = require({json.dumps(str(MARKDOWN_JS))});\n"
        "const inputs = JSON.parse(fs.readFileSync(0, 'utf8'));\n"
        "const outputs = inputs.map((text) => mod.renderMarkdown(text));\n"
        "process.stdout.write(JSON.stringify(outputs));\n"
    )
    proc = subprocess.run(
        [NODE_BIN, "-e", script],
        input=json.dumps(cases, ensure_ascii=False),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=15,
    )
    return json.loads(proc.stdout)


class MarkdownStaticIntegrationTests(unittest.TestCase):
    def test_static_markdown_asset_and_html_wiring(self):
        app = create_app(settings=Settings(), model=None)
        with TestClient(app) as client:
            index_resp = client.get("/")
            self.assertEqual(index_resp.status_code, 200)
            self.assertEqual(index_resp.headers.get("cache-control"), "no-store")

            expected_versions = {
                name: hashlib.sha256((ROOT / "static" / name).read_bytes()).hexdigest()[:12]
                for name in ("styles.css", "markdown.js", "app.js")
            }
            md_script = (
                f'<script src="/static/markdown.js?v={expected_versions["markdown.js"]}"></script>'
            )
            app_script = (
                f'<script src="/static/app.js?v={expected_versions["app.js"]}"></script>'
            )
            css_link = (
                f'<link rel="stylesheet" href="/static/styles.css?v={expected_versions["styles.css"]}">'
            )
            self.assertIn(css_link, index_resp.text)
            self.assertIn(md_script, index_resp.text)
            self.assertIn(app_script, index_resp.text)
            self.assertLess(
                index_resp.text.index(md_script),
                index_resp.text.index(app_script),
            )

            md_resp = client.get(
                f'/static/markdown.js?v={expected_versions["markdown.js"]}'
            )
            self.assertEqual(md_resp.status_code, 200)
            self.assertEqual(md_resp.headers.get("cache-control"), "no-store")
            self.assertIn("MyAgentMarkdown", md_resp.text)

            app_js_resp = client.get(
                f'/static/app.js?v={expected_versions["app.js"]}'
            )
            self.assertEqual(app_js_resp.status_code, 200)
            self.assertEqual(app_js_resp.headers.get("cache-control"), "no-store")
            app_js = app_js_resp.text
            self.assertIn("renderAssistantMarkdown", app_js)
            self.assertIn("window.MyAgentMarkdown", app_js)
            # 用户消息仍使用 textContent 纯文本展示
            self.assertRegex(
                app_js,
                r'function addUserMessage\(text, timestamp\)\s*\{\s*'
                r'appendMessage\("user", \(content\) => \{\s*'
                r'const body = document\.createElement\("div"\);\s*'
                r'body\.className = "text";\s*'
                r'body\.textContent = text;',
            )

            css_resp = client.get(
                f'/static/styles.css?v={expected_versions["styles.css"]}'
            )
            self.assertEqual(css_resp.status_code, 200)
            self.assertEqual(css_resp.headers.get("cache-control"), "no-store")
            self.assertIn(".text.markdown", css_resp.text)
            self.assertIn(".md-table-wrap", css_resp.text)
            self.assertRegex(css_resp.text, r"\.text\s*\{[^}]*user-select:\s*text")
            self.assertRegex(css_resp.text, r"\.tool-body\s*\{[^}]*user-select:\s*text")
            self.assertRegex(css_resp.text, r"\.thinking-body\s*\{[^}]*user-select:\s*text")


@unittest.skipUnless(NODE_BIN, "未检测到 node，跳过 JS 渲染单元测试")
class MarkdownRendererTests(unittest.TestCase):
    def render(self, text: str) -> str:
        return run_markdown_js([text])[0]

    def test_headings_paragraphs_and_hr(self):
        md = "# 一级标题\n\n## 二级标题 ##\n\n#不是标题\n第一行\n第二行\n\n---"
        html = self.render(md)
        self.assertIn("<h1>一级标题</h1>", html)
        self.assertIn("<h2>二级标题</h2>", html)
        self.assertIn("<p>#不是标题<br>第一行<br>第二行</p>", html)
        self.assertIn("<hr>", html)

    def test_inline_emphasis_and_identifier_safety(self):
        md = (
            "这是**「加粗」**、__双下划线加粗__、*斜体*、***粗斜体***、~~删除线~~、"
            "**嵌套 *斜体***、_词边界斜体_，以及标识符 draw_framework.py、"
            "foo__bar__baz、`__pycache__` 和 ~$report.docx。"
        )
        html = self.render(md)
        self.assertIn("<strong>「加粗」</strong>", html)
        self.assertIn("<strong>双下划线加粗</strong>", html)
        self.assertIn("<em>斜体</em>", html)
        self.assertIn("<strong><em>粗斜体</em></strong>", html)
        self.assertIn("<del>删除线</del>", html)
        self.assertIn("<strong>嵌套 <em>斜体</em></strong>", html)
        self.assertIn("<em>词边界斜体</em>", html)
        # 标识符内部下划线、反引号内双下划线与单个 ~ 不应误解析
        self.assertIn("draw_framework.py", html)
        self.assertNotIn("<em>framework</em>", html)
        self.assertIn("foo__bar__baz", html)
        self.assertNotIn("<strong>bar</strong>", html)
        self.assertIn("<code>__pycache__</code>", html)
        self.assertIn("~$report.docx", html)

    def test_inline_and_fenced_code(self):
        md = (
            "路径 `C:\\Users\\21526\\Desktop\\本地任务` 与多反引号 ``a `b` *c* <tag>``。\n\n"
            "```python\n"
            "x = 1 < 2 and 3 > 1\n"
            "print('<script>alert(1)</script>')\n"
            "```\n\n"
            "```evil\" onclick=\"alert(1)\n"
            "safe\n"
            "```"
        )
        html = self.render(md)
        self.assertIn("<code>C:\\Users\\21526\\Desktop\\本地任务</code>", html)
        self.assertIn("<code>a `b` *c* &lt;tag&gt;</code>", html)
        self.assertIn('<span class="md-code-lang">python</span>', html)
        self.assertIn('<code class="language-python">', html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        # 非法语言名应被忽略，不得注入属性
        self.assertNotIn("onclick=", html)

    def test_table_with_alignment_and_pipe_inside_code(self):
        md = (
            "| 文件 | 大小 | 说明 |\n"
            "|:---|---:|:---:|\n"
            "| `科研Agent全景清单.md` | 37 KB | 支持 `a | b` 与 \\| 竖线 |\n"
            "| `~$锁文件.docx` | 162 B |\n"
        )
        html = self.render(md)
        self.assertIn('<div class="md-table-wrap"><table>', html)
        self.assertIn('<th style="text-align:left">文件</th>', html)
        self.assertIn('<th style="text-align:right">大小</th>', html)
        self.assertIn('<th style="text-align:center">说明</th>', html)
        self.assertIn("<code>a | b</code>", html)
        self.assertIn("与 | 竖线", html)
        # 缺列行补齐空 td
        self.assertIn(
            '<tr><td style="text-align:left"><code>~$锁文件.docx</code></td>'
            '<td style="text-align:right">162 B</td>'
            '<td style="text-align:center"></td></tr>',
            html,
        )

    def test_nested_lists_and_ordered_start(self):
        md = (
            "- `.agents/skills/`: 8 个技能包\n"
            "- `_ppt_work/`: PPT 工作区：\n"
            "  - 脚本：`deck.py`\n"
            "\t- Tab 缩进子项\n"
            "    - 三级嵌套\n"
            "\n"
            "3. 第三步\n"
            "4. 第四步\n"
        )
        html = self.render(md)
        self.assertIn("<ul><li><code>.agents/skills/</code>", html)
        self.assertIn(
            "<ul><li>脚本：<code>deck.py</code></li>"
            "<li>Tab 缩进子项<ul><li>三级嵌套</li></ul></li></ul>",
            html,
        )
        self.assertIn('<ol start="3"><li>第三步</li><li>第四步</li></ol>', html)

    def test_blockquote_supports_nested_blocks(self):
        md = (
            "> 注意：两个 `~$` 开头的是锁文件。\n"
            ">\n"
            "> - 建议先检查 Word\n"
            "> - 确认后再删除\n"
        )
        html = self.render(md)
        self.assertIn("<blockquote>", html)
        self.assertIn("<code>~$</code>", html)
        self.assertIn("<ul><li>建议先检查 Word</li><li>确认后再删除</li></ul>", html)

    def test_links_and_xss_protection(self):
        cases = [
            "[安全链接](https://example.com/a(b)?x=1&y=2)",
            "<https://example.com/auto>",
            "[邮件](mailto:user@example.com)",
            "[JS协议](javascript:alert(1))",
            "[大写JS](JaVaScRiPt:alert(1))",
            "[Data协议](data:text/html,<script>alert(1)</script>)",
            "<script>alert('xss')</script>",
            '<img src=x onerror="alert(1)">',
            '<a href="javascript:alert(1)">raw</a>',
            '[属性注入](https://example.com" onclick="alert(1))',
        ]
        results = run_markdown_js(cases)

        self.assertIn(
            '<a href="https://example.com/a(b)?x=1&amp;y=2" target="_blank" rel="noopener noreferrer">安全链接</a>',
            results[0],
        )
        self.assertIn(
            '<a href="https://example.com/auto" target="_blank" rel="noopener noreferrer">https://example.com/auto</a>',
            results[1],
        )
        self.assertIn('href="mailto:user@example.com"', results[2])

        # 所有危险用例都只能是纯 <p> 转义文本，不得出现任何可执行标签或链接
        for dangerous_html in results[3:]:
            self.assertTrue(
                dangerous_html.startswith("<p>") and dangerous_html.endswith("</p>"),
                dangerous_html,
            )
            inner = dangerous_html[3:-4]
            self.assertNotIn("<", inner)
            self.assertNotIn(">", inner)
            self.assertNotIn("<script", dangerous_html.lower())
            self.assertNotIn("<img", dangerous_html.lower())
            self.assertNotIn("<a ", dangerous_html.lower())
            self.assertNotIn('href="javascript:', dangerous_html.lower())

    def test_deep_nesting_does_not_overflow_stack(self):
        deep_quotes = "> " * 40 + "内容"
        deep_stars = "**" * 40 + "内容" + "**" * 40
        out = run_markdown_js([deep_quotes, deep_stars])
        self.assertIn("内容", out[0])
        self.assertIn("内容", out[1])

    def test_real_world_deepseek_reply_with_code_inside_bold_and_lists(self):
        md = (
            "我按你的要求查找并尝试读取 `AGENTS.md`，但**该文件在当前工作目录中不存在**。\n\n"
            "1. 有 `.agents` 目录、2 个 `~$` 临时文件，**没有 `AGENTS.md`**。\n"
            "2. 执行 `dir /s /b *AGENTS*` 只匹配到 `.agents` 目录本身。\n\n"
            "- 总结例如 `.agents/skills/<名称>/SKILL.md`，请指定名称；\n"
            "- 如果 `AGENTS.md` 放在其他位置，请提供完整路径。"
        )
        html = self.render(md)
        self.assertIn("<strong>该文件在当前工作目录中不存在</strong>", html)
        self.assertIn("<strong>没有 <code>AGENTS.md</code></strong>", html)
        self.assertIn("<code>dir /s /b *AGENTS*</code>", html)
        self.assertIn("<code>.agents/skills/&lt;名称&gt;/SKILL.md</code>", html)
        self.assertIn("<ol><li>", html)
        self.assertIn("<ul><li>", html)


if __name__ == "__main__":
    unittest.main()

"""验证 prototypes/context-window 三版上下文窗口 Demo 的结构、资源引用与脚本语法。"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PROTO_DIR = ROOT / "prototypes" / "context-window"

EXPECTED_FILES = (
    "index.html",
    "base.css",
    "shared.js",
    "a-ring.html",
    "b-pill.html",
    "c-rail.html",
)

DEMO_PAGES = ("a-ring.html", "b-pill.html", "c-rail.html")


class ContextWindowDemoTests(unittest.TestCase):
    def test_expected_files_exist_and_are_valid_utf8(self) -> None:
        for name in EXPECTED_FILES:
            path = PROTO_DIR / name
            self.assertTrue(path.is_file(), f"缺少原型文件：{path}")
            content = path.read_text(encoding="utf-8")
            self.assertGreater(len(content.strip()), 50, f"文件内容过短：{name}")

    def test_switcher_registers_all_three_demos(self) -> None:
        index_html = (PROTO_DIR / "index.html").read_text(encoding="utf-8")
        for demo_file in DEMO_PAGES:
            self.assertIn(f"./{demo_file}", index_html)
            self.assertTrue((PROTO_DIR / demo_file).is_file())
        for pct in ("18", "34", "76", "93"):
            self.assertIn(f'data-pct="{pct}"', index_html)
        for limit in ("128000", "200000", "1000000"):
            self.assertIn(f'data-limit="{limit}"', index_html)

    def test_relative_asset_links_exist(self) -> None:
        asset_re = re.compile(r'(?:src|href)="(\./[^"]+)"')
        for name in DEMO_PAGES:
            html = (PROTO_DIR / name).read_text(encoding="utf-8")
            refs = asset_re.findall(html)
            self.assertTrue(refs, f"{name} 未引用任何本地资源")
            for rel in refs:
                target = (PROTO_DIR / rel).resolve()
                self.assertTrue(target.is_file(), f"{name} 引用的资源不存在：{rel}")

    def test_demo_variants_mount_distinct_ui_hooks(self) -> None:
        seen_variants: set[str] = set()
        for name in DEMO_PAGES:
            html = (PROTO_DIR / name).read_text(encoding="utf-8")
            match = re.search(r'window\.CTX_VARIANT\s*=\s*"([abc])"', html)
            self.assertIsNotNone(match, f"{name} 缺少 window.CTX_VARIANT 声明")
            seen_variants.add(match.group(1))
            self.assertIn("window.CtxDemo.mount", html)
        self.assertEqual(seen_variants, {"a", "b", "c"})

    def test_javascript_syntax_with_node_if_available(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("当前环境未安装 node")

        shared_js = PROTO_DIR / "shared.js"
        res = subprocess.run([node, "--check", str(shared_js)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"shared.js 语法检查失败：{res.stderr}")

        script_re = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.DOTALL)
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("index.html", *DEMO_PAGES):
                html = (PROTO_DIR / name).read_text(encoding="utf-8")
                scripts = script_re.findall(html)
                self.assertTrue(scripts, f"{name} 缺少内联脚本")
                for idx, code in enumerate(scripts):
                    tmp_js = Path(tmp) / f"{name}.{idx}.js"
                    tmp_js.write_text(code, encoding="utf-8")
                    check = subprocess.run([node, "--check", str(tmp_js)], capture_output=True, text=True)
                    self.assertEqual(
                        check.returncode,
                        0,
                        f"{name} 内联脚本 #{idx} 语法错误：{check.stderr}",
                    )


if __name__ == "__main__":
    unittest.main()

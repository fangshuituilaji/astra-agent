from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
STYLES_PATH = ROOT / "static" / "styles.css"
INDEX_HTML_PATH = ROOT / "static" / "index.html"
APP_JS_PATH = ROOT / "static" / "app.js"
MARKDOWN_JS_PATH = ROOT / "static" / "markdown.js"
KATEX_CSS_PATH = ROOT / "static" / "vendor" / "katex" / "katex.min.css"
FONTS_DIR = ROOT / "static" / "vendor" / "fonts"
SCRIPT_PATH = ROOT / "tools" / "extract_claude_fonts.py"

STYLES = STYLES_PATH.read_text(encoding="utf-8")
INDEX_HTML = INDEX_HTML_PATH.read_text(encoding="utf-8")
APP_JS = APP_JS_PATH.read_text(encoding="utf-8")
MARKDOWN_JS = MARKDOWN_JS_PATH.read_text(encoding="utf-8")

FONT_OUTPUTS = {
    "anthropic-sans-roman-var.woff2": "AnthropicInterface-Variable-",
    "anthropic-sans-italic-var.woff2": "AnthropicInterface-Italic-Variable-",
    "anthropic-mono-roman.woff2": "AnthropicMono-Roman-Web",
}
BODY_FONT_STACK = (
    '"Anthropic Sans", "PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", '
    '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
)
FULL_MONO_STACK = (
    '"Anthropic Mono", ui-monospace, SFMono-Regular, Consolas, '
    '"Cascadia Mono", monospace'
)
SHORTHAND_PREFIX = re.compile(r"^(?:\d{3}\s+)?\d+(?:\.\d+)?px(?:\/[\d.]+)?$")


def fonts_module():
    from tools import extract_claude_fonts

    return extract_claude_fonts


def strip_css_comments(css: str) -> str:
    return re.sub(r"/\*[\s\S]*?\*/", "", css)


def parse_declarations(body: str) -> dict[str, str]:
    declarations: dict[str, str] = {}
    for part in body.split(";"):
        if ":" in part:
            key, value = part.split(":", 1)
            declarations[key.strip()] = " ".join(value.split())
    return declarations


def iter_css_rules(css: str):
    cleaned = strip_css_comments(css)
    for match in re.finditer(r"([^{}]+)\{([^{}]+)\}", cleaned):
        selector = " ".join(match.group(1).split())
        yield selector, parse_declarations(match.group(2))


def leading_font_faces(css: str) -> tuple[list[dict[str, str]], str]:
    text = strip_css_comments(css).lstrip()
    position = 0
    faces: list[dict[str, str]] = []
    while True:
        match = re.match(r"@font-face\s*\{([^}]*)\}\s*", text[position:])
        if not match:
            break
        faces.append(parse_declarations(match.group(1)))
        position += match.end()
    return faces, text[position:]


def fake_woff2(tag: str) -> bytes:
    return b"wOF2" + tag.encode("utf-8") + b"\x00" * 24


def make_asar_header(files: dict[str, bytes]) -> tuple[bytes, bytes]:
    root: dict = {"files": {}}
    offset = 0
    payload = bytearray()
    for name, data in files.items():
        node = root
        parts = name.split("/")
        for part in parts[:-1]:
            node = node["files"].setdefault(part, {"files": {}})
        node["files"][parts[-1]] = {"size": len(data), "offset": str(offset)}
        offset += len(data)
        payload.extend(data)
    raw = json.dumps(root, separators=(",", ":")).encode("utf-8")
    padded = (len(raw) + 3) & ~3
    payload_size = 4 + padded
    header_pickle_size = 4 + payload_size
    prefix = struct.pack("<4I", 4, header_pickle_size, payload_size, len(raw))
    return prefix + raw + b"\x00" * (padded - len(raw)), bytes(payload)


def write_asar(path: Path, files: dict[str, bytes]) -> Path:
    header, payload = make_asar_header(files)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + payload)
    return path


def standard_asar_files() -> dict[str, bytes]:
    return {
        ".vite/renderer/main_window/assets/AnthropicInterface-Variable-AAA111.woff2": fake_woff2("roman"),
        ".vite/renderer/main_window/assets/AnthropicInterface-Italic-Variable-BBB222.woff2": fake_woff2("italic"),
        "resources/frame/runtime/_runtime/AnthropicMono-Roman-Web.49b8b95c.woff2": fake_woff2("mono"),
    }


class TypographyStylesheetTests(unittest.TestCase):
    def test_top_font_faces_declare_local_anthropic_fonts(self):
        faces, remainder = leading_font_faces(STYLES)
        self.assertEqual(len(faces), 3, "styles.css 顶部必须连续声明 3 个 @font-face")
        self.assertTrue(
            remainder.lstrip().startswith(":root"),
            "@font-face 之后应直接进入原有 :root 样式",
        )

        roman, italic, mono = faces
        self.assertEqual(roman["font-family"], '"Anthropic Sans"')
        self.assertEqual(
            roman["src"],
            'url("/static/vendor/fonts/anthropic-sans-roman-var.woff2") format("woff2")',
        )
        self.assertEqual(roman["font-weight"], "300 800")
        self.assertEqual(roman["font-style"], "normal")
        self.assertEqual(roman["font-display"], "swap")
        self.assertEqual(roman["font-feature-settings"], '"dlig" 0, "pnum" 1')

        self.assertEqual(italic["font-family"], '"Anthropic Sans"')
        self.assertEqual(
            italic["src"],
            'url("/static/vendor/fonts/anthropic-sans-italic-var.woff2") format("woff2")',
        )
        self.assertEqual(italic["font-weight"], "300 800")
        self.assertEqual(italic["font-style"], "italic")
        self.assertEqual(italic["font-display"], "swap")
        self.assertEqual(italic["font-feature-settings"], '"dlig" 0, "pnum" 1')

        self.assertEqual(mono["font-family"], '"Anthropic Mono"')
        self.assertEqual(
            mono["src"],
            'url("/static/vendor/fonts/anthropic-mono-roman.woff2") format("woff2")',
        )
        self.assertEqual(mono["font-weight"], "400")
        self.assertEqual(mono["font-style"], "normal")
        self.assertEqual(mono["font-display"], "swap")

    def test_font_references_are_local_and_never_external(self):
        urls = re.findall(r'url\(["\']?([^"\')]+)["\']?\)', STYLES)
        self.assertEqual(
            urls,
            [
                "/static/vendor/fonts/anthropic-sans-roman-var.woff2",
                "/static/vendor/fonts/anthropic-sans-italic-var.woff2",
                "/static/vendor/fonts/anthropic-mono-roman.woff2",
            ],
        )
        for name, content in (
            ("styles.css", STYLES),
            ("index.html", INDEX_HTML),
            ("app.js", APP_JS),
            ("markdown.js", MARKDOWN_JS),
        ):
            lower = content.lower()
            for forbidden in (
                "@import",
                "fonts.googleapis",
                "fonts.gstatic",
                "use.typekit",
                "cdn.jsdelivr",
                "unpkg.com",
                "cdnjs.cloudflare.com",
                "data:font",
                "data:application/font",
                "woff2;base64",
            ):
                self.assertNotIn(forbidden, lower, f"{name} 不得包含外链或内联字体：{forbidden}")
        self.assertNotRegex(STYLES, r"https?://")
        self.assertNotIn("@import", STYLES)

    def test_preload_if_present_only_targets_primary_body_font(self):
        preloads = re.findall(r"<link\b[^>]*rel=[\"']preload[\"'][^>]*>", INDEX_HTML)
        font_preloads = [tag for tag in preloads if 'as="font"' in tag or "as='font'" in tag]
        for tag in font_preloads:
            href = re.search(r'href=["\']([^"\']+)["\']', tag)
            self.assertIsNotNone(href)
            self.assertEqual(
                href.group(1),
                "/static/vendor/fonts/anthropic-sans-roman-var.woff2",
            )
            self.assertIn('crossorigin', tag)

    def test_body_font_stack_uses_anthropic_sans_with_cjk_fallbacks(self):
        rules = dict(iter_css_rules(STYLES))
        body = rules["body"]
        self.assertEqual(body["font"], f"14px/1.6 {BODY_FONT_STACK}")
        stack = body["font"].split(" ", 1)[1]
        ordered = [
            '"Anthropic Sans"',
            '"PingFang SC"',
            '"Microsoft YaHei"',
            '"Noto Sans CJK SC"',
            "-apple-system",
            "BlinkMacSystemFont",
            '"Segoe UI"',
            "sans-serif",
        ]
        positions = [stack.index(token) for token in ordered]
        self.assertEqual(positions, sorted(positions))
        self.assertTrue(stack.endswith("sans-serif"))
        self.assertNotRegex(STYLES, r"(?<![\w-])(?:\"Google Sans\"|'Google Sans'|Google Sans|\"Inter\"|'Inter')(?![\w-])")
        controls = rules["button, input, textarea, select"]
        self.assertEqual(controls["font"], "inherit")

    def test_every_declared_font_family_is_unified(self):
        body_seen = 0
        mono_seen = 0
        mono_selectors: list[str] = []
        for selector, declarations in iter_css_rules(STYLES):
            if selector == "@font-face":
                continue
            for key in ("font", "font-family"):
                if key not in declarations:
                    continue
                value = declarations[key]
                if value == "inherit" or value.endswith(" inherit"):
                    continue
                if value == f"14px/1.6 {BODY_FONT_STACK}":
                    body_seen += 1
                    continue
                if "monospace" in value:
                    self.assertTrue(
                        value.endswith(FULL_MONO_STACK),
                        f"{selector} 的等宽字体栈未统一：{value}",
                    )
                    prefix = value[: -len(FULL_MONO_STACK)].strip()
                    if prefix:
                        self.assertRegex(prefix, SHORTHAND_PREFIX, f"{selector} 的等宽声明混入其他字体：{value}")
                    mono_seen += 1
                    mono_selectors.append(selector)
                    continue
                self.fail(f"{selector} 使用了未统一的字体声明：{key}: {value}")
        self.assertEqual(body_seen, 1)
        self.assertGreaterEqual(mono_seen, 26)
        self.assertEqual(STYLES.count("ui-monospace"), STYLES.count(FULL_MONO_STACK))
        self.assertEqual(STYLES.count(FULL_MONO_STACK), mono_seen)
        self.assertNotRegex(STYLES, r"Consolas,\s*monospace")
        for selector in (
            ".text.markdown code",
            ".text.markdown .md-code-lang",
            ".tool-name",
            ".tool-row code",
            ".ws-item-path",
            ".ws-custom-row input",
            ".detail-row .dir-detail",
            ".jobs-empty-hint code",
            ".skill-name",
            ".mcp-config-hint",
            ".tools-env-value",
        ):
            self.assertIn(selector, mono_selectors, f"{selector} 必须使用 Anthropic Mono 等宽栈")

    def test_katex_font_declarations_remain_untouched(self):
        katex_css = KATEX_CSS_PATH.read_text(encoding="utf-8")
        self.assertIn("@font-face{font-display:block;font-family:KaTeX_Main", katex_css)
        self.assertIn(".katex{font:normal 1.21em KaTeX_Main,math,Times New Roman,serif;", katex_css)
        self.assertIn("font-family:KaTeX_Typewriter", katex_css)
        self.assertNotIn("Anthropic", katex_css)
        self.assertNotIn("KaTeX_", STYLES)
        for selector, declarations in iter_css_rules(STYLES):
            if ".katex" in selector:
                self.assertNotIn("font", declarations, f"{selector} 不得覆盖 KaTeX 字体")
                self.assertNotIn("font-family", declarations, f"{selector} 不得覆盖 KaTeX 字体")
        katex_link = INDEX_HTML.index("/static/vendor/katex/katex.min.css")
        styles_link = INDEX_HTML.index("/static/styles.css")
        self.assertLess(katex_link, styles_link)

    def test_inline_assets_never_redeclare_fonts(self):
        for name, content in (("index.html", INDEX_HTML), ("app.js", APP_JS), ("markdown.js", MARKDOWN_JS)):
            self.assertNotIn("font-family", content, f"{name} 不应含内联字体声明")
            self.assertNotIn("@font-face", content, f"{name} 不应声名字体")
        self.assertNotIn("Google Sans", APP_JS)
        self.assertNotIn("Google Sans", MARKDOWN_JS)
        self.assertNotIn("Google Sans", INDEX_HTML)

    def test_static_route_serves_present_font_and_404s_missing_font(self):
        from fastapi.testclient import TestClient

        from app import main as main_module
        from app.config import Settings

        with tempfile.TemporaryDirectory() as tmp:
            static_dir = Path(tmp) / "static"
            fonts_dir = static_dir / "vendor" / "fonts"
            fonts_dir.mkdir(parents=True)
            (static_dir / "index.html").write_text("<!doctype html>", encoding="utf-8")
            (static_dir / "styles.css").write_text(STYLES, encoding="utf-8")
            (fonts_dir / "README.md").write_text("readme", encoding="utf-8")
            with mock.patch.object(main_module, "STATIC_DIR", static_dir):
                app = main_module.create_app(settings=Settings(), model=None)
                with TestClient(app) as client:
                    css_resp = client.get("/static/styles.css")
                    self.assertEqual(css_resp.status_code, 200)
                    self.assertIn("@font-face", css_resp.text)
                    for name in FONT_OUTPUTS:
                        missing = client.get(f"/static/vendor/fonts/{name}")
                        self.assertEqual(missing.status_code, 404)
                    for name in FONT_OUTPUTS:
                        (fonts_dir / name).write_bytes(fake_woff2(name))
                    for name in FONT_OUTPUTS:
                        present = client.get(f"/static/vendor/fonts/{name}")
                        self.assertEqual(present.status_code, 200)
                        self.assertEqual(present.content, fake_woff2(name))
                        self.assertEqual(present.headers.get("cache-control"), "no-store")


class FontExtractionScriptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.tool = fonts_module()

    def tearDown(self):
        self.temp.cleanup()

    def test_script_exists_is_importable_and_exposes_cli_options(self):
        self.assertTrue(SCRIPT_PATH.is_file(), "缺少本地提取脚本 tools/extract_claude_fonts.py")
        self.assertEqual(self.tool.DEFAULT_DEST, FONTS_DIR)
        for attr in ("extract_fonts", "detect_asar_paths", "resolve_source", "select_font_entries", "main"):
            self.assertTrue(callable(getattr(self.tool, attr, None)), f"提取脚本缺少可测试入口 {attr}")
        source = SCRIPT_PATH.read_text(encoding="utf-8")
        for hardcoded in ("20.3155", "pzs8sxrjxfjjc", "C:/Users", "C:\\Users"):
            self.assertNotIn(hardcoded, source, "提取脚本不得写死本机版本或路径")
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "--help"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--source", proc.stdout)
        self.assertIn("--dest", proc.stdout)

    def test_extract_from_synthetic_asar_prefers_main_window_and_skips_no_grade(self):
        files = {
            ".vite/renderer/main_window/assets/AnthropicInterface-Variable-AAA111.woff2": fake_woff2("main-roman"),
            ".vite/renderer/about_window/assets/AnthropicInterface-Variable-OTHER.woff2": fake_woff2("about-roman"),
            ".vite/renderer/main_window/assets/AnthropicInterface-Variable-CCC-no-grade.woff2": fake_woff2("main-nograde"),
            ".vite/renderer/main_window/assets/AnthropicInterface-Italic-Variable-BBB222.woff2": fake_woff2("main-italic"),
            ".vite/renderer/about_window/assets/AnthropicInterface-Italic-Variable-OTHER.woff2": fake_woff2("about-italic"),
            "resources/frame/runtime/_runtime/AnthropicInterface-Variable-26-348-1-1.12e5395c.woff2": fake_woff2("runtime-roman"),
            "resources/frame/runtime/_runtime/AnthropicInterface-Italic-Variable-26-348-1-1.49fd1358.woff2": fake_woff2("runtime-italic"),
            "resources/frame/runtime/_runtime/AnthropicInterface-Variable-26-348-1-no-grade.d72ba6f1.woff2": fake_woff2("runtime-nograde"),
            "resources/frame/runtime/_runtime/AnthropicMono-Roman-Web.49b8b95c.woff2": fake_woff2("mono"),
            "resources/frame/runtime/_runtime/AnthropicMono-Roman-Web-no-grade.deadbeef.woff2": fake_woff2("mono-nograde"),
            "resources/frame/runtime/_runtime/AnthropicSerif-Roman-Variable-26-179-2.ac9c19c7.woff2": fake_woff2("serif"),
            "resources/frame/runtime/_runtime/AnthropicSans-Roman-Web.1b75c8ee.woff2": fake_woff2("sans-web"),
        }
        asar = write_asar(self.root / "app.asar", files)
        out = self.root / "out"
        result = self.tool.extract_fonts(source=str(asar), dest=str(out))
        self.assertEqual({path.name for path in out.iterdir()}, set(FONT_OUTPUTS))
        self.assertEqual(
            (out / "anthropic-sans-roman-var.woff2").read_bytes(),
            fake_woff2("main-roman"),
        )
        self.assertEqual(
            (out / "anthropic-sans-italic-var.woff2").read_bytes(),
            fake_woff2("main-italic"),
        )
        self.assertEqual(
            (out / "anthropic-mono-roman.woff2").read_bytes(),
            fake_woff2("mono"),
        )
        self.assertTrue(
            result["anthropic-sans-roman-var.woff2"]["source"].endswith(
                ".vite/renderer/main_window/assets/AnthropicInterface-Variable-AAA111.woff2"
            )
        )
        self.assertEqual(result["anthropic-mono-roman.woff2"]["size"], len(fake_woff2("mono")))
        self.assertEqual(result["anthropic-mono-roman.woff2"]["path"], str(out / "anthropic-mono-roman.woff2"))

    def test_extract_falls_back_to_highest_non_no_grade_runtime_version(self):
        files = {
            "resources/frame/runtime/_runtime/AnthropicInterface-Variable-26-303-2.ef7fb763.woff2": fake_woff2("v303"),
            "resources/frame/runtime/_runtime/AnthropicInterface-Variable-26-348-1.6967a332.woff2": fake_woff2("v348-1"),
            "resources/frame/runtime/_runtime/AnthropicInterface-Variable-26-348-1-1.12e5395c.woff2": fake_woff2("v348-1-1"),
            "resources/frame/runtime/_runtime/AnthropicInterface-Variable-26-400-1-no-grade.aaaaaaaa.woff2": fake_woff2("v400-nograde"),
            "resources/frame/runtime/_runtime/AnthropicInterface-Italic-Variable-26-348-1.f.woff2": fake_woff2("italic-old"),
            "resources/frame/runtime/_runtime/AnthropicInterface-Italic-Variable-26-348-1-1.49fd1358.woff2": fake_woff2("italic-new"),
            "resources/frame/runtime/_runtime/AnthropicMono-Roman-Web.49b8b95c.woff2": fake_woff2("mono"),
        }
        asar = write_asar(self.root / "runtime.asar", files)
        out = self.root / "out"
        self.tool.extract_fonts(source=str(asar), dest=str(out))
        self.assertEqual((out / "anthropic-sans-roman-var.woff2").read_bytes(), fake_woff2("v348-1-1"))
        self.assertEqual((out / "anthropic-sans-italic-var.woff2").read_bytes(), fake_woff2("italic-new"))
        self.assertEqual((out / "anthropic-mono-roman.woff2").read_bytes(), fake_woff2("mono"))

    def test_extract_requires_all_three_fonts_and_leaves_destination_untouched_on_failure(self):
        files = {
            ".vite/renderer/main_window/assets/AnthropicInterface-Variable-AAA111.woff2": fake_woff2("roman"),
            ".vite/renderer/main_window/assets/AnthropicInterface-Italic-Variable-BBB222.woff2": fake_woff2("italic"),
        }
        asar = write_asar(self.root / "missing-mono.asar", files)
        out = self.root / "out"
        with self.assertRaises(self.tool.FontExtractionError) as ctx:
            self.tool.extract_fonts(source=str(asar), dest=str(out))
        self.assertIn("AnthropicMono-Roman-Web", str(ctx.exception))
        self.assertFalse(out.exists() and any(out.iterdir()))

        no_grade_only = write_asar(
            self.root / "nograde.asar",
            {
                ".vite/renderer/main_window/assets/AnthropicInterface-Variable-CCC-no-grade.woff2": fake_woff2("nograde"),
                ".vite/renderer/main_window/assets/AnthropicInterface-Italic-Variable-BBB222.woff2": fake_woff2("italic"),
                "resources/frame/runtime/_runtime/AnthropicMono-Roman-Web.49b8b95c.woff2": fake_woff2("mono"),
            },
        )
        with self.assertRaises(self.tool.FontExtractionError) as ctx:
            self.tool.extract_fonts(source=str(no_grade_only), dest=str(out))
        self.assertIn("AnthropicInterface-Variable", str(ctx.exception))
        self.assertFalse(out.exists() and any(out.iterdir()))

    def test_extract_rejects_invalid_asar_missing_source_and_non_woff2_payload(self):
        out = self.root / "out"
        junk = self.root / "junk.bin"
        junk.write_bytes(b"not an asar archive at all")
        with self.assertRaises(self.tool.FontExtractionError):
            self.tool.extract_fonts(source=str(junk), dest=str(out))
        with self.assertRaises(self.tool.FontExtractionError) as ctx:
            self.tool.extract_fonts(source=str(self.root / "absent.asar"), dest=str(out))
        self.assertIn("absent.asar", str(ctx.exception))

        empty_dir = self.root / "empty-resources"
        empty_dir.mkdir()
        with self.assertRaises(self.tool.FontExtractionError) as ctx:
            self.tool.extract_fonts(source=str(empty_dir), dest=str(out))
        self.assertIn("AnthropicInterface-Variable", str(ctx.exception))

        files = standard_asar_files()
        files[".vite/renderer/main_window/assets/AnthropicInterface-Variable-AAA111.woff2"] = b"not-woff2"
        bad_font = write_asar(self.root / "bad-font.asar", files)
        with self.assertRaises(self.tool.FontExtractionError) as ctx:
            self.tool.extract_fonts(source=str(bad_font), dest=str(out))
        self.assertIn("woff2", str(ctx.exception))
        self.assertFalse(out.exists() and any(out.iterdir()))

    def test_extract_overwrites_existing_files_idempotently_without_temp_leftovers(self):
        asar = write_asar(self.root / "app.asar", standard_asar_files())
        out = self.root / "nested" / "fonts"
        out.mkdir(parents=True)
        (out / "anthropic-sans-roman-var.woff2").write_bytes(b"stale")
        (out / "anthropic-mono-roman.woff2").write_bytes(b"stale")
        first = self.tool.extract_fonts(source=str(asar), dest=str(out))
        second = self.tool.extract_fonts(source=str(asar), dest=str(out))
        self.assertEqual(first, second)
        self.assertEqual({path.name for path in out.iterdir()}, set(FONT_OUTPUTS))
        self.assertEqual((out / "anthropic-sans-roman-var.woff2").read_bytes(), fake_woff2("roman"))
        self.assertEqual((out / "anthropic-mono-roman.woff2").read_bytes(), fake_woff2("mono"))

    def test_extract_from_resources_directory_and_app_bundle(self):
        resources = self.root / "resources"
        raw_files = standard_asar_files()
        for relative, data in raw_files.items():
            target = resources / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        (resources / "AnthropicInterface-Variable-CCC-no-grade.woff2").write_bytes(fake_woff2("nograde"))
        out = self.root / "out-dir"
        self.tool.extract_fonts(source=str(resources), dest=str(out))
        self.assertEqual((out / "anthropic-sans-roman-var.woff2").read_bytes(), fake_woff2("roman"))
        self.assertEqual((out / "anthropic-sans-italic-var.woff2").read_bytes(), fake_woff2("italic"))
        self.assertEqual((out / "anthropic-mono-roman.woff2").read_bytes(), fake_woff2("mono"))

        bundle = self.root / "Claude.app"
        write_asar(bundle / "Contents" / "Resources" / "app.asar", standard_asar_files())
        out_bundle = self.root / "out-bundle"
        self.tool.extract_fonts(source=str(bundle), dest=str(out_bundle))
        self.assertEqual({path.name for path in out_bundle.iterdir()}, set(FONT_OUTPUTS))

    def test_cli_main_reports_success_and_failure(self):
        asar = write_asar(self.root / "app.asar", standard_asar_files())
        out = self.root / "cli-out"
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = self.tool.main(["--source", str(asar), "--dest", str(out)])
        self.assertEqual(code, 0)
        self.assertIn("anthropic-sans-roman-var.woff2", stdout.getvalue())
        self.assertIn("anthropic-sans-italic-var.woff2", stdout.getvalue())
        self.assertIn("anthropic-mono-roman.woff2", stdout.getvalue())
        self.assertEqual({path.name for path in out.iterdir()}, set(FONT_OUTPUTS))

        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = self.tool.main(["--source", str(self.root / "missing.asar"), "--dest", str(self.root / "nope")])
        self.assertNotEqual(code, 0)
        self.assertIn("missing.asar", stderr.getvalue())

    def test_detect_sources_windows_and_macos_without_real_installation(self):
        win_program = self.root / "ProgramFiles"
        win_asar = write_asar(
            win_program / "WindowsApps" / "Claude_20.3155.1.0_x64__abc" / "app" / "resources" / "app.asar",
            standard_asar_files(),
        )
        local_app = self.root / "Local"
        local_asar = write_asar(
            local_app / "AnthropicClaude" / "app-9.8.7" / "resources" / "app.asar",
            standard_asar_files(),
        )
        detected = self.tool.detect_asar_paths(
            platform_name="win32",
            env={"ProgramFiles": str(win_program), "LOCALAPPDATA": str(local_app)},
            home=self.root / "home",
            msix_roots=[],
        )
        self.assertEqual(detected[0], win_asar.resolve())
        self.assertIn(local_asar.resolve(), detected)
        self.assertEqual(len(detected), 2)

        empty_program = self.root / "EmptyProgram"
        empty_program.mkdir()
        only_local = self.tool.detect_asar_paths(
            platform_name="win32",
            env={"ProgramFiles": str(empty_program), "LOCALAPPDATA": str(local_app)},
            home=self.root / "home",
            msix_roots=[],
        )
        self.assertEqual(only_local, [local_asar.resolve()])

        mac_system = self.root / "Applications"
        mac_asar = write_asar(
            mac_system / "Claude.app" / "Contents" / "Resources" / "app.asar",
            standard_asar_files(),
        )
        mac_detected = self.tool.detect_asar_paths(
            platform_name="darwin",
            env={},
            home=self.root / "home",
            system_roots=[mac_system],
        )
        self.assertEqual(mac_detected, [mac_asar.resolve()])

        user_apps = self.root / "home" / "Applications"
        user_asar = write_asar(
            user_apps / "Claude.app" / "Contents" / "Resources" / "app.asar",
            standard_asar_files(),
        )
        user_detected = self.tool.detect_asar_paths(
            platform_name="darwin",
            env={},
            home=self.root / "home",
            system_roots=[empty_program],
        )
        self.assertEqual(user_detected, [user_asar.resolve()])
        self.assertEqual(
            self.tool.detect_asar_paths(platform_name="linux", env={}, home=self.root / "home"),
            [],
        )

    def test_detect_sources_uses_msix_registry_roots_when_windowsapps_listing_is_blocked(self):
        msix_root = self.root / "msix" / "Claude_21.1.0_x64__xyz"
        msix_asar = write_asar(msix_root / "app" / "resources" / "app.asar", standard_asar_files())
        old_root = self.root / "msix" / "Claude_19.0.0_x64__old"
        write_asar(old_root / "app" / "resources" / "app.asar", standard_asar_files())
        other_root = self.root / "msix" / "Other_1.0.0_x64__zzz"
        write_asar(other_root / "app" / "resources" / "app.asar", standard_asar_files())

        class FakeKey:
            def __init__(self, subkeys=None, values=None):
                self.subkeys = subkeys or {}
                self.values = values or {}

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        root_key = FakeKey(
            subkeys={
                "Claude_21.1.0_x64__xyz": FakeKey(
                    values={"PackageRootFolder": str(msix_root), "DisplayName": "Claude"}
                ),
                "Claude_19.0.0_x64__old": FakeKey(
                    values={"PackageRootFolder": str(old_root), "DisplayName": "Claude"}
                ),
                "Other_1.0.0_x64__zzz": FakeKey(
                    values={"PackageRootFolder": str(other_root), "DisplayName": "Other"}
                ),
            }
        )

        class FakeWinreg:
            HKEY_CURRENT_USER = object()
            _root = root_key

            @classmethod
            def OpenKey(cls, hive, path):
                if path.endswith("Repository\\Packages"):
                    return cls._root
                if path in cls._root.subkeys:
                    return cls._root.subkeys[path]
                raise OSError("missing key")

            @classmethod
            def EnumKey(cls, key, index):
                names = sorted(key.subkeys)
                if index >= len(names):
                    raise OSError("no more items")
                return names[index]

            @classmethod
            def QueryValueEx(cls, key, name):
                if name not in key.values:
                    raise OSError("missing value")
                return key.values[name], 1

        with mock.patch.dict(sys.modules, {"winreg": FakeWinreg}):
            roots = self.tool._registry_msix_roots()
            self.assertEqual(roots, [old_root, msix_root])
            empty_program = self.root / "EmptyProgram2"
            empty_program.mkdir()
            empty_local = self.root / "EmptyLocal2"
            empty_local.mkdir()
            detected = self.tool.detect_asar_paths(
                platform_name="win32",
                env={"ProgramFiles": str(empty_program), "LOCALAPPDATA": str(empty_local)},
                home=self.root / "home",
            )
        self.assertEqual(detected[0], msix_asar.resolve())
        self.assertEqual(len(detected), 2)

    def test_resolve_source_without_detection_gives_actionable_error(self):
        with mock.patch.object(self.tool, "detect_asar_paths", return_value=[]):
            with self.assertRaises(self.tool.FontExtractionError) as ctx:
                self.tool.extract_fonts(source=None, dest=str(self.root / "out"))
        message = str(ctx.exception)
        self.assertIn("--source", message)
        self.assertIn("app.asar", message)


class FontVendorPolicyTests(unittest.TestCase):
    def test_gitignore_excludes_local_font_binaries_and_temporary_files(self):
        lines = [
            line.strip()
            for line in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        self.assertIn("static/vendor/fonts/*.woff2", lines)
        for pattern in (
            "static/vendor/fonts/*.woff",
            "static/vendor/fonts/*.ttf",
            "static/vendor/fonts/*.otf",
            "static/vendor/fonts/*.tmp",
            "static/vendor/fonts/*.bak",
        ):
            self.assertIn(pattern, lines)
        self.assertNotIn("static/vendor/fonts/", lines)
        self.assertNotIn("static/vendor/fonts/*", lines)
        self.assertNotIn("*.woff2", lines)

    def test_git_check_ignore_ignores_font_binaries_but_not_readme_or_katex(self):
        git = shutil.which("git")
        if not git:
            self.skipTest("git 不可用")
        proc = subprocess.run([git, "rev-parse", "--is-inside-work-tree"], cwd=ROOT, capture_output=True, text=True)
        if proc.returncode != 0:
            self.skipTest("当前目录不是 Git 工作区")

        def ignored(relative: str) -> bool:
            result = subprocess.run(
                [git, "check-ignore", "-q", "--no-index", relative],
                cwd=ROOT,
                capture_output=True,
            )
            return result.returncode == 0

        for name in FONT_OUTPUTS:
            self.assertTrue(ignored(f"static/vendor/fonts/{name}"), f"{name} 必须被 .gitignore 忽略")
        for extra in (
            "static/vendor/fonts/scratch.woff2.tmp",
            "static/vendor/fonts/scratch.woff",
            "static/vendor/fonts/scratch.ttf",
            "static/vendor/fonts/scratch.otf",
            "static/vendor/fonts/backup.woff2.bak",
        ):
            self.assertTrue(ignored(extra), f"{extra} 必须被 .gitignore 忽略")
        self.assertFalse(ignored("static/vendor/fonts/README.md"))
        self.assertFalse(ignored("static/vendor/katex/fonts/KaTeX_Main-Regular.woff2"))

    def test_git_tracks_no_font_binaries_under_vendor_fonts(self):
        git = shutil.which("git")
        if not git:
            self.skipTest("git 不可用")
        proc = subprocess.run([git, "rev-parse", "--is-inside-work-tree"], cwd=ROOT, capture_output=True, text=True)
        if proc.returncode != 0:
            self.skipTest("当前目录不是 Git 工作区")
        listed = subprocess.run(
            [git, "ls-files", "static/vendor/fonts"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(listed.returncode, 0)
        tracked = [line.strip() for line in listed.stdout.splitlines() if line.strip()]
        for path in tracked:
            self.assertEqual(path, "static/vendor/fonts/README.md", f"字体目录只允许跟踪 README.md：{path}")
        for suffix in (".woff2", ".woff", ".ttf", ".otf"):
            self.assertFalse(any(path.lower().endswith(suffix) for path in tracked))

    def test_fonts_readme_documents_source_license_boundary_and_commands(self):
        readme = FONTS_DIR / "README.md"
        self.assertTrue(readme.is_file(), "缺少 static/vendor/fonts/README.md")
        text = readme.read_text(encoding="utf-8")
        for token in (
            "AnthropicInterface-Variable",
            "AnthropicInterface-Italic-Variable",
            "AnthropicMono-Roman-Web",
            "anthropic-sans-roman-var.woff2",
            "anthropic-sans-italic-var.woff2",
            "anthropic-mono-roman.woff2",
            "tools/extract_claude_fonts.py",
            ".gitignore",
            "--source",
            "--dest",
            "Windows",
            "macOS",
            "不推送",
            "个人使用",
            "回退",
        ):
            self.assertIn(token, text, f"README.md 缺少说明：{token}")


class TypographyPackagingTests(unittest.TestCase):
    def test_specs_collect_whole_static_directory_without_requiring_fonts(self):
        for spec_name in ("Astra.spec", "Astra-macOS.spec"):
            spec_text = (ROOT / spec_name).read_text(encoding="utf-8")
            self.assertIn('os.path.join(project_root, "static"), "static"', spec_text)
            self.assertNotIn("vendor/fonts", spec_text)
            self.assertNotIn(".woff2", spec_text)

    def test_static_asset_validation_tolerates_absent_or_present_fonts(self):
        from tools import build_desktop

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "source"
            packed = base / "packed"
            (source / "vendor" / "katex").mkdir(parents=True)
            (packed / "vendor" / "katex").mkdir(parents=True)
            (source / "app.js").write_text("console.log(1);", encoding="utf-8")
            (packed / "app.js").write_text("console.log(1);", encoding="utf-8")
            (source / "styles.css").write_text(STYLES, encoding="utf-8")
            (packed / "styles.css").write_text(STYLES, encoding="utf-8")
            build_desktop._validate_static_assets(source, packed)

            for root in (source, packed):
                fonts = root / "vendor" / "fonts"
                fonts.mkdir(parents=True)
                (fonts / "README.md").write_text("readme", encoding="utf-8")
                (fonts / "anthropic-sans-roman-var.woff2").write_bytes(fake_woff2("roman"))
                (fonts / "anthropic-mono-roman.woff2").write_bytes(fake_woff2("mono"))
            build_desktop._validate_static_assets(source, packed)

            (packed / "styles.css").unlink()
            with self.assertRaises(SystemExit):
                build_desktop._validate_static_assets(source, packed)

    def test_versioned_static_assets_cover_only_tracked_files_and_missing_returns_zero(self):
        from app import main as main_module

        self.assertEqual(
            tuple(main_module.VERSIONED_STATIC_ASSETS),
            (
                "vendor/katex/katex.min.css",
                "vendor/katex/katex.min.js",
                "styles.css",
                "markdown.js",
                "app.js",
            ),
        )
        for name in main_module.VERSIONED_STATIC_ASSETS:
            self.assertFalse(name.endswith((".woff2", ".woff", ".ttf", ".otf")))
            self.assertNotIn("vendor/fonts", name)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(main_module._asset_version(Path(tmp) / "anthropic-mono-roman.woff2"), "0")


if __name__ == "__main__":
    unittest.main()

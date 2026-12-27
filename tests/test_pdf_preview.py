from __future__ import annotations

import atexit
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from fastapi.testclient import TestClient


_IMPORT_HOME = tempfile.mkdtemp(prefix="astra-pdf-preview-import-home-")
os.environ.setdefault("ASTRA_HOME", _IMPORT_HOME)
atexit.register(shutil.rmtree, _IMPORT_HOME, ignore_errors=True)

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


ROOT = Path(__file__).resolve().parents[1]
MARKDOWN_JS = ROOT / "static" / "markdown.js"
NODE_BIN = shutil.which("node")
PDFJS_DIR = ROOT / "static" / "vendor" / "pdfjs"
MAX_PDF_BYTES = 100 * 1024 * 1024


def make_pdf_bytes(pad: bytes = b"") -> bytes:
    safe_pad = pad.replace(b"\r", b" ").replace(b"\n", b" ")
    stream_data = b"BT /F1 12 Tf 72 720 Td (Hello PDF) Tj ET\n"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream_data)).encode("ascii") + b" >>\nstream\n"
        + stream_data
        + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = []
    for index, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{index} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
    if safe_pad:
        out += b"% " + safe_pad + b"\n"
    xref_pos = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode("ascii")
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n"
    ).encode("ascii")
    return bytes(out)


PDF_FIXTURE = make_pdf_bytes(bytes(range(1, 256)) * 32)


class _AnchorHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: list[dict[str, str | None]] = []
        self.script_tags = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self.anchors.append(dict(attrs))
        elif tag == "script":
            self.script_tags += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)


def parse_anchors(markup: str) -> _AnchorHTMLParser:
    parser = _AnchorHTMLParser()
    parser.feed(markup)
    parser.close()
    return parser


class PdfPreviewApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.base = Path(self._tmp.name).resolve()
        self.home_dir = self.base / "home"
        self.home_dir.mkdir(parents=True, exist_ok=True)
        self._old_home = os.environ.get("ASTRA_HOME")
        os.environ["ASTRA_HOME"] = str(self.home_dir)

        self.workspace = self.base / "workspace"
        self.workspace.mkdir(parents=True, exist_ok=True)
        (self.workspace / "papers").mkdir(parents=True, exist_ok=True)
        self.pdf_path = self.workspace / "papers" / "sample.pdf"
        self.pdf_path.write_bytes(PDF_FIXTURE)

        self.outside_dir = self.base / "outside"
        self.outside_dir.mkdir(parents=True, exist_ok=True)
        self.outside_pdf = self.outside_dir / "secret.pdf"
        self.outside_bytes = make_pdf_bytes(b"OUTSIDE-SECRET-PDF-CONTENT")
        self.outside_pdf.write_bytes(self.outside_bytes)

        self.settings = Settings(
            api_key="test-secret-key",
            base_url="http://127.0.0.1:9/v1",
            model="test-model",
        )
        self.app = create_app(
            settings=self.settings,
            model=None,
            default_workspace=self.workspace,
            sessions_dir=self.base / "sessions",
            config_file=self.base / "config.json",
            projects_file=self.base / "projects.json",
            attachments_dir=self.base / "attachments",
            jobs_dir=self.base / "jobs",
            global_skills_dir=self.base / "skills",
            mcp_config_file=self.base / "mcp.json",
        )

    def tearDown(self) -> None:
        if self._old_home is None:
            os.environ.pop("ASTRA_HOME", None)
        else:
            os.environ["ASTRA_HOME"] = self._old_home
        self._tmp.cleanup()

    def _make_session(
        self, client: TestClient, workspace: Path, permission_mode: str = "auto"
    ) -> str:
        manager = self.app.state.manager
        manager.reset_session(workspace=str(workspace))
        session = manager.session
        session.messages.append({"role": "user", "content": "会话初始化"})
        manager.persist_session(session)
        session_id = session.id
        if permission_mode != "auto":
            resp = client.patch(
                f"/api/sessions/{session_id}/permission",
                json={"permission_mode": permission_mode, "confirmed": True},
            )
            self.assertEqual(resp.status_code, 200, resp.text)
        return session_id

    def test_full_pdf_200_and_required_headers(self):
        with TestClient(self.app) as client:
            session_id = self._make_session(client, self.workspace)
            resp = client.get(
                "/api/workspace/pdf",
                params={"path": "papers/sample.pdf", "session_id": session_id, "v": "v-token"},
            )
            self.assertEqual(resp.status_code, 200, resp.text)
            self.assertEqual(resp.content, PDF_FIXTURE)
            headers = resp.headers
            self.assertEqual(headers.get("content-type"), "application/pdf")
            self.assertEqual(headers.get("accept-ranges"), "bytes")
            self.assertEqual(
                headers.get("cache-control"), "no-store, no-cache, must-revalidate"
            )
            self.assertEqual(headers.get("pragma"), "no-cache")
            self.assertEqual(headers.get("expires"), "0")
            self.assertEqual(headers.get("x-content-type-options"), "nosniff")
            self.assertNotIn("etag", headers)
            self.assertNotIn("last-modified", headers)

    def test_never_304_with_if_none_match_and_v_ignored_on_content_change(self):
        with TestClient(self.app) as client:
            first = client.get(
                "/api/workspace/pdf",
                params={"path": "papers/sample.pdf", "v": "fixed-token"},
            )
            self.assertEqual(first.status_code, 200)
            etag_like = first.headers.get("etag", '"stale-etag"')

            conditional = client.get(
                "/api/workspace/pdf",
                params={"path": "papers/sample.pdf", "v": "fixed-token"},
                headers={"If-None-Match": etag_like},
            )
            self.assertEqual(conditional.status_code, 200)
            self.assertEqual(conditional.content, PDF_FIXTURE)
            self.assertNotIn("etag", conditional.headers)
            self.assertNotIn("last-modified", conditional.headers)

            wildcard = client.get(
                "/api/workspace/pdf",
                params={"path": "papers/sample.pdf"},
                headers={"If-None-Match": "*"},
            )
            self.assertEqual(wildcard.status_code, 200)

            updated_bytes = make_pdf_bytes(b"UPDATED-PDF-BYTES-AFTER-FIRST-READ")
            self.assertNotEqual(updated_bytes, PDF_FIXTURE)
            self.pdf_path.write_bytes(updated_bytes)
            refreshed = client.get(
                "/api/workspace/pdf",
                params={"path": "papers/sample.pdf", "v": "fixed-token"},
                headers={"If-None-Match": etag_like},
            )
            self.assertEqual(refreshed.status_code, 200)
            self.assertEqual(refreshed.content, updated_bytes)

    def test_single_range_requests_206(self):
        size = len(PDF_FIXTURE)
        cases = [
            ("bytes=0-1023", 0, 1023),
            (f"bytes=0-{size - 1}", 0, size - 1),
            ("bytes=100-", 100, size - 1),
            (f"bytes={size - 1}-", size - 1, size - 1),
            ("bytes=0-0", 0, 0),
            ("bytes=-100", size - 100, size - 1),
            (f"bytes=-{size}", 0, size - 1),
        ]
        with TestClient(self.app) as client:
            session_id = self._make_session(client, self.workspace)
            for range_header, start, end in cases:
                with self.subTest(range=range_header):
                    resp = client.get(
                        "/api/workspace/pdf",
                        params={"path": "papers/sample.pdf", "session_id": session_id},
                        headers={"Range": range_header},
                    )
                    self.assertEqual(resp.status_code, 206, resp.text)
                    self.assertEqual(
                        resp.headers.get("content-range"),
                        f"bytes {start}-{end}/{size}",
                    )
                    self.assertEqual(resp.headers.get("content-type"), "application/pdf")
                    self.assertEqual(resp.headers.get("accept-ranges"), "bytes")
                    self.assertIn("no-store", resp.headers.get("cache-control", ""))
                    self.assertEqual(resp.headers.get("x-content-type-options"), "nosniff")
                    self.assertNotIn("etag", resp.headers)
                    self.assertNotIn("last-modified", resp.headers)
                    self.assertEqual(resp.content, PDF_FIXTURE[start : end + 1])
                    self.assertEqual(len(resp.content), end - start + 1)

    def test_invalid_or_unsatisfiable_ranges_416(self):
        size = len(PDF_FIXTURE)
        bad_ranges = [
            f"bytes={size}-",
            f"bytes={size + 50}-{size + 100}",
            "bytes=200-100",
            f"bytes={size}-{size - 10}",
            "bytes=abc-def",
            "bytes=10-abc",
            "bytes=-",
            "0-10",
            "bytes=-0",
            "bytes=0-1,3-4",
            "bytes=0-1,10-20",
        ]
        with TestClient(self.app) as client:
            for range_header in bad_ranges:
                with self.subTest(range=range_header):
                    resp = client.get(
                        "/api/workspace/pdf",
                        params={"path": "papers/sample.pdf"},
                        headers={"Range": range_header},
                    )
                    self.assertEqual(resp.status_code, 416)
                    self.assertEqual(
                        resp.headers.get("content-range"), f"bytes */{size}"
                    )

    def test_missing_path_missing_file_and_directory(self):
        (self.workspace / "folder.pdf").mkdir()
        with TestClient(self.app) as client:
            no_param = client.get("/api/workspace/pdf")
            self.assertIn(no_param.status_code, (400, 422))

            empty_path = client.get("/api/workspace/pdf", params={"path": ""})
            self.assertIn(empty_path.status_code, (400, 422))

            missing = client.get(
                "/api/workspace/pdf", params={"path": "papers/missing.pdf"}
            )
            self.assertEqual(missing.status_code, 404)
            self.assertIn("application/json", missing.headers.get("content-type", ""))
            self.assertTrue(missing.json().get("detail"))

            directory = client.get(
                "/api/workspace/pdf", params={"path": "folder.pdf"}
            )
            self.assertEqual(directory.status_code, 404)
            self.assertIn("application/json", directory.headers.get("content-type", ""))
            self.assertTrue(directory.json().get("detail"))

    def test_non_path_outside_tool_error_returns_400_json(self):
        with TestClient(self.app) as client:
            resp = client.get(
                "/api/workspace/pdf", params={"path": "bad\x00name.pdf"}
            )
            self.assertEqual(resp.status_code, 400)
            self.assertIn("application/json", resp.headers.get("content-type", ""))
            self.assertTrue(resp.json().get("detail"))

    def test_non_pdf_magic_returns_415_even_with_pdf_extension(self):
        (self.workspace / "fake.pdf").write_bytes(b"<html><body>not pdf</body></html>")
        (self.workspace / "short_header.pdf").write_bytes(b"%PDF")
        (self.workspace / "evil.html").write_bytes(b"<!doctype html><script>alert(1)</script>")
        (self.workspace / "evil.svg").write_bytes(b'<svg onload="alert(1)"></svg>')
        (self.workspace / "script.pdf").write_bytes(b"#!/bin/sh\n%PDF- later\n")

        with TestClient(self.app) as client:
            for name in (
                "fake.pdf",
                "short_header.pdf",
                "evil.html",
                "evil.svg",
                "script.pdf",
            ):
                with self.subTest(path=name):
                    resp = client.get("/api/workspace/pdf", params={"path": name})
                    self.assertEqual(resp.status_code, 415)
                    self.assertIn("application/json", resp.headers.get("content-type", ""))
                    self.assertNotEqual(
                        resp.headers.get("content-type"), "application/pdf"
                    )
                    self.assertTrue(resp.json().get("detail"))

    def test_size_limit_100mb_boundary_and_over_limit_413(self):
        exact_path = self.workspace / "exact100.pdf"
        with open(exact_path, "wb") as handle:
            handle.write(PDF_FIXTURE[:1024])
            handle.truncate(MAX_PDF_BYTES)

        over_path = self.workspace / "over100.pdf"
        with open(over_path, "wb") as handle:
            handle.write(PDF_FIXTURE[:1024])
            handle.truncate(MAX_PDF_BYTES + 1)

        self.assertEqual(exact_path.stat().st_size, MAX_PDF_BYTES)
        self.assertEqual(over_path.stat().st_size, MAX_PDF_BYTES + 1)

        with TestClient(self.app) as client:
            over = client.get("/api/workspace/pdf", params={"path": "over100.pdf"})
            self.assertEqual(over.status_code, 413)
            self.assertIn("application/json", over.headers.get("content-type", ""))
            self.assertTrue(over.json().get("detail"))
            self.assertNotEqual(over.headers.get("content-type"), "application/pdf")

            exact = client.get(
                "/api/workspace/pdf",
                params={"path": "exact100.pdf"},
                headers={"Range": "bytes=0-4"},
            )
            self.assertEqual(exact.status_code, 206, exact.text)
            self.assertEqual(exact.content, b"%PDF-")
            self.assertEqual(
                exact.headers.get("content-range"), f"bytes 0-4/{MAX_PDF_BYTES}"
            )

    def test_unknown_session_id_returns_404(self):
        with TestClient(self.app) as client:
            session_id = self._make_session(client, self.workspace)
            missing = client.get(
                "/api/workspace/pdf",
                params={
                    "path": "papers/sample.pdf",
                    "session_id": "nonexistent_session_id_123",
                },
            )
            self.assertEqual(missing.status_code, 404)
            self.assertTrue(missing.json().get("detail"))

            present = client.get(
                "/api/workspace/pdf",
                params={"path": "papers/sample.pdf", "session_id": session_id},
            )
            self.assertEqual(present.status_code, 200)

    def test_auto_mode_blocks_outside_paths_403(self):
        with TestClient(self.app) as client:
            auto_id = self._make_session(client, self.workspace, "auto")
            for bad_path in ("../outside/secret.pdf", str(self.outside_pdf)):
                with self.subTest(path=bad_path):
                    resp = client.get(
                        "/api/workspace/pdf",
                        params={"path": bad_path, "session_id": auto_id},
                    )
                    self.assertEqual(resp.status_code, 403)
                    self.assertIn("application/json", resp.headers.get("content-type", ""))
                    self.assertTrue(resp.json().get("detail"))
                    self.assertNotIn(self.outside_bytes[:16], resp.content)

    def test_bypass_mode_allows_outside_pdf(self):
        with TestClient(self.app) as client:
            auto_id = self._make_session(client, self.workspace, "auto")
            bypass_id = self._make_session(client, self.workspace, "bypass")

            patch_resp = client.patch(
                f"/api/sessions/{bypass_id}/permission",
                json={"permission_mode": "bypass", "confirmed": True},
            )
            self.assertEqual(patch_resp.status_code, 200)

            for rel_path in ("../outside/secret.pdf", str(self.outside_pdf)):
                with self.subTest(path=rel_path):
                    ok = client.get(
                        "/api/workspace/pdf",
                        params={"path": rel_path, "session_id": bypass_id},
                    )
                    self.assertEqual(ok.status_code, 200, ok.text)
                    self.assertEqual(ok.headers.get("content-type"), "application/pdf")
                    self.assertEqual(ok.content, self.outside_bytes)

                    denied = client.get(
                        "/api/workspace/pdf",
                        params={"path": rel_path, "session_id": auto_id},
                    )
                    self.assertEqual(denied.status_code, 403)

    def test_session_id_selects_its_own_workspace_not_current_session(self):
        ws_a = self.base / "ws_a"
        ws_b = self.base / "ws_b"
        for ws in (ws_a, ws_b):
            (ws / "papers").mkdir(parents=True, exist_ok=True)
        bytes_a = make_pdf_bytes(b"WORKSPACE-A-SPECIFIC-BYTES")
        bytes_b = make_pdf_bytes(b"WORKSPACE-B-SPECIFIC-BYTES")
        (ws_a / "papers" / "same.pdf").write_bytes(bytes_a)
        (ws_b / "papers" / "same.pdf").write_bytes(bytes_b)

        with TestClient(self.app) as client:
            sid_a = self._make_session(client, ws_a)
            sid_b = self._make_session(client, ws_b)
            # 当前选中 ws_b 会话，确保按 session_id 而不是当前会话解析工作目录
            self.app.state.manager.select_session(sid_b)

            resp_a = client.get(
                "/api/workspace/pdf",
                params={"path": "papers/same.pdf", "session_id": sid_a},
            )
            self.assertEqual(resp_a.status_code, 200, resp_a.text)
            self.assertEqual(resp_a.content, bytes_a)

            resp_b = client.get(
                "/api/workspace/pdf",
                params={"path": "papers/same.pdf", "session_id": sid_b},
            )
            self.assertEqual(resp_b.status_code, 200, resp_b.text)
            self.assertEqual(resp_b.content, bytes_b)

            # 不传 session_id 时使用默认会话/默认工作目录
            self.app.state.manager.reset_session(workspace=str(ws_a))
            default_resp = client.get(
                "/api/workspace/pdf", params={"path": "papers/same.pdf"}
            )
            self.assertEqual(default_resp.status_code, 200, default_resp.text)
            self.assertEqual(default_resp.content, bytes_a)

    def test_file_handle_released_after_responses_windows_safe(self):
        target = self.workspace / "papers" / "handle_test.pdf"
        target.write_bytes(PDF_FIXTURE)

        def assert_file_movable_and_overwritable(label: str) -> None:
            renamed = target.with_name("handle_test_renamed.pdf")
            if renamed.exists():
                renamed.unlink()
            os.replace(target, renamed)
            replacement_bytes = make_pdf_bytes(f"OVERWRITTEN-{label}".encode("ascii"))
            with open(renamed, "wb") as handle:
                handle.write(replacement_bytes)
            os.replace(renamed, target)
            self.assertEqual(target.read_bytes(), replacement_bytes)
            target.write_bytes(PDF_FIXTURE)

        with TestClient(self.app) as client:
            full = client.get("/api/workspace/pdf", params={"path": "papers/handle_test.pdf"})
            self.assertEqual(full.status_code, 200)
            assert_file_movable_and_overwritable("full")

            partial = client.get(
                "/api/workspace/pdf",
                params={"path": "papers/handle_test.pdf"},
                headers={"Range": "bytes=10-99"},
            )
            self.assertEqual(partial.status_code, 206)
            assert_file_movable_and_overwritable("range")

            invalid_range = client.get(
                "/api/workspace/pdf",
                params={"path": "papers/handle_test.pdf"},
                headers={"Range": "bytes=99999999-"},
            )
            self.assertEqual(invalid_range.status_code, 416)
            assert_file_movable_and_overwritable("range416")


class PdfVendorStaticTests(unittest.TestCase):
    def test_pdfjs_vendor_static_files_served_as_javascript(self):
        candidates = [
            PDFJS_DIR / "pdf.min.js",
            PDFJS_DIR / "pdf.worker.min.js",
        ]
        existing = [path for path in candidates if path.is_file()]
        if not existing:
            self.skipTest("pdfjs vendor 文件尚未就绪")

        settings = Settings(
            api_key="test-secret-key",
            base_url="http://127.0.0.1:9/v1",
            model="test-model",
        )
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            tmp_path = Path(tmp)
            app = create_app(
                settings=settings,
                model=None,
                default_workspace=tmp_path,
                sessions_dir=tmp_path / "sessions",
                config_file=tmp_path / "config.json",
                projects_file=tmp_path / "projects.json",
                attachments_dir=tmp_path / "attachments",
                jobs_dir=tmp_path / "jobs",
                global_skills_dir=tmp_path / "skills",
                mcp_config_file=tmp_path / "mcp.json",
            )
            with TestClient(app) as client:
                for path in existing:
                    url = f"/static/vendor/pdfjs/{path.name}"
                    with self.subTest(url=url):
                        resp = client.get(url)
                        self.assertEqual(resp.status_code, 200)
                        content_type = (resp.headers.get("content-type") or "").lower()
                        self.assertIn("javascript", content_type)
                        self.assertNotIn("html", content_type)
                        self.assertGreater(len(resp.content), 10000)


@unittest.skipUnless(NODE_BIN, "未检测到 node，跳过 JS pdf: 引用渲染测试")
class PdfCitationMarkdownTests(unittest.TestCase):
    def render(self, texts: list[str]) -> list[str]:
        script = (
            "const fs = require('fs');\n"
            "const mod = require(process.argv[2]);\n"
            "const payload = JSON.parse(fs.readFileSync(0, 'utf8'));\n"
            "const outputs = payload.cases.map((t) => mod.renderMarkdown(t));\n"
            "process.stdout.write(JSON.stringify(outputs));\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            script_path = Path(tmp) / "render_pdf_links.cjs"
            script_path.write_text(script, encoding="utf-8")
            proc = subprocess.run(
                [NODE_BIN, str(script_path), str(MARKDOWN_JS)],
                input=json.dumps({"cases": texts}, ensure_ascii=False),
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
                timeout=20,
            )
        return json.loads(proc.stdout)

    def _assert_valid_citation(
        self,
        html: str,
        expected_path: str,
        expected_page: str,
        expected_label: str | None = None,
    ) -> None:
        parsed = parse_anchors(html)
        citations = [
            attrs
            for attrs in parsed.anchors
            if "pdf-citation" in (attrs.get("class") or "").split()
        ]
        self.assertEqual(
            len(citations), 1, f"应渲染且仅渲染一个 .pdf-citation 链接：{html}"
        )
        attrs = citations[0]
        self.assertEqual(attrs.get("data-pdf-path"), expected_path)
        self.assertEqual(attrs.get("data-pdf-page"), expected_page)
        href = attrs.get("href") or ""
        self.assertFalse(href.lower().startswith("pdf:"), f"href 不得为 pdf: 协议：{href}")
        self.assertFalse(href.lower().startswith("javascript:"))
        self.assertNotRegex(href.lower(), r"^[a-z][a-z0-9+.-]*:")
        for key in attrs:
            self.assertFalse(key.lower().startswith("on"), f"不应出现事件属性：{key}")
        if expected_label is not None:
            self.assertIn(expected_label, html)

    def _assert_no_pdf_citation(self, html: str) -> None:
        lowered = html.lower()
        self.assertNotIn("pdf-citation", lowered)
        self.assertNotIn('href="pdf:', lowered)
        self.assertNotIn("href='pdf:", lowered)
        for attrs in parse_anchors(html).anchors:
            href = (attrs.get("href") or "").lower()
            self.assertFalse(href.startswith("pdf:"))
            self.assertFalse(href.startswith("javascript:"))

    def test_valid_pdf_links_render_safe_citation_attributes(self):
        cases = [
            "[Zhang et al., p.4](pdf:papers/manuscript.pdf#page=4)",
            "[b](pdf:papers/manuscript.pdf)",
            "[c](pdf:papers/a%20b.PDF#page=14)",
            "[d](pdf:../ref.pdf#page=2)",
            "[e](pdf:../../x.pdf)",
            "[f](pdf:papers/%E8%AE%BA%E6%96%87.pdf#page=3)",
        ]
        htmls = self.render(cases)
        self._assert_valid_citation(htmls[0], "papers/manuscript.pdf", "4", "Zhang et al., p.4")
        self._assert_valid_citation(htmls[1], "papers/manuscript.pdf", "1", "b")
        self._assert_valid_citation(htmls[2], "papers/a b.pdf", "14", "c")
        self._assert_valid_citation(htmls[3], "../ref.pdf", "2", "d")
        self._assert_valid_citation(htmls[4], "../../x.pdf", "1", "e")
        self._assert_valid_citation(htmls[5], "papers/论文.pdf", "3", "f")

        mixed = self.render(
            ["正文 [p.14](pdf:papers/a.pdf#page=14) 与 [官网](https://example.com) 同段。"]
        )[0]
        self.assertIn('href="https://example.com"', mixed)
        self.assertIn("pdf-citation", mixed)
        parsed = parse_anchors(mixed)
        self.assertEqual(len(parsed.anchors), 2)

    def test_pdf_page_param_invalid_defaults_to_1(self):
        fragments = [
            "#page=0",
            "#page=abc",
            "#page=-3",
            "#page=1.5",
            "#page=",
        ]
        cases = [f"[x](pdf:papers/m.pdf{frag})" for frag in fragments]
        cases.append("[x](pdf:papers/m.pdf)")
        htmls = self.render(cases)
        for html in htmls:
            self._assert_valid_citation(html, "papers/m.pdf", "1", "x")

    def test_pdf_citation_label_and_surrounding_html_escaped(self):
        html = self.render(
            [
                '[<b>p.1</b> & "q"](pdf:papers/a.pdf#page=2) <script>alert(1)</script> '
                '<img src=x onerror="alert(1)">'
            ]
        )[0]
        self._assert_valid_citation(html, "papers/a.pdf", "2")
        self.assertIn("&lt;b&gt;p.1&lt;/b&gt;", html)
        self.assertIn("&amp;", html)
        self.assertNotIn("<b>p.1</b>", html)
        self.assertNotIn("<script", html.lower())
        self.assertNotIn("<img", html.lower())
        self.assertEqual(parse_anchors(html).script_tags, 0)

    def test_non_pdf_and_empty_paths_rejected(self):
        cases = [
            "[x](pdf:foo.txt)",
            "[x](pdf:foo.pdf.txt)",
            "[x](pdf:foo.svg)",
            "[x](pdf:foo.exe#page=1)",
            "[x](pdf:)",
            "[x](pdf:javascript:alert(1))",
            "[x](file:///C:/secret.pdf)",
        ]
        htmls = self.render(cases)
        for case, html in zip(cases, htmls):
            with self.subTest(case=case):
                self._assert_no_pdf_citation(html)

    def test_pdf_links_with_control_characters_rejected(self):
        cases = [
            "[x](pdf:papers/a\tb.pdf)",
            "[x](pdf:papers/a\x07b.pdf)",
            "[x](pdf:papers/a%0Ab.pdf)",
            "[x](pdf:papers/a%09b.pdf)",
            "[x](pdf:papers/a\nb.pdf)",
            "[x](pdf:papers/a\rb.pdf)",
        ]
        htmls = self.render(cases)
        for case, html in zip(cases, htmls):
            with self.subTest(case=repr(case)):
                self._assert_no_pdf_citation(html)

    def test_pdf_link_quote_attribute_injection_stays_safe(self):
        raw_url = "pdf:papers/a%22%20onmouseover%3Dalert(1).pdf"
        cases = [
            f"[click]({raw_url})",
            "[click](pdf:%22%3E%3Cscript%3Ealert(1)%3C/script%3E.pdf)",
            '[click](pdf:papers/a"onclick="alert(1).pdf)',
            '[click](pdf:papers/a%22%20onmouseover%3D%22javascript:alert(1).pdf)',
        ]
        htmls = self.render(cases)
        for case, html in zip(cases, htmls):
            with self.subTest(case=case):
                self.assertNotIn("<script", html.lower())
                self.assertEqual(parse_anchors(html).script_tags, 0)
                self.assertNotIn('" onmouseover=', html)
                self.assertNotIn('" onclick=', html)
                parsed = parse_anchors(html)
                for attrs in parsed.anchors:
                    for key in attrs:
                        self.assertFalse(key.lower().startswith("on"), attrs)
                    href = (attrs.get("href") or "").lower()
                    self.assertFalse(href.startswith("pdf:"))
                    self.assertFalse(href.startswith("javascript:"))

        # 若实现选择放行并转义属性值，则 data-pdf-path 原始 HTML 中引号必须是实体而非裸引号
        first_html = htmls[0]
        raw_tag_match = re.search(r"<a\b[^>]*>", first_html)
        if raw_tag_match and "pdf-citation" in raw_tag_match.group(0):
            tag = raw_tag_match.group(0)
            value_match = re.search(r'data-pdf-path="([^"]*)"', tag)
            self.assertIsNotNone(value_match, tag)
            self.assertIn("&quot;", value_match.group(1))

        expected_decoded = 'papers/a" onmouseover=alert(1).pdf'
        parsed_first = parse_anchors(htmls[0])
        for attrs in parsed_first.anchors:
            if "pdf-citation" in (attrs.get("class") or "").split():
                self.assertEqual(attrs.get("data-pdf-path"), expected_decoded)

    def test_existing_url_whitelist_and_xss_rules_unchanged(self):
        cases = [
            "[安全](https://example.com/a(b)?x=1&y=2)",
            "[http](http://example.com/a)",
            "[邮件](mailto:user@example.com)",
            "[JS协议](javascript:alert(1))",
            "[大写JS](JaVaScRiPt:alert(1))",
            "[Data协议](data:text/html,<script>alert(1)</script>)",
            "<script>alert('xss')</script>",
            '<img src=x onerror="alert(1)">',
            "![SVG图片](evil.svg)",
            "![DataSVG](data:image/svg+xml,<svg onload=alert(1)>)",
        ]
        results = self.render(cases)
        self.assertIn(
            '<a href="https://example.com/a(b)?x=1&amp;y=2" target="_blank" rel="noopener noreferrer">安全</a>',
            results[0],
        )
        self.assertIn('href="http://example.com/a"', results[1])
        self.assertIn('href="mailto:user@example.com"', results[2])

        for bad in results[3:]:
            with self.subTest(html=bad):
                lowered = bad.lower()
                self.assertNotIn("<a ", lowered)
                self.assertNotIn("<img", lowered)
                self.assertNotIn("<script", lowered)
                self.assertNotIn('href="javascript:', lowered)
                self.assertNotIn('href="data:', lowered)
                self.assertNotIn("pdf-citation", lowered)


if __name__ == "__main__":
    unittest.main()

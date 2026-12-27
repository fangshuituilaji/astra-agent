from __future__ import annotations

import asyncio
import builtins
import hashlib
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pymupdf

from app.attachments import AttachmentStore, is_valid_image_data
from app.schemas import PERMISSION_MODE_AUTO, PERMISSION_MODE_BYPASS
from app.tools.base import ToolContext, extract_tool_images
from app.tools.registry import build_default_registry

MAX_PDF_BYTES = 100 * 1024 * 1024
MAX_PDF_TEXT_BYTES = 64 * 1024
LINE_FIELDS = ("total_lines", "start_line", "end_line", "numbered_content")


class PdfToolTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.attachments_dir = self.root / "attachments"
        self._old_astra_home = os.environ.get("ASTRA_HOME")
        os.environ["ASTRA_HOME"] = str(self.root / "astra_home")

        self.registry = build_default_registry()
        self.attachment_store = AttachmentStore(self.attachments_dir)
        self.ctx = ToolContext(
            workspace=str(self.workspace),
            permission_mode=PERMISSION_MODE_AUTO,
            attachment_store=self.attachment_store,
        )

    def tearDown(self):
        if self._old_astra_home is None:
            os.environ.pop("ASTRA_HOME", None)
        else:
            os.environ["ASTRA_HOME"] = self._old_astra_home
        self._tmp.cleanup()

    def execute(self, name, arguments, ctx=None):
        return asyncio.run(self.registry.execute(name, arguments, ctx or self.ctx))

    def assert_error_code(self, result, expected_code):
        self.assertFalse(result.ok, f"预期失败 {expected_code}，实际成功返回")
        self.assertIsNotNone(result.error)
        self.assertNotEqual(result.error.code, "internal_error", result.error.message)
        self.assertEqual(result.error.code, expected_code, result.error.message)

    def assert_pdf_ok(self, result):
        self.assertTrue(result.ok, getattr(result.error, "message", None))
        self.assertIsInstance(result.data, dict)
        self.assertEqual(
            result.data.get("kind"), "pdf", "预期返回 PDF 数据（kind='pdf'）"
        )


    def save_pdf(self, rel_path, doc):
        target = self.workspace / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(target))
        doc.close()
        return target

    def make_numbered_pdf(self, rel_path, page_count, prefix="PAGE_MARK"):
        doc = pymupdf.open()
        for page_no in range(1, page_count + 1):
            page = doc.new_page(width=595, height=842)
            page.insert_text(
                (50, 60),
                f"{prefix}_{page_no} unique body sentence on page {page_no}",
                fontsize=11,
            )
            page.insert_text(
                (50, 90),
                f"Additional body text {page_no} for layout stability.",
                fontsize=10,
            )
        return self.save_pdf(rel_path, doc)


class PdfRecognitionAndParamTests(PdfToolTestCase):
    def test_null_like_pages_query_and_line_args_ignored(self):
        self.make_numbered_pdf("sample.pdf", 3)
        null_likes = [None, "null", "NULL", "", "   ", "None"]

        for value in null_likes:
            with self.subTest(pages=value):
                result = self.execute(
                    "read_file",
                    {
                        "path": "sample.pdf",
                        "pages": value,
                        "query": value,
                        "render": None if value is None else "",
                        "offset": 999,
                        "limit": 1,
                        "include_line_numbers": True,
                    },
                )
                self.assert_pdf_ok(result)
                self.assertTrue(result.data["content"].startswith("[p.1]"))
                for field in LINE_FIELDS:
                    self.assertNotIn(field, result.data)

        for query_value in (None, "null", "", "  "):
            with self.subTest(query=query_value, pages="2"):
                result = self.execute(
                    "read_file",
                    {
                        "path": "sample.pdf",
                        "pages": "2",
                        "query": query_value,
                        "offset": 999,
                        "limit": 1,
                    },
                )
                self.assert_pdf_ok(result)
                self.assertIn("[p.2]", result.data["content"])
                self.assertNotIn("PAGE_MARK_1", result.data["content"])

    def test_uppercase_suffix_and_magic_header_without_pdf_extension(self):
        self.make_numbered_pdf("report.PDF", 2)
        result = self.execute("read_file", {"path": "report.PDF", "pages": "2"})
        self.assert_pdf_ok(result)
        self.assertEqual(result.data["page_count"], 2)
        self.assertIn("PAGE_MARK_2", result.data["content"])
        self.assertEqual(result.data["path"], "report.PDF")

        no_ext = self.make_numbered_pdf("magic_paper", 2)
        self.assertTrue(no_ext.read_bytes().startswith(b"%PDF-"))
        result = self.execute("read_file", {"path": "magic_paper", "pages": "1"})
        self.assert_pdf_ok(result)
        self.assertEqual(result.data["path"], "magic_paper")
        self.assertIn("PAGE_MARK_1", result.data["content"])

        dat_named = self.make_numbered_pdf("paper.dat", 2)
        self.assertTrue(dat_named.read_bytes().startswith(b"%PDF-"))
        result = self.execute("read_file", {"path": "paper.dat"})
        self.assert_pdf_ok(result)

    def test_invalid_pdf_extension_mismatch_and_corrupted_bytes(self):
        (self.workspace / "fake.pdf").write_text(
            "This is ordinary text, definitely not a PDF.", encoding="utf-8"
        )
        self.assert_error_code(
            self.execute("read_file", {"path": "fake.pdf"}), "invalid_pdf"
        )

        upper_fake = self.workspace / "fake_upper.PDF"
        upper_fake.write_bytes(b"Not a PDF header at all\n")
        self.assert_error_code(
            self.execute("read_file", {"path": "fake_upper.PDF"}), "invalid_pdf"
        )

        (self.workspace / "broken.pdf").write_bytes(
            b"%PDF-1.7\ncorrupted content without xref or trailer"
        )
        self.assert_error_code(
            self.execute("read_file", {"path": "broken.pdf"}), "invalid_pdf"
        )

    def test_directory_returns_not_a_file(self):
        (self.workspace / "plain_dir").mkdir()
        (self.workspace / "folder.pdf").mkdir()
        for path in ("plain_dir", "folder.pdf"):
            with self.subTest(path=path):
                self.assert_error_code(
                    self.execute("read_file", {"path": path}), "not_a_file"
                )

    def test_pdf_over_100mb_rejected_as_too_large(self):
        huge = self.workspace / "huge.pdf"
        with open(huge, "wb") as handle:
            handle.write(b"%PDF-1.7\n")
            handle.seek(MAX_PDF_BYTES)
            handle.write(b"\x00")
        self.assertGreater(huge.stat().st_size, MAX_PDF_BYTES)
        self.assert_error_code(
            self.execute("read_file", {"path": "huge.pdf"}), "pdf_too_large"
        )

    def test_missing_pymupdf_engine_returns_engine_unavailable(self):
        self.make_numbered_pdf("engine.pdf", 2)
        real_import = builtins.__import__

        def fake_import(name, globals=None, locals=None, fromlist=(), level=0):
            if name == "pymupdf" or name.startswith("pymupdf."):
                raise ImportError("No module named 'pymupdf'")
            return real_import(name, globals, locals, fromlist, level)

        with mock.patch("builtins.__import__", side_effect=fake_import):
            result = self.execute("read_file", {"path": "engine.pdf"})
        self.assert_error_code(result, "pdf_engine_unavailable")

    def test_encrypted_pdf_and_empty_password_unlock(self):
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((50, 60), "Confidential PDF content line", fontsize=11)
        encrypted_path = self.workspace / "secret.pdf"
        doc.save(
            str(encrypted_path),
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            user_pw="strong-user-password",
            owner_pw="strong-owner-password",
        )
        doc.close()
        self.assert_error_code(
            self.execute("read_file", {"path": "secret.pdf"}), "pdf_encrypted"
        )

        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((50, 60), "Empty user password body text", fontsize=11)
        empty_pw_path = self.workspace / "empty_pw.pdf"
        doc.save(
            str(empty_pw_path),
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            user_pw="",
            owner_pw="owner-only-password",
        )
        doc.close()
        result = self.execute("read_file", {"path": "empty_pw.pdf"})
        self.assert_pdf_ok(result)
        self.assertIn("Empty user password body text", result.data["content"])

    def test_workspace_boundary_auto_rejected_and_bypass_allowed(self):
        outside_dir = self.root / "outside"
        outside_dir.mkdir()
        outside_doc = pymupdf.open()
        page = outside_doc.new_page()
        page.insert_text((50, 60), "Outside workspace secret PDF", fontsize=11)
        outside_pdf = outside_dir / "outside.pdf"
        outside_doc.save(str(outside_pdf))
        outside_doc.close()

        auto_ctx = ToolContext(
            workspace=str(self.workspace),
            permission_mode=PERMISSION_MODE_AUTO,
            attachment_store=self.attachment_store,
        )
        for path in ("../outside/outside.pdf", str(outside_pdf)):
            with self.subTest(path=path):
                self.assert_error_code(
                    self.execute("read_file", {"path": path}, ctx=auto_ctx),
                    "path_outside_workspace",
                )

        bypass_ctx = ToolContext(
            workspace=str(self.workspace),
            permission_mode=PERMISSION_MODE_BYPASS,
            attachment_store=self.attachment_store,
        )
        result = self.execute(
            "read_file", {"path": str(outside_pdf)}, ctx=bypass_ctx
        )
        self.assert_pdf_ok(result)
        self.assertIn("Outside workspace secret PDF", result.data["content"])

    def test_missing_pdf_file_is_structured_error(self):
        self.assert_error_code(
            self.execute("read_file", {"path": "missing.pdf"}), "path_not_found"
        )


class PdfOverviewTests(PdfToolTestCase):
    def _make_overview_pdf(self, rel_path="papers/manuscript.pdf", page_count=5):
        doc = pymupdf.open()
        for page_no in range(1, page_count + 1):
            page = doc.new_page(width=595, height=842)
            page.insert_text(
                (50, 50),
                f"Document body line 10pt page {page_no} overview text.",
                fontsize=10,
            )
            page.insert_text(
                (50, 70),
                f"Second body line 11pt page {page_no} more body content here.",
                fontsize=11,
            )
            if page_no == 1:
                page.insert_text(
                    (50, 120), "Opening abstract paragraph on page one.", fontsize=10
                )
            if page_no == 2:
                page.insert_text(
                    (50, 110), "1. Introduction", fontsize=16, fontname="hebo"
                )
                page.insert_text(
                    (50, 140),
                    "Body paragraph 10pt describing the introduction background.",
                    fontsize=10,
                )
                page.insert_text(
                    (50, 165),
                    "Fig. 1 Small caption of the first figure illustration",
                    fontsize=8,
                )
            if page_no == 3:
                page.insert_text(
                    (50, 110), "2. Methods", fontsize=14, fontname="hebo"
                )
                page.insert_text(
                    (50, 140), "Methods body text at 11pt size.", fontsize=11
                )
        path = self.save_pdf(rel_path, doc)
        with pymupdf.open(str(path)) as doc_again:
            doc_again.set_toc(
                [[1, "Chapter 1 Overview", 1], [2, "1. Introduction", 2], [1, "Chapter 2", 3]]
            )
            doc_again.saveIncr()
        return path

    def test_overview_common_fields_citation_and_no_line_fields(self):
        self._make_overview_pdf()
        result = self.execute(
            "read_file",
            {
                "path": "papers/manuscript.pdf",
                "offset": 999,
                "limit": 1,
                "include_line_numbers": True,
            },
        )
        self.assert_pdf_ok(result)
        data = result.data
        self.assertEqual(data["kind"], "pdf")
        self.assertEqual(data["path"], "papers/manuscript.pdf")
        self.assertNotIn("\\", data["path"])
        self.assertEqual(data["page_count"], 5)
        self.assertIsInstance(data["content"], str)
        self.assertTrue(data["content"])
        self.assertTrue(data["content"].startswith("[p.1]"), data["content"][:40])
        self.assertIn("pdf:", data["citation_hint"])
        self.assertIn("#page=", data["citation_hint"])
        self.assertIsInstance(data["truncated"], bool)
        self.assertIs(data["has_more"], True)
        self.assertIsInstance(data["toc"], list)
        self.assertIsInstance(data["sections"], list)
        self.assertIn("title", data)
        for field in LINE_FIELDS:
            self.assertNotIn(field, data)

        for item in data["toc"]:
            for key in ("level", "title", "page"):
                self.assertIn(key, item)

    def test_overview_toc_empty_without_bookmarks_and_single_page_has_more(self):
        self.make_numbered_pdf("no_toc_one.pdf", 1)
        result = self.execute("read_file", {"path": "no_toc_one.pdf"})
        self.assertTrue(result.ok, result.error)
        self.assertIn("toc", result.data)
        self.assertEqual(result.data["toc"], [])
        self.assertIn("has_more", result.data)
        self.assertIs(result.data["has_more"], False)
        self.assertIsInstance(result.data["truncated"], bool)
        self.assertIsInstance(result.data["sections"], list)
        self.assertTrue(result.data["content"].startswith("[p.1]"))
        self.assertEqual(result.data["page_count"], 1)

    def test_toc_and_font_based_sections_and_fig_caption_filtered(self):
        self._make_overview_pdf()
        result = self.execute("read_file", {"path": "papers/manuscript.pdf"})
        self.assert_pdf_ok(result)
        data = result.data

        self.assertIn("toc", data)
        self.assertIn("sections", data)
        toc_titles = [item["title"] for item in data["toc"]]
        self.assertIn("Chapter 1 Overview", toc_titles)
        self.assertIn("1. Introduction", toc_titles)
        for item in data["toc"]:
            self.assertIsInstance(item["level"], int)
            self.assertIsInstance(item["title"], str)
            self.assertIsInstance(item["page"], int)
            self.assertTrue(1 <= item["page"] <= data["page_count"])

        sections = data["sections"]
        self.assertIsInstance(sections, list)
        self.assertTrue(sections, "应识别出大号粗体章节标题")
        matched = [s for s in sections if "1. Introduction" in str(s.get("title", ""))]
        self.assertTrue(matched, f"sections 未找到 1. Introduction：{str(sections)[:400]}")
        self.assertEqual(matched[0]["page"], 2)
        self.assertFalse(
            any("Fig. 1" in str(s.get("title", "")) for s in sections),
            f"小字号图注不应进入 sections：{str(sections)[:400]}",
        )
        self.assertFalse(
            any("Document body line" in str(s.get("title", "")) for s in sections),
            f"正文不应误判为章节标题：{str(sections)[:400]}",
        )


class PdfPagesRangeTests(PdfToolTestCase):
    def _assert_page_markers_only(self, content, expected_pages, forbidden_pages):
        for page_no in expected_pages:
            self.assertIn(f"[p.{page_no}]", content)
        for page_no in forbidden_pages:
            self.assertNotIn(f"[p.{page_no}]", content)

    def _content_page_numbers(self, content):
        return [int(n) for n in re.findall(r"\[p\.(\d+)\]", content)]

    def test_valid_pages_expressions_and_structure(self):
        self.make_numbered_pdf("pages10.pdf", 10)

        result = self.execute("read_file", {"path": "pages10.pdf", "pages": "3-8"})
        self.assert_pdf_ok(result)
        data = result.data
        self.assertEqual(data["kind"], "pdf")
        self.assertEqual(data["start_page"], 3)
        self.assertEqual(data["end_page"], 8)
        self.assertEqual(data["page_count"], 10)
        self.assertNotIn("pages_content", data)
        self.assertEqual(
            self._content_page_numbers(data["content"]), [3, 4, 5, 6, 7, 8]
        )
        for page_no in (3, 4, 5, 6, 7, 8):
            self.assertIn(f"PAGE_MARK_{page_no}", data["content"])
        self._assert_page_markers_only(data["content"], [3, 8], [2, 9])
        self.assertIn("pdf:", data["citation_hint"])
        self.assertIn("#page=", data["citation_hint"])
        for field in LINE_FIELDS:
            self.assertNotIn(field, data)

        multi = self.execute(
            "read_file", {"path": "pages10.pdf", "pages": "1,3,5-7"}
        )
        self.assertTrue(multi.ok, multi.error)
        self.assertEqual(multi.data.get("kind"), "pdf")
        self.assertNotIn("pages_content", multi.data)
        self.assertEqual(
            self._content_page_numbers(multi.data["content"]), [1, 3, 5, 6, 7]
        )
        self.assertEqual(multi.data["start_page"], 1)
        self.assertEqual(multi.data["end_page"], 7)
        self._assert_page_markers_only(multi.data["content"], [1, 3, 5, 6, 7], [2, 4, 8])

        spaced = self.execute(
            "read_file", {"path": "pages10.pdf", "pages": " 1, 3 "}
        )
        self.assertTrue(spaced.ok, spaced.error)
        self.assertEqual(spaced.data.get("kind"), "pdf")
        self.assertNotIn("pages_content", spaced.data)
        self.assertEqual(self._content_page_numbers(spaced.data["content"]), [1, 3])

        dup_unsorted = self.execute(
            "read_file", {"path": "pages10.pdf", "pages": "5,2,5,3"}
        )
        self.assertTrue(dup_unsorted.ok, dup_unsorted.error)
        self.assertEqual(dup_unsorted.data.get("kind"), "pdf")
        self.assertNotIn("pages_content", dup_unsorted.data)
        self.assertEqual(
            self._content_page_numbers(dup_unsorted.data["content"]), [2, 3, 5]
        )

    def test_invalid_pages_syntax_returns_invalid_page_range(self):
        self.make_numbered_pdf("pages10.pdf", 10)
        for bad in ("abc", "0", "4-2", "-1", "1,,2", "0-3", "1-2-3", "2,a", "1.5"):
            with self.subTest(pages=bad):
                self.assert_error_code(
                    self.execute("read_file", {"path": "pages10.pdf", "pages": bad}),
                    "invalid_page_range",
                )

    def test_start_out_of_bounds_and_end_clamped_to_last_page(self):
        self.make_numbered_pdf("pages10.pdf", 10)
        self.assert_error_code(
            self.execute("read_file", {"path": "pages10.pdf", "pages": "11-12"}),
            "page_range_out_of_bounds",
        )
        self.assert_error_code(
            self.execute("read_file", {"path": "pages10.pdf", "pages": "20"}),
            "page_range_out_of_bounds",
        )

        result = self.execute("read_file", {"path": "pages10.pdf", "pages": "8-12"})
        self.assert_pdf_ok(result)
        data = result.data
        self.assertEqual(data["start_page"], 8)
        self.assertEqual(data["end_page"], 10)
        self.assertNotIn("pages_content", data)
        self.assertEqual(self._content_page_numbers(data["content"]), [8, 9, 10])
        self._assert_page_markers_only(data["content"], [8, 10], [7, 11])
        self.assertIs(data["truncated"], True)
        self.assertTrue(isinstance(data.get("note"), str) and data["note"].strip())

    def test_single_read_capped_at_20_pages(self):
        self.make_numbered_pdf("pages30.pdf", 30)
        result = self.execute("read_file", {"path": "pages30.pdf", "pages": "1-30"})
        self.assert_pdf_ok(result)
        data = result.data
        self.assertNotIn("pages_content", data)
        returned_pages = self._content_page_numbers(data["content"])
        self.assertEqual(returned_pages, list(range(1, 21)))
        self.assertIn("[p.20]", data["content"])
        self.assertNotIn("[p.21]", data["content"])
        self.assertNotIn("PAGE_MARK_21", data["content"])
        self.assertIs(data["truncated"], True)
        self.assertIs(data["has_more"], True)

    def test_single_page_over_64kb_truncated_by_bytes_without_garbled_utf8(self):
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=9500)
        line = "汉字边界测试utf8编码" * 10
        for i in range(550):
            page.insert_text(
                (30, 20 + i * 16), line, fontsize=10, fontname="china-s"
            )
        target = self.save_pdf("long_page.pdf", doc)
        with pymupdf.open(str(target)) as check_doc:
            raw_text = check_doc[0].get_text("text")
        self.assertGreater(len(raw_text.encode("utf-8")), MAX_PDF_TEXT_BYTES)

        result = self.execute("read_file", {"path": "long_page.pdf", "pages": "1"})
        self.assert_pdf_ok(result)
        data = result.data
        self.assertNotIn("pages_content", data)
        content = data["content"]
        self.assertTrue(content.startswith("[p.1]"), content[:40])
        content_bytes = content.encode("utf-8")
        self.assertGreater(len(content_bytes), 0)
        self.assertLessEqual(len(content_bytes), MAX_PDF_TEXT_BYTES)
        self.assertNotIn("�", content)
        self.assertTrue(data["truncated"] or data["has_more"])

    def test_two_column_text_not_interleaved_line_by_line(self):
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        left_lines = [
            "LEFT_A1 alpha first sentence",
            "LEFT_A2 beta second sentence",
            "LEFT_A3 gamma third sentence",
        ]
        right_lines = [
            "RIGHT_B1 delta first sentence",
            "RIGHT_B2 epsilon second sentence",
            "RIGHT_B3 zeta third sentence",
        ]
        for idx, text in enumerate(left_lines):
            page.insert_text((50, 60 + idx * 18), text, fontsize=10)
        for idx, text in enumerate(right_lines):
            page.insert_text((350, 60 + idx * 18), text, fontsize=10)
        self.save_pdf("twocol.pdf", doc)

        result = self.execute("read_file", {"path": "twocol.pdf", "pages": "1"})
        self.assert_pdf_ok(result)
        self.assertNotIn("pages_content", result.data)
        text = result.data["content"]

        positions = [text.find(token) for token in [
            "LEFT_A1", "LEFT_A2", "LEFT_A3", "RIGHT_B1", "RIGHT_B2", "RIGHT_B3"
        ]]
        for token, pos in zip(
            ("LEFT_A1", "LEFT_A2", "LEFT_A3", "RIGHT_B1", "RIGHT_B2", "RIGHT_B3"),
            positions,
        ):
            self.assertGreaterEqual(pos, 0, f"缺少文本 {token}：{text[:400]}")
        self.assertTrue(
            positions[0] < positions[1] < positions[2] < positions[3] < positions[4] < positions[5],
            f"双栏阅读顺序发生交错：{positions}\n{text[:400]}",
        )

    def test_image_only_and_blank_pages_hint_render_option(self):
        doc = pymupdf.open()
        page1 = doc.new_page()
        page1.insert_text((50, 60), "Text page one content", fontsize=11)

        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 120, 120))
        pix.clear_with(180)
        png_bytes = pix.tobytes("png")
        page2 = doc.new_page(width=595, height=842)
        page2.insert_image(pymupdf.Rect(50, 50, 250, 250), stream=png_bytes)

        doc.new_page(width=595, height=842)
        self.save_pdf("scanned.pdf", doc)

        for pages_arg in ("2", "3"):
            with self.subTest(pages=pages_arg):
                result = self.execute(
                    "read_file", {"path": "scanned.pdf", "pages": pages_arg}
                )
                self.assertTrue(result.ok, result.error)
                combined = str(result.data.get("content", "")) + "\n" + str(
                    result.data.get("note", "")
                )
                self.assertTrue(
                    "无可提取文字层" in combined
                    or "render=true" in combined.lower(),
                    f"缺少无文字层提示：{combined[:400]}",
                )


class PdfQueryTests(PdfToolTestCase):
    def _make_query_pdf(self):
        doc = pymupdf.open()
        texts = [
            "The Drone flies over the field. Another drone lands safely here.",
            "Completely unrelated paragraph with birds and clouds only.",
            "DRONE fleet study: a Drone network and three more drone nodes.",
            "Final page discusses aerial vehicles and sensors only.",
        ]
        for text in texts:
            page = doc.new_page()
            page.insert_text((50, 60), text, fontsize=11)
        self.save_pdf("query.pdf", doc)

    def test_query_case_insensitive_fields_snippet_and_page_marker(self):
        self._make_query_pdf()
        result = self.execute("read_file", {"path": "query.pdf", "query": "DRONE"})
        self.assert_pdf_ok(result)
        data = result.data

        self.assertIn("matches", data)
        self.assertIsInstance(data["matches"], list)
        self.assertTrue(data["matches"])
        self.assertIsInstance(data["total_matches"], int)
        self.assertGreater(data["total_matches"], 0)
        self.assertGreaterEqual(data["total_matches"], len(data["matches"]))
        self.assertIn("searched_pages", data)
        self.assertIsInstance(data["content"], str)
        self.assertIn("[p.", data["content"])

        matched_pages = {item["page"] for item in data["matches"]}
        self.assertTrue(matched_pages.issubset({1, 2, 3, 4}), matched_pages)
        self.assertNotIn(2, matched_pages)
        self.assertIn(1, matched_pages)
        self.assertIn(3, matched_pages)
        for item in data["matches"]:
            self.assertEqual(set(item.keys()), {"page", "match_count"})
            self.assertNotIn("snippet", item)
            self.assertIsInstance(item["page"], int)
            self.assertIn(item["page"], (1, 3))
            self.assertIsInstance(item["match_count"], int)
            self.assertGreaterEqual(item["match_count"], 1)

        matches_json = json.dumps(data["matches"], ensure_ascii=False)
        self.assertNotIn("Drone", matches_json)
        self.assertIn("Drone", data["content"])
        self.assertIn("Drone flies over", data["content"])
        snippet_lines = [
            line for line in data["content"].splitlines() if "drone" in line.lower()
        ]
        self.assertTrue(snippet_lines, data["content"][:400])
        for line in snippet_lines:
            self.assertNotIn(line, matches_json)

    def test_query_scoped_by_pages_and_zero_hits(self):
        self._make_query_pdf()
        scoped = self.execute(
            "read_file", {"path": "query.pdf", "query": "DRONE", "pages": "3"}
        )
        self.assert_pdf_ok(scoped)
        self.assertIn("matches", scoped.data)
        self.assertTrue(scoped.data["matches"])
        self.assertTrue(
            all(item["page"] == 3 for item in scoped.data["matches"]),
            str(scoped.data["matches"])[:400],
        )

        scoped_miss = self.execute(
            "read_file", {"path": "query.pdf", "query": "DRONE", "pages": "2"}
        )
        self.assert_pdf_ok(scoped_miss)
        self.assertIn("total_matches", scoped_miss.data)
        self.assertIn("matches", scoped_miss.data)
        self.assertEqual(scoped_miss.data["total_matches"], 0)
        self.assertEqual(scoped_miss.data["matches"], [])

        no_hit = self.execute(
            "read_file", {"path": "query.pdf", "query": "zzz_nonexistent_keyword_999"}
        )
        self.assert_pdf_ok(no_hit)
        self.assertIn("total_matches", no_hit.data)
        self.assertIn("matches", no_hit.data)
        self.assertEqual(no_hit.data["total_matches"], 0)
        self.assertEqual(no_hit.data["matches"], [])


class PdfRenderTests(PdfToolTestCase):
    def test_render_default_first_page_fields_and_extract_tool_images(self):
        self.make_numbered_pdf("render_sample.pdf", 5)
        result = self.execute(
            "read_file", {"path": "render_sample.pdf", "render": True}
        )
        self.assert_pdf_ok(result)
        data = result.data
        self.assertEqual(data["kind"], "pdf")
        self.assertIn("images", data)
        self.assertIsInstance(data["images"], list)
        self.assertEqual(len(data["images"]), 1)
        self.assertIsInstance(data["content"], str)
        self.assertTrue(data["content"])
        self.assertIn("[p.1]", data["content"])
        self.assertIn("PAGE_MARK_1", data["content"])

        extracted = extract_tool_images("read_file", data)
        self.assertEqual(len(extracted), len(data["images"]))
        self.assertEqual(
            [item["id"] for item in extracted],
            [item["id"] for item in data["images"]],
        )

        for img in data["images"]:
            self.assertEqual(img["page"], 1)
            self.assertEqual(img["mime_type"], "image/png")
            self.assertEqual(img["filename"], "render_sample_p1.png")
            self.assertGreater(img["width"], 0)
            self.assertGreater(img["height"], 0)
            self.assertGreater(img["size_bytes"], 0)
            self.assertTrue(img["url"])
            self.assertTrue(img["id"])

            found = self.attachment_store.get_file(img["id"])
            self.assertIsNotNone(found)
            blob_path, _info = found
            self.assertTrue(blob_path.is_file())
            raw_png = blob_path.read_bytes()
            self.assertTrue(raw_png.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertTrue(is_valid_image_data(raw_png))

    def test_render_pages_2_to_5_capped_to_first_three(self):
        self.make_numbered_pdf("render_sample.pdf", 5)
        result = self.execute(
            "read_file", {"path": "render_sample.pdf", "render": True, "pages": "2-5"}
        )
        self.assert_pdf_ok(result)
        data = result.data
        self.assertIn("images", data)
        images = data["images"]
        self.assertEqual(len(images), 3)
        self.assertEqual([img["page"] for img in images], [2, 3, 4])
        self.assertIs(data["truncated"], True)
        self.assertTrue(isinstance(data.get("note"), str) and data["note"].strip())
        for img, page_no in zip(images, (2, 3, 4)):
            self.assertEqual(img["filename"], f"render_sample_p{page_no}.png")
            self.assertEqual(img["mime_type"], "image/png")
        for page_no in (2, 3, 4):
            self.assertIn(f"[p.{page_no}]", data["content"])
            self.assertIn(f"PAGE_MARK_{page_no}", data["content"])
        self.assertNotIn("[p.5]", data["content"])
        self.assertNotIn("PAGE_MARK_5", data["content"])
        self.assertEqual(len(extract_tool_images("read_file", data)), 3)

    def test_render_without_attachment_store_does_not_crash(self):
        self.make_numbered_pdf("no_store.pdf", 2)
        ctx = ToolContext(
            workspace=str(self.workspace),
            permission_mode=PERMISSION_MODE_AUTO,
            attachment_store=None,
        )
        result = self.execute(
            "read_file", {"path": "no_store.pdf", "render": True}, ctx=ctx
        )
        self.assert_pdf_ok(result)
        self.assertIsInstance(result.data.get("images", []), list)


class PdfV0151ContractTests(PdfToolTestCase):
    def test_精读无_pages_content_且完整序列化不重复(self):
        doc = pymupdf.open()
        for page_no in range(1, 6):
            page = doc.new_page(width=595, height=842)
            page.insert_text(
                (50, 80),
                f"UNIQUE_FEATURE_SENTENCE_P{page_no}_alpha appears here once.",
                fontsize=11,
            )
            page.insert_text(
                (50, 110),
                f"Ordinary body paragraph on page {page_no} with extra context words.",
                fontsize=11,
            )
        self.save_pdf("dedup.pdf", doc)

        result = self.execute("read_file", {"path": "dedup.pdf", "pages": "2-3"})
        self.assert_pdf_ok(result)
        data = result.data
        self.assertNotIn("pages_content", data)
        content = data["content"]
        self.assertEqual(content.count("[p.2]"), 1)
        self.assertEqual(content.count("[p.3]"), 1)

        serialized = json.dumps(data, ensure_ascii=False)
        for page_no in (2, 3):
            token = f"UNIQUE_FEATURE_SENTENCE_P{page_no}_alpha"
            self.assertEqual(content.count(token), 1, content[:500])
            self.assertEqual(serialized.count(token), 1, serialized[:500])

    def test_单栏多行公式视觉行顺序与上下标合并(self):
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        page.insert_text(
            (50, 90),
            "BODY_PARAGRAPH_ABOVE ordinary introduction text before the displayed equation.",
            fontsize=11,
        )
        # 求和上限视觉行 y=200：窄片段跨中线附近分布
        page.insert_text((255, 200), "UPPER_LIMIT_L", fontsize=9)
        page.insert_text((318, 200), "N", fontsize=9)
        page.insert_text((332, 200), "T", fontsize=9)
        # 主体行 y=228
        page.insert_text((150, 228), "MAIN_MIN_BODY", fontsize=12)
        page.insert_text((252, 228), "∑", fontsize=13, fontname="china-s")
        page.insert_text((272, 228), "EXPR_TAIL", fontsize=11)
        # 求和下限视觉行 y=256（小字号，中心略偏中线右侧）
        page.insert_text((282, 256), "LOWER_t1", fontsize=8)
        # 约束行 y=280：主词 + 小字号偏移窄片段
        page.insert_text((120, 280), "ST_CONSTRAINT_ALPHA", fontsize=11)
        page.insert_text((265, 282), "sub_k", fontsize=8)
        page.insert_text((308, 282), "cond_idx", fontsize=8)
        # WHERE 正文行 y=315：主词 + 下标窄 span + 右侧解释词在同一视觉行
        page.insert_text((60, 315), "WHERE_CLAUSE", fontsize=10)
        page.insert_text((145, 316.5), "idx", fontsize=8)
        page.insert_text((162, 315), "follows_here", fontsize=10)
        page.insert_text(
            (50, 360),
            "BODY_PARAGRAPH_BELOW ordinary conclusion text after the displayed equation.",
            fontsize=11,
        )
        self.save_pdf("formula.pdf", doc)

        result = self.execute("read_file", {"path": "formula.pdf", "pages": "1"})
        self.assert_pdf_ok(result)
        content = result.data["content"]

        ordered_tokens = [
            "UPPER_LIMIT_L",
            "MAIN_MIN_BODY",
            "LOWER_t1",
            "ST_CONSTRAINT_ALPHA",
            "WHERE_CLAUSE",
        ]
        positions = [content.find(token) for token in ordered_tokens]
        for token, pos in zip(ordered_tokens, positions):
            self.assertGreaterEqual(pos, 0, f"缺少 {token}：\n{content}")
        self.assertTrue(
            positions[0] < positions[1] < positions[2] < positions[3] < positions[4],
            f"公式视觉行顺序错误：{positions}\n{content}",
        )

        where_lines = [line for line in content.splitlines() if "WHERE_CLAUSE" in line]
        self.assertEqual(len(where_lines), 1, content)
        self.assertIn("idx", where_lines[0])
        self.assertIn("follows_here", where_lines[0])
        self.assertIsNone(
            re.search(r" {5,}", content), f"存在连续对齐空格：{content!r}"
        )

    def test_真双栏至少5行先左后右(self):
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        for i in range(5):
            y = 60 + i * 22
            page.insert_text(
                (50, y),
                f"LEFT_COL_SENTENCE_{i + 1} alpha beta",
                fontsize=10,
            )
            page.insert_text(
                (340, y),
                f"RIGHT_COL_SENTENCE_{i + 1} epsilon zeta",
                fontsize=10,
            )
        self.save_pdf("true_twocol.pdf", doc)

        result = self.execute("read_file", {"path": "true_twocol.pdf", "pages": "1"})
        self.assert_pdf_ok(result)
        content = result.data["content"]
        left_positions = [content.find(f"LEFT_COL_SENTENCE_{i}") for i in range(1, 6)]
        right_positions = [content.find(f"RIGHT_COL_SENTENCE_{i}") for i in range(1, 6)]
        self.assertTrue(all(p >= 0 for p in left_positions), content)
        self.assertTrue(all(p >= 0 for p in right_positions), content)
        self.assertTrue(
            left_positions == sorted(left_positions)
            and right_positions == sorted(right_positions)
            and max(left_positions) < min(right_positions),
            f"真双栏未先左后右：L={left_positions} R={right_positions}\n{content}",
        )

    def test_细填充矩形三线表转Markdown管道表(self):
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        for y in (200, 250, 300, 350, 400):
            page.draw_rect(
                pymupdf.Rect(50, y, 545, y + 0.6), color=None, fill=(0, 0, 0)
            )
        page.insert_text(
            (50, 120),
            "BEFORE_TABLE_PARAGRAPH intro text with ordinary sentence length.",
            fontsize=11,
        )
        page.insert_text(
            (50, 450),
            "AFTER_TABLE_PARAGRAPH outro text with ordinary sentence length.",
            fontsize=11,
        )
        # 表头带 (200, 250)：col2 两行表头 Disp / retention
        page.insert_text((60, 228), "Config", fontsize=9)
        page.insert_text((180, 222), "Disp", fontsize=9)
        page.insert_text((180, 240), "retention", fontsize=9)
        page.insert_text((280, 228), "RMSE", fontsize=9)
        page.insert_text((365, 228), "MAE", fontsize=9)
        page.insert_text((450, 228), "Score", fontsize=9)
        # 数据带 1 (250, 300)：两行标签 + 垂直居中数字
        page.insert_text((60, 272), "Enhanced field and joint", fontsize=9)
        page.insert_text((60, 292), "optimization", fontsize=9)
        for x, val in zip((180, 280, 365, 450), ("2.782", "4.648", "0.751", "1.902")):
            page.insert_text((x, 283), val, fontsize=10)
        # 数据带 2 (300, 350) 与数据带 3 (350, 400)
        page.insert_text((60, 330), "Equal-weight base", fontsize=9)
        for x, val in zip((180, 280, 365, 450), ("1.234", "2.345", "0.456", "0.789")):
            page.insert_text((x, 330), val, fontsize=10)
        page.insert_text((60, 380), "Baseline config", fontsize=9)
        for x, val in zip((180, 280, 365, 450), ("3.456", "5.678", "0.987", "2.345")):
            page.insert_text((x, 380), val, fontsize=10)
        self.save_pdf("table.pdf", doc)

        result = self.execute("read_file", {"path": "table.pdf", "pages": "1"})
        self.assert_pdf_ok(result)
        data = result.data
        content = data["content"]

        pipe_lines = [
            line.strip() for line in content.splitlines() if line.strip().startswith("|")
        ]
        self.assertTrue(pipe_lines, f"未输出 Markdown 管道表：\n{content}")
        self.assertTrue(all(line.count("|") >= 3 for line in pipe_lines), pipe_lines)
        self.assertTrue(
            any(
                all(
                    token in line
                    for token in (
                        "Enhanced field and joint",
                        "optimization",
                        "2.782",
                        "4.648",
                        "0.751",
                    )
                )
                for line in pipe_lines
            ),
            f"两行标签与数字未合到同一行：{pipe_lines}",
        )
        self.assertTrue(
            any(
                any("Disp" in cell and "retention" in cell for cell in line.split("|"))
                for line in pipe_lines
            ),
            f"两行表头未合到同一单元格：{pipe_lines}",
        )

        data_pipe_lines = [line for line in pipe_lines if "---" not in line]
        self.assertTrue(data_pipe_lines)
        cell_lengths = {len(line.split("|")) for line in data_pipe_lines}
        self.assertEqual(len(cell_lengths), 1, f"各行列数不一致：{pipe_lines}")
        for line in data_pipe_lines:
            non_empty_cells = [c for c in line.split("|") if c.strip()]
            self.assertEqual(len(non_empty_cells), 5, f"列对齐出现多余空列：{line}")

        for marker in ("BEFORE_TABLE_PARAGRAPH", "AFTER_TABLE_PARAGRAPH"):
            self.assertIn(marker, content)
            self.assertFalse(any(marker in line for line in pipe_lines))

        self.assertIn("render=true", data.get("note", ""))
        self.assertFalse(data.get("images"))

    def test_公式页note提示看图且未传render不出图(self):
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        page.insert_text((50, 70), "Ordinary body paragraph before formulas.", fontsize=11)
        for row in range(4):
            y = 160 + row * 32
            page.insert_text((60, y), "∑", fontsize=12, fontname="china-s")
            page.insert_text((74, y + 3), "i=1", fontsize=8)
            page.insert_text((94, y - 4), "T", fontsize=8)
            page.insert_text(
                (110, y), f"formula body expression row {row} terms", fontsize=11
            )
        target = self.save_pdf("formula_note.pdf", doc)
        with pymupdf.open(str(target)) as check_doc:
            sigma_lines = [
                line for line in check_doc[0].get_text("text").splitlines() if "∑" in line
            ]
        self.assertGreaterEqual(len(sigma_lines), 3, sigma_lines)

        result = self.execute("read_file", {"path": "formula_note.pdf", "pages": "1"})
        self.assert_pdf_ok(result)
        data = result.data
        self.assertIn("render=true", data.get("note", ""))
        self.assertFalse(data.get("images"))

    def test_render_无文字层页同时出图与文字层提示(self):
        doc = pymupdf.open()
        page1 = doc.new_page(width=595, height=842)
        page1.insert_text((50, 60), "Page one ordinary text layer.", fontsize=11)
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 120, 120))
        pix.clear_with(180)
        png_bytes = pix.tobytes("png")
        page2 = doc.new_page(width=595, height=842)
        page2.insert_image(pymupdf.Rect(50, 50, 250, 250), stream=png_bytes)
        self.save_pdf("render_scanned.pdf", doc)

        result = self.execute(
            "read_file",
            {"path": "render_scanned.pdf", "render": True, "pages": "2"},
        )
        self.assert_pdf_ok(result)
        data = result.data
        self.assertEqual(len(data["images"]), 1)
        self.assertEqual(data["images"][0]["mime_type"], "image/png")
        self.assertIn("[p.2]", data["content"])
        combined = str(data.get("content", "")) + "\n" + str(data.get("note", ""))
        self.assertTrue(
            "无可提取文字层" in combined or "render=true" in combined.lower(),
            f"缺少无文字层提示：{combined[:400]}",
        )


class WriteFilePdfGuardTests(PdfToolTestCase):
    def test_write_file_all_modes_reject_pdf_and_keep_sha256(self):
        self.make_numbered_pdf("protected.pdf", 3)
        self.make_numbered_pdf("protected_upper.PDF", 3)

        for rel in ("protected.pdf", "protected_upper.PDF"):
            target = self.workspace / rel
            original_hash = hashlib.sha256(target.read_bytes()).hexdigest()
            calls = (
                {"mode": "write", "content": "overwrite payload"},
                {"mode": "replace", "start_line": 1, "content": "replaced"},
                {"mode": "insert", "start_line": 1, "content": "inserted"},
                {"mode": "delete", "start_line": 1},
            )
            for extra in calls:
                with self.subTest(rel=rel, mode=extra["mode"]):
                    result = self.execute(
                        "write_file", {"path": rel, **extra}
                    )
                    self.assertFalse(result.ok, f"不应允许写入 PDF：{extra}")
                    self.assertIsNotNone(result.error)
                    self.assertNotEqual(result.error.code, "internal_error")
                    self.assertTrue(result.error.code)
                    current_hash = hashlib.sha256(target.read_bytes()).hexdigest()
                    self.assertEqual(current_hash, original_hash)

    def test_write_file_normal_text_modes_still_work(self):
        write_res = self.execute(
            "write_file", {"path": "notes.txt", "content": "alpha\nbeta\n"}
        )
        self.assertTrue(write_res.ok, write_res.error)

        replace_res = self.execute(
            "write_file",
            {"path": "notes.txt", "mode": "replace", "start_line": 1, "content": "ALPHA"},
        )
        self.assertTrue(replace_res.ok, replace_res.error)

        insert_res = self.execute(
            "write_file",
            {"path": "notes.txt", "mode": "insert", "start_line": 2, "content": "mid"},
        )
        self.assertTrue(insert_res.ok, insert_res.error)

        delete_res = self.execute(
            "write_file",
            {"path": "notes.txt", "mode": "delete", "start_line": 3},
        )
        self.assertTrue(delete_res.ok, delete_res.error)
        self.assertEqual(
            (self.workspace / "notes.txt").read_text(encoding="utf-8"), "ALPHA\nmid\n"
        )


if __name__ == "__main__":
    unittest.main()

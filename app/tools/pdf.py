from __future__ import annotations

import os
import re
from typing import Any

from app.attachments import AttachmentError
from app.tools.base import ToolContext, ToolError, truncate_utf8_bytes


MAX_PDF_BYTES = 100 * 1024 * 1024
MAX_PDF_PAGES_PER_READ = 20
MAX_PDF_TEXT_BYTES = 64 * 1024
MAX_PDF_RENDER_PAGES = 3
MAX_PDF_MATCHES = 50
MAX_PDF_SECTIONS = 80

_NULL_LIKE_STRINGS = frozenset({"", "null", "none", "nil", "undefined"})
_PAGE_ITEM_RE = re.compile(r"^(\d+)(?:\s*-\s*(\d+))?$")
_SECTION_NUM_RE = re.compile(r"^\d+(?:\.\d+)*[.)]?\s+\S")
_SECTION_WORD_RE = re.compile(
    r"^(?:abstract|highlights|introduction|related work|background|methods?|materials and methods|"
    r"results(?: and discussion)?|discussion|conclusions?|references|acknowledg\w*|appendix|keywords)\b",
    re.IGNORECASE,
)
_CAPTION_RE = re.compile(r"^(?:fig\.?|figure|table|tab\.?)\s*\d", re.IGNORECASE)


def normalize_nullable_str(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str) and value.strip().lower() in _NULL_LIKE_STRINGS:
        return None
    return value


def parse_page_ranges(raw_pages: str, page_count: int) -> tuple[list[int], bool]:
    text = raw_pages.strip()
    if not text:
        raise ToolError("invalid_page_range", "页码范围不能为空。")
    intervals: list[tuple[int, int]] = []
    for raw_part in text.split(","):
        part = raw_part.strip()
        match = _PAGE_ITEM_RE.match(part)
        if not match:
            raise ToolError(
                "invalid_page_range",
                f"非法页码表达式：{raw_part!r}。请使用如 3-8 或 1,3,5-7 的格式。",
            )
        start = int(match.group(1))
        end = int(match.group(2)) if match.group(2) is not None else start
        if start < 1 or end < 1 or end < start:
            raise ToolError(
                "invalid_page_range",
                f"页码区间无效：{part!r}（页码需 >= 1 且区间不能倒序）。",
            )
        intervals.append((start, end))

    min_start = min(start for start, _ in intervals)
    if min_start > page_count:
        raise ToolError(
            "page_range_out_of_bounds",
            f"起始页码 {min_start} 超出 PDF 总页数 {page_count}。",
            {"page_count": page_count},
        )

    selected: set[int] = set()
    clamped = False
    for start, end in intervals:
        if end > page_count or start > page_count:
            clamped = True
        if start > page_count:
            continue
        for page_no in range(start, min(end, page_count) + 1):
            selected.add(page_no)
    ordered = sorted(selected)
    if not ordered:
        raise ToolError(
            "page_range_out_of_bounds",
            f"指定页码超出 PDF 总页数 {page_count}。",
            {"page_count": page_count},
        )
    return ordered, clamped


def _extract_page_blocks(page: Any) -> list[dict[str, Any]]:
    page_width = float(page.rect.width) or 1.0
    center_x = page_width / 2.0
    full_blocks: list[dict[str, Any]] = []
    column_blocks: list[dict[str, Any]] = []

    for block in page.get_text("dict").get("blocks", []) or []:
        if block.get("type") != 0:
            continue
        lines_text: list[str] = []
        for line in block.get("lines", []) or []:
            line_str = "".join(str(s.get("text", "")) for s in line.get("spans", []) or [])
            if line_str.strip():
                lines_text.append(line_str)
        if not lines_text:
            continue
        text = "\n".join(lines_text).strip()
        x0, y0, x1, y1 = (float(v) for v in block["bbox"])
        width = x1 - x0
        yc = (y0 + y1) / 2.0
        crosses_mid = x0 < center_x < x1
        if width >= page_width * 0.62 or (crosses_mid and width >= page_width * 0.50):
            full_blocks.append({"y0": y0, "text": text})
        else:
            col = 0 if (x0 + x1) / 2.0 < center_x else 1
            column_blocks.append({"y0": y0, "x0": x0, "yc": yc, "text": text, "col": col})

    full_blocks.sort(key=lambda item: item["y0"])
    column_blocks.sort(key=lambda item: (item["y0"], item["x0"]))

    buckets: list[list[dict[str, Any]]] = [[] for _ in range(len(full_blocks) + 1)]
    for item in column_blocks:
        band_index = len(full_blocks)
        for idx, fb in enumerate(full_blocks):
            if item["yc"] < fb["y0"]:
                band_index = idx
                break
        buckets[band_index].append(item)

    ordered: list[str] = []
    for idx in range(len(full_blocks) + 1):
        band = buckets[idx]
        ordered.extend(b["text"] for b in band if b["col"] == 0)
        ordered.extend(b["text"] for b in band if b["col"] == 1)
        if idx < len(full_blocks):
            ordered.append(full_blocks[idx]["text"])
    return "\n\n".join(ordered)


def _extract_page_text(page: Any) -> str:
    try:
        return _extract_page_blocks(page)
    except Exception:
        return page.get_text("text") or ""


def _extract_toc(doc: Any) -> list[dict[str, Any]]:
    try:
        raw_toc = doc.get_toc(simple=True) or []
    except Exception:
        return []
    toc: list[dict[str, Any]] = []
    for entry in raw_toc:
        try:
            level, title, page_no = entry[0], entry[1], entry[2]
            if int(page_no) < 1:
                continue
            toc.append(
                {
                    "level": int(level),
                    "title": str(title),
                    "page": int(page_no),
                }
            )
        except Exception:
            continue
    return toc


def _looks_like_section_title(text: str) -> bool:
    cleaned = text.strip()
    if not (2 <= len(cleaned) <= 120):
        return False
    if cleaned.isdigit() or _CAPTION_RE.match(cleaned):
        return False
    if _SECTION_NUM_RE.match(cleaned):
        return True
    return bool(_SECTION_WORD_RE.match(cleaned))


def _extract_sections(doc: Any, page_count: int) -> list[dict[str, Any]]:
    size_weights: dict[float, int] = {}
    page_line_records: list[tuple[int, list[tuple[float, float, str, bool, float]]]] = []
    scan_pages = min(page_count, 80)

    for page_no in range(1, scan_pages + 1):
        try:
            page_dict = doc[page_no - 1].get_text("dict")
        except Exception:
            continue
        records: list[tuple[float, float, str, bool, float]] = []
        for block in page_dict.get("blocks", []) or []:
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []) or []:
                spans = line.get("spans", []) or []
                text = "".join(str(s.get("text", "")) for s in spans).strip()
                if not text:
                    continue
                size_chars = 0
                bold_chars = 0
                weighted_size_sum = 0.0
                for span in spans:
                    n = len(str(span.get("text", "")).strip())
                    if n <= 0:
                        continue
                    size = round(float(span.get("size") or 0.0), 1)
                    size_weights[size] = size_weights.get(size, 0) + n
                    size_chars += n
                    weighted_size_sum += size * n
                    flags = int(span.get("flags") or 0)
                    fname = str(span.get("font") or "").lower()
                    if flags & 16 or "bold" in fname:
                        bold_chars += n
                if size_chars > 0:
                    avg_size = round(weighted_size_sum / size_chars, 1)
                    bbox = line.get("bbox") or (0, 0, 0, 0)
                    records.append(
                        (float(bbox[1]), float(bbox[0]), text, bold_chars * 2 >= size_chars, avg_size)
                    )
        records.sort(key=lambda item: (item[0], item[1]))
        page_line_records.append((page_no, records))

    if not size_weights:
        return []
    body_size = max(size_weights.items(), key=lambda kv: kv[1])[0]
    if body_size <= 0:
        return []

    sections: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for page_no, records in page_line_records:
        for _y, _x, text, _is_bold, line_size in records:
            if len(sections) >= MAX_PDF_SECTIONS:
                break
            if line_size < body_size * 1.05 or not _looks_like_section_title(text):
                continue
            key = (text, page_no)
            if key in seen:
                continue
            seen.add(key)
            sections.append({"title": text, "page": page_no})
    sections.sort(key=lambda item: item["page"])
    return sections[:MAX_PDF_SECTIONS]


def _citation_hint(display: str) -> str:
    return (
        f"引用本 PDF 内容请使用格式 [引用文字](pdf:{display}#page=N)，"
        "其中 N 为正文中的 [p.N] 物理页码（1 起始），不要使用文本行号。"
    )


def _render_pages(
    doc: Any,
    params: Any,
    base: dict[str, Any],
    stem: str,
    ctx: ToolContext,
) -> dict[str, Any]:
    page_count = base["page_count"]
    notes: list[str] = []
    if params.pages is None:
        requested_pages = [1]
        clamped = False
    else:
        requested_pages, clamped = parse_page_ranges(params.pages, page_count)

    render_pages = requested_pages[:MAX_PDF_RENDER_PAGES]
    truncated = len(requested_pages) > MAX_PDF_RENDER_PAGES or clamped
    if len(requested_pages) > MAX_PDF_RENDER_PAGES:
        notes.append(
            f"单次最多渲染 {MAX_PDF_RENDER_PAGES} 页，剩余页请分批调用（如继续传入后续 pages）。"
        )
    if clamped:
        notes.append(f"请求页码超出 PDF 总页数 {page_count}，区间已夹紧到末页。")

    images: list[dict[str, Any]] = []
    store = ctx.attachment_store
    for page_no in render_pages:
        page = doc[page_no - 1]
        pix = page.get_pixmap(dpi=150)
        png_bytes = pix.tobytes("png")
        filename = f"{stem}_p{page_no}.png"
        if store is not None:
            try:
                stored = store.save_bytes(png_bytes, filename=filename)
            except AttachmentError as exc:
                raise ToolError(exc.code, exc.message, {"path": base["path"]}) from exc
            images.append(
                {
                    "id": stored.id,
                    "filename": stored.filename,
                    "mime_type": "image/png",
                    "width": stored.width or pix.width,
                    "height": stored.height or pix.height,
                    "size_bytes": stored.size_bytes,
                    "url": stored.url,
                    "page": page_no,
                }
            )
    if store is None:
        notes.append("当前未配置附件存储，页面图像未能附带保存。")

    pages_label = "、".join(str(n) for n in render_pages)
    content = (
        f"已渲染第 {pages_label} 页（共 {len(render_pages)} 页，PDF 总页数 {page_count}），"
        "页面图像已通过多模态消息附带。"
    )
    result = {
        **base,
        "content": content,
        "images": images,
        "truncated": truncated,
        "has_more": len(requested_pages) > len(render_pages),
    }
    if notes:
        result["note"] = " ".join(notes)
    return result


def _query_pages(
    doc: Any,
    params: Any,
    query: str,
    base: dict[str, Any],
) -> dict[str, Any]:
    page_count = base["page_count"]
    clamped = False
    if params.pages is not None:
        search_pages, clamped = parse_page_ranges(params.pages, page_count)
    else:
        search_pages = list(range(1, page_count + 1))

    pattern = re.compile(re.escape(query.strip()), re.IGNORECASE)
    matches: list[dict[str, Any]] = []
    searched_pages: list[int] = []
    total_matches = 0
    truncated = clamped
    used_bytes = 0

    for page_no in search_pages:
        try:
            raw_text = doc[page_no - 1].get_text("text") or ""
        except Exception:
            continue
        clean = re.sub(r"\s+", " ", raw_text)
        hits = list(pattern.finditer(clean))
        searched_pages.append(page_no)
        if not hits:
            continue
        total_matches += len(hits)
        snippets = [
            clean[max(0, h.start() - 120) : min(len(clean), h.end() + 120)].strip()
            for h in hits[:3]
        ]
        entry_bytes = sum(len(s.encode("utf-8")) for s in snippets)
        if len(matches) < MAX_PDF_MATCHES and used_bytes + entry_bytes <= MAX_PDF_TEXT_BYTES:
            matches.append(
                {
                    "page": page_no,
                    "snippet": " … ".join(snippets),
                    "match_count": len(hits),
                }
            )
            used_bytes += entry_bytes
        else:
            truncated = True

    if matches:
        content = "\n\n".join(
            f"[p.{m['page']}]（本页命中 {m['match_count']} 处）\n{m['snippet']}" for m in matches
        )
    else:
        content = f"在已检索的 {len(searched_pages)} 页中未找到关键词 {query.strip()!r}。"

    return {
        **base,
        "query": query.strip(),
        "matches": matches,
        "total_matches": total_matches,
        "searched_pages": searched_pages,
        "content": content,
        "truncated": bool(truncated),
    }


def _read_pages_text(
    doc: Any,
    params: Any,
    base: dict[str, Any],
) -> dict[str, Any]:
    page_count = base["page_count"]

    if params.pages is None:
        result = {
            **base,
            "toc": _extract_toc(doc),
            "sections": _extract_sections(doc, page_count),
        }
        page_text = _extract_page_text(doc[0])
        page_truncated = False
        if not page_text.strip():
            page_text = "（该页无可提取文字层，可传 render=true 查看页面图像）"
        else:
            clipped = truncate_utf8_bytes(page_text, MAX_PDF_TEXT_BYTES)
            if len(clipped.encode("utf-8")) < len(page_text.encode("utf-8")):
                page_truncated = True
                page_text = clipped
        result["content"] = f"[p.1]\n{page_text}"
        result["truncated"] = page_truncated
        result["has_more"] = page_count > 1
        return result

    requested_pages, clamped = parse_page_ranges(params.pages, page_count)
    target_pages = requested_pages[:MAX_PDF_PAGES_PER_READ]
    notes: list[str] = []
    if len(requested_pages) > MAX_PDF_PAGES_PER_READ:
        notes.append(f"单次最多读取 {MAX_PDF_PAGES_PER_READ} 页，超出部分请分批读取。")
    if clamped:
        notes.append(f"请求页码超出 PDF 总页数 {page_count}，已夹紧到末页。")

    pages_content: list[dict[str, Any]] = []
    segments: list[str] = []
    used_bytes = 0
    byte_truncated = False
    has_empty_layer = False

    for page_no in target_pages:
        remaining = MAX_PDF_TEXT_BYTES - used_bytes
        if remaining <= 0:
            byte_truncated = True
            break
        page_text = _extract_page_text(doc[page_no - 1])
        if not page_text.strip():
            has_empty_layer = True
            page_text = "（该页无可提取文字层，可传 render=true 查看页面图像）"
        else:
            clipped = truncate_utf8_bytes(page_text, remaining)
            if len(clipped.encode("utf-8")) < len(page_text.encode("utf-8")):
                byte_truncated = True
            page_text = clipped
        used_bytes += len(page_text.encode("utf-8"))
        pages_content.append({"page": page_no, "text": page_text})
        segments.append(f"[p.{page_no}]\n{page_text}")

    if has_empty_layer:
        notes.append("部分页面无可提取文字层，可传 render=true 查看页面图像。")

    content = "\n\n".join(segments) if segments else "（未读取到页面内容）"
    start_page = pages_content[0]["page"] if pages_content else target_pages[0]
    end_page = pages_content[-1]["page"] if pages_content else target_pages[0]
    truncated = clamped or byte_truncated or len(requested_pages) > len(target_pages)
    has_more = (
        byte_truncated
        or len(requested_pages) > len(target_pages)
        or (bool(pages_content) and end_page < page_count)
    )

    result = {
        **base,
        "pages_content": pages_content,
        "content": content,
        "start_page": start_page,
        "end_page": end_page,
        "truncated": bool(truncated),
        "has_more": bool(has_more),
    }
    if notes:
        result["note"] = " ".join(notes)
    return result


def read_pdf(
    params: Any,
    target: str,
    display: str,
    size_bytes: int,
    head: bytes,
    ctx: ToolContext,
) -> dict[str, Any]:
    if size_bytes > MAX_PDF_BYTES:
        raise ToolError(
            "pdf_too_large",
            f"PDF 文件超过 {MAX_PDF_BYTES // (1024 * 1024)} MB 大小上限。",
            {"path": display, "size_bytes": size_bytes},
        )
    if not head.startswith(b"%PDF-") and target.lower().endswith(".pdf"):
        raise ToolError(
            "invalid_pdf",
            "文件扩展名为 .pdf，但内容不是有效的 PDF 文件。",
            {"path": display},
        )

    try:
        import pymupdf
    except ImportError as exc:
        raise ToolError(
            "pdf_engine_unavailable",
            "当前运行环境未安装 PyMuPDF（pymupdf）PDF 引擎，无法读取 PDF。",
            {"path": display},
        ) from exc

    try:
        doc = pymupdf.open(target)
    except Exception as exc:
        raise ToolError("invalid_pdf", "PDF 文件损坏或无法解析打开。", {"path": display}) from exc

    try:
        if not getattr(doc, "is_pdf", True):
            raise ToolError("invalid_pdf", "目标文件不是有效的 PDF 文档。", {"path": display})
        if doc.needs_pass:
            try:
                authed = doc.authenticate("")
            except Exception:
                authed = 0
            if not authed or doc.needs_pass:
                raise ToolError(
                    "pdf_encrypted",
                    "PDF 文件已加密，需要密码才能读取，暂不支持加密 PDF。",
                    {"path": display},
                )
        page_count = int(doc.page_count)
        if page_count < 1:
            raise ToolError("invalid_pdf", "PDF 文件无有效页面或已损坏。", {"path": display})

        base = {
            "kind": "pdf",
            "path": display,
            "title": (doc.metadata or {}).get("title") or os.path.splitext(os.path.basename(target))[0],
            "page_count": page_count,
            "size_bytes": size_bytes,
            "citation_hint": _citation_hint(display),
        }
        stem = os.path.splitext(os.path.basename(target))[0]
        if params.render:
            return _render_pages(doc, params, base, stem, ctx)
        if params.query is not None:
            return _query_pages(doc, params, params.query, base)
        return _read_pages_text(doc, params, base)
    except ToolError:
        raise
    except OSError as exc:
        raise ToolError("io_error", f"读取 PDF 文件失败：{exc.strerror or exc}", {"path": display}) from exc
    except Exception as exc:
        raise ToolError(
            "invalid_pdf",
            f"PDF 解析失败：{type(exc).__name__}",
            {"path": display},
        ) from exc
    finally:
        try:
            doc.close()
        except Exception:
            pass

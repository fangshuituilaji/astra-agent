from __future__ import annotations

import os
import re
from collections import Counter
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
_MATH_CHARS = ("∑", "∏", "∫")
_TABLE_FORMULA_NOTE = (
    "部分页面含表格或复杂公式，纯文本可能有损，可传 render=true 查看原页图像核对。"
)
_EMPTY_TEXT_HINT = "（该页无可提取文字层，可传 render=true 查看页面图像）"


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


def _collect_native_lines(page: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    spans: list[dict[str, Any]] = []
    native_lines: list[dict[str, Any]] = []
    page_dict = page.get_text("dict") or {}
    for b_idx, block in enumerate(page_dict.get("blocks", []) or []):
        if block.get("type") != 0:
            continue
        for l_idx, line in enumerate(block.get("lines", []) or []):
            line_spans: list[dict[str, Any]] = []
            line_text_parts: list[str] = []
            for span in line.get("spans", []) or []:
                text = str(span.get("text", ""))
                if not text.strip():
                    continue
                try:
                    x0, y0, x1, y1 = (float(v) for v in span["bbox"])
                except Exception:
                    continue
                size = float(span.get("size") or 10.0)
                item = {
                    "x0": x0,
                    "y0": y0,
                    "x1": x1,
                    "y1": y1,
                    "cy": (y0 + y1) / 2.0,
                    "size": size,
                    "text": text,
                    "line_id": (b_idx, l_idx),
                }
                line_spans.append(item)
                spans.append(item)
                line_text_parts.append(text)
            if line_spans:
                lx0 = min(s["x0"] for s in line_spans)
                ly0 = min(s["y0"] for s in line_spans)
                lx1 = max(s["x1"] for s in line_spans)
                ly1 = max(s["y1"] for s in line_spans)
                native_lines.append(
                    {
                        "line_id": (b_idx, l_idx),
                        "x0": lx0,
                        "y0": ly0,
                        "x1": lx1,
                        "y1": ly1,
                        "cy": (ly0 + ly1) / 2.0,
                        "text": "".join(line_text_parts).strip(),
                        "spans": line_spans,
                    }
                )
    return spans, native_lines


def _spans_to_row_text(spans: list[dict[str, Any]]) -> str:
    out: list[str] = []
    prev_x1: float | None = None
    prev_size = 10.0
    for sp in sorted(spans, key=lambda s: (s["x0"], s["y0"])):
        if (
            prev_x1 is not None
            and sp["x0"] - prev_x1 > 0.24 * max(sp["size"], prev_size, 6.0)
            and out
            and not out[-1].endswith(" ")
        ):
            out.append(" ")
        out.append(sp["text"])
        prev_x1 = sp["x1"] if prev_x1 is None else max(prev_x1, sp["x1"])
        prev_size = sp["size"]
    return "".join(out).strip()


def _group_visual_rows(spans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered_spans = sorted(spans, key=lambda s: (s["cy"], s["x0"]))
    rows: list[dict[str, Any]] = []
    for sp in ordered_spans:
        target = None
        for row in reversed(rows[-12:]):
            h_sp = sp["y1"] - sp["y0"]
            h_row = row["y1"] - row["y0"]
            overlap = min(sp["y1"], row["y1"]) - max(sp["y0"], row["y0"])
            if not (overlap >= 0.5 * min(h_sp, h_row) or abs(sp["cy"] - row["cy"]) < 2.2):
                continue
            target = row
            break
        if target is None:
            rows.append(
                {
                    "y0": sp["y0"],
                    "y1": sp["y1"],
                    "x0": sp["x0"],
                    "x1": sp["x1"],
                    "cy": sp["cy"],
                    "spans": [sp],
                }
            )
        else:
            target["spans"].append(sp)
            target["y0"] = min(target["y0"], sp["y0"])
            target["y1"] = max(target["y1"], sp["y1"])
            target["x0"] = min(target["x0"], sp["x0"])
            target["x1"] = max(target["x1"], sp["x1"])
            target["cy"] = sum(s["cy"] for s in target["spans"]) / len(target["spans"])

    for row in rows:
        row["x0"] = min(s["x0"] for s in row["spans"])
        row["x1"] = max(s["x1"] for s in row["spans"])
        row["text"] = _spans_to_row_text(row["spans"])
    rows.sort(key=lambda r: (r["cy"], r["x0"]))
    return [r for r in rows if r["text"]]


def _horizontal_rule_lines(page: Any, page_width: float) -> list[tuple[float, float, float]]:
    segments: list[tuple[float, float, float]] = []
    try:
        drawings = page.get_drawings() or []
    except Exception:
        return []

    for drawing in drawings:
        for item in drawing.get("items", []) or []:
            kind = item[0]
            if kind == "re":
                rect = item[1]
                if 0 <= rect.height <= 1.5 and rect.width >= 15:
                    segments.append(((rect.y0 + rect.y1) / 2.0, float(rect.x0), float(rect.x1)))
            elif kind == "l":
                p1, p2 = item[1], item[2]
                if abs(p1.y - p2.y) <= 1.5 and abs(p1.x - p2.x) >= 15:
                    segments.append(
                        ((float(p1.y) + float(p2.y)) / 2.0, min(float(p1.x), float(p2.x)), max(float(p1.x), float(p2.x)))
                    )

    if not segments:
        return []
    segments.sort(key=lambda s: s[0])
    y_groups: list[list[Any]] = []
    for y, x0, x1 in segments:
        if y_groups and abs(y - y_groups[-1][0]) <= 1.5:
            group = y_groups[-1]
            group[1].append((x0, x1))
            group[0] = (group[0] * (len(group[1]) - 1) + y) / len(group[1])
        else:
            y_groups.append([y, [(x0, x1)]])

    lines: list[tuple[float, float, float]] = []
    for gy, intervals, *_ in y_groups:
        intervals.sort()
        merged: list[list[float]] = []
        for x0, x1 in intervals:
            if merged and x0 <= merged[-1][1] + 5.0:
                merged[-1][1] = max(merged[-1][1], x1)
            else:
                merged.append([x0, x1])
        for x0, x1 in merged:
            if x1 - x0 >= 120.0 and x1 - x0 >= page_width * 0.30:
                lines.append((gy, x0, x1))
    lines.sort(key=lambda item: item[0])
    return lines


def _find_rule_tables(
    page: Any, spans: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    page_width = float(page.rect.width) or 1.0
    lines = _horizontal_rule_lines(page, page_width)
    if len(lines) < 3:
        return []

    groups: list[list[tuple[float, float, float]]] = []
    for ln in lines:
        if groups:
            last = groups[-1][-1]
            if (
                abs(ln[1] - last[1]) <= 5.0
                and abs(ln[2] - last[2]) <= 5.0
                and 2.0 <= ln[0] - last[0] <= 60.0
            ):
                groups[-1].append(ln)
                continue
        groups.append([ln])

    tables: list[dict[str, Any]] = []
    for group in groups:
        if len(group) < 3:
            continue
        bands: list[tuple[float, float, list[dict[str, Any]]]] = []
        for idx in range(len(group) - 1):
            ya, yb = group[idx][0], group[idx + 1][0]
            band_spans = [s for s in spans if ya < s["cy"] < yb]
            chunks: list[dict[str, Any]] = []
            for sp in sorted(band_spans, key=lambda s: (s["x0"], s["cy"])):
                gap_limit = max(9.0, 0.85 * sp["size"])
                if chunks and sp["x0"] - chunks[-1]["x1"] <= gap_limit:
                    chunk = chunks[-1]
                    chunk["items"].append(sp)
                    chunk["x1"] = max(chunk["x1"], sp["x1"])
                    chunk["x0"] = min(chunk["x0"], sp["x0"])
                else:
                    chunks.append({"x0": sp["x0"], "x1": sp["x1"], "items": [sp]})
            chunks.sort(key=lambda c: c["x0"])
            bands.append((ya, yb, chunks))

        counts = [len(chunks) for _, _, chunks in bands if chunks]
        if not counts or sum(counts) / len(counts) < 2:
            continue
        col_count = Counter(counts).most_common(1)[0][0]
        if col_count < 2:
            continue

        full_bands = [chunks for _, _, chunks in bands if len(chunks) == col_count]
        anchor_x0 = [
            sum(b[j]["x0"] for b in full_bands) / len(full_bands) for j in range(col_count)
        ]
        anchor_cx = [
            sum((b[j]["x0"] + b[j]["x1"]) / 2.0 for b in full_bands) / len(full_bands)
            for j in range(col_count)
        ]

        table_rows: list[list[str]] = []
        for _, _, raw_chunks in bands:
            if not raw_chunks:
                continue
            chunks = [dict(c, items=list(c["items"])) for c in raw_chunks]
            while len(chunks) > col_count:
                gaps = [
                    (chunks[k + 1]["x0"] - chunks[k]["x0"], k)
                    for k in range(len(chunks) - 1)
                ]
                _, merge_idx = min(gaps)
                left, right = chunks[merge_idx], chunks[merge_idx + 1]
                merged_chunk = {
                    "x0": min(left["x0"], right["x0"]),
                    "x1": max(left["x1"], right["x1"]),
                    "items": left["items"] + right["items"],
                }
                chunks[merge_idx : merge_idx + 2] = [merged_chunk]

            cell_spans: list[list[dict[str, Any]]] = [[] for _ in range(col_count)]
            if len(chunks) == col_count:
                for j, chunk in enumerate(chunks):
                    cell_spans[j] = chunk["items"]
            else:
                for chunk in chunks:
                    cx = (chunk["x0"] + chunk["x1"]) / 2.0
                    col_idx = min(
                        range(col_count),
                        key=lambda k: abs(chunk["x0"] - anchor_x0[k])
                        + abs(cx - anchor_cx[k]),
                    )
                    cell_spans[col_idx].extend(chunk["items"])

            row_cells: list[str] = []
            for items in cell_spans:
                rows_in_cell = _group_visual_rows(items)
                text = " ".join(r["text"] for r in rows_in_cell if r["text"])
                text = re.sub(r"\s+", " ", text.replace("|", " ")).strip()
                row_cells.append(text)
            table_rows.append(row_cells)

        if len(table_rows) < 2:
            continue
        md_lines = ["| " + " | ".join(table_rows[0]) + " |"]
        md_lines.append("| " + " | ".join(["---"] * col_count) + " |")
        for row in table_rows[1:]:
            md_lines.append("| " + " | ".join(row) + " |")
        tables.append(
            {
                "y0": group[0][0],
                "y1": group[-1][0],
                "markdown": "\n".join(md_lines),
            }
        )
    tables.sort(key=lambda t: t["y0"])
    return tables


def _is_two_column(native_lines: list[dict[str, Any]], page_width: float) -> bool:
    lefts = [
        r
        for r in native_lines
        if r["x1"] < page_width * 0.46
        and r["x0"] < page_width * 0.35
        and r["x1"] - r["x0"] >= page_width * 0.12
    ]
    rights = [
        r
        for r in native_lines
        if r["x0"] > page_width * 0.54 and r["x1"] - r["x0"] >= page_width * 0.12
    ]
    pairs = 0
    used_rights: set[int] = set()
    for left in lefts:
        for idx, right in enumerate(rights):
            if idx in used_rights:
                continue
            min_h = min(left["y1"] - left["y0"], right["y1"] - right["y0"])
            overlap = min(left["y1"], right["y1"]) - max(left["y0"], right["y0"])
            if (
                (overlap >= 0.3 * min_h or abs(left["cy"] - right["cy"]) < 6.0)
                and right["x0"] - left["x1"] >= page_width * 0.04
            ):
                pairs += 1
                used_rights.add(idx)
                break
    return pairs >= 3


def _order_body_lines(
    native_lines: list[dict[str, Any]], page_width: float, two_col: bool
) -> list[str]:
    if not native_lines:
        return []
    if not two_col:
        rows = _group_visual_rows([s for ln in native_lines for s in ln["spans"]])
        return [r["text"] for r in sorted(rows, key=lambda r: (r["cy"], r["x0"]))]

    wide = sorted(
        (
            ln
            for ln in native_lines
            if ln["x0"] < page_width * 0.46 and ln["x1"] > page_width * 0.54
        ),
        key=lambda ln: ln["cy"],
    )
    wide_ids = {ln["line_id"] for ln in wide}
    left_buckets: list[list[dict[str, Any]]] = [[] for _ in range(len(wide) + 1)]
    right_buckets: list[list[dict[str, Any]]] = [[] for _ in range(len(wide) + 1)]
    for ln in native_lines:
        if ln["line_id"] in wide_ids:
            continue
        band_index = len(wide)
        for idx, w_ln in enumerate(wide):
            if ln["cy"] < w_ln["cy"]:
                band_index = idx
                break
        if (ln["x0"] + ln["x1"]) / 2.0 < page_width / 2.0:
            left_buckets[band_index].append(ln)
        else:
            right_buckets[band_index].append(ln)

    out: list[str] = []
    for idx in range(len(wide) + 1):
        for bucket in (left_buckets[idx], right_buckets[idx]):
            rows = _group_visual_rows([s for ln in bucket for s in ln["spans"]])
            out.extend(r["text"] for r in sorted(rows, key=lambda r: (r["cy"], r["x0"])))
        if idx < len(wide):
            out.append(wide[idx]["text"])
    return out


def _has_formula_feature(rows: list[dict[str, Any]]) -> bool:
    math_rows = sum(1 for r in rows if any(ch in r["text"] for ch in _MATH_CHARS))
    if math_rows >= 2:
        return True
    offset_rows = 0
    for row in rows:
        spans = row["spans"]
        if len(spans) < 2:
            continue
        max_size = max(s["size"] for s in spans)
        if max_size <= 0:
            continue
        big_y1 = max(s["y1"] for s in spans if s["size"] >= max_size * 0.95)
        shifted_small = sum(
            1
            for s in spans
            if s["size"] <= max_size * 0.85 and abs(s["y1"] - big_y1) >= 1.2
        )
        if shifted_small:
            offset_rows += 1
    return (math_rows >= 1 and offset_rows >= 2) or offset_rows >= 4


def _extract_page_layout(page: Any) -> tuple[str, bool]:
    page_width = float(page.rect.width) or 1.0
    spans, native_lines = _collect_native_lines(page)
    if not spans:
        return "", False
    tables = _find_rule_tables(page, spans)

    def outside_tables(cy: float) -> bool:
        return not any(t["y0"] - 0.5 <= cy <= t["y1"] + 0.5 for t in tables)

    body_spans = [s for s in spans if outside_tables(s["cy"])]
    body_native_lines = [ln for ln in native_lines if outside_tables(ln["cy"])]
    body_rows = _group_visual_rows(body_spans)
    two_col = _is_two_column(body_native_lines, page_width)
    has_complex = bool(tables) or _has_formula_feature(body_rows)

    if not tables:
        return "\n".join(_order_body_lines(body_native_lines, page_width, two_col)), has_complex

    parts: list[str] = []
    remaining = body_native_lines
    for table in tables:
        before = [ln for ln in remaining if ln["cy"] <= table["y0"]]
        after = [ln for ln in remaining if ln["cy"] > table["y1"]]
        seg_lines = _order_body_lines(before, page_width, two_col)
        if seg_lines:
            parts.append("\n".join(seg_lines))
        parts.append(table["markdown"])
        remaining = after
    tail_lines = _order_body_lines(remaining, page_width, two_col)
    if tail_lines:
        parts.append("\n".join(tail_lines))
    return "\n\n".join(p for p in parts if p), has_complex


def _extract_page_text(page: Any) -> str:
    try:
        return _extract_page_layout(page)[0]
    except Exception:
        return page.get_text("text") or ""


def _extract_page_text_with_flags(page: Any) -> tuple[str, bool]:
    try:
        return _extract_page_layout(page)
    except Exception:
        return (page.get_text("text") or ""), False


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
    header = (
        f"已渲染第 {pages_label} 页（共 {len(render_pages)} 页，PDF 总页数 {page_count}），"
        "页面图像已通过多模态消息附带。"
    )
    segments: list[str] = []
    used_bytes = len(header.encode("utf-8"))
    has_empty_layer = False
    text_budget_clipped = False
    for page_no in render_pages:
        page_text, _has_complex = _extract_page_text_with_flags(doc[page_no - 1])
        if not page_text.strip():
            has_empty_layer = True
            page_text = _EMPTY_TEXT_HINT
        seg = f"\n\n[p.{page_no}]\n{page_text}"
        seg_bytes = len(seg.encode("utf-8"))
        if used_bytes + seg_bytes > MAX_PDF_TEXT_BYTES:
            remaining = MAX_PDF_TEXT_BYTES - used_bytes - len(f"\n\n[p.{page_no}]\n".encode("utf-8"))
            if remaining > 0:
                clipped = truncate_utf8_bytes(page_text, remaining)
                segments.append(f"\n\n[p.{page_no}]\n{clipped}")
                used_bytes += len(f"\n\n[p.{page_no}]\n{clipped}".encode("utf-8"))
            text_budget_clipped = True
            break
        segments.append(seg)
        used_bytes += seg_bytes

    if text_budget_clipped:
        truncated = True
        notes.append("正文超出单次文本字节上限，已截断部分页面文本。")
    if has_empty_layer:
        notes.append("部分页面无可提取文字层，可传 render=true 查看页面图像。")

    result = {
        **base,
        "content": header + "".join(segments),
        "images": images,
        "truncated": bool(truncated),
        "has_more": len(requested_pages) > len(render_pages) or text_budget_clipped,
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
    snippets: list[str] = []
    searched_pages: list[int] = []
    total_matches = 0
    truncated = clamped
    used_bytes = 0

    for page_no in search_pages:
        page_text = _extract_page_text(doc[page_no - 1])
        clean = re.sub(r"\s+", " ", page_text)
        hits = list(pattern.finditer(clean))
        searched_pages.append(page_no)
        if not hits:
            continue
        total_matches += len(hits)
        snippets_joined = " … ".join(
            clean[max(0, h.start() - 120) : min(len(clean), h.end() + 120)].strip()
            for h in hits[:3]
        )
        entry = f"[p.{page_no}]（本页命中 {len(hits)} 处）\n{snippets_joined}"
        entry_bytes = len(entry.encode("utf-8")) + (2 if matches else 0)
        if len(matches) < MAX_PDF_MATCHES and used_bytes + entry_bytes <= MAX_PDF_TEXT_BYTES:
            matches.append({"page": page_no, "match_count": len(hits)})
            snippets.append(entry)
            used_bytes += entry_bytes
        else:
            truncated = True

    notes: list[str] = []
    if clamped:
        notes.append(f"请求页码超出 PDF 总页数 {page_count}，检索范围已夹紧到末页。")
    if truncated and not clamped:
        notes.append("命中片段过多，已按命中页数或文本字节上限截断展示。")

    if snippets:
        content = "\n\n".join(snippets)
    else:
        content = f"在已检索的 {len(searched_pages)} 页中未找到关键词 {query.strip()!r}。"

    result = {
        **base,
        "query": query.strip(),
        "matches": matches,
        "total_matches": total_matches,
        "searched_pages": searched_pages,
        "content": content,
        "truncated": bool(truncated),
    }
    if notes:
        result["note"] = " ".join(notes)
    return result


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
        page_text, has_complex = _extract_page_text_with_flags(doc[0])
        notes: list[str] = []
        prefix = "[p.1]\n"
        if not page_text.strip():
            page_text = _EMPTY_TEXT_HINT
            notes.append("第 1 页无可提取文字层，可传 render=true 查看页面图像。")
        budget = MAX_PDF_TEXT_BYTES - len(prefix.encode("utf-8"))
        clipped = truncate_utf8_bytes(page_text, budget)
        page_truncated = len(clipped.encode("utf-8")) < len(page_text.encode("utf-8"))
        if has_complex:
            notes.append(_TABLE_FORMULA_NOTE)
        result["content"] = prefix + clipped
        result["truncated"] = page_truncated
        result["has_more"] = page_count > 1 or page_truncated
        if notes:
            result["note"] = " ".join(notes)
        return result

    requested_pages, clamped = parse_page_ranges(params.pages, page_count)
    target_pages = requested_pages[:MAX_PDF_PAGES_PER_READ]
    notes = []
    if len(requested_pages) > MAX_PDF_PAGES_PER_READ:
        notes.append(f"单次最多读取 {MAX_PDF_PAGES_PER_READ} 页，超出部分请分批读取。")
    if clamped:
        notes.append(f"请求页码超出 PDF 总页数 {page_count}，已夹紧到末页。")

    segments: list[str] = []
    included_pages: list[int] = []
    used_bytes = 0
    byte_truncated = False
    has_empty_layer = False
    has_complex_page = False

    for page_no in target_pages:
        page_text, has_complex = _extract_page_text_with_flags(doc[page_no - 1])
        if has_complex:
            has_complex_page = True
        if not page_text.strip():
            has_empty_layer = True
            page_text = _EMPTY_TEXT_HINT

        prefix = f"[p.{page_no}]\n"
        sep_bytes = 2 if segments else 0
        remaining = (
            MAX_PDF_TEXT_BYTES
            - used_bytes
            - sep_bytes
            - len(prefix.encode("utf-8"))
        )
        if remaining <= 0:
            byte_truncated = True
            break
        clipped = truncate_utf8_bytes(page_text, remaining)
        if len(clipped.encode("utf-8")) < len(page_text.encode("utf-8")):
            byte_truncated = True
        segment = prefix + clipped
        segments.append(segment)
        included_pages.append(page_no)
        used_bytes += sep_bytes + len(segment.encode("utf-8"))
        if byte_truncated:
            break

    if has_empty_layer:
        notes.append("部分页面无可提取文字层，可传 render=true 查看页面图像。")
    if has_complex_page:
        notes.append(_TABLE_FORMULA_NOTE)

    content = "\n\n".join(segments) if segments else "（未读取到页面内容）"
    start_page = included_pages[0] if included_pages else target_pages[0]
    end_page = included_pages[-1] if included_pages else target_pages[0]
    truncated = clamped or byte_truncated or len(requested_pages) > len(target_pages)
    has_more = (
        byte_truncated
        or len(requested_pages) > len(target_pages)
        or (bool(included_pages) and end_page < page_count)
    )

    result = {
        **base,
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

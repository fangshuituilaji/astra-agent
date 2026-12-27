from __future__ import annotations

import asyncio
import codecs
import io
import os
import stat as stat_module
import tempfile
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.attachments import (
    MAX_IMAGE_BYTES,
    AttachmentError,
    detect_image_info,
    is_image_filename,
    is_valid_image_data,
)
from app.sessions import replace_with_retry
from app.tools.base import (
    ToolContext,
    ToolError,
    coerce_optional_int,
    is_bypass_permissions,
    truncate_utf8_bytes,
)
from app.tools.pdf import normalize_nullable_str
from app.tools.registry import ToolSpec


MAX_READ_BYTES = 256 * 1024
DEFAULT_READ_LINE_LIMIT = 2000
MAX_WRITE_BYTES = 1024 * 1024
MAX_EDIT_FILE_BYTES = 10 * 1024 * 1024
MAX_LIST_ENTRIES = 500
_DETECT_SAMPLE_BYTES = 64 * 1024
_LINE_ENDING_TO_EOL = {"lf": "\n", "crlf": "\r\n", "cr": "\r"}


class ReadFileArgs(BaseModel):
    path: str = Field(
        min_length=1,
        max_length=1_000,
        description="相对当前工作目录的文件路径；也允许工作目录内的绝对路径。",
    )
    offset: int | None = Field(
        default=None,
        ge=1,
        description="可选，1 起始的读取起始行号；仅用于文本文件，读取图片或 PDF 时忽略。",
    )
    limit: int | None = Field(
        default=None,
        ge=1,
        description=(
            f"可选，最多读取的行数；传 offset 但未传 limit 时默认 {DEFAULT_READ_LINE_LIMIT} 行；"
            "两者均未传时从第 1 行读取至 256 KB 上限；仅用于文本文件，读取图片或 PDF 时忽略。"
        ),
    )
    include_line_numbers: bool = Field(
        default=False,
        description=(
            "可选，为 true 时额外返回 cat -n 风格的 numbered_content 字段"
            "（content 始终保留纯原文）；读取图片或 PDF 时忽略。"
        ),
    )
    pages: str | None = Field(
        default=None,
        description=(
            "可选，PDF 物理页码范围（1 起始），如 3-8 或 1,3,5-7；"
            "不传时默认返回概览（目录、章节与第 1 页正文）。"
        ),
    )
    query: str | None = Field(
        default=None,
        description="可选，PDF 关键词检索（大小写不敏感），返回命中页码、上下文片段与次数。",
    )
    render: bool = Field(
        default=False,
        description="可选，仅 PDF：为 true 时渲染目标页面为 PNG 图像附带返回（单次最多 3 页，默认第 1 页）。",
    )

    @field_validator("offset", "limit", mode="before")
    @classmethod
    def _coerce_null_like(cls, value: Any) -> Any:
        return coerce_optional_int(value)

    @field_validator("pages", "query", mode="before")
    @classmethod
    def _coerce_optional_str(cls, value: Any) -> Any:
        return normalize_nullable_str(value)

    @field_validator("render", mode="before")
    @classmethod
    def _coerce_render_flag(cls, value: Any) -> Any:
        if value is None or (isinstance(value, str) and value.strip().lower() in {"", "null", "none"}):
            return False
        return value


class WriteFileArgs(BaseModel):
    path: str = Field(
        min_length=1,
        max_length=1_000,
        description="相对当前工作目录的目标文件路径；整文件写入时父目录不存在会自动创建。",
    )
    mode: Literal["write", "replace", "insert", "delete"] = Field(
        default="write",
        description=(
            "写入模式：write（默认，创建或覆盖整文件）、replace（按行替换）、"
            "insert（在指定行前插入，total_lines+1 表示末尾追加）、delete（删除行区间）。"
            "不支持读取；按行读取请使用 read_file。"
        ),
    )
    content: str | None = Field(
        default=None,
        description=(
            f"写入或替换/插入的文本内容，UTF-8 编码后不得超过 {MAX_WRITE_BYTES} 字节；"
            "write/replace/insert 模式必填，delete 模式不要传非空 content。"
        ),
    )
    start_line: int | None = Field(
        default=None,
        ge=1,
        description=(
            "1 起始目标行号：replace/insert/delete 模式必填；write 模式不可传。"
            "insert 允许 1..total_lines+1。"
        ),
    )
    end_line: int | None = Field(
        default=None,
        ge=1,
        description=(
            "1 起始闭区间结束行号（含）：仅 replace/delete 可选，省略时默认等于 start_line，"
            "且必须 >= start_line；write 模式不可传，insert 模式忽略该参数。"
        ),
    )

    @field_validator("start_line", "end_line", mode="before")
    @classmethod
    def _coerce_null_like(cls, value: Any) -> Any:
        return coerce_optional_int(value)


class ListFilesArgs(BaseModel):
    path: str = Field(
        default=".",
        min_length=1,
        max_length=1_000,
        description="相对当前工作目录的目录路径，默认为工作目录根目录。",
    )


def resolve_workspace(workspace: str) -> str:
    if not workspace or not workspace.strip():
        raise ToolError("invalid_workspace", "工作目录不能为空。")
    if not os.path.isabs(workspace):
        raise ToolError("invalid_workspace", "工作目录必须是绝对路径。")
    root = os.path.realpath(os.path.abspath(workspace))
    if not os.path.isdir(root):
        raise ToolError("invalid_workspace", "工作目录不存在或不是目录。")
    return root


def resolve_path(
    workspace: str,
    raw_path: str,
    *,
    allow_outside_workspace: bool = False,
) -> str:
    root = resolve_workspace(workspace)
    if not raw_path or not raw_path.strip():
        raise ToolError("invalid_path", "路径不能为空。")
    if "\x00" in raw_path:
        raise ToolError("invalid_path", "路径包含非法空字符。", {"path": raw_path})
    candidate = raw_path.strip()
    if not os.path.isabs(candidate):
        candidate = os.path.join(root, candidate)
    resolved = os.path.realpath(os.path.abspath(candidate))
    if allow_outside_workspace:
        return resolved
    root_key = os.path.normcase(root)
    target_key = os.path.normcase(resolved)
    try:
        common = os.path.commonpath([root_key, target_key])
    except ValueError as exc:
        raise ToolError(
            "path_outside_workspace",
            "目标路径超出当前工作目录，已拒绝访问。",
            {"path": raw_path},
        ) from exc
    if common != root_key:
        raise ToolError(
            "path_outside_workspace",
            "目标路径超出当前工作目录，已拒绝访问。",
            {"path": raw_path},
        )
    return resolved


def relative_display(workspace: str, target: str) -> str:
    root = resolve_workspace(workspace)
    resolved_target = os.path.realpath(os.path.abspath(target))
    root_key = os.path.normcase(root)
    target_key = os.path.normcase(resolved_target)
    try:
        inside = os.path.commonpath([root_key, target_key]) == root_key
    except ValueError:
        inside = False
    if not inside:
        return resolved_target
    relative = os.path.relpath(resolved_target, root)
    if relative == ".":
        return "."
    return relative.replace(os.sep, "/")


def _detect_encoding_from_sample(sample: bytes, *, is_eof: bool) -> str:
    if sample.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    for encoding in ("utf-8", "gbk"):
        try:
            codecs.getincrementaldecoder(encoding)().decode(sample, final=is_eof)
            return encoding
        except UnicodeDecodeError:
            continue
    return "utf-8 (replaced)"


def _detect_encoding_strict(data: bytes) -> tuple[str, str] | None:
    if data.startswith(b"\xef\xbb\xbf"):
        try:
            return data.decode("utf-8-sig"), "utf-8-sig"
        except UnicodeDecodeError:
            return None
    for encoding in ("utf-8", "gbk"):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return None


def _count_line_endings(text: str) -> tuple[int, int, int]:
    crlf_count = text.count("\r\n")
    lf_count = text.count("\n") - crlf_count
    cr_count = text.count("\r") - crlf_count
    return lf_count, crlf_count, cr_count


def _classify_line_ending(lf_count: int, crlf_count: int, cr_count: int) -> str:
    present = sum(1 for count in (lf_count, crlf_count, cr_count) if count > 0)
    if present == 0:
        return "none"
    if present > 1:
        return "mixed"
    if crlf_count > 0:
        return "crlf"
    if cr_count > 0:
        return "cr"
    return "lf"


def _dominant_eol(lf_count: int, crlf_count: int, cr_count: int) -> tuple[str, str]:
    line_ending = _classify_line_ending(lf_count, crlf_count, cr_count)
    if line_ending in _LINE_ENDING_TO_EOL:
        return line_ending, _LINE_ENDING_TO_EOL[line_ending]
    if crlf_count >= lf_count and crlf_count >= cr_count and crlf_count > 0:
        return line_ending, "\r\n"
    if cr_count > lf_count and cr_count > crlf_count:
        return line_ending, "\r"
    return line_ending, "\n"


def _encode_text_for_write(text: str, encoding: str, display: str) -> bytes:
    try:
        return text.encode(encoding)
    except UnicodeEncodeError as exc:
        raise ToolError(
            "encoding_error",
            f"新内容包含目标编码（{encoding}）无法表示的字符，已拒绝写入。",
            {"path": display, "encoding": encoding},
        ) from exc


def _iter_bounded_segments(stream: io.TextIOBase, chunk_size: int = MAX_READ_BYTES + 4):
    carry = ""
    while True:
        chunk = stream.readline(chunk_size)
        if not chunk:
            if carry:
                yield carry, True
            break
        if carry:
            if chunk.startswith("\n"):
                yield carry + "\n", True
                carry = ""
                rest = chunk[1:]
                if not rest:
                    continue
                chunk = rest
            else:
                yield carry, True
                carry = ""
        if len(chunk) == chunk_size and chunk.endswith("\r"):
            carry = chunk
            continue
        is_line_end = chunk.endswith(("\n", "\r"))
        yield chunk, is_line_end


def _stream_read_attempt(
    target: str,
    *,
    encoding_label: str,
    offset: int | None,
    limit: int | None,
    display: str,
) -> dict:
    is_ranged = offset is not None or limit is not None
    start = offset if offset is not None else 1
    effective_limit = (
        limit if limit is not None else (DEFAULT_READ_LINE_LIMIT if is_ranged else None)
    )
    if encoding_label == "utf-8 (replaced)":
        codec, errors = "utf-8", "replace"
    else:
        codec, errors = encoding_label, "strict"

    collected: list[str] = []
    used_bytes = 0
    total_lines = 0
    end_line = 0
    truncated = False
    has_more = False
    stop_collecting = False
    at_line_start = True
    lf_count = 0
    crlf_count = 0
    cr_count = 0

    with open(target, "rb") as raw_handle:
        wrapper = io.TextIOWrapper(
            raw_handle, encoding=codec, errors=errors, newline=""
        )
        for segment, is_line_end in _iter_bounded_segments(wrapper):
            line_started_here = at_line_start
            if line_started_here:
                total_lines += 1
            at_line_start = is_line_end

            if is_line_end:
                if segment.endswith("\r\n"):
                    crlf_count += 1
                elif segment.endswith("\n"):
                    lf_count += 1
                elif segment.endswith("\r"):
                    cr_count += 1

            lineno = total_lines
            if lineno < start:
                continue

            if stop_collecting:
                has_more = True
                continue

            if line_started_here and effective_limit is not None and len(collected) >= effective_limit:
                stop_collecting = True
                if limit is None:
                    truncated = True
                has_more = True
                continue

            seg_bytes = len(segment.encode("utf-8"))
            if used_bytes + seg_bytes > MAX_READ_BYTES:
                if not collected:
                    clipped = truncate_utf8_bytes(segment, MAX_READ_BYTES)
                    collected.append(clipped)
                    used_bytes = len(clipped.encode("utf-8"))
                    end_line = lineno
                stop_collecting = True
                truncated = True
                has_more = True
                continue

            collected.append(segment)
            used_bytes += seg_bytes
            end_line = lineno
            if not is_line_end and len(segment) >= MAX_READ_BYTES + 4:
                continue

    if start > total_lines:
        raise ToolError(
            "line_range_out_of_bounds",
            f"起始行 {start} 超出文件总行数 {total_lines}。",
            {"path": display, "start_line": start, "total_lines": total_lines},
        )

    line_ending = _classify_line_ending(lf_count, crlf_count, cr_count)
    return {
        "content": "".join(collected),
        "encoding": encoding_label,
        "line_ending": line_ending,
        "start_line": start if collected else 0,
        "end_line": end_line if collected else 0,
        "total_lines": total_lines,
        "truncated": truncated,
        "has_more": has_more,
    }


def _read_text_by_lines(
    target: str,
    *,
    display: str,
    size_bytes: int,
    offset: int | None,
    limit: int | None,
    include_line_numbers: bool,
) -> dict:
    start = offset if offset is not None else 1
    if size_bytes == 0:
        if start > 1:
            raise ToolError(
                "line_range_out_of_bounds",
                f"文件为空（0 行），起始行 {start} 超出范围。",
                {"path": display, "start_line": start, "total_lines": 0},
            )
        result = {
            "path": display,
            "content": "",
            "encoding": "utf-8",
            "line_ending": "none",
            "size_bytes": 0,
            "start_line": 0,
            "end_line": 0,
            "total_lines": 0,
            "truncated": False,
            "has_more": False,
        }
        if include_line_numbers:
            result["numbered_content"] = ""
        return result

    with open(target, "rb") as handle:
        sample = handle.read(_DETECT_SAMPLE_BYTES)
    is_eof = len(sample) < _DETECT_SAMPLE_BYTES
    detected_enc = _detect_encoding_from_sample(sample, is_eof=is_eof)
    if detected_enc == "utf-8-sig":
        attempts = ("utf-8-sig", "utf-8 (replaced)")
    elif detected_enc == "utf-8":
        attempts = ("utf-8", "gbk", "utf-8 (replaced)")
    elif detected_enc == "gbk":
        attempts = ("gbk", "utf-8 (replaced)")
    else:
        attempts = ("utf-8 (replaced)",)

    parsed: dict | None = None
    for encoding_label in attempts:
        try:
            parsed = _stream_read_attempt(
                target,
                encoding_label=encoding_label,
                offset=offset,
                limit=limit,
                display=display,
            )
            break
        except UnicodeDecodeError:
            continue
    assert parsed is not None

    result = {
        "path": display,
        "content": parsed["content"],
        "encoding": parsed["encoding"],
        "line_ending": parsed["line_ending"],
        "size_bytes": size_bytes,
        "start_line": parsed["start_line"],
        "end_line": parsed["end_line"],
        "total_lines": parsed["total_lines"],
        "truncated": parsed["truncated"],
        "has_more": parsed["has_more"],
    }
    if include_line_numbers:
        if parsed["content"]:
            numbered_lines = [
                f"{parsed['start_line'] + idx:>6}\t{line}"
                for idx, line in enumerate(parsed["content"].splitlines(keepends=True))
            ]
            result["numbered_content"] = "".join(numbered_lines)
        else:
            result["numbered_content"] = ""
    return result


def _atomic_write_bytes(target: str, payload: bytes, *, preserve_mode: bool) -> None:
    parent = os.path.dirname(target) or "."
    orig_mode: int | None = None
    if preserve_mode and os.name != "nt":
        try:
            orig_mode = stat_module.S_IMODE(os.stat(target).st_mode)
        except OSError:
            orig_mode = None

    fd, tmp_path = tempfile.mkstemp(
        prefix=".astra-write-", suffix=".tmp", dir=parent
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
        if orig_mode is not None:
            os.chmod(tmp_path, orig_mode)
        replace_with_retry(Path(tmp_path), Path(target))
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _normalize_content_eol(content: str, eol: str) -> str:
    return content.replace("\r\n", "\n").replace("\r", "\n").replace("\n", eol)


def _apply_line_edit(
    lines: list[str],
    *,
    mode: Literal["replace", "insert", "delete"],
    start_line: int,
    end_line: int | None,
    content: str | None,
    eol: str,
    display: str,
) -> tuple[list[str], int, int, int | None]:
    total_before = len(lines)
    if mode in ("replace", "delete"):
        resolved_end = end_line if end_line is not None else start_line
        if start_line > total_before or resolved_end > total_before:
            raise ToolError(
                "line_range_out_of_bounds",
                f"行区间 {start_line}..{resolved_end} 超出文件总行数 {total_before}。",
                {
                    "path": display,
                    "start_line": start_line,
                    "end_line": resolved_end,
                    "total_lines": total_before,
                },
            )
        lines_replaced = resolved_end - start_line + 1
        if mode == "delete":
            updated = lines[: start_line - 1] + lines[resolved_end:]
            return updated, lines_replaced, 0, resolved_end

        normalized = _normalize_content_eol(content or "", eol)
        new_lines = normalized.splitlines(keepends=True)
        had_trailing_eol = lines[resolved_end - 1].endswith(("\r\n", "\n", "\r"))
        if new_lines and had_trailing_eol and not new_lines[-1].endswith(("\r\n", "\n", "\r")):
            new_lines[-1] += eol
        updated = lines[: start_line - 1] + new_lines + lines[resolved_end:]
        return updated, lines_replaced, len(new_lines), resolved_end

    if start_line > total_before + 1:
        raise ToolError(
            "line_range_out_of_bounds",
            f"插入位置第 {start_line} 行超出允许范围 1..{total_before + 1}。",
            {
                "path": display,
                "start_line": start_line,
                "total_lines": total_before,
            },
        )
    normalized = _normalize_content_eol(content or "", eol)
    new_lines = normalized.splitlines(keepends=True)
    if start_line <= total_before:
        if new_lines and not new_lines[-1].endswith(("\r\n", "\n", "\r")):
            new_lines[-1] += eol
        updated = lines[: start_line - 1] + new_lines + lines[start_line - 1 :]
    else:
        prefix = list(lines)
        if prefix and new_lines and not prefix[-1].endswith(("\r\n", "\n", "\r")):
            prefix[-1] += eol
        updated = prefix + new_lines
    return updated, 0, len(new_lines), None


def _validate_write_params(params: WriteFileArgs) -> None:
    if params.mode == "write":
        if params.start_line is not None or params.end_line is not None:
            raise ToolError(
                "invalid_arguments",
                "mode='write' 整文件写入模式不能传入 start_line 或 end_line；按行修改请指定 replace/insert/delete。",
            )
        if params.content is None:
            raise ToolError("invalid_arguments", "mode='write' 必须提供 content 参数。")
        return

    if params.start_line is None:
        raise ToolError(
            "invalid_arguments",
            f"mode='{params.mode}' 必须提供 start_line 参数。",
        )

    if params.mode == "insert":
        if params.content is None:
            raise ToolError("invalid_arguments", "mode='insert' 必须提供 content 参数。")
        return

    if params.end_line is not None and params.end_line < params.start_line:
        raise ToolError(
            "invalid_arguments",
            f"end_line（{params.end_line}）不能小于 start_line（{params.start_line}）。",
        )
    if params.mode == "replace" and params.content is None:
        raise ToolError("invalid_arguments", "mode='replace' 必须提供 content 参数。")
    if params.mode == "delete" and params.content is not None and params.content != "":
        raise ToolError(
            "invalid_arguments",
            "mode='delete' 删除模式不能传入非空 content 参数。",
        )


def _map_os_error(exc: OSError, path: str) -> ToolError:
    if isinstance(exc, FileNotFoundError):
        return ToolError("path_not_found", "路径不存在。", {"path": path})
    if isinstance(exc, IsADirectoryError):
        return ToolError("not_a_file", "目标路径是目录，无法按文件处理。", {"path": path})
    if isinstance(exc, NotADirectoryError):
        return ToolError("not_a_directory", "目标路径不是目录。", {"path": path})
    if isinstance(exc, PermissionError):
        return ToolError("permission_denied", "没有访问目标路径的权限。", {"path": path})
    return ToolError(
        "io_error",
        f"文件操作失败：{exc.strerror or type(exc).__name__}",
        {"path": path},
    )


def _resolve_tool_target(ctx: ToolContext, raw_path: str) -> tuple[str, str]:
    target = resolve_path(
        ctx.workspace,
        raw_path,
        allow_outside_workspace=is_bypass_permissions(ctx),
    )
    return target, relative_display(ctx.workspace, target)


def _read_file_sync(params: ReadFileArgs, ctx: ToolContext) -> dict:
    target, display = _resolve_tool_target(ctx, params.path)
    if os.path.isdir(target):
        raise ToolError("not_a_file", "目标路径是目录，请使用 list_files 查看目录。", {"path": display})
    try:
        stat = os.stat(target)
        with open(target, "rb") as handle:
            head = handle.read(64)
    except OSError as exc:
        raise _map_os_error(exc, display) from exc

    detected_head = detect_image_info(head)
    if detected_head is not None or is_image_filename(target):
        if stat.st_size > MAX_IMAGE_BYTES:
            raise ToolError(
                "image_too_large",
                f"图片文件超过 {MAX_IMAGE_BYTES // (1024 * 1024)} MB 上限，无法读取。",
                {"path": display, "size_bytes": stat.st_size},
            )
        try:
            with open(target, "rb") as handle:
                img_bytes = handle.read(MAX_IMAGE_BYTES + 1)
        except OSError as exc:
            raise _map_os_error(exc, display) from exc
        detected = detect_image_info(img_bytes)
        if detected is not None:
            if not is_valid_image_data(img_bytes):
                raise ToolError(
                    "invalid_image",
                    "图片文件已损坏或无法解码，请更换有效的图片文件后重试。",
                    {"path": display},
                )
            mime_type, _ext, width, height = detected
            attachment_id: str | None = None
            url: str | None = None
            if ctx.attachment_store is not None:
                try:
                    stored = ctx.attachment_store.save_bytes(
                        img_bytes, filename=os.path.basename(target)
                    )
                    attachment_id = stored.id
                    url = stored.url
                    width = stored.width
                    height = stored.height
                except AttachmentError as exc:
                    raise ToolError(exc.code, exc.message, {"path": display}) from exc
            return {
                "kind": "image",
                "path": display,
                "filename": os.path.basename(target),
                "mime_type": mime_type,
                "size_bytes": stat.st_size,
                "width": width,
                "height": height,
                "attachment_id": attachment_id,
                "url": url,
                "note": "图片已读取并将通过多模态消息提供查看。",
            }
        if is_image_filename(target):
            raise ToolError(
                "invalid_image",
                "文件扩展名为图片格式，但内容不是有效的 PNG/JPEG/WEBP/GIF/BMP 图片。",
                {"path": display},
            )

    if head.startswith(b"%PDF-") or target.lower().endswith(".pdf"):
        from app.tools.pdf import read_pdf

        try:
            return read_pdf(
                params,
                target,
                display,
                stat.st_size,
                head,
                ctx,
            )
        except OSError as exc:
            raise _map_os_error(exc, display) from exc

    try:
        return _read_text_by_lines(
            target,
            display=display,
            size_bytes=stat.st_size,
            offset=params.offset,
            limit=params.limit,
            include_line_numbers=params.include_line_numbers,
        )
    except OSError as exc:
        raise _map_os_error(exc, display) from exc


def _write_file_sync(params: WriteFileArgs, ctx: ToolContext) -> dict:
    _validate_write_params(params)
    target, display = _resolve_tool_target(ctx, params.path)

    is_pdf_target = target.lower().endswith(".pdf")
    if not is_pdf_target and os.path.isfile(target):
        try:
            with open(target, "rb") as handle:
                is_pdf_target = handle.read(5) == b"%PDF-"
        except OSError:
            pass
    if is_pdf_target:
        raise ToolError(
            "not_a_text_file",
            "PDF 文件不支持写入或按行修改，请使用只读方式读取。",
            {"path": display},
        )

    if params.mode == "write":
        assert params.content is not None
        payload = params.content.encode("utf-8")
        if len(payload) > MAX_WRITE_BYTES:
            raise ToolError(
                "content_too_large",
                f"写入内容超过 {MAX_WRITE_BYTES} 字节上限，请拆分后再写入。",
                {"path": display, "size_bytes": len(payload)},
            )
        if os.path.isdir(target):
            raise ToolError("not_a_file", "目标路径是目录，无法写入文件。", {"path": display})
        try:
            parent = os.path.dirname(target)
            if parent:
                os.makedirs(parent, exist_ok=True)
            _atomic_write_bytes(target, payload, preserve_mode=os.path.isfile(target))
        except OSError as exc:
            raise _map_os_error(exc, display) from exc
        return {
            "path": display,
            "bytes_written": len(payload),
            "encoding": "utf-8",
        }

    assert params.start_line is not None
    if params.content is not None:
        content_utf8_len = len(params.content.encode("utf-8"))
        if content_utf8_len > MAX_WRITE_BYTES:
            raise ToolError(
                "content_too_large",
                f"写入内容超过 {MAX_WRITE_BYTES} 字节上限，请拆分后再写入。",
                {"path": display, "size_bytes": content_utf8_len},
            )
    if os.path.isdir(target):
        raise ToolError("not_a_file", "目标路径是目录，无法按行修改。", {"path": display})
    try:
        file_stat = os.stat(target)
    except OSError as exc:
        raise _map_os_error(exc, display) from exc

    if file_stat.st_size > MAX_EDIT_FILE_BYTES:
        raise ToolError(
            "file_too_large",
            f"原文件超过 {MAX_EDIT_FILE_BYTES} 字节上限，无法安全执行按行修改。",
            {"path": display, "size_bytes": file_stat.st_size},
        )

    try:
        with open(target, "rb") as handle:
            raw = handle.read(MAX_EDIT_FILE_BYTES + 1)
    except OSError as exc:
        raise _map_os_error(exc, display) from exc

    if len(raw) > MAX_EDIT_FILE_BYTES:
        raise ToolError(
            "file_too_large",
            f"原文件超过 {MAX_EDIT_FILE_BYTES} 字节上限，无法安全执行按行修改。",
            {"path": display, "size_bytes": len(raw)},
        )

    if detect_image_info(raw[:64]) is not None or is_image_filename(target):
        raise ToolError(
            "not_a_text_file",
            "图片文件不支持按行修改。",
            {"path": display},
        )
    if b"\x00" in raw:
        raise ToolError(
            "binary_file",
            "目标文件包含二进制 NUL 字节，已拒绝按行修改以防损坏文件。",
            {"path": display},
        )

    decoded = _detect_encoding_strict(raw)
    if decoded is None:
        raise ToolError(
            "unsupported_encoding",
            "无法无损解码目标文件（仅支持 utf-8 / utf-8-sig / gbk），已拒绝按行修改以防损坏原内容。",
            {"path": display},
        )
    text, encoding = decoded
    lf_count, crlf_count, cr_count = _count_line_endings(text)
    line_ending, eol = _dominant_eol(lf_count, crlf_count, cr_count)
    lines = text.splitlines(keepends=True)

    updated_lines, lines_replaced, lines_written, resolved_end = _apply_line_edit(
        lines,
        mode=params.mode,
        start_line=params.start_line,
        end_line=params.end_line,
        content=params.content,
        eol=eol,
        display=display,
    )
    updated_text = "".join(updated_lines)
    payload = _encode_text_for_write(updated_text, encoding, display)

    if len(payload) > MAX_EDIT_FILE_BYTES:
        raise ToolError(
            "file_too_large",
            f"修改后文件超过 {MAX_EDIT_FILE_BYTES} 字节上限，已拒绝写入。",
            {"path": display, "size_bytes": len(payload)},
        )

    try:
        _atomic_write_bytes(target, payload, preserve_mode=True)
    except OSError as exc:
        raise _map_os_error(exc, display) from exc

    return {
        "path": display,
        "mode": params.mode,
        "start_line": params.start_line,
        "end_line": resolved_end,
        "lines_replaced": lines_replaced,
        "lines_written": lines_written,
        "total_lines": len(updated_lines),
        "bytes_written": len(payload),
        "encoding": encoding,
        "line_ending": line_ending,
    }


def _list_files_sync(params: ListFilesArgs, ctx: ToolContext) -> dict:
    target, display = _resolve_tool_target(ctx, params.path)
    if not os.path.isdir(target):
        raise ToolError("not_a_directory", "目标路径不是目录。", {"path": display})
    entries: list[dict] = []
    try:
        with os.scandir(target) as iterator:
            for entry in iterator:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        kind = "directory"
                        size = None
                    elif entry.is_file(follow_symlinks=False):
                        kind = "file"
                        size = entry.stat(follow_symlinks=False).st_size
                    elif entry.is_symlink():
                        kind = "symlink"
                        size = None
                    else:
                        kind = "other"
                        size = None
                except OSError:
                    kind = "unknown"
                    size = None
                entries.append(
                    {
                        "name": entry.name,
                        "type": kind,
                        "size": size,
                    }
                )
    except OSError as exc:
        raise _map_os_error(exc, display) from exc

    entries.sort(key=lambda item: (item["type"] != "directory", item["name"].lower()))
    total = len(entries)
    truncated = total > MAX_LIST_ENTRIES
    return {
        "path": display,
        "entries": entries[:MAX_LIST_ENTRIES],
        "total": total,
        "truncated": truncated,
    }




async def read_file(params: ReadFileArgs, ctx: ToolContext) -> dict:
    return await asyncio.to_thread(_read_file_sync, params, ctx)


async def write_file(params: WriteFileArgs, ctx: ToolContext) -> dict:
    return _write_file_sync(params, ctx)


async def list_files(params: ListFilesArgs, ctx: ToolContext) -> dict:
    return await asyncio.to_thread(_list_files_sync, params, ctx)


READ_FILE_SPEC = ToolSpec(
    name="read_file",
    description=(
        "读取当前工作目录内的文本、PDF 或图片文件（图片支持 PNG/JPEG/WEBP/GIF/BMP，单图上限 10 MB；PDF 上限 100 MB）。"
        "path 使用相对工作目录的路径。文本文件按行读取（1 起始 offset + limit，默认最多 "
        f"{DEFAULT_READ_LINE_LIMIT} 行，未传时从第 1 行读取至 {MAX_READ_BYTES} 字节上限），"
        "可选 numbered_content（cat -n 风格，content 始终为纯原文）。"
        "PDF 按物理页处理：默认概览返回 toc 书签、sections 虚拟章节和第 1 页正文；"
        "可用 pages（如 3-8 或 1,3,5-7）按页精读（正文在 content 返回）、query 关键词检索、render=true 渲染页面图像并同时返回正文（单次最多 3 页）。"
        "图片与 PDF 均忽略行号参数；引用 PDF 内容请使用返回提示中的物理页码格式 [引用文字](pdf:路径#page=N)，其中 N 取自 [p.N] 页码标记。"
    ),
    args_model=ReadFileArgs,
    handler=read_file,
)

WRITE_FILE_SPEC = ToolSpec(
    name="write_file",
    description=(
        "在当前工作目录内写入或按行修改文本文件（仅写入，不含读取；按行读取请用 read_file）。"
        "默认 mode='write' 创建或覆盖整文件（必要时自动创建父目录，按 UTF-8 写入，上限 1 MB）；"
        "mode='replace'/'insert'/'delete' 针对已存在文本文件按 1 起始行号（start_line / end_line 闭区间）"
        "执行替换、行前插入（仅需 start_line 与 content，end_line 会被忽略；total_lines+1 为末尾追加）或删除，"
        "保留原编码（utf-8/utf-8-sig/gbk）"
        "与主换行风格（LF/CRLF），拒改二进制/图片/有损解码文件，单次写入 <= 1 MB、整文件 <= 10 MB，"
        "采用同目录临时文件原子替换（POSIX 下保留权限位）。"
    ),
    args_model=WriteFileArgs,
    handler=write_file,
)

LIST_FILES_SPEC = ToolSpec(
    name="list_files",
    description=(
        "列出当前工作目录内某个目录的直接子项，返回名称、类型（directory/file/symlink）"
        f"和文件大小；最多返回 {MAX_LIST_ENTRIES} 项。"
    ),
    args_model=ListFilesArgs,
    handler=list_files,
)

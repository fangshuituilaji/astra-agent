from __future__ import annotations

import asyncio
import fnmatch
import json
import os
import re
import stat as stat_module
from typing import Any

from pydantic import BaseModel, Field

from app.attachments import detect_image_info, is_image_filename
from app.tools.base import ToolContext, ToolError, is_bypass_permissions
from app.tools.files import (
    MAX_EDIT_FILE_BYTES,
    MAX_WRITE_BYTES,
    _atomic_write_bytes,
    _count_line_endings,
    _detect_encoding_strict,
    _dominant_eol,
    _map_os_error,
    _normalize_content_eol,
    _truncate_text_utf8_bytes,
    relative_display,
    resolve_path,
    resolve_workspace,
)
from app.tools.registry import ToolSpec


MAX_CONTEXT_LINES = 5
DEFAULT_GREP_MAX_RESULTS = 100
MAX_GREP_MATCHES = 500
DEFAULT_GLOB_LIMIT = 200
MAX_GLOB_LIMIT = 1000
MAX_SEARCH_FILE_BYTES = 2 * 1024 * 1024
MAX_OUTPUT_BYTES = 64 * 1024
IGNORED_DIR_NAMES = frozenset(
    {
        ".git",
        "node_modules",
        "__pycache__",
        ".venv",
        "venv",
        "dist",
        "build",
        ".mypy_cache",
        ".pytest_cache",
    }
)
_LINE_BREAK_RE = re.compile(r"\r\n|\r|\n")
_BRACE_GROUP_RE = re.compile(r"\{([^{}]*)\}")
_ENVELOPE_DURATION_MS = 9_999_999_999


class GrepArgs(BaseModel):
    pattern: str = Field(
        min_length=1,
        max_length=4000,
        description="必填，Python 正则表达式。",
    )
    path: str = Field(
        default=".",
        min_length=1,
        max_length=1_000,
        description="可选，文件或目录路径，默认工作目录。",
    )
    include: str | None = Field(
        default=None,
        min_length=1,
        max_length=500,
        description="可选，文件名 glob，如 *.py、*.{py,md}、**/*.py。",
    )
    case_sensitive: bool = Field(
        default=True,
        description="可选，区分大小写，默认 true。",
    )
    context_lines: int = Field(
        default=0,
        ge=0,
        le=MAX_CONTEXT_LINES,
        description="可选，命中前后上下文行数（0–5），默认 0。",
    )
    max_results: int = Field(
        default=DEFAULT_GREP_MAX_RESULTS,
        ge=1,
        le=MAX_GREP_MATCHES,
        description="可选，最多返回命中行数（1–500），默认 100。",
    )


class GlobArgs(BaseModel):
    pattern: str = Field(
        min_length=1,
        max_length=1_000,
        description="必填，相对基准目录的 glob，支持 *、?、[]、{a,b}、**。",
    )
    path: str = Field(
        default=".",
        min_length=1,
        max_length=1_000,
        description="可选，基准目录，默认工作目录。",
    )
    limit: int = Field(
        default=DEFAULT_GLOB_LIMIT,
        ge=1,
        le=MAX_GLOB_LIMIT,
        description="可选，最多返回文件数（1–1000），默认 200。",
    )


class PatchFileArgs(BaseModel):
    path: str = Field(
        min_length=1,
        max_length=1_000,
        description="必填，已存在的文件路径（新建用 write_file）。",
    )
    old_string: str = Field(
        min_length=1,
        description="必填，非空字面量子串，空白与换行须完全一致。",
    )
    new_string: str = Field(
        description="必填，替换文本，空串表示删除。",
    )
    replace_all: bool = Field(
        default=False,
        description="可选，为 true 时替换全部出现，默认 false。",
    )


def _split_lines(text: str) -> list[str]:
    if not text:
        return []
    lines = _LINE_BREAK_RE.split(text)
    if lines and lines[-1] == "" and text.endswith(("\n", "\r")):
        lines.pop()
    return lines


def _count_text_lines(text: str) -> int:
    if not text:
        return 0
    breaks = len(_LINE_BREAK_RE.findall(text))
    if text.endswith(("\n", "\r")):
        return breaks
    return breaks + 1


def _line_number_at(text: str, position: int) -> int:
    return len(_LINE_BREAK_RE.findall(text[:position])) + 1


def _expand_brace_pattern(pattern: str) -> list[str]:
    results = [pattern]
    while True:
        changed = False
        expanded: list[str] = []
        for item in results:
            match = _BRACE_GROUP_RE.search(item)
            if match is not None and "," in match.group(1):
                prefix = item[: match.start()]
                suffix = item[match.end() :]
                for option in match.group(1).split(","):
                    expanded.append(prefix + option + suffix)
                changed = True
            else:
                expanded.append(item)
        results = expanded
        if not changed:
            return results


def _match_path_pattern(pattern: str, rel_path: str) -> bool:
    segments = [segment for segment in pattern.split("/") if segment != ""]
    if not segments:
        return False
    parts = rel_path.split("/")
    memo: dict[tuple[int, int], bool] = {}

    def match(pattern_index: int, path_index: int) -> bool:
        key = (pattern_index, path_index)
        if key in memo:
            return memo[key]
        if pattern_index == len(segments):
            result = path_index == len(parts)
        elif segments[pattern_index] == "**":
            if match(pattern_index + 1, path_index):
                result = True
            elif path_index < len(parts):
                result = match(pattern_index, path_index + 1)
            else:
                result = False
        elif path_index >= len(parts):
            result = False
        elif fnmatch.fnmatchcase(parts[path_index], segments[pattern_index]):
            result = match(pattern_index + 1, path_index + 1)
        else:
            result = False
        memo[key] = result
        return result

    return match(0, 0)


def _matches_include(include: str, rel_path: str) -> bool:
    basename = rel_path.rsplit("/", 1)[-1]
    for expanded in _expand_brace_pattern(include.replace("\\", "/")):
        normalized = expanded
        while normalized.startswith("./"):
            normalized = normalized[2:]
        if not normalized:
            continue
        if "/" in normalized:
            if _match_path_pattern(normalized, rel_path):
                return True
        elif fnmatch.fnmatchcase(basename, normalized):
            return True
    return False


def _normalize_glob_pattern(pattern: str) -> str:
    normalized = pattern.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if not normalized or normalized.startswith("/"):
        raise ToolError(
            "invalid_arguments",
            "glob 的 pattern 必须是非空的相对路径模式。",
            {"pattern": pattern},
        )
    return normalized


def _is_within(base: str, target: str) -> bool:
    base_key = os.path.normcase(base)
    target_key = os.path.normcase(target)
    try:
        return os.path.commonpath([base_key, target_key]) == base_key
    except ValueError:
        return False


def _is_link_entry(entry: os.DirEntry, parent_real: str) -> bool:
    try:
        if entry.is_symlink():
            return True
    except OSError:
        return True
    is_junction = getattr(entry, "is_junction", None)
    if callable(is_junction):
        try:
            if is_junction():
                return True
        except OSError:
            return True
    try:
        expected = os.path.normcase(os.path.join(parent_real, entry.name))
        actual = os.path.normcase(os.path.realpath(entry.path))
    except OSError:
        return True
    return actual != expected


def _walk_files(root_dir: str):
    root_real = os.path.realpath(root_dir)
    try:
        with os.scandir(root_real) as iterator:
            entries = sorted(list(iterator), key=lambda item: item.name)
    except OSError:
        return
    stack: list[list[Any]] = [[root_real, entries, 0]]
    while stack:
        frame = stack[-1]
        current, current_entries, index = frame
        if index >= len(current_entries):
            stack.pop()
            continue
        frame[2] = index + 1
        entry = current_entries[index]
        try:
            if _is_link_entry(entry, current):
                continue
            if entry.is_dir(follow_symlinks=False):
                if entry.name in IGNORED_DIR_NAMES:
                    continue
                child_real = os.path.realpath(entry.path)
                if not _is_within(root_real, child_real):
                    continue
                try:
                    with os.scandir(child_real) as iterator:
                        child_entries = sorted(
                            list(iterator), key=lambda item: item.name
                        )
                except OSError:
                    continue
                stack.append([child_real, child_entries, 0])
            elif entry.is_file(follow_symlinks=False):
                file_real = os.path.realpath(entry.path)
                if not _is_within(root_real, file_real):
                    continue
                yield file_real
        except OSError:
            continue


def _load_text_for_search(path: str) -> str | None:
    try:
        file_stat = os.stat(path, follow_symlinks=False)
    except OSError:
        return None
    if not stat_module.S_ISREG(file_stat.st_mode):
        return None
    if file_stat.st_size > MAX_SEARCH_FILE_BYTES:
        return None
    if is_image_filename(path):
        return None
    try:
        with open(path, "rb") as handle:
            raw = handle.read(MAX_SEARCH_FILE_BYTES + 1)
    except OSError:
        return None
    if len(raw) > MAX_SEARCH_FILE_BYTES:
        return None
    if b"\x00" in raw:
        return None
    if detect_image_info(raw[:64]) is not None:
        return None
    decoded = _detect_encoding_strict(raw)
    if decoded is None:
        return None
    return decoded[0]


def _serialized_result_bytes(data: dict[str, Any]) -> int:
    envelope = {
        "ok": True,
        "data": data,
        "error": None,
        "duration_ms": _ENVELOPE_DURATION_MS,
    }
    return len(json.dumps(envelope, ensure_ascii=False).encode("utf-8"))


def _fit_grep_output(data: dict[str, Any]) -> dict[str, Any]:
    matches = data["matches"]
    while _serialized_result_bytes(data) > MAX_OUTPUT_BYTES and matches:
        if len(matches) > 1:
            matches.pop()
            data["truncated"] = True
            continue
        match = matches[0]
        trimmed = False
        for key in ("after", "before"):
            value = match.get(key)
            if isinstance(value, list) and value:
                value.pop()
                trimmed = True
                data["truncated"] = True
                break
        if trimmed:
            continue
        text = match.get("text")
        if isinstance(text, str) and text:
            excess = _serialized_result_bytes(data) - MAX_OUTPUT_BYTES
            current_bytes = len(text.encode("utf-8"))
            budget = max(0, current_bytes - excess - 4)
            match["text"] = _truncate_text_utf8_bytes(text, budget)
            data["truncated"] = True
            if len(match["text"].encode("utf-8")) >= current_bytes:
                matches.pop()
            continue
        matches.pop()
        data["truncated"] = True
    return data


def _fit_glob_output(data: dict[str, Any]) -> dict[str, Any]:
    while _serialized_result_bytes(data) > MAX_OUTPUT_BYTES and data["files"]:
        data["files"].pop()
        data["truncated"] = True
    return data


def _display_path(workspace: str, target: str) -> str:
    return relative_display(workspace, target).replace(os.sep, "/")


def _resolve_search_target(ctx: ToolContext, raw_path: str) -> tuple[str, str]:
    target = resolve_path(
        ctx.workspace,
        raw_path,
        allow_outside_workspace=is_bypass_permissions(ctx),
    )
    return target, _display_path(ctx.workspace, target)


def _grep_sync(params: GrepArgs, ctx: ToolContext) -> dict[str, Any]:
    flags = 0 if params.case_sensitive else re.IGNORECASE
    try:
        regex = re.compile(params.pattern, flags)
    except re.error as exc:
        raise ToolError(
            "invalid_arguments",
            f"正则表达式无效：{exc}",
            {"pattern": params.pattern},
        ) from exc
    target, display = _resolve_search_target(ctx, params.path)
    try:
        target_stat = os.stat(target)
    except OSError as exc:
        raise _map_os_error(exc, display) from exc
    workspace = resolve_workspace(ctx.workspace)
    candidates: list[tuple[str, str]] = []
    if stat_module.S_ISDIR(target_stat.st_mode):
        for path in _walk_files(target):
            rel = _display_path(workspace, path)
            if params.include is not None and not _matches_include(params.include, rel):
                continue
            candidates.append((rel, path))
        candidates.sort(key=lambda item: item[0])
    elif stat_module.S_ISREG(target_stat.st_mode):
        rel = _display_path(workspace, target)
        if params.include is None or _matches_include(params.include, rel):
            candidates.append((rel, target))
    else:
        raise ToolError(
            "not_a_file",
            "目标路径既不是普通文件也不是目录。",
            {"path": display},
        )

    matches: list[dict[str, Any]] = []
    total_matches = 0
    context = params.context_lines
    max_results = params.max_results
    for rel, path in candidates:
        text = _load_text_for_search(path)
        if text is None:
            continue
        lines = _split_lines(text)
        for index, line in enumerate(lines):
            if regex.search(line) is None:
                continue
            total_matches += 1
            if len(matches) >= max_results:
                continue
            item: dict[str, Any] = {
                "path": rel,
                "line": index + 1,
                "text": line,
            }
            if context > 0:
                item["before"] = lines[max(0, index - context) : index]
                item["after"] = lines[index + 1 : index + 1 + context]
            matches.append(item)
    data = {
        "pattern": params.pattern,
        "path": display,
        "matches": matches,
        "total_matches": total_matches,
        "truncated": total_matches > len(matches),
    }
    return _fit_grep_output(data)


def _glob_sync(params: GlobArgs, ctx: ToolContext) -> dict[str, Any]:
    pattern = _normalize_glob_pattern(params.pattern)
    variants = _expand_brace_pattern(pattern)
    target, display = _resolve_search_target(ctx, params.path)
    try:
        target_stat = os.stat(target)
    except OSError as exc:
        raise _map_os_error(exc, display) from exc
    if not stat_module.S_ISDIR(target_stat.st_mode):
        raise ToolError(
            "not_a_directory",
            "基准路径不是目录。",
            {"path": display},
        )
    workspace = resolve_workspace(ctx.workspace)
    target_real = os.path.realpath(target)
    matched: list[str] = []
    for path in _walk_files(target_real):
        rel_base = os.path.relpath(path, target_real).replace(os.sep, "/")
        if not any(_match_path_pattern(item, rel_base) for item in variants):
            continue
        if _load_text_for_search(path) is None:
            continue
        matched.append(_display_path(workspace, path))
    matched.sort()
    total = len(matched)
    files = matched[: params.limit]
    data = {
        "pattern": params.pattern,
        "path": display,
        "files": files,
        "total": total,
        "truncated": total > len(files),
    }
    return _fit_glob_output(data)


def _find_occurrences(text: str, needle: str) -> list[int]:
    positions: list[int] = []
    start = 0
    while True:
        index = text.find(needle, start)
        if index < 0:
            return positions
        positions.append(index)
        start = index + len(needle)


def _patch_file_sync(params: PatchFileArgs, ctx: ToolContext) -> dict[str, Any]:
    target, display = _resolve_search_target(ctx, params.path)
    if os.path.isdir(target):
        raise ToolError(
            "not_a_file",
            "目标路径是目录，无法执行片段替换。",
            {"path": display},
        )
    try:
        file_stat = os.stat(target)
    except OSError as exc:
        raise _map_os_error(exc, display) from exc
    if not stat_module.S_ISREG(file_stat.st_mode):
        raise ToolError(
            "not_a_file",
            "目标路径不是普通文件，无法执行片段替换。",
            {"path": display},
        )
    if file_stat.st_size > MAX_EDIT_FILE_BYTES:
        raise ToolError(
            "file_too_large",
            f"原文件超过 {MAX_EDIT_FILE_BYTES // (1024 * 1024)} MB 上限，无法安全执行片段替换。",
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
            f"原文件超过 {MAX_EDIT_FILE_BYTES // (1024 * 1024)} MB 上限，无法安全执行片段替换。",
            {"path": display, "size_bytes": len(raw)},
        )
    if detect_image_info(raw[:64]) is not None or is_image_filename(target):
        raise ToolError(
            "not_a_text_file",
            "图片文件不支持片段替换。",
            {"path": display},
        )
    if b"\x00" in raw:
        raise ToolError(
            "binary_file",
            "目标文件包含二进制 NUL 字节，已拒绝片段替换以防损坏文件。",
            {"path": display},
        )
    decoded = _detect_encoding_strict(raw)
    if decoded is None:
        raise ToolError(
            "unsupported_encoding",
            "无法无损解码目标文件（仅支持 utf-8 / utf-8-sig / gbk），已拒绝片段替换以防损坏原内容。",
            {"path": display},
        )
    text, encoding = decoded
    positions = _find_occurrences(text, params.old_string)
    if not positions:
        raise ToolError(
            "patch_target_not_found",
            "未找到与 old_string 完全一致的文本片段（空白、换行与缩进需完全一致），未写入文件。",
            {"path": display, "occurrences": 0},
        )
    if len(positions) > 1 and not params.replace_all:
        line_numbers = [_line_number_at(text, pos) for pos in positions]
        shown = "、".join(str(number) for number in line_numbers[:10])
        location = f"第 {shown} 行" if len(line_numbers) <= 10 else f"第 {shown} 行等共 {len(line_numbers)} 处"
        raise ToolError(
            "patch_target_not_unique",
            f"old_string 在文件中出现 {len(positions)} 次（{location}），请补充更多上下文使其唯一，或设置 replace_all=true。",
            {
                "path": display,
                "occurrences": len(positions),
                "line_numbers": line_numbers[:50],
            },
        )
    line_ending, eol = _dominant_eol(*_count_line_endings(text))
    new_string = params.new_string
    if line_ending in ("lf", "crlf", "cr") and ("\n" in new_string or "\r" in new_string):
        new_string = _normalize_content_eol(new_string, eol)
    if params.replace_all:
        parts: list[str] = []
        cursor = 0
        for position in positions:
            parts.append(text[cursor:position])
            parts.append(new_string)
            cursor = position + len(params.old_string)
        parts.append(text[cursor:])
        updated_text = "".join(parts)
        replacements = len(positions)
    else:
        position = positions[0]
        updated_text = (
            text[:position]
            + new_string
            + text[position + len(params.old_string) :]
        )
        replacements = 1
    try:
        payload = updated_text.encode(encoding)
    except UnicodeEncodeError as exc:
        raise ToolError(
            "encoding_error",
            f"新内容包含目标编码（{encoding}）无法表示的字符，已拒绝写入。",
            {"path": display, "encoding": encoding},
        ) from exc
    if len(payload) > MAX_WRITE_BYTES:
        raise ToolError(
            "file_too_large",
            f"修改后文件超过 {MAX_WRITE_BYTES // (1024 * 1024)} MB 上限，已拒绝写入。",
            {"path": display, "size_bytes": len(payload)},
        )
    try:
        _atomic_write_bytes(target, payload, preserve_mode=True)
    except OSError as exc:
        raise _map_os_error(exc, display) from exc
    return {
        "path": display,
        "replacements": replacements,
        "replace_all": params.replace_all,
        "lines_before": _count_text_lines(text),
        "lines_after": _count_text_lines(updated_text),
        "bytes_written": len(payload),
        "encoding": encoding,
        "line_ending": line_ending,
    }


async def grep(params: GrepArgs, ctx: ToolContext) -> dict[str, Any]:
    return await asyncio.to_thread(_grep_sync, params, ctx)


async def glob(params: GlobArgs, ctx: ToolContext) -> dict[str, Any]:
    return await asyncio.to_thread(_glob_sync, params, ctx)


async def patch_file(params: PatchFileArgs, ctx: ToolContext) -> dict[str, Any]:
    return _patch_file_sync(params, ctx)


GREP_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "pattern": {"type": "string"},
        "path": {"type": "string", "default": "."},
        "include": {"type": "string"},
        "case_sensitive": {"type": "boolean", "default": True},
        "context_lines": {
            "type": "integer",
            "default": 0,
            "minimum": 0,
            "maximum": MAX_CONTEXT_LINES,
        },
        "max_results": {
            "type": "integer",
            "default": DEFAULT_GREP_MAX_RESULTS,
            "minimum": 1,
            "maximum": MAX_GREP_MATCHES,
        },
    },
    "required": ["pattern"],
}

GLOB_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "pattern": {"type": "string"},
        "path": {"type": "string", "default": "."},
        "limit": {
            "type": "integer",
            "default": DEFAULT_GLOB_LIMIT,
            "minimum": 1,
            "maximum": MAX_GLOB_LIMIT,
        },
    },
    "required": ["pattern"],
}

PATCH_FILE_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "path": {"type": "string"},
        "old_string": {"type": "string", "minLength": 1},
        "new_string": {"type": "string"},
        "replace_all": {"type": "boolean", "default": False},
    },
    "required": ["path", "old_string", "new_string"],
}

GREP_SPEC = ToolSpec(
    name="grep",
    description=(
        "按正则检索工作目录文本，跳过二进制、>2 MB 文件、忽略目录与符号链接；"
        "返回按路径与行号排序的 matches、total_matches、truncated；≤64 KB。"
    ),
    args_model=GrepArgs,
    handler=grep,
    json_schema=GREP_JSON_SCHEMA,
)

GLOB_SPEC = ToolSpec(
    name="glob",
    description=(
        "按 glob 匹配工作目录文本文件，跳过目录、二进制、>2 MB 文件、忽略目录与符号链接；"
        "返回相对工作目录、以 / 分隔且排序的 files、total、truncated；≤64 KB。"
    ),
    args_model=GlobArgs,
    handler=glob,
    json_schema=GLOB_JSON_SCHEMA,
)

PATCH_FILE_SPEC = ToolSpec(
    name="patch_file",
    description=(
        "精确字面替换已存在文本文件。0 处返回 patch_target_not_found；"
        "多处且 replace_all=false 返回 patch_target_not_unique（附行号）。"
        "保留编码、换行与权限位；拒绝二进制、图片、有损解码、超 1 MB 结果。"
        "返回 path、replacements、replace_all 与行数/字节统计。"
    ),
    args_model=PatchFileArgs,
    handler=patch_file,
    json_schema=PATCH_FILE_JSON_SCHEMA,
)

"""文件读取、写入和目录枚举工具。"""

from __future__ import annotations

import asyncio
import os

from pydantic import BaseModel, Field

from app.attachments import (
    MAX_IMAGE_BYTES,
    AttachmentError,
    detect_image_info,
    is_image_filename,
)
from app.tools.base import ToolContext, ToolError
from app.tools.registry import ToolSpec


MAX_READ_BYTES = 256 * 1024
MAX_WRITE_BYTES = 1024 * 1024
MAX_LIST_ENTRIES = 500


class ReadFileArgs(BaseModel):
    path: str = Field(
        min_length=1,
        max_length=1_000,
        description="相对当前工作目录的文件路径；也允许工作目录内的绝对路径。",
    )


class WriteFileArgs(BaseModel):
    path: str = Field(
        min_length=1,
        max_length=1_000,
        description="相对当前工作目录的目标文件路径；父目录不存在时会自动创建。",
    )
    content: str = Field(
        description=f"写入文件的完整文本内容，UTF-8 编码后不得超过 {MAX_WRITE_BYTES} 字节。",
    )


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


def resolve_path(workspace: str, raw_path: str) -> str:
    """解析路径并确保真实路径仍位于工作目录内。"""
    root = resolve_workspace(workspace)
    if not raw_path or not raw_path.strip():
        raise ToolError("invalid_path", "路径不能为空。")
    candidate = raw_path.strip()
    if not os.path.isabs(candidate):
        candidate = os.path.join(root, candidate)
    resolved = os.path.realpath(os.path.abspath(candidate))
    root_key = os.path.normcase(root)
    target_key = os.path.normcase(resolved)
    try:
        common = os.path.commonpath([root_key, target_key])
    except ValueError as exc:  # 不同盘符等情况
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
    relative = os.path.relpath(target, root)
    if relative == ".":
        return "."
    return relative.replace(os.sep, "/")


def _decode_text(data: bytes) -> tuple[str, str]:
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig"), "utf-8-sig"
    for encoding in ("utf-8",):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    try:
        return data.decode("gbk"), "gbk"
    except UnicodeDecodeError:
        return data.decode("utf-8", errors="replace"), "utf-8 (replaced)"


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


def _read_file_sync(params: ReadFileArgs, ctx: ToolContext) -> dict:
    target = resolve_path(ctx.workspace, params.path)
    display = relative_display(ctx.workspace, target)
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

    try:
        with open(target, "rb") as handle:
            raw = handle.read(MAX_READ_BYTES + 1)
    except OSError as exc:
        raise _map_os_error(exc, display) from exc

    truncated = len(raw) > MAX_READ_BYTES or stat.st_size > MAX_READ_BYTES
    raw = raw[:MAX_READ_BYTES]
    text, encoding = _decode_text(raw)
    return {
        "path": display,
        "content": text,
        "encoding": encoding,
        "size_bytes": stat.st_size,
        "truncated": truncated,
    }


def _write_file_sync(params: WriteFileArgs, ctx: ToolContext) -> dict:
    target = resolve_path(ctx.workspace, params.path)
    display = relative_display(ctx.workspace, target)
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
        with open(target, "wb") as handle:
            handle.write(payload)
    except OSError as exc:
        raise _map_os_error(exc, display) from exc
    return {
        "path": display,
        "bytes_written": len(payload),
        "encoding": "utf-8",
    }


def _list_files_sync(params: ListFilesArgs, ctx: ToolContext) -> dict:
    target = resolve_path(ctx.workspace, params.path)
    display = relative_display(ctx.workspace, target)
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
    # 写操作不使用线程卸载：取消线程中的 to_thread Future 不会中止底层写入，
    # 会破坏“停止后不再改文件”的边界；单次写入上限 1 MB，直接同步完成更可控。
    return _write_file_sync(params, ctx)


async def list_files(params: ListFilesArgs, ctx: ToolContext) -> dict:
    return await asyncio.to_thread(_list_files_sync, params, ctx)


READ_FILE_SPEC = ToolSpec(
    name="read_file",
    description=(
        "读取当前工作目录内的文本文件或图片文件（支持 PNG/JPEG/WEBP/GIF/BMP，单图上限 10 MB）。"
        "path 使用相对工作目录的路径；文本文件最多读取 "
        f"{MAX_READ_BYTES} 字节，超出会截断并标记 truncated；图片文件会自动附带视觉内容供你直接查看。"
    ),
    args_model=ReadFileArgs,
    handler=read_file,
)

WRITE_FILE_SPEC = ToolSpec(
    name="write_file",
    description=(
        "在当前工作目录内创建或覆盖文本文件。path 使用相对工作目录的路径；"
        "必要时自动创建父目录；内容按 UTF-8 写入。"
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

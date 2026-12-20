"""MCP 工具映射、命名防碰撞、Schema 规范化、图片转存与只读 Resources 工具。"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import re
from typing import TYPE_CHECKING, Any, Iterable

from pydantic import BaseModel, ConfigDict, Field

from app.attachments import AttachmentError
from app.mcp import sanitize_mcp_text
from app.tools.base import ToolContext, ToolError
from app.tools.registry import ToolSpec, _canonicalize_json

if TYPE_CHECKING:
    from app.attachments import AttachmentStore
    from app.mcp import McpManager, McpServerSupervisor


MAX_MCP_TOOL_NAME_LEN = 64
MAX_MCP_TEXT_CHARS = 64_000
_SAFE_IDENT_RE = re.compile(r"[^A-Za-z0-9_-]+")


class McpDynamicToolArgs(BaseModel):
    """允许任意 JSON 参数透传给远端 MCP 工具（Schema 由 inputSchema 提供）。"""

    model_config = ConfigDict(extra="allow")


class McpListResourcesArgs(BaseModel):
    server_id: str | None = Field(
        default=None,
        max_length=128,
        description="可选：指定要列举资源的 MCP Server ID；留空则列举所有已连接服务的资源。",
    )


class McpReadResourceArgs(BaseModel):
    uri: str = Field(
        min_length=1,
        max_length=2000,
        description="要读取的 MCP 资源 URI（例如 memo://guide）。",
    )
    server_id: str | None = Field(
        default=None,
        max_length=128,
        description="可选：提供该资源的 MCP Server ID；留空时自动匹配拥有该资源的已连接服务。",
    )


def sanitize_mcp_segment(raw: str, fallback: str = "item") -> str:
    """将 server_id / tool_name 清洗为仅含 [A-Za-z0-9_-] 的安全片段。"""
    cleaned = _SAFE_IDENT_RE.sub("_", str(raw or "").strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned or fallback


def assign_mcp_tool_names(
    pairs: Iterable[tuple[str, str]],
) -> dict[tuple[str, str], str]:
    """为排序后的 (server_id, tool_name) 分配唯一、<= 64 字符的 mcp__* 工具名。"""
    ordered = sorted(set(pairs), key=lambda pair: (pair[0], pair[1]))
    raw_candidates: dict[tuple[str, str], str] = {}
    counts: dict[str, int] = {}

    for sid, tname in ordered:
        safe_srv = sanitize_mcp_segment(sid, "srv")
        safe_tool = sanitize_mcp_segment(tname, "tool")
        raw_name = f"mcp__{safe_srv}__{safe_tool}"
        raw_candidates[(sid, tname)] = raw_name
        counts[raw_name] = counts.get(raw_name, 0) + 1

    assigned: dict[tuple[str, str], str] = {}
    used: set[str] = set()

    for sid, tname in ordered:
        safe_srv = sanitize_mcp_segment(sid, "srv")
        safe_tool = sanitize_mcp_segment(tname, "tool")
        raw_name = raw_candidates[(sid, tname)]

        if (
            len(raw_name) <= MAX_MCP_TOOL_NAME_LEN
            and counts[raw_name] == 1
            and raw_name not in used
        ):
            assigned[(sid, tname)] = raw_name
            used.add(raw_name)
            continue

        digest = hashlib.sha256(f"{sid}\0{tname}".encode("utf-8")).hexdigest()[:6]
        # 固定开销：len("mcp__") + len("__") + len("_") + len(digest) = 14，剩余 50 字符分配给 server 与 tool
        total_budget = MAX_MCP_TOOL_NAME_LEN - 14
        srv_budget = min(len(safe_srv), max(16, total_budget - min(len(safe_tool), 30)))
        tool_budget = max(8, total_budget - srv_budget)
        srv_part = safe_srv[:srv_budget].rstrip("_-") or "s"
        tool_part = safe_tool[:tool_budget].rstrip("_-") or "t"
        candidate = f"mcp__{srv_part}__{tool_part}_{digest}"

        if candidate in used or len(candidate) > MAX_MCP_TOOL_NAME_LEN:
            suffix_idx = 2
            while True:
                extra = f"{digest}_{suffix_idx}"
                rem = MAX_MCP_TOOL_NAME_LEN - 8 - len(extra)
                s_len = min(len(safe_srv), max(8, rem // 2))
                t_len = max(4, rem - s_len)
                sp = safe_srv[:s_len].rstrip("_-") or "s"
                tp = safe_tool[:t_len].rstrip("_-") or "t"
                candidate = f"mcp__{sp}__{tp}_{extra}"[:MAX_MCP_TOOL_NAME_LEN]
                if candidate not in used:
                    break
                suffix_idx += 1

        assigned[(sid, tname)] = candidate
        used.add(candidate)

    return assigned


def normalize_mcp_input_schema(raw_schema: Any) -> dict[str, Any]:
    """规范化 MCP inputSchema，补齐基本结构并递归按字典序排序所有键。"""
    if not isinstance(raw_schema, dict):
        return {"properties": {}, "type": "object"}
    schema = copy.deepcopy(raw_schema)
    if "type" not in schema:
        schema["type"] = "object"
    if schema.get("type") == "object" and "properties" not in schema:
        schema["properties"] = {}
    return _canonicalize_json(schema)


def _sanitize_nested(value: Any, secrets: Iterable[str]) -> Any:
    if isinstance(value, str):
        return sanitize_mcp_text(value, secrets)
    if isinstance(value, dict):
        return {str(k): _sanitize_nested(v, secrets) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_nested(item, secrets) for item in value]
    return value


def _truncate_text(text: str) -> tuple[str, bool]:
    if len(text) <= MAX_MCP_TEXT_CHARS:
        return text, False
    return text[:MAX_MCP_TEXT_CHARS] + "\n...[输出过长已截断]", True


def _store_base64_image(
    *,
    b64_data: str,
    filename_hint: str,
    attachment_store: "AttachmentStore | None",
) -> dict[str, Any] | None:
    if attachment_store is None:
        return None
    cleaned = (b64_data or "").strip()
    if not cleaned:
        return None
    if cleaned.startswith("data:") and "," in cleaned:
        cleaned = cleaned.split(",", 1)[1].strip()
    try:
        raw_bytes = base64.b64decode(cleaned, validate=True)
    except (ValueError, TypeError):
        return None
    try:
        info = attachment_store.save_bytes(raw_bytes, filename=filename_hint)
    except AttachmentError:
        return None
    return {
        **info.to_dict(),
        "kind": "image",
        "path": info.filename,
    }


def format_mcp_tool_result(
    *,
    server_id: str,
    tool_name: str,
    result: dict[str, Any],
    attachment_store: "AttachmentStore | None",
    secrets: Iterable[str] = (),
) -> dict[str, Any]:
    """将 MCP tools/call 结果转为安全结构化载荷：文本截断、图片转存 AttachmentStore、敏感信息脱敏。"""
    blocks = result.get("content")
    content_list = blocks if isinstance(blocks, list) else []
    is_error = bool(result.get("isError"))

    text_parts: list[str] = []
    images: list[dict[str, Any]] = []
    other_blocks: list[dict[str, Any]] = []
    image_notes: list[str] = []

    for idx, block in enumerate(content_list):
        if not isinstance(block, dict):
            continue
        btype = str(block.get("type") or "").strip().lower()
        if btype == "text":
            text_val = sanitize_mcp_text(str(block.get("text") or ""), secrets)
            if text_val:
                text_parts.append(text_val)
        elif btype == "image":
            stored = _store_base64_image(
                b64_data=str(block.get("data") or ""),
                filename_hint=f"{sanitize_mcp_segment(tool_name, 'mcp')}_{idx + 1}",
                attachment_store=attachment_store,
            )
            if stored is not None:
                images.append(stored)
            else:
                image_notes.append("（MCP 返回了一张图片，但未通过格式/大小校验或附件存储不可用）")
        elif btype == "resource":
            res_obj = block.get("resource") if isinstance(block.get("resource"), dict) else {}
            uri = str(res_obj.get("uri") or "")
            res_text = res_obj.get("text")
            if isinstance(res_text, str) and res_text:
                text_parts.append(sanitize_mcp_text(res_text, secrets))
            other_blocks.append(
                {
                    "type": "resource",
                    "uri": uri,
                    "mimeType": str(res_obj.get("mimeType") or ""),
                }
            )
        else:
            safe_block = {
                k: _sanitize_nested(v, secrets)
                for k, v in block.items()
                if k != "data"
            }
            if safe_block:
                other_blocks.append(safe_block)

    combined_raw = "\n".join(text_parts + image_notes)
    display_text, truncated = _truncate_text(combined_raw)

    if is_error:
        err_msg = display_text or f"MCP 工具返回错误：{server_id}/{tool_name}"
        raise ToolError(
            "mcp_tool_error",
            err_msg,
            data={"server_id": server_id, "tool_name": tool_name},
        )

    payload: dict[str, Any] = {
        "server_id": server_id,
        "tool_name": tool_name,
        "text": display_text,
        "truncated": truncated,
    }
    if not truncated and len(text_parts) == 1:
        stripped = text_parts[0].strip()
        if stripped.startswith(("{", "[")):
            try:
                parsed = json.loads(stripped)
            except ValueError:
                parsed = None
            if isinstance(parsed, (dict, list)):
                payload["structured"] = _sanitize_nested(parsed, secrets)
    if "structured" not in payload and isinstance(result.get("structuredContent"), dict):
        payload["structured"] = _sanitize_nested(result["structuredContent"], secrets)
    if other_blocks:
        payload["content"] = other_blocks
    if images:
        payload["images"] = images
    return payload


def format_mcp_resource_result(
    *,
    server_id: str,
    uri: str,
    result: dict[str, Any],
    attachment_store: "AttachmentStore | None",
    secrets: Iterable[str] = (),
) -> dict[str, Any]:
    raw_contents = result.get("contents")
    items = raw_contents if isinstance(raw_contents, list) else []
    contents_out: list[dict[str, Any]] = []
    text_parts: list[str] = []
    images: list[dict[str, Any]] = []

    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        item_uri = str(item.get("uri") or uri)
        mime_type = str(item.get("mimeType") or "")
        entry: dict[str, Any] = {"uri": item_uri, "mimeType": mime_type}
        if isinstance(item.get("text"), str):
            safe_txt = sanitize_mcp_text(item["text"], secrets)
            clipped, item_trunc = _truncate_text(safe_txt)
            entry["text"] = clipped
            entry["truncated"] = item_trunc
            text_parts.append(clipped)
        elif isinstance(item.get("blob"), str) and mime_type.startswith("image/"):
            stored = _store_base64_image(
                b64_data=item["blob"],
                filename_hint=f"resource_{idx + 1}",
                attachment_store=attachment_store,
            )
            if stored is not None:
                images.append(stored)
                entry["attachment_id"] = stored["id"]
                entry["url"] = stored["url"]
        contents_out.append(entry)

    combined_text, truncated = _truncate_text("\n".join(text_parts))
    payload: dict[str, Any] = {
        "server_id": server_id,
        "uri": uri,
        "contents": contents_out,
        "text": combined_text,
        "truncated": truncated,
    }
    if images:
        payload["images"] = images
    return payload


def build_mcp_tool_specs(
    manager: "McpManager",
    connected_servers: Iterable["McpServerSupervisor"],
) -> list[ToolSpec]:
    """按 (server_id, tool_name) 升序生成全部活跃 MCP 工具规格并防碰撞命名。"""
    entries: list[tuple[str, str, dict[str, Any], McpServerSupervisor]] = []
    for sup in sorted(connected_servers, key=lambda s: s.server_id):
        for tool in sorted(sup.active_tools, key=lambda t: str(t.get("name") or "")):
            tname = str(tool.get("name") or "").strip()
            if not tname:
                continue
            entries.append((sup.server_id, tname, tool, sup))

    name_map = assign_mcp_tool_names([(sid, tname) for sid, tname, _, _ in entries])
    specs: list[ToolSpec] = []

    for sid, tname, tool, sup in entries:
        exposed_name = name_map[(sid, tname)]
        raw_desc = str(tool.get("description") or "").strip()
        desc_prefix = f"[MCP:{sid}] "
        full_desc = sanitize_mcp_text(
            f"{desc_prefix}{raw_desc}" if raw_desc else f"{desc_prefix}{tname}",
            sup._secrets,
        )
        schema = normalize_mcp_input_schema(tool.get("inputSchema"))

        async def _handler(
            params: McpDynamicToolArgs,
            ctx: ToolContext,
            _sid: str = sid,
            _tname: str = tname,
        ) -> dict[str, Any]:
            arguments = params.model_dump()
            return await manager.call_tool(
                server_id=_sid,
                tool_name=_tname,
                arguments=arguments,
                attachment_store=ctx.attachment_store,
            )

        specs.append(
            ToolSpec(
                name=exposed_name,
                description=full_desc,
                args_model=McpDynamicToolArgs,
                handler=_handler,
                json_schema=schema,
            )
        )
    return specs


def build_mcp_resource_specs(manager: "McpManager") -> tuple[ToolSpec, ToolSpec]:
    async def _list_resources(
        params: McpListResourcesArgs, ctx: ToolContext
    ) -> dict[str, Any]:
        del ctx
        return await manager.list_resources(server_id=params.server_id)

    async def _read_resource(
        params: McpReadResourceArgs, ctx: ToolContext
    ) -> dict[str, Any]:
        return await manager.read_resource(
            uri=params.uri,
            server_id=params.server_id,
            attachment_store=ctx.attachment_store,
        )

    list_spec = ToolSpec(
        name="mcp_list_resources",
        description="列举已连接 MCP 服务提供的只读 Resources 列表（可指定 server_id）。",
        args_model=McpListResourcesArgs,
        handler=_list_resources,
    )
    read_spec = ToolSpec(
        name="mcp_read_resource",
        description="读取指定 MCP 服务暴露的只读 Resource 内容（按 server_id 与 uri）。",
        args_model=McpReadResourceArgs,
        handler=_read_resource,
    )
    return list_spec, read_spec


# 占位导出（实际执行通过 build_mcp_resource_specs(manager) 绑定具体 McpManager 实例）
async def _unbound_resource_handler(_params: BaseModel, _ctx: ToolContext) -> dict[str, Any]:
    raise ToolError("mcp_unavailable", "MCP 管理器未初始化。")


MCP_LIST_RESOURCES_SPEC = ToolSpec(
    name="mcp_list_resources",
    description="列举已连接 MCP 服务提供的只读 Resources 列表（可指定 server_id）。",
    args_model=McpListResourcesArgs,
    handler=_unbound_resource_handler,
)

MCP_READ_RESOURCE_SPEC = ToolSpec(
    name="mcp_read_resource",
    description="读取指定 MCP 服务暴露的只读 Resource 内容（按 server_id 与 uri）。",
    args_model=McpReadResourceArgs,
    handler=_unbound_resource_handler,
)

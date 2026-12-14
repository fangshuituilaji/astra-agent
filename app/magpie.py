"""本地 Magpie 网关发现与模型目录拉取。"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from app.config import Settings
from app.context_usage import (
    DEFAULT_CONTEXT_WINDOW,
    extract_context_window,
    resolve_context_window,
)


logger = logging.getLogger("myagent.magpie")

DEFAULT_MAGPIE_TIMEOUT_SECONDS = 3.0
DEFAULT_MAGPIE_API_KEY = "magpie"
_NON_CHAT_TYPES = frozenset({"embedding", "image", "video", "audio", "rerank"})


def default_magpie_gateway_file() -> Path:
    """Magpie 默认写入运行态网关地址的文件路径（~/.config/magpie/gateway.json）。"""
    return (Path.home() / ".config" / "magpie" / "gateway.json").resolve()


def normalize_openai_base_url(raw: str) -> tuple[str, str]:
    """规范化 OpenAI 兼容地址为 .../v1，同时返回便于展示的 host:port 地址。"""
    cleaned = (raw or "").strip()
    if not cleaned:
        raise ValueError("网关地址不能为空。")
    if "://" not in cleaned:
        cleaned = f"http://{cleaned}"
    parsed = urlparse(cleaned)
    if not parsed.netloc:
        raise ValueError(f"网关地址无效：{raw}")
    path = (parsed.path or "").rstrip("/")
    if not path:
        path = "/v1"
    elif not path.endswith("/v1"):
        path = f"{path}/v1"
    base_url = f"{parsed.scheme}://{parsed.netloc}{path}"
    return base_url, parsed.netloc


@dataclass(frozen=True)
class MagpieGatewayInfo:
    base_url: str
    addr: str
    version: str | None = None
    source: str = "gateway_file"
    gateway_file: str | None = None


@dataclass(frozen=True)
class ModelInfo:
    id: str
    source: str
    display_name: str
    label: str
    owned_by: str = ""
    reasoning: bool = True
    reasoning_levels: tuple[str, ...] = ()
    tool_call: bool = True
    context_window: int = DEFAULT_CONTEXT_WINDOW
    context_window_source: str = "default"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source": self.source,
            "display_name": self.display_name,
            "label": self.label,
            "owned_by": self.owned_by,
            "reasoning": self.reasoning,
            "reasoning_levels": list(self.reasoning_levels),
            "tool_call": self.tool_call,
            "context_window": self.context_window,
            "context_window_source": self.context_window_source,
        }


@dataclass(frozen=True)
class MagpieCatalog:
    enabled: bool = False
    connected: bool = False
    base_url: str | None = None
    addr: str | None = None
    version: str | None = None
    models: list[ModelInfo] = field(default_factory=list)
    error: str | None = None


def discover_magpie_gateway(
    base_url_override: str | None = None,
    gateway_file: str | Path | None = None,
) -> MagpieGatewayInfo | None:
    """定位本地 Magpie 网关地址：优先 MAGPIE_BASE_URL，其次读取 gateway.json。"""
    if base_url_override and base_url_override.strip():
        try:
            base_url, addr = normalize_openai_base_url(base_url_override)
        except ValueError:
            logger.warning("MAGPIE_BASE_URL 格式无效：%s", base_url_override)
            return None
        return MagpieGatewayInfo(
            base_url=base_url,
            addr=addr,
            version=None,
            source="env",
            gateway_file=None,
        )

    target_file = (
        Path(gateway_file).expanduser().resolve()
        if gateway_file
        else default_magpie_gateway_file()
    )
    if not target_file.is_file():
        return None
    try:
        payload = json.loads(target_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("无法解析 Magpie 网关信息文件：%s", target_file)
        return None
    if not isinstance(payload, dict):
        return None
    raw_addr = str(payload.get("url") or payload.get("addr") or "").strip()
    if not raw_addr:
        return None
    try:
        base_url, addr = normalize_openai_base_url(raw_addr)
    except ValueError:
        return None
    version = str(payload.get("version") or "").strip() or None
    return MagpieGatewayInfo(
        base_url=base_url,
        addr=addr,
        version=version,
        source="gateway_file",
        gateway_file=str(target_file),
    )


def _extract_reasoning_levels(item: dict[str, Any]) -> tuple[str, ...]:
    levels: list[str] = []
    raw_levels = item.get("reasoning_levels")
    if isinstance(raw_levels, list):
        for entry in raw_levels:
            text = str(entry).strip().lower()
            if text and text not in levels:
                levels.append(text)
    if not levels:
        supported = item.get("supported_reasoning_levels")
        if isinstance(supported, list):
            for entry in supported:
                if isinstance(entry, dict):
                    text = str(entry.get("effort") or "").strip().lower()
                else:
                    text = str(entry).strip().lower()
                if text and text not in levels:
                    levels.append(text)
    return tuple(levels)


def _is_chat_model(item: dict[str, Any]) -> bool:
    model_type = str(item.get("type") or "").strip().lower()
    if model_type in _NON_CHAT_TYPES:
        return False
    modalities = item.get("modalities")
    if isinstance(modalities, dict):
        outputs = modalities.get("output")
        if isinstance(outputs, list) and outputs:
            lowered = {str(x).strip().lower() for x in outputs}
            if "text" not in lowered:
                return False
    return True


def parse_magpie_models(payload: Any) -> list[ModelInfo]:
    """解析 Magpie /v1/models 响应为可展示的 ModelInfo 列表。"""
    if not isinstance(payload, dict):
        return []
    raw_items = payload.get("data")
    if not isinstance(raw_items, list):
        return []

    models: list[ModelInfo] = []
    seen: set[str] = set()
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        model_id = str(item.get("id") or "").strip()
        if not model_id or model_id in seen:
            continue
        if not _is_chat_model(item):
            continue
        seen.add(model_id)
        display_name = str(item.get("display_name") or "").strip() or model_id
        magpie_label = str(item.get("magpie_label") or "").strip()
        owned_by = str(item.get("owned_by") or "").strip()
        if magpie_label:
            label = magpie_label
        elif owned_by and display_name != model_id:
            label = f"{display_name} · {owned_by}"
        else:
            label = display_name
        levels = _extract_reasoning_levels(item)
        raw_reasoning = item.get("reasoning")
        if isinstance(raw_reasoning, bool):
            reasoning = raw_reasoning
        else:
            reasoning = bool(levels)
        raw_tool_call = item.get("tool_call")
        tool_call = raw_tool_call if isinstance(raw_tool_call, bool) else True
        context_window, context_window_source = resolve_context_window(
            model_id,
            owned_by=owned_by,
            metadata_limit=extract_context_window(item),
        )
        models.append(
            ModelInfo(
                id=model_id,
                source="magpie",
                display_name=display_name,
                label=label,
                owned_by=owned_by,
                reasoning=reasoning,
                reasoning_levels=levels,
                tool_call=tool_call,
                context_window=context_window,
                context_window_source=context_window_source,
            )
        )
    return models


async def fetch_magpie_catalog(
    settings: Settings,
    timeout: float = DEFAULT_MAGPIE_TIMEOUT_SECONDS,
) -> MagpieCatalog:
    """探测本地 Magpie 网关并拉取已注册模型列表。"""
    if not settings.magpie_enabled:
        return MagpieCatalog(enabled=False, connected=False)

    gateway = discover_magpie_gateway(
        base_url_override=settings.magpie_base_url,
        gateway_file=settings.magpie_gateway_file,
    )
    if gateway is None:
        return MagpieCatalog(
            enabled=True,
            connected=False,
            error="未检测到本地 Magpie 网关，请先启动 Magpie 或设置 MAGPIE_BASE_URL。",
        )

    headers: dict[str, str] = {"Accept": "application/json"}
    if settings.magpie_api_key:
        headers["Authorization"] = f"Bearer {settings.magpie_api_key}"

    url = f"{gateway.base_url}/models"
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(url, headers=headers)
    except httpx.TimeoutException:
        return MagpieCatalog(
            enabled=True,
            connected=False,
            base_url=gateway.base_url,
            addr=gateway.addr,
            version=gateway.version,
            error=f"连接 Magpie 网关超时（{gateway.addr}），请确认 Magpie 正常运行。",
        )
    except httpx.HTTPError:
        return MagpieCatalog(
            enabled=True,
            connected=False,
            base_url=gateway.base_url,
            addr=gateway.addr,
            version=gateway.version,
            error=f"无法连接本地 Magpie 网关（{gateway.addr}），请确认 Magpie 正在运行。",
        )

    if response.status_code in (401, 403):
        return MagpieCatalog(
            enabled=True,
            connected=False,
            base_url=gateway.base_url,
            addr=gateway.addr,
            version=gateway.version,
            error="Magpie 网关要求鉴权，请在 ~/.myagent/.env 中设置 MAGPIE_API_KEY。",
        )
    if response.status_code != 200:
        return MagpieCatalog(
            enabled=True,
            connected=False,
            base_url=gateway.base_url,
            addr=gateway.addr,
            version=gateway.version,
            error=f"读取 Magpie 模型列表失败（HTTP {response.status_code}）。",
        )

    try:
        payload = response.json()
    except ValueError:
        return MagpieCatalog(
            enabled=True,
            connected=False,
            base_url=gateway.base_url,
            addr=gateway.addr,
            version=gateway.version,
            error="Magpie 返回了无法解析的模型目录数据。",
        )

    models = parse_magpie_models(payload)
    return MagpieCatalog(
        enabled=True,
        connected=True,
        base_url=gateway.base_url,
        addr=gateway.addr,
        version=gateway.version,
        models=models,
        error=None if models else "Magpie 已连接，但当前没有暴露可用对话模型。",
    )

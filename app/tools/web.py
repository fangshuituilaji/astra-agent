from __future__ import annotations

import asyncio
import email.utils
import json
import re
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field, field_validator

from app.config import get_deepseek_api_key, is_valid_deepseek_api_key
from app.tools.base import ToolContext, ToolError
from app.tools.registry import ToolSpec


DEEPSEEK_API_BASE_URL = "https://api.deepseek.com"
WEB_SEARCH_ENDPOINT = f"{DEEPSEEK_API_BASE_URL}/v1/tools/search"
FETCH_URL_ENDPOINT = f"{DEEPSEEK_API_BASE_URL}/v1/tools/fetch"
REQUEST_TIMEOUT_SECONDS = 30.0
TOTAL_TIMEOUT_SECONDS = 90.0
MAX_RETRIES = 2
RETRY_BACKOFF_BASE_SECONDS = 0.5
RETRY_AFTER_MAX_SECONDS = 10.0
MAX_OUTPUT_BYTES = 64 * 1024
MAX_QUERY_CHARS = 10_000
MAX_FETCH_URL_CHARS = 8_192
MAX_SEARCH_COUNT = 50
DEFAULT_SEARCH_COUNT = 10
MAX_ERROR_MESSAGE_CHARS = 300

_RETRYABLE_STATUS_CODES = frozenset({408, 429})
_ENVELOPE_DURATION_MS = 9_999_999_999
_SEARCH_RESULT_STRING_FIELDS = (
    "title",
    "url",
    "snippet",
    "summary",
    "content",
    "site_name",
    "date",
)
_SEARCH_RESULT_NUMERIC_FIELDS = ("authority", "rerank_score")
_KEY_TOKEN_PATTERN = re.compile(r"sk-[A-Za-z0-9_-]{4,}")
_BEARER_PATTERN = re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]+")

_HTTP_TRANSPORT: httpx.AsyncBaseTransport | None = None


def _now() -> float:
    return time.monotonic()


async def _sleep(seconds: float) -> None:
    await asyncio.sleep(seconds)


def validate_fetch_url(raw: Any) -> str:
    if not isinstance(raw, str):
        raise ValueError("url 必须是字符串。")
    if not raw or not raw.strip():
        raise ValueError("url 不能为空。")
    if len(raw) > MAX_FETCH_URL_CHARS:
        raise ValueError(f"url 长度不能超过 {MAX_FETCH_URL_CHARS} 个字符。")
    if any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in raw):
        raise ValueError("url 不能包含空白或控制字符。")
    try:
        parsed = urlsplit(raw)
        parsed.port
    except ValueError as exc:
        raise ValueError("url 格式无效。") from exc
    if (parsed.scheme or "").lower() not in ("http", "https"):
        raise ValueError("仅支持 http 或 https 协议的 URL。")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise ValueError("url 不能携带用户名或密码。")
    host = parsed.hostname
    if not host or not host.strip():
        raise ValueError("url 必须包含有效的主机名。")
    return raw


class WebSearchArgs(BaseModel):
    query: str = Field(
        min_length=1,
        max_length=MAX_QUERY_CHARS,
        description=(
            "必填搜索查询词（1–10000 字符，不能全空白）；原样传递 site:、-site:、lang:、"
            "after:、before:、引号等搜索语法，请勿自行拼接。"
        ),
    )
    count: int = Field(
        default=DEFAULT_SEARCH_COUNT,
        ge=1,
        le=MAX_SEARCH_COUNT,
        description=f"返回结果数量（1–{MAX_SEARCH_COUNT}），默认 {DEFAULT_SEARCH_COUNT}。",
    )
    need_content: bool = Field(
        default=False,
        description="是否同时返回网页正文 content；默认 false 只返回摘要以节省上下文与费用。",
    )
    ori_question: str | None = Field(
        default=None,
        min_length=1,
        max_length=MAX_QUERY_CHARS,
        description="可选，原始用户问题（1–10000 字符），有助于提升检索结果相关性。",
    )

    @field_validator("query")
    @classmethod
    def _validate_query(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("query 不能为空或全空白。")
        return value

    @field_validator("ori_question")
    @classmethod
    def _validate_ori_question(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("ori_question 不能为空或全空白。")
        return value


class FetchUrlArgs(BaseModel):
    url: str = Field(
        min_length=1,
        max_length=MAX_FETCH_URL_CHARS,
        description=(
            f"要抓取为 Markdown 的网页 URL：仅支持含主机名的 http/https 地址，长度 ≤ {MAX_FETCH_URL_CHARS} 字符，"
            "不能携带用户名或密码。"
        ),
    )

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        return validate_fetch_url(value)


def truncate_utf8_bytes(text: str, max_bytes: int) -> str:
    if max_bytes <= 0:
        return ""
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text
    cut = encoded[:max_bytes]
    while cut:
        try:
            return cut.decode("utf-8")
        except UnicodeDecodeError as exc:
            cut = cut[: exc.start]
    return ""


def _serialized_result_bytes(data: dict[str, Any]) -> int:
    envelope = {
        "ok": True,
        "data": data,
        "error": None,
        "duration_ms": _ENVELOPE_DURATION_MS,
    }
    return len(json.dumps(envelope, ensure_ascii=False).encode("utf-8"))


def _json_string_extra(text: str) -> int:
    return len(json.dumps(text, ensure_ascii=False).encode("utf-8")) - 2


def _fit_string_prefix(text: str, budget: int) -> tuple[str, int]:
    full_extra = _json_string_extra(text)
    if full_extra <= budget:
        return text, full_extra
    if budget <= 0 or not text:
        return "", 0
    lo, hi = 0, min(len(text), budget)
    best = ""
    best_extra = 0
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = text[:mid]
        extra = _json_string_extra(candidate)
        if extra <= budget:
            best = candidate
            best_extra = extra
            lo = mid + 1
        else:
            hi = mid - 1
    return best, best_extra


def _apply_slot_limits(
    data: dict[str, Any],
    slots: list[tuple[dict[str, Any], str]],
) -> dict[str, Any]:
    values = [
        holder.get(key) if isinstance(holder.get(key), str) else ""
        for holder, key in slots
    ]
    base = _serialized_result_bytes(data) - sum(_json_string_extra(text) for text in values)
    if base > MAX_OUTPUT_BYTES:
        return data
    remaining = MAX_OUTPUT_BYTES - base
    for (holder, key), text in zip(slots, values):
        if not text:
            continue
        fitted, used = _fit_string_prefix(text, remaining)
        holder[key] = fitted
        remaining -= used
    return data


def _fit_search_output(data: dict[str, Any]) -> dict[str, Any]:
    if _serialized_result_bytes(data) <= MAX_OUTPUT_BYTES:
        return data
    data["truncated"] = True
    slots: list[tuple[dict[str, Any], str]] = []
    while True:
        slots = [(data, "query")]
        for result in data["results"]:
            for field in ("content", "summary", "snippet"):
                slots.append((result, field))
        values = [holder.get(key) or "" for holder, key in slots]
        base = _serialized_result_bytes(data) - sum(
            _json_string_extra(text) for text in values
        )
        if base <= MAX_OUTPUT_BYTES or not data["results"]:
            break
        data["results"].pop()
    return _apply_slot_limits(data, slots)


def _fit_fetch_output(data: dict[str, Any]) -> dict[str, Any]:
    if _serialized_result_bytes(data) <= MAX_OUTPUT_BYTES:
        return data
    data["truncated"] = True
    return _apply_slot_limits(
        data,
        [(data, "url"), (data, "title"), (data, "content")],
    )


def _normalize_search_payload(
    payload: dict[str, Any], params: WebSearchArgs
) -> dict[str, Any]:
    root = payload
    if isinstance(payload.get("data"), dict) and "results" not in payload:
        root = payload["data"]
    raw_results = root.get("results")
    results: list[dict[str, Any]] = []
    if isinstance(raw_results, list):
        for item in raw_results:
            if not isinstance(item, dict):
                continue
            normalized: dict[str, Any] = {}
            for field in _SEARCH_RESULT_STRING_FIELDS:
                value = item.get(field)
                normalized[field] = "" if value is None else value if isinstance(value, str) else str(value)
            for field in _SEARCH_RESULT_NUMERIC_FIELDS:
                value = item.get(field)
                normalized[field] = value if isinstance(value, (int, float)) and not isinstance(value, bool) else None
            results.append(normalized)
    raw_query = root.get("query")
    query = raw_query if isinstance(raw_query, str) and raw_query else params.query
    raw_count = root.get("count")
    count = raw_count if isinstance(raw_count, int) and not isinstance(raw_count, bool) else len(results)
    data = {"query": query, "count": count, "results": results, "truncated": False}
    return _fit_search_output(data)


def _normalize_fetch_payload(
    payload: dict[str, Any], params: FetchUrlArgs
) -> dict[str, Any]:
    root = payload
    if isinstance(payload.get("data"), dict) and "content" not in payload:
        root = payload["data"]
    raw_url = root.get("url")
    url = raw_url if isinstance(raw_url, str) and raw_url.strip() else params.url
    title = root.get("title")
    title = "" if title is None else title if isinstance(title, str) else str(title)
    content = root.get("content")
    content = "" if content is None else content if isinstance(content, str) else str(content)
    data = {"url": url, "title": title, "content": content, "truncated": False}
    return _fit_fetch_output(data)


def _extract_error_message(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return ""
    if not isinstance(payload, dict):
        return ""
    error = payload.get("error")
    if isinstance(error, dict):
        message = error.get("message")
        return message if isinstance(message, str) else ""
    if isinstance(error, str):
        return error
    message = payload.get("message")
    return message if isinstance(message, str) else ""


def _sanitize_text(text: str, api_key: str) -> str:
    cleaned = str(text or "")
    cleaned = _KEY_TOKEN_PATTERN.sub("sk-***", cleaned)
    if api_key:
        cleaned = cleaned.replace(api_key, "***")
    cleaned = _BEARER_PATTERN.sub("Bearer ***", cleaned)
    cleaned = "".join(
        " " if ord(ch) < 32 or ord(ch) == 127 else ch for ch in cleaned
    )
    cleaned = " ".join(cleaned.split())
    if len(cleaned) > MAX_ERROR_MESSAGE_CHARS:
        cleaned = cleaned[:MAX_ERROR_MESSAGE_CHARS] + "…"
    return cleaned


def _map_http_error(
    status: int,
    response: httpx.Response,
    api_key: str,
    kind: str,
) -> ToolError:
    server_text = _sanitize_text(_extract_error_message(response), api_key)
    suffix = f"：{server_text}" if server_text else ""
    prefix = f"（HTTP {status}）"
    if status == 401:
        return ToolError(
            "web_tools_auth_failed",
            f"DeepSeek API Key 鉴权失败{prefix}，请在 设置 → 联网工具 中检查或重新填写 API Key{suffix}",
        )
    if status == 402:
        return ToolError(
            "web_tools_insufficient_balance",
            f"DeepSeek 账户余额不足{prefix}{suffix}",
        )
    if status == 429:
        return ToolError(
            "web_tools_rate_limited",
            f"请求过于频繁，已触发 DeepSeek 联网工具限流{prefix}{suffix}",
        )
    if status == 403:
        return ToolError(
            "web_tools_forbidden",
            f"DeepSeek 联网工具拒绝了该请求{prefix}{suffix}",
        )
    if status == 404 and kind == "fetch":
        return ToolError(
            "web_tools_fetch_empty",
            f"无法获取该网页的正文内容{prefix}{suffix}",
        )
    if 400 <= status < 500:
        return ToolError(
            "web_tools_request_failed",
            f"DeepSeek 联网工具请求失败{prefix}{suffix}",
        )
    return ToolError(
        "web_tools_unavailable",
        f"DeepSeek 联网工具服务暂不可用{prefix}{suffix}",
    )


def _retry_after_seconds(response: httpx.Response) -> float | None:
    raw = response.headers.get("retry-after")
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        try:
            parsed = email.utils.parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError):
            return None
        if parsed is None:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        value = (parsed - datetime.now(timezone.utc)).total_seconds()
    if value < 0:
        value = 0.0
    return min(value, RETRY_AFTER_MAX_SECONDS)


def _retry_delay(
    response: httpx.Response, attempt: int, elapsed: float
) -> float | None:
    header_delay = _retry_after_seconds(response)
    if header_delay is not None:
        delay = header_delay
    else:
        delay = RETRY_BACKOFF_BASE_SECONDS * (2 ** attempt)
    delay = max(0.0, min(delay, RETRY_AFTER_MAX_SECONDS))
    if elapsed + delay >= TOTAL_TIMEOUT_SECONDS:
        return None
    return delay


def _make_client(timeout: float) -> httpx.AsyncClient:
    kwargs: dict[str, Any] = {"timeout": httpx.Timeout(timeout)}
    if _HTTP_TRANSPORT is not None:
        kwargs["transport"] = _HTTP_TRANSPORT
    return httpx.AsyncClient(**kwargs)


def _parse_success_body(response: httpx.Response) -> dict[str, Any]:
    try:
        payload = response.json()
    except ValueError as exc:
        raise ToolError(
            "web_tools_unavailable",
            "DeepSeek 联网工具返回了无法解析的响应（HTTP 200）。",
        ) from exc
    if not isinstance(payload, dict):
        raise ToolError(
            "web_tools_unavailable",
            "DeepSeek 联网工具返回了无法解析的响应（HTTP 200）。",
        )
    return payload


async def _request_tool(
    endpoint: str,
    body: dict[str, Any],
    api_key: str,
    *,
    kind: str,
) -> dict[str, Any]:
    started = _now()
    attempt = 0
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    while True:
        elapsed = _now() - started
        remaining = TOTAL_TIMEOUT_SECONDS - elapsed
        if remaining <= 0:
            raise ToolError(
                "web_tools_unavailable",
                "DeepSeek 联网工具请求总耗时超过上限，请稍后重试。",
            )
        timeout = min(REQUEST_TIMEOUT_SECONDS, remaining)
        try:
            async with _make_client(timeout) as client:
                response = await client.post(endpoint, json=body, headers=headers)
        except httpx.TimeoutException as exc:
            raise ToolError(
                "web_tools_unavailable",
                f"DeepSeek 联网工具请求超时（{timeout:g} 秒）。",
            ) from exc
        except httpx.HTTPError as exc:
            raise ToolError(
                "web_tools_unavailable",
                f"无法连接 DeepSeek 联网工具服务：{_sanitize_text(type(exc).__name__, api_key)}。",
            ) from exc
        except OSError as exc:
            raise ToolError(
                "web_tools_unavailable",
                f"无法连接 DeepSeek 联网工具服务：{_sanitize_text(type(exc).__name__, api_key)}。",
            ) from exc
        except UnicodeEncodeError as exc:
            raise ToolError(
                "web_tools_invalid_api_key",
                "DeepSeek API Key 格式无效（不能包含非 ASCII 字符），请在 设置 → 联网工具 中重新填写。",
            ) from exc
        status = response.status_code
        if status == 200:
            return _parse_success_body(response)
        retryable = status in _RETRYABLE_STATUS_CODES or 500 <= status <= 599
        if retryable and attempt < MAX_RETRIES:
            elapsed_after = _now() - started
            delay = _retry_delay(response, attempt, elapsed_after)
            if delay is not None:
                if delay > 0:
                    await _sleep(delay)
                attempt += 1
                continue
        raise _map_http_error(status, response, api_key, kind)


def _require_api_key() -> str:
    api_key = get_deepseek_api_key()
    if not api_key:
        raise ToolError(
            "web_tools_not_configured",
            "尚未配置 DeepSeek API Key，请在 设置 → 联网工具 中填写 DeepSeek API Key。",
        )
    if not is_valid_deepseek_api_key(api_key):
        raise ToolError(
            "web_tools_invalid_api_key",
            "DeepSeek API Key 格式无效（不能包含非 ASCII 字符、空白或控制字符），请在 设置 → 联网工具 中重新填写。",
        )
    return api_key


async def web_search(params: WebSearchArgs, ctx: ToolContext) -> dict[str, Any]:
    api_key = _require_api_key()
    body: dict[str, Any] = {
        "type": "text",
        "query": params.query,
        "count": params.count,
        "need_content": params.need_content,
    }
    if params.ori_question is not None:
        body["ori_question"] = params.ori_question
    payload = await _request_tool(WEB_SEARCH_ENDPOINT, body, api_key, kind="search")
    return _normalize_search_payload(payload, params)


async def fetch_url(params: FetchUrlArgs, ctx: ToolContext) -> dict[str, Any]:
    api_key = _require_api_key()
    payload = await _request_tool(
        FETCH_URL_ENDPOINT, {"url": params.url}, api_key, kind="fetch"
    )
    return _normalize_fetch_payload(payload, params)


WEB_SEARCH_SPEC = ToolSpec(
    name="web_search",
    description=(
        "使用 DeepSeek 官方联网搜索接口检索网页（需先在 设置 → 联网工具 中配置 DeepSeek API Key）。"
        "query 必填（1–10000 字符，不能全空白），原样传递 site:、-site:、lang:、after:、before:、引号等搜索语法；"
        "count 为返回结果数（1–50，默认 10）；need_content 默认 false（只返回摘要，设为 true 同时返回网页正文）；"
        "ori_question 可选，传入原始问题以提升相关性。"
        "返回 query、count 与 results（title/url/snippet/summary/content/site_name/date/authority/rerank_score），"
        f"单次结果序列化后最多 {MAX_OUTPUT_BYTES // 1024} KB，超限会在 UTF-8 字符边界截断并返回 truncated=true。"
    ),
    args_model=WebSearchArgs,
    handler=web_search,
)

FETCH_URL_SPEC = ToolSpec(
    name="fetch_url",
    description=(
        "使用 DeepSeek 官方网页抓取接口把指定网页转换为 Markdown 正文（需先配置 DeepSeek API Key）。"
        f"url 仅支持含主机名的 http/https 地址，长度不超过 {MAX_FETCH_URL_CHARS} 字符，不能携带用户名或密码；"
        "返回 url、title 与 Markdown 内容 content；"
        f"单次结果序列化后最多 {MAX_OUTPUT_BYTES // 1024} KB，超限会在 UTF-8 字符边界截断并返回 truncated=true。"
    ),
    args_model=FetchUrlArgs,
    handler=fetch_url,
)

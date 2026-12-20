"""上下文窗口上限解析、本地轻量 Token 估算与基于真实 usage 的占用校准。"""

from __future__ import annotations

import json
import re
from typing import Any


DEFAULT_CONTEXT_WINDOW = 128_000
IMAGE_ESTIMATED_TOKENS = 1200
_MIN_CONTEXT_WINDOW = 1024
_MESSAGE_OVERHEAD_TOKENS = 4

_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")
_O_SERIES_RE = re.compile(r"(?:^|[/\-_\s:])o[134](?:$|[/\-_\s:])")

_TOP_LEVEL_WINDOW_KEYS = (
    "context_window",
    "context_length",
    "max_context_length",
    "max_input_tokens",
    "input_token_limit",
)


def _coerce_window_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        parsed = int(value)
    elif isinstance(value, str):
        cleaned = value.strip().lower().replace(",", "")
        if not cleaned:
            return None
        multiplier = 1
        if cleaned.endswith("k"):
            multiplier = 1000
            cleaned = cleaned[:-1].strip()
        elif cleaned.endswith("m"):
            multiplier = 1_000_000
            cleaned = cleaned[:-1].strip()
        try:
            parsed = int(float(cleaned) * multiplier)
        except ValueError:
            return None
    else:
        return None
    return parsed if parsed >= _MIN_CONTEXT_WINDOW else None


def extract_context_window(item: dict[str, Any] | None) -> int | None:
    """从模型目录元数据字典中按优先级提取上下文窗口上限。"""
    if not isinstance(item, dict):
        return None

    for key in _TOP_LEVEL_WINDOW_KEYS:
        parsed = _coerce_window_int(item.get(key))
        if parsed is not None:
            return parsed

    for container_key, sub_keys in (
        ("limit", ("context", "input")),
        ("limits", ("context", "input", "context_window")),
        ("architecture", ("context_length", "context_window")),
    ):
        nested = item.get(container_key)
        if isinstance(nested, dict):
            for sub_key in sub_keys:
                parsed = _coerce_window_int(nested.get(sub_key))
                if parsed is not None:
                    return parsed
    return None


def resolve_context_window(
    model_id: str | None,
    owned_by: str = "",
    metadata_limit: int | None = None,
) -> tuple[int, str]:
    """解析模型上下文窗口上限及来源（metadata / inferred / default）。"""
    parsed_meta = _coerce_window_int(metadata_limit)
    if parsed_meta is not None:
        return parsed_meta, "metadata"

    haystack = f"{model_id or ''} {owned_by or ''}".strip().lower()
    if not haystack:
        return DEFAULT_CONTEXT_WINDOW, "default"

    if "gemini" in haystack:
        return 1_000_000, "inferred"
    if "gpt-4.1" in haystack or "gpt4.1" in haystack:
        return 1_000_000, "inferred"
    if "gpt-5" in haystack:
        return 400_000, "inferred"
    if "claude" in haystack:
        return 200_000, "inferred"
    if _O_SERIES_RE.search(haystack):
        return 200_000, "inferred"
    if ("kimi" in haystack or "moonshot" in haystack) and any(
        token in haystack for token in ("k2", "k3", "256")
    ):
        return 256_000, "inferred"
    if any(token in haystack for token in ("step-5", "step-3", "step-2", "step5", "step3", "step2")):
        return 256_000, "inferred"
    if any(
        family in haystack
        for family in (
            "deepseek",
            "gpt-4o",
            "qwen",
            "glm",
            "kimi",
            "moonshot",
            "step",
            "doubao",
            "minimax",
        )
    ):
        return 128_000, "inferred"

    return DEFAULT_CONTEXT_WINDOW, "default"


def estimate_text_tokens(text: str | None) -> int:
    """对中英文混排文本进行轻量近似 Token 估算。"""
    if not text:
        return 0
    cjk_count = len(_CJK_RE.findall(text))
    other_count = max(0, len(text) - cjk_count)
    return int(round(cjk_count * 0.85 + other_count * 0.28))


def estimate_message_tokens(message: dict[str, Any] | None) -> int:
    """估算单条 OpenAI 消息字典的上下文 Token 占用（含图片与工具调用参数）。"""
    if not isinstance(message, dict):
        return 0

    total = _MESSAGE_OVERHEAD_TOKENS
    content = message.get("content")
    if isinstance(content, str):
        total += estimate_text_tokens(content)
    elif isinstance(content, list):
        for part in content:
            if not isinstance(part, dict):
                continue
            part_type = str(part.get("type") or "").lower()
            if part_type == "text":
                total += estimate_text_tokens(str(part.get("text") or ""))
            elif part_type == "image_url":
                total += IMAGE_ESTIMATED_TOKENS

    reasoning = message.get("reasoning_content")
    if isinstance(reasoning, str) and reasoning:
        total += estimate_text_tokens(reasoning)

    tool_calls = message.get("tool_calls")
    if isinstance(tool_calls, list) and tool_calls:
        try:
            serialized = json.dumps(tool_calls, ensure_ascii=False)
        except (TypeError, ValueError):
            serialized = str(tool_calls)
        total += estimate_text_tokens(serialized)

    attachments = message.get("attachments")
    if isinstance(attachments, list) and attachments:
        total += len(attachments) * IMAGE_ESTIMATED_TOKENS

    return total


def _scale_breakdown(
    est_sys: int,
    est_hist: int,
    est_tool: int,
    target_total: int,
) -> dict[str, int]:
    """按估算比例缩放三段结构，确保三者之和严格等于 target_total。"""
    if target_total <= 0:
        return {"system": 0, "history": 0, "tools": 0}
    raw_sum = est_sys + est_hist + est_tool
    if raw_sum <= 0:
        return {"system": 0, "history": target_total, "tools": 0}

    sys_val = round(target_total * (est_sys / raw_sum))
    tool_val = round(target_total * (est_tool / raw_sum))
    hist_val = target_total - sys_val - tool_val
    if hist_val < 0:
        # 防止舍入导致负值，按需从较大分段收回差额
        overflow = -hist_val
        hist_val = 0
        if tool_val >= overflow:
            tool_val -= overflow
        else:
            overflow -= tool_val
            tool_val = 0
            sys_val = max(0, sys_val - overflow)
    return {
        "system": sys_val,
        "history": hist_val,
        "tools": tool_val,
    }


def _extract_measured_total(last_usage: dict[str, Any] | None) -> int | None:
    if not isinstance(last_usage, dict):
        return None
    raw_total = last_usage.get("total_tokens")
    if isinstance(raw_total, (int, float)) and raw_total > 0:
        return int(raw_total)
    prompt = last_usage.get("prompt_tokens")
    completion = last_usage.get("completion_tokens")
    prompt_int = int(prompt) if isinstance(prompt, (int, float)) and prompt > 0 else 0
    comp_int = int(completion) if isinstance(completion, (int, float)) and completion > 0 else 0
    combined = prompt_int + comp_int
    return combined if combined > 0 else None


def estimate_system_baseline_tokens(
    system_prompt: str | None = None,
    tool_definitions: list[dict[str, Any]] | None = None,
) -> int:
    """估算系统提示词与工具定义占用的基础 Token 基准。"""
    est_sys = estimate_text_tokens(system_prompt or "")
    if tool_definitions:
        try:
            tools_json = json.dumps(tool_definitions, ensure_ascii=False)
        except (TypeError, ValueError):
            tools_json = str(tool_definitions)
        est_sys += estimate_text_tokens(tools_json)
    return est_sys


def build_context_usage_snapshot(
    *,
    messages: list[dict[str, Any]] | None = None,
    system_prompt: str | None = None,
    tool_definitions: list[dict[str, Any]] | None = None,
    last_usage: dict[str, Any] | None = None,
    context_window: int = DEFAULT_CONTEXT_WINDOW,
    context_window_source: str = "default",
    model: str = "",
    model_display: str = "",
    streaming: bool = False,
    extra_delta_tokens: int = 0,
) -> dict[str, Any]:
    """构建前后端通用的实时上下文窗口使用快照。"""
    limit = _coerce_window_int(context_window) or DEFAULT_CONTEXT_WINDOW
    msgs = list(messages or [])
    delta = max(0, int(extra_delta_tokens or 0))

    cached_tokens = 0
    cache_hit_rate = 0.0
    has_cache_metrics = False
    if isinstance(last_usage, dict):
        raw_cached = last_usage.get("cached_tokens")
        if isinstance(raw_cached, (int, float)) and raw_cached >= 0:
            cached_tokens = int(raw_cached)
            has_cache_metrics = True
        raw_prompt = last_usage.get("prompt_tokens")
        if isinstance(raw_prompt, (int, float)) and raw_prompt > 0:
            has_cache_metrics = True
        raw_rate = last_usage.get("cache_hit_rate")
        if isinstance(raw_rate, (int, float)) and raw_rate >= 0:
            cache_hit_rate = float(raw_rate)
        elif isinstance(raw_prompt, (int, float)) and raw_prompt > 0 and cached_tokens > 0:
            cache_hit_rate = round(cached_tokens / float(raw_prompt), 4)

    est_sys = estimate_system_baseline_tokens(system_prompt, tool_definitions)
    if not msgs and delta <= 0:
        return {
            "used_tokens": 0,
            "context_window": limit,
            "context_window_source": context_window_source or "default",
            "remaining_tokens": limit,
            "usage_ratio": 0.0,
            "usage_percent": 0.0,
            "level": "safe",
            "used_source": "empty",
            "streaming": bool(streaming),
            "baseline_tokens": est_sys,
            "breakdown": {"system": 0, "history": 0, "tools": 0},
            "cached_tokens": 0,
            "cache_hit_rate": 0.0,
            "has_cache_metrics": False,
            "model": model,
            "model_display": model_display or model,
        }

    est_hist = delta
    est_tool = 0
    for msg in msgs:
        if not isinstance(msg, dict):
            continue
        tok = estimate_message_tokens(msg)
        if msg.get("role") == "tool":
            est_tool += tok
        else:
            est_hist += tok
    est_total = est_sys + est_hist + est_tool

    measured_total = _extract_measured_total(last_usage)
    used_source = "estimated"
    used_tokens = est_total

    if measured_total is not None:
        recorded_count = last_usage.get("message_count") if isinstance(last_usage, dict) else None
        if isinstance(recorded_count, int) and 0 < recorded_count <= len(msgs):
            tail_tokens = sum(estimate_message_tokens(m) for m in msgs[recorded_count:])
            used_tokens = measured_total + tail_tokens + delta
            used_source = "exact" if (tail_tokens == 0 and delta == 0) else "calibrated"
        elif recorded_count is None:
            used_tokens = measured_total + delta
            used_source = "exact" if delta == 0 else "calibrated"
        else:
            used_tokens = est_total
            used_source = "estimated"

    used_tokens = max(0, int(used_tokens))
    remaining_tokens = max(0, limit - used_tokens)
    usage_ratio = round(min(1.0, used_tokens / limit), 4) if limit > 0 else 0.0
    usage_percent = round(min(100.0, (used_tokens / limit) * 100.0), 1) if limit > 0 else 0.0
    level = "danger" if usage_percent >= 85.0 else "warn" if usage_percent >= 60.0 else "safe"
    breakdown = _scale_breakdown(est_sys, est_hist, est_tool, used_tokens)

    return {
        "used_tokens": used_tokens,
        "context_window": limit,
        "context_window_source": context_window_source or "default",
        "remaining_tokens": remaining_tokens,
        "usage_ratio": usage_ratio,
        "usage_percent": usage_percent,
        "level": level,
        "used_source": used_source,
        "streaming": bool(streaming),
        "baseline_tokens": est_sys,
        "breakdown": breakdown,
        "cached_tokens": cached_tokens,
        "cache_hit_rate": cache_hit_rate,
        "has_cache_metrics": has_cache_metrics,
        "model": model,
        "model_display": model_display or model,
    }

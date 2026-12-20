"""上下文自动压缩：可配置阈值计算、去系统提示词序列化与接力新起点构造。"""

from __future__ import annotations

import copy
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from app.config import load_user_config, update_user_config
from app.context_usage import build_context_usage_snapshot, estimate_text_tokens


COMPACTION_CONFIG_KEY = "context_compaction"
COMPACTION_DEFAULT_RATIO_PERCENT = 50
COMPACTION_DEFAULT_MAX_TOKENS = 512_000  # 512K 固定阈值示例（1M 窗口约一半）
COMPACTION_MIN_RATIO_PERCENT = 10
COMPACTION_MAX_RATIO_PERCENT = 95
COMPACTION_MIN_TOKENS = 4096
COMPACTION_MAX_TOKENS = 10_000_000

HANDOVER_USER_PREFIX = "[自动接力起点 · 已压缩更早上下文]"
HANDOVER_CONTINUE_PREFIX = "[自动上下文接力 · 当前任务继续执行]"
HANDOVER_ACK_TEXT = (
    "已清晰接手以上全部用户目标、原话约束与关键进度事实，我将以此作为全新起点继续执行。"
)

COMPACTION_SYSTEM_PROMPT = (
    "你是上下文全量交接器。当前会话上下文已达到阈值，需要等效于「自动重开一个新会话并由你代写开场接力提示词」。\n"
    "注意：输入给你的是脱去系统提示词和工具定义后的真实会话历史（重点标出了用户的历次原话以及全部工具输入输出）。"
    "新起点主 Agent 会自行重新挂载系统提示词和可用工具，因此你无需重复系统身份规则。\n"
    "请严格输出高密度、事实准确的中文交接提示词，按优先级必须包含以下结构：\n"
    "## 一、用户想要什么（核心目标与历次原话诉求）\n"
    "- 精准还原用户最终想要达成的目标，并尽量忠实保留用户亲口提出的关键原话、范围约束、偏好要求与明确拒绝过的做法。\n"
    "## 二、已完成动作与确定性结论\n"
    "- 按关键进展概括已经完成的工作、修改过的模块及已经验证通过的事实。\n"
    "## 三、关键工具输入输出、文件路径与规范要点\n"
    "- 精确保留后续仍要使用的文件绝对/相对路径、代码函数/类名、配置字段、命令参数、工具返回关键数据及已读取的 Skill 约束（绝不编造未出现路径或数字）。\n"
    "## 四、遇到的问题与避坑约束\n"
    "- 记录出现过的报错、已排除的无效方案与不能破坏的前置边界。\n"
    "## 五、当前断点与接手后下一步\n"
    "- 清晰说明目前进行到哪一步、还剩什么待办，以及新起点应立即执行的动作。"
)

_DATA_URI_RE = re.compile(r"data:image/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=]+")


DEFAULT_COMPACTION_CONFIG: dict[str, Any] = {
    "enabled": True,
    "mode": "ratio",
    "ratio_percent": COMPACTION_DEFAULT_RATIO_PERCENT,
    "max_tokens": COMPACTION_DEFAULT_MAX_TOKENS,
}


def normalize_compaction_config(raw: Any) -> dict[str, Any]:
    """规范化上下文压缩配置，确保开关、模式与阈值落在安全合法范围内。"""
    data = raw if isinstance(raw, Mapping) else {}
    enabled = bool(data.get("enabled", DEFAULT_COMPACTION_CONFIG["enabled"]))

    raw_mode = str(data.get("mode") or DEFAULT_COMPACTION_CONFIG["mode"]).strip().lower()
    mode = "tokens" if raw_mode == "tokens" else "ratio"

    raw_ratio = data.get("ratio_percent", DEFAULT_COMPACTION_CONFIG["ratio_percent"])
    try:
        ratio_int = int(round(float(raw_ratio)))
    except (TypeError, ValueError):
        ratio_int = COMPACTION_DEFAULT_RATIO_PERCENT
    ratio_percent = max(
        COMPACTION_MIN_RATIO_PERCENT,
        min(COMPACTION_MAX_RATIO_PERCENT, ratio_int),
    )

    raw_tokens = data.get("max_tokens", DEFAULT_COMPACTION_CONFIG["max_tokens"])
    try:
        tokens_int = int(raw_tokens)
    except (TypeError, ValueError):
        tokens_int = COMPACTION_DEFAULT_MAX_TOKENS
    max_tokens = max(COMPACTION_MIN_TOKENS, min(COMPACTION_MAX_TOKENS, tokens_int))

    return {
        "enabled": enabled,
        "mode": mode,
        "ratio_percent": ratio_percent,
        "max_tokens": max_tokens,
    }


def load_compaction_config(config_file: Path | None = None) -> dict[str, Any]:
    """从 ~/.myagent/config.json 读取上下文压缩配置。"""
    cfg = load_user_config(config_file=config_file)
    return normalize_compaction_config(cfg.get(COMPACTION_CONFIG_KEY))


def save_compaction_config(
    raw: Mapping[str, Any],
    config_file: Path | None = None,
) -> dict[str, Any]:
    """校验并原子写入上下文压缩配置到 ~/.myagent/config.json。"""
    normalized = normalize_compaction_config(raw)
    update_user_config({COMPACTION_CONFIG_KEY: normalized}, config_file=config_file)
    return normalized


def calculate_compaction_threshold(
    context_window: int,
    config: Mapping[str, Any] | None = None,
) -> int:
    """结合模型窗口与用户配置计算当前生效的压缩触发 Token 阈值。"""
    normalized = normalize_compaction_config(config)
    window = max(COMPACTION_MIN_TOKENS, int(context_window or 0))
    if normalized["mode"] == "tokens":
        return max(COMPACTION_MIN_TOKENS, int(normalized["max_tokens"]))
    ratio = float(normalized["ratio_percent"]) / 100.0
    return max(COMPACTION_MIN_TOKENS, int(round(window * ratio)))


def minimum_valid_fixed_tokens(baseline_tokens: int) -> int:
    """固定压缩阈值至少需高于系统提示词与工具定义基础占用，防止空载反复触发。"""
    return max(8192, int(baseline_tokens or 0) + 4096)


def should_compact_context(
    used_tokens: int,
    context_window: int,
    config: Mapping[str, Any] | None = None,
) -> tuple[bool, int]:
    """判定当前上下文占用是否已触发自动压缩，并返回 (是否触发, 生效阈值)。"""
    normalized = normalize_compaction_config(config)
    threshold = calculate_compaction_threshold(context_window, normalized)
    if not normalized["enabled"]:
        return False, threshold
    return int(used_tokens) >= threshold, threshold


def _strip_inline_data_uri(text: str) -> str:
    return _DATA_URI_RE.sub("[历史 Base64 图片已省略]", text)


def _extract_text_and_image_notes(msg: Mapping[str, Any]) -> tuple[str, list[str]]:
    raw_content = msg.get("content")
    text_parts: list[str] = []
    image_notes: list[str] = []

    if isinstance(raw_content, str):
        cleaned = _strip_inline_data_uri(raw_content).strip()
        if cleaned:
            text_parts.append(cleaned)
    elif isinstance(raw_content, list):
        for part in raw_content:
            if not isinstance(part, Mapping):
                continue
            ptype = str(part.get("type") or "")
            if ptype == "text":
                txt = _strip_inline_data_uri(str(part.get("text") or "")).strip()
                if txt:
                    text_parts.append(txt)
            elif ptype == "image_url":
                image_notes.append("[附带图片]")

    attachments = msg.get("attachments")
    if isinstance(attachments, list):
        for att in attachments:
            if not isinstance(att, Mapping):
                continue
            label = str(att.get("path") or att.get("filename") or "图片").strip()
            note = f"[附带图片：{label}]"
            if note not in image_notes:
                image_notes.append(note)

    return "\n".join(text_parts).strip(), image_notes


def serialize_history_for_compaction(
    messages: list[dict[str, Any]],
    *,
    extra_instructions: str | None = None,
) -> str:
    """将对话轨迹序列化为纯净文本供独立压缩模型总结（不含 system_prompt/tools/Base64）。"""
    blocks: list[str] = []
    turn_index = 0

    for raw in messages:
        if not isinstance(raw, Mapping):
            continue
        role = str(raw.get("role") or "").strip().lower()
        if role == "system":
            continue

        if role == "user":
            text, img_notes = _extract_text_and_image_notes(raw)
            is_internal_tool_img = text.startswith(
                ("以下为通过工具读取的图像结果", "（附带此前刚通过工具获取的图片", "（请结合上述工具结果")
            )
            is_bg_notify = text.startswith(("【后台子 Agent", "后台子 Agent"))
            img_suffix = (" " + " ".join(img_notes)) if img_notes else ""
            if is_internal_tool_img or is_bg_notify:
                blocks.append(f"[内部上下文 / 工具附带信息]\n{text}{img_suffix}".strip())
            else:
                turn_index += 1
                blocks.append(
                    f"=== 第 {turn_index} 次用户原话输入 ===\n"
                    f"[用户原话]：{text or '（仅发送图片）'}{img_suffix}"
                )
            continue

        if role == "assistant":
            text, _img_notes = _extract_text_and_image_notes(raw)
            lines: list[str] = []
            if text:
                lines.append(f"[助手输出]：{text}")
            tool_calls = raw.get("tool_calls")
            if isinstance(tool_calls, list) and tool_calls:
                for call in tool_calls:
                    if not isinstance(call, Mapping):
                        continue
                    call_id = str(call.get("id") or "")
                    fn = call.get("function")
                    if isinstance(fn, Mapping):
                        name = str(fn.get("name") or "")
                        args = _strip_inline_data_uri(str(fn.get("arguments") or "{}"))
                    else:
                        name = str(call.get("name") or "")
                        args = _strip_inline_data_uri(str(call.get("arguments") or "{}"))
                    lines.append(f"[工具调用请求 {name} (id={call_id})] 输入参数：{args}")
            if lines:
                blocks.append("\n".join(lines))
            continue

        if role == "tool":
            call_id = str(raw.get("tool_call_id") or "")
            raw_text = _strip_inline_data_uri(str(raw.get("content") or "")).strip()
            blocks.append(f"[工具执行结果 (id={call_id})] 输出：{raw_text}")

    joined = "\n\n".join(block for block in blocks if block.strip())
    note = (extra_instructions or "").strip()
    if note:
        joined = f"{joined}\n\n=== 本次压缩额外要求 ===\n{note}" if joined else note
    return joined.strip()


def build_handover_messages(
    summary_text: str,
    *,
    continue_mode: bool = False,
) -> list[dict[str, Any]]:
    """根据接力摘要构造重置后的全新起点消息列表。"""
    cleaned = (summary_text or "").strip()
    if continue_mode:
        return [
            {
                "role": "user",
                "content": (
                    f"{HANDOVER_CONTINUE_PREFIX}\n"
                    "前序对话与工具执行已由系统全量压缩整理为以下接力背景，请严格继承其中的用户目标与关键事实，"
                    "立即继续推进完成当前任务（无需重头向用户复述请求）：\n\n"
                    f"{cleaned}"
                ),
            }
        ]
    return [
        {
            "role": "user",
            "content": (
                f"{HANDOVER_USER_PREFIX}\n"
                "以下为上一阶段对话的全部精炼接力提示词，请直接作为当前唯一背景继续工作：\n\n"
                f"{cleaned}"
            ),
        },
        {
            "role": "assistant",
            "content": HANDOVER_ACK_TEXT,
        },
    ]


def is_handover_prefix_only(messages: list[dict[str, Any]]) -> bool:
    """判断当前消息列表是否仅为刚压缩完、尚未开展新一轮的接力起点。"""
    if not messages:
        return True
    first = messages[0] if isinstance(messages[0], Mapping) else {}
    first_content = str(first.get("content") or "")
    if len(messages) == 1:
        return first.get("role") == "user" and (
            first_content.startswith(HANDOVER_USER_PREFIX)
            or first_content.startswith(HANDOVER_CONTINUE_PREFIX)
        )
    if len(messages) == 2:
        second = messages[1] if isinstance(messages[1], Mapping) else {}
        return (
            first.get("role") == "user"
            and first_content.startswith(HANDOVER_USER_PREFIX)
            and second.get("role") == "assistant"
            and str(second.get("content") or "") == HANDOVER_ACK_TEXT
        )
    return False


def compute_compaction_metrics(
    *,
    before_messages: list[dict[str, Any]],
    after_messages: list[dict[str, Any]],
    system_prompt: str,
    tool_definitions: list[dict[str, Any]],
    before_last_usage: dict[str, Any] | None,
    context_window: int,
    context_window_source: str,
    model: str,
    model_display: str,
    summary_text: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """计算压缩前后的上下文占用快照与展示指标。"""
    before_snap = build_context_usage_snapshot(
        messages=before_messages,
        system_prompt=system_prompt,
        tool_definitions=tool_definitions,
        last_usage=before_last_usage,
        context_window=context_window,
        context_window_source=context_window_source,
        model=model,
        model_display=model_display,
        streaming=False,
    )
    after_snap = build_context_usage_snapshot(
        messages=after_messages,
        system_prompt=system_prompt,
        tool_definitions=tool_definitions,
        last_usage=None,
        context_window=context_window,
        context_window_source=context_window_source,
        model=model,
        model_display=model_display,
        streaming=False,
    )
    before_tok = int(before_snap.get("used_tokens") or 0)
    after_tok = int(after_snap.get("used_tokens") or 0)
    freed_pct = (
        round(max(0.0, ((before_tok - after_tok) / float(before_tok)) * 100.0), 1)
        if before_tok > 0
        else 0.0
    )
    meta = {
        "before_tokens": before_tok,
        "after_tokens": after_tok,
        "freed_percent": freed_pct,
        "compressed_message_count": len(before_messages),
        "summary_tokens": estimate_text_tokens(summary_text),
    }
    return meta, after_snap

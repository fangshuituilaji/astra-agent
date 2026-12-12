"""DeepSeek 流式调用、思考解析与摘要调用。"""

from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from openai import (
    APIConnectionError,
    APIError,
    APITimeoutError,
    AsyncOpenAI,
    AuthenticationError,
    RateLimitError,
)

from app.config import Settings
from app.schemas import ToolCallRequest


logger = logging.getLogger("myagent.model")

MODEL_TIMEOUT_SECONDS = 120.0
SUMMARY_TIMEOUT_SECONDS = 60.0
TITLE_TIMEOUT_SECONDS = 15.0
TITLE_MAX_CHARS = 20

SUMMARY_SYSTEM_PROMPT = (
    "你是思考摘要器。把用户提供的 Agent 思考片段压缩成一句不超过 "
    "{max_chars} 个汉字的中文摘要，保留关键判断、关键发现和下一步动作，"
    "不添加原文没有的信息，不要任何前缀、引号或解释。"
)

TITLE_SYSTEM_PROMPT = (
    "你是会话标题生成器。根据用户的第一条输入生成一个简短准确的中文会话标题，"
    "长度控制在 4 到 16 个汉字（不超过 20 字），直接输出标题本身，"
    "不要引号、书名号、句号、序号、前缀或任何解释。"
)

_TITLE_PREFIX_RE = re.compile(r"^(?:会话标题|标题|主题)\s*[:：]\s*")
_TITLE_WRAP_CHARS = "\"'`“”‘’「」『』《》【】"


def clean_session_title(raw: str, max_chars: int = TITLE_MAX_CHARS) -> str:
    """清洗模型返回的会话标题，移除前缀、包裹引号和末尾句号。"""
    first_line = ""
    for line in (raw or "").splitlines():
        stripped = line.strip()
        if stripped:
            first_line = stripped
            break
    cleaned = _TITLE_PREFIX_RE.sub("", first_line).strip()
    cleaned = cleaned.rstrip("。！？.!?").strip()
    cleaned = cleaned.strip(_TITLE_WRAP_CHARS).strip()
    cleaned = cleaned.rstrip("。！？.!?").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        raise ModelError("标题模型返回了空内容。")
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars].rstrip()
    return cleaned

ReasoningCallback = Callable[[str], Awaitable[None]]


@dataclass
class ModelReply:
    content: str | None = None
    reasoning_content: str | None = None
    tool_calls: list[ToolCallRequest] = field(default_factory=list)


class ModelError(Exception):
    """可读的模型调用错误，不包含密钥或原始响应体。"""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ModelClient(Protocol):
    async def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        on_reasoning_delta: ReasoningCallback | None = None,
    ) -> ModelReply: ...

    async def summarize(self, text: str, max_chars: int) -> str: ...


class DeepSeekClient:
    """通过 OpenAI 兼容接口流式调用 DeepSeek。"""

    def __init__(self, settings: Settings) -> None:
        if not settings.model_ready:
            raise ModelError(settings.config_error or "模型配置不完整。")
        assert settings.api_key is not None
        assert settings.base_url is not None
        assert settings.model is not None
        self._model = settings.model
        self._reasoning_effort = settings.reasoning_effort
        self._client = AsyncOpenAI(
            api_key=settings.api_key,
            base_url=settings.base_url,
            timeout=MODEL_TIMEOUT_SECONDS,
            max_retries=1,
        )

    async def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        on_reasoning_delta: ReasoningCallback | None = None,
    ) -> ModelReply:
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "stream": True,
            "reasoning_effort": self._reasoning_effort,
            "extra_body": {"thinking": {"type": "enabled"}},
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        try:
            stream = await self._client.chat.completions.create(**kwargs)
        except Exception as exc:  # noqa: BLE001 - 模型边界必须兜底
            raise self._translate_error(exc) from exc

        reasoning_parts: list[str] = []
        content_parts: list[str] = []
        tool_calls: dict[int, dict[str, str]] = {}
        try:
            async for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                reasoning_delta = getattr(delta, "reasoning_content", None)
                if reasoning_delta:
                    reasoning_parts.append(reasoning_delta)
                    if on_reasoning_delta is not None:
                        await on_reasoning_delta(reasoning_delta)
                if delta.content:
                    content_parts.append(delta.content)
                for tool_delta in delta.tool_calls or []:
                    index = tool_delta.index or 0
                    item = tool_calls.setdefault(
                        index, {"id": "", "name": "", "arguments": ""}
                    )
                    if tool_delta.id:
                        item["id"] = tool_delta.id
                    function = tool_delta.function
                    if function is not None:
                        if function.name:
                            item["name"] = function.name
                        if function.arguments:
                            item["arguments"] += function.arguments
        except Exception as exc:  # noqa: BLE001 - 流式迭代同样需要兜底
            raise self._translate_error(exc) from exc
        finally:
            try:
                await stream.close()
            except Exception:  # noqa: BLE001 - 关闭失败不覆盖原始结果
                logger.debug("关闭模型流失败", exc_info=True)

        calls = [
            ToolCallRequest(
                id=item["id"] or f"call_{index}",
                name=item["name"],
                arguments=item["arguments"] or "{}",
            )
            for index, item in sorted(tool_calls.items())
            if item["name"]
        ]
        # 思考模式下即使本轮没有推理内容，也需要回传空字符串字段，
        # 否则后续携带 tools 的请求会被 DeepSeek 拒绝。
        reasoning = "".join(reasoning_parts)
        content = "".join(content_parts) or None
        return ModelReply(
            content=content,
            reasoning_content=reasoning,
            tool_calls=calls,
        )

    async def summarize(self, text: str, max_chars: int) -> str:
        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {
                        "role": "system",
                        "content": SUMMARY_SYSTEM_PROMPT.format(max_chars=max_chars),
                    },
                    {"role": "user", "content": text},
                ],
                temperature=0.2,
                max_tokens=max(60, max_chars * 3),
                extra_body={"thinking": {"type": "disabled"}},
            )
        except Exception as exc:  # noqa: BLE001 - 摘要失败由调用方降级
            raise self._translate_error(exc) from exc

        if not response.choices:
            raise ModelError("摘要模型没有返回结果。")
        content = (response.choices[0].message.content or "").strip()
        if not content:
            raise ModelError("摘要模型返回了空内容。")
        return content

    async def generate_title(
        self,
        first_prompt: str,
        max_chars: int = TITLE_MAX_CHARS,
    ) -> str:
        """使用关闭思考模式的模型（默认 deepseek-flash）根据首条输入生成简短标题。"""
        snippet = (first_prompt or "").strip()[:1000]
        if not snippet:
            raise ModelError("无法为空输入生成标题。")
        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": TITLE_SYSTEM_PROMPT},
                    {"role": "user", "content": snippet},
                ],
                temperature=0.2,
                max_tokens=48,
                timeout=TITLE_TIMEOUT_SECONDS,
                extra_body={"thinking": {"type": "disabled"}},
            )
        except Exception as exc:  # noqa: BLE001 - 标题生成失败由调用方降级
            raise self._translate_error(exc) from exc

        if not response.choices:
            raise ModelError("标题模型没有返回结果。")
        raw = response.choices[0].message.content or ""
        return clean_session_title(raw, max_chars=max_chars)

    def _translate_error(self, exc: Exception) -> ModelError:
        if isinstance(exc, ModelError):
            return exc
        if isinstance(exc, AuthenticationError):
            logger.warning("模型认证失败 status=%s", getattr(exc, "status_code", None))
            return ModelError("模型认证失败，请检查 DEEPSEEK_API_KEY 是否正确。")
        if isinstance(exc, RateLimitError):
            logger.warning("模型请求被限流 status=%s", getattr(exc, "status_code", None))
            return ModelError("模型请求被限流，请稍后重试。")
        if isinstance(exc, APITimeoutError):
            logger.warning("模型请求超时")
            return ModelError("模型请求超时，请稍后重试。")
        if isinstance(exc, APIConnectionError):
            logger.warning("模型连接失败 type=%s", type(exc).__name__)
            return ModelError("无法连接模型服务，请检查 DEEPSEEK_BASE_URL 与网络。")
        if isinstance(exc, APIError):
            status = getattr(exc, "status_code", None)
            logger.warning("模型接口错误 status=%s", status)
            return ModelError(
                f"模型请求失败（HTTP {status}）。" if status else "模型请求失败。"
            )
        logger.warning("模型调用异常 type=%s", type(exc).__name__)
        return ModelError(f"模型调用异常：{type(exc).__name__}")

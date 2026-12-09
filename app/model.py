"""DeepSeek 调用与响应解析。"""

from __future__ import annotations

import logging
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


@dataclass
class ModelReply:
    content: str | None = None
    tool_calls: list[ToolCallRequest] = field(default_factory=list)


class ModelError(Exception):
    """可读的模型调用错误，不包含密钥或原始响应体。"""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ModelClient(Protocol):
    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> ModelReply: ...


class DeepSeekClient:
    """通过 OpenAI 兼容接口调用 DeepSeek。"""

    def __init__(self, settings: Settings) -> None:
        if not settings.model_ready:
            raise ModelError(settings.config_error or "模型配置不完整。")
        assert settings.api_key is not None
        assert settings.base_url is not None
        assert settings.model is not None
        self._model = settings.model
        self._client = AsyncOpenAI(
            api_key=settings.api_key,
            base_url=settings.base_url,
            timeout=MODEL_TIMEOUT_SECONDS,
            max_retries=1,
        )

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> ModelReply:
        kwargs: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        try:
            response = await self._client.chat.completions.create(**kwargs)
        except AuthenticationError as exc:
            logger.warning("模型认证失败 status=%s", getattr(exc, "status_code", None))
            raise ModelError("模型认证失败，请检查 DEEPSEEK_API_KEY 是否正确。") from exc
        except RateLimitError as exc:
            logger.warning("模型请求被限流 status=%s", getattr(exc, "status_code", None))
            raise ModelError("模型请求被限流，请稍后重试。") from exc
        except APITimeoutError as exc:
            logger.warning("模型请求超时")
            raise ModelError("模型请求超时，请稍后重试。") from exc
        except APIConnectionError as exc:
            logger.warning("模型连接失败 type=%s", type(exc).__name__)
            raise ModelError("无法连接模型服务，请检查 DEEPSEEK_BASE_URL 与网络。") from exc
        except APIError as exc:
            status = getattr(exc, "status_code", None)
            logger.warning("模型接口错误 status=%s", status)
            raise ModelError(
                f"模型请求失败（HTTP {status}）。" if status else "模型请求失败。"
            ) from exc
        except Exception as exc:  # noqa: BLE001 - 模型边界必须兜底
            logger.warning("模型调用异常 type=%s", type(exc).__name__)
            raise ModelError(f"模型调用异常：{type(exc).__name__}") from exc

        if not response.choices:
            raise ModelError("模型没有返回任何结果。")

        message = response.choices[0].message
        tool_calls: list[ToolCallRequest] = []
        for index, call in enumerate(message.tool_calls or []):
            function = call.function
            tool_calls.append(
                ToolCallRequest(
                    id=call.id or f"call_{index}",
                    name=function.name,
                    arguments=function.arguments or "{}",
                )
            )
        return ModelReply(content=message.content, tool_calls=tool_calls)

from __future__ import annotations

import inspect
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

from app.compaction import COMPACTION_SYSTEM_PROMPT
from app.config import Settings
from app.schemas import ToolCallRequest

if TYPE_CHECKING:
    from openai import AsyncOpenAI


logger = logging.getLogger("myagent.model")


def _openai() -> Any:
    import openai

    return openai


def supports_stream_param(stream_fn: Any, param_name: str) -> bool:
    try:
        params = inspect.signature(stream_fn).parameters
    except (TypeError, ValueError):
        return False
    if param_name in params:
        return True
    return any(
        param.kind == inspect.Parameter.VAR_KEYWORD for param in params.values()
    )


MODEL_TIMEOUT_SECONDS = 120.0
TITLE_TIMEOUT_SECONDS = 15.0
COMPACTION_TIMEOUT_SECONDS = 120.0
COMPACTION_MAX_OUTPUT_TOKENS = 4096
TITLE_MAX_CHARS = 20

TITLE_SYSTEM_PROMPT = (
    "你是会话标题生成器。根据用户的第一条输入生成一个简短准确的中文会话标题，"
    "长度控制在 4 到 16 个汉字（不超过 20 字），直接输出标题本身，"
    "不要引号、书名号、句号、序号、前缀或任何解释。"
)

_TITLE_PREFIX_RE = re.compile(r"^(?:会话标题|标题|主题)\s*[:：]\s*")
_TITLE_WRAP_CHARS = "\"'`“”‘’「」『』《》【】"
_EFFORT_PRIORITY_MAIN = ("high", "medium", "max", "xhigh", "low")
_EFFORT_PRIORITY_LOW = ("low", "medium", "high", "xhigh", "max")


def clean_session_title(raw: str, max_chars: int = TITLE_MAX_CHARS) -> str:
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
ContentCallback = Callable[[str], Awaitable[None]]


@dataclass(frozen=True)
class EndpointConfig:
    base_url: str
    api_key: str
    model: str
    source: str = "direct"
    owned_by: str = ""
    reasoning: bool = True
    reasoning_levels: tuple[str, ...] = ()


@dataclass
class ModelReply:
    content: str | None = None
    reasoning_content: str | None = None
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    usage: dict[str, Any] | None = None


def build_session_cache_headers(cache_key: str | None) -> dict[str, str]:
    cleaned = (cache_key or "").strip()
    if not cleaned:
        return {}
    return {
        "session_id": cleaned,
        "x-session-id": cleaned,
        "x-session-affinity": cleaned,
        "x-conversation-id": cleaned,
        "x-prompt-cache-key": cleaned,
    }


def _extract_usage_metrics(usage_obj: Any) -> dict[str, Any] | None:
    if usage_obj is None:
        return None

    def _get(obj: Any, key: str) -> Any:
        if obj is None:
            return None
        if isinstance(obj, dict):
            return obj.get(key)
        return getattr(obj, key, None)

    prompt_tokens = _get(usage_obj, "prompt_tokens")
    completion_tokens = _get(usage_obj, "completion_tokens")
    total_tokens = _get(usage_obj, "total_tokens")
    details = _get(usage_obj, "prompt_tokens_details")
    cached_tokens = _get(details, "cached_tokens")
    if cached_tokens is None:
        cached_tokens = _get(usage_obj, "cached_tokens")
    if cached_tokens is None:
        cached_tokens = _get(usage_obj, "prompt_cache_hit_tokens")
    if prompt_tokens is None and completion_tokens is None and cached_tokens is None:
        return None

    prompt_int = int(prompt_tokens or 0)
    cached_int = int(cached_tokens or 0)
    completion_int = int(completion_tokens or 0)
    total_int = int(total_tokens or (prompt_int + completion_int))
    hit_rate = round(cached_int / prompt_int, 4) if prompt_int > 0 else 0.0
    return {
        "prompt_tokens": prompt_int,
        "completion_tokens": completion_int,
        "total_tokens": total_int,
        "cached_tokens": cached_int,
        "cache_hit_rate": hit_rate,
    }


def _strip_images_from_messages(
    messages: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], bool]:
    changed = False
    cleaned: list[dict[str, Any]] = []
    for message in messages:
        content = message.get("content")
        if isinstance(content, list) and any(
            isinstance(part, dict) and part.get("type") == "image_url"
            for part in content
        ):
            parts: list[Any] = []
            for part in content:
                if isinstance(part, dict) and part.get("type") == "image_url":
                    parts.append(
                        {"type": "text", "text": "（图片内容无法被当前模型解析，已省略）"}
                    )
                    changed = True
                else:
                    parts.append(part)
            cleaned.append({**message, "content": parts})
        else:
            cleaned.append(message)
    return cleaned, changed


class ModelError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class ModelClient(Protocol):
    async def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        on_reasoning_delta: ReasoningCallback | None = None,
        on_content_delta: ContentCallback | None = None,
        *,
        cache_key: str | None = None,
    ) -> ModelReply: ...

    async def compact_history(
        self,
        text: str,
        *,
        extra_instructions: str | None = None,
    ) -> str: ...


def _is_deepseek_model(endpoint: EndpointConfig) -> bool:
    return (
        endpoint.owned_by.lower() == "deepseek"
        or "deepseek" in endpoint.model.lower()
    )


def _pick_main_effort(endpoint: EndpointConfig, preferred: str | None) -> str | None:
    if not endpoint.reasoning:
        return None
    normalized = (preferred or "").strip().lower()
    if not endpoint.reasoning_levels:
        return normalized or None
    if normalized and normalized in endpoint.reasoning_levels:
        return normalized
    non_none = [level for level in endpoint.reasoning_levels if level != "none"]
    if not non_none:
        return endpoint.reasoning_levels[0]
    for candidate in _EFFORT_PRIORITY_MAIN:
        if candidate in non_none:
            return candidate
    return non_none[-1]


def _pick_low_effort(endpoint: EndpointConfig) -> str | None:
    if not endpoint.reasoning:
        return None
    if not endpoint.reasoning_levels:
        return None
    for candidate in _EFFORT_PRIORITY_LOW:
        if candidate in endpoint.reasoning_levels:
            return candidate
    return endpoint.reasoning_levels[0]


def _build_auxiliary_kwargs(
    endpoint: EndpointConfig,
    messages: list[dict[str, Any]],
    compact_max_tokens: int,
    timeout: float | None = None,
) -> dict[str, Any]:
    kwargs: dict[str, Any] = {
        "model": endpoint.model,
        "messages": messages,
        "temperature": 0.2,
    }
    if timeout is not None:
        kwargs["timeout"] = timeout

    if endpoint.source == "direct":
        kwargs["max_tokens"] = compact_max_tokens
        kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
        return kwargs

    levels = endpoint.reasoning_levels
    if "none" in levels:
        kwargs["max_tokens"] = compact_max_tokens
        kwargs["reasoning_effort"] = "none"
        if _is_deepseek_model(endpoint):
            kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
    elif not endpoint.reasoning:
        kwargs["max_tokens"] = compact_max_tokens
    else:
        kwargs["max_tokens"] = max(1024, compact_max_tokens)
        low_effort = _pick_low_effort(endpoint)
        if low_effort:
            kwargs["reasoning_effort"] = low_effort
    return kwargs


class OpenAICompatClient:
    def __init__(
        self,
        main_endpoint: EndpointConfig,
        compaction_endpoint: EndpointConfig | None = None,
        title_endpoint: EndpointConfig | None = None,
        reasoning_effort: str | None = "high",
        *,
        summary_endpoint: EndpointConfig | None = None,
    ) -> None:
        self._main_endpoint = main_endpoint
        self._compaction_endpoint = (
            compaction_endpoint or summary_endpoint or main_endpoint
        )
        self._title_endpoint = title_endpoint or main_endpoint
        self._model = main_endpoint.model
        self._compaction_model = self._compaction_endpoint.model
        self._title_model = self._title_endpoint.model
        self._reasoning_effort = reasoning_effort
        openai = _openai()
        self._client = openai.AsyncOpenAI(
            api_key=main_endpoint.api_key,
            base_url=main_endpoint.base_url,
            timeout=MODEL_TIMEOUT_SECONDS,
            max_retries=1,
        )
        self._auxiliary_clients: dict[tuple[str, str, str], AsyncOpenAI] = {}
        for endpoint, timeout in (
            (self._compaction_endpoint, COMPACTION_TIMEOUT_SECONDS),
            (self._title_endpoint, TITLE_TIMEOUT_SECONDS),
        ):
            if endpoint is main_endpoint:
                continue
            key = (endpoint.base_url, endpoint.api_key, str(timeout))
            if key not in self._auxiliary_clients:
                self._auxiliary_clients[key] = openai.AsyncOpenAI(
                    api_key=endpoint.api_key,
                    base_url=endpoint.base_url,
                    timeout=timeout,
                    max_retries=1,
                )

    def _auxiliary_client(self, endpoint: EndpointConfig, timeout: float) -> AsyncOpenAI:
        if endpoint == self._main_endpoint:
            return self._client
        return self._auxiliary_clients[(endpoint.base_url, endpoint.api_key, str(timeout))]

    async def aclose(self) -> None:
        clients = [self._client, *self._auxiliary_clients.values()]
        for client in clients:
            try:
                await client.close()
            except Exception:
                logger.debug("关闭 OpenAI 客户端连接池失败", exc_info=True)

    async def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        on_reasoning_delta: ReasoningCallback | None = None,
        on_content_delta: ContentCallback | None = None,
        *,
        cache_key: str | None = None,
    ) -> ModelReply:
        endpoint = self._main_endpoint
        cleaned_cache_key = (cache_key or "").strip() or None
        kwargs: dict[str, Any] = {
            "model": endpoint.model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if cleaned_cache_key:
            kwargs["prompt_cache_key"] = cleaned_cache_key
            kwargs["user"] = cleaned_cache_key
            kwargs["extra_headers"] = build_session_cache_headers(cleaned_cache_key)
        if endpoint.source == "direct":
            effort = (self._reasoning_effort or "high").strip().lower()
            kwargs["reasoning_effort"] = effort
            kwargs["extra_body"] = {
                "thinking": {"type": "disabled" if effort == "none" else "enabled"}
            }
        else:
            effort = _pick_main_effort(endpoint, self._reasoning_effort)
            if effort:
                kwargs["reasoning_effort"] = effort
            if endpoint.reasoning and _is_deepseek_model(endpoint):
                kwargs["extra_body"] = {
                    "thinking": {"type": "disabled" if effort == "none" else "enabled"}
                }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        try:
            stream = await self._open_stream_with_fallback(kwargs)
        except Exception as exc:
            raise self._translate_error(exc, endpoint.source) from exc

        reasoning_parts: list[str] = []
        content_parts: list[str] = []
        tool_calls: dict[int, dict[str, str]] = {}
        usage_metrics: dict[str, Any] | None = None
        try:
            async for chunk in stream:
                chunk_usage = _extract_usage_metrics(getattr(chunk, "usage", None))
                if chunk_usage is not None:
                    usage_metrics = chunk_usage
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                reasoning_delta = getattr(delta, "reasoning_content", None) or getattr(
                    delta, "reasoning", None
                )
                if reasoning_delta:
                    reasoning_parts.append(reasoning_delta)
                    if on_reasoning_delta is not None:
                        await on_reasoning_delta(reasoning_delta)
                if delta.content:
                    content_parts.append(delta.content)
                    if on_content_delta is not None:
                        await on_content_delta(delta.content)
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
        except Exception as exc:
            raise self._translate_error(exc, endpoint.source) from exc
        finally:
            try:
                await stream.close()
            except Exception:
                logger.debug("关闭模型流失败", exc_info=True)

        if usage_metrics is not None:
            logger.info(
                "模型响应完成 model=%s cache_key=%s prompt=%s cached=%s hit=%.1f%% completion=%s",
                endpoint.model,
                cleaned_cache_key or "-",
                usage_metrics["prompt_tokens"],
                usage_metrics["cached_tokens"],
                usage_metrics["cache_hit_rate"] * 100.0,
                usage_metrics["completion_tokens"],
            )

        calls = [
            ToolCallRequest(
                id=item["id"] or f"call_{index}",
                name=item["name"],
                arguments=item["arguments"] or "{}",
            )
            for index, item in sorted(tool_calls.items())
            if item["name"]
        ]
        reasoning = "".join(reasoning_parts)
        content = "".join(content_parts) or None
        return ModelReply(
            content=content,
            reasoning_content=reasoning,
            tool_calls=calls,
            usage=usage_metrics,
        )

    async def _open_stream_with_fallback(self, kwargs: dict[str, Any]) -> Any:
        attempt = dict(kwargs)
        model_name = attempt.get("model")
        bad_request = _openai().BadRequestError

        def _without(field: str) -> dict[str, Any]:
            logger.warning("上游拒收可选参数 %s，已剥离重试 model=%s", field, model_name)
            return {k: v for k, v in attempt.items() if k != field}

        while True:
            try:
                return await self._client.chat.completions.create(**attempt)
            except bad_request as exc:
                err_text = str(exc).lower()
                if (
                    "user" in attempt
                    and "user" in err_text
                    and "prompt_cache_key" not in err_text
                    and "stream_options" not in err_text
                ):
                    attempt = _without("user")
                    continue
                if "prompt_cache_key" in attempt:
                    attempt = _without("prompt_cache_key")
                    continue
                if "stream_options" in attempt:
                    attempt = _without("stream_options")
                    continue
                if "user" in attempt:
                    attempt = _without("user")
                    continue
                messages = attempt.get("messages")
                if isinstance(messages, list):
                    stripped_messages, changed = _strip_images_from_messages(messages)
                    if changed:
                        logger.warning(
                            "上游拒收图片输入，已省略图片内容重试 model=%s", model_name
                        )
                        attempt = {**attempt, "messages": stripped_messages}
                        continue
                raise

    async def _create_auxiliary_completion(
        self,
        endpoint: EndpointConfig,
        client: AsyncOpenAI,
        messages: list[dict[str, Any]],
        compact_max_tokens: int,
        timeout: float | None = None,
    ) -> Any:
        kwargs = _build_auxiliary_kwargs(
            endpoint,
            messages,
            compact_max_tokens=compact_max_tokens,
            timeout=timeout,
        )
        try:
            return await client.chat.completions.create(**kwargs)
        except _openai().BadRequestError:
            if endpoint.source != "magpie" or (
                "reasoning_effort" not in kwargs and "extra_body" not in kwargs
            ):
                raise
            fallback_kwargs: dict[str, Any] = {
                "model": endpoint.model,
                "messages": messages,
                "temperature": 0.2,
                "max_tokens": max(512, compact_max_tokens),
            }
            if timeout is not None:
                fallback_kwargs["timeout"] = timeout
            return await client.chat.completions.create(**fallback_kwargs)

    async def generate_title(
        self,
        first_prompt: str,
        max_chars: int = TITLE_MAX_CHARS,
    ) -> str:
        snippet = (first_prompt or "").strip()[:1000]
        if not snippet:
            raise ModelError("无法为空输入生成标题。")
        messages = [
            {"role": "system", "content": TITLE_SYSTEM_PROMPT},
            {"role": "user", "content": snippet},
        ]
        try:
            response = await self._create_auxiliary_completion(
                self._title_endpoint,
                self._auxiliary_client(self._title_endpoint, TITLE_TIMEOUT_SECONDS),
                messages,
                compact_max_tokens=48,
                timeout=TITLE_TIMEOUT_SECONDS,
            )
        except Exception as exc:
            raise self._translate_error(exc, self._title_endpoint.source) from exc

        if not response.choices:
            raise ModelError("标题模型没有返回结果。")
        raw = response.choices[0].message.content or ""
        return clean_session_title(raw, max_chars=max_chars)

    async def compact_history(
        self,
        text: str,
        *,
        extra_instructions: str | None = None,
    ) -> str:
        user_content = (text or "").strip()
        if not user_content:
            raise ModelError("上下文压缩失败：没有可压缩的对话内容。")
        extra = (extra_instructions or "").strip()
        if extra and extra not in user_content:
            user_content = f"{user_content}\n\n=== 本次压缩额外要求 ===\n{extra}"
        messages = [
            {"role": "system", "content": COMPACTION_SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ]
        try:
            response = await self._create_auxiliary_completion(
                self._compaction_endpoint,
                self._auxiliary_client(
                    self._compaction_endpoint, COMPACTION_TIMEOUT_SECONDS
                ),
                messages,
                compact_max_tokens=COMPACTION_MAX_OUTPUT_TOKENS,
                timeout=COMPACTION_TIMEOUT_SECONDS,
            )
        except Exception as exc:
            raw_msg = str(exc or "").lower()
            if any(
                kw in raw_msg
                for kw in ("context", "maximum", "too long", "token", "length")
            ):
                hint = "压缩模型超出上下文上限"
            else:
                hint = self._translate_error(
                    exc, self._compaction_endpoint.source
                ).message
            raise ModelError(
                f"上下文压缩失败（压缩模型 {self._compaction_endpoint.model}：{hint}）。"
            ) from exc

        if not response.choices:
            raise ModelError("上下文压缩失败：压缩模型未返回有效结果。")
        content = (response.choices[0].message.content or "").strip()
        if not content:
            raise ModelError("上下文压缩失败：压缩模型返回了空接力内容。")
        return content

    def _translate_error(self, exc: Exception, source: str = "direct") -> ModelError:
        if isinstance(exc, ModelError):
            return exc
        openai = _openai()
        is_magpie = source == "magpie"
        if isinstance(exc, openai.AuthenticationError):
            logger.warning("模型认证失败 status=%s", getattr(exc, "status_code", None))
            if is_magpie:
                return ModelError("Magpie 网关认证失败，请检查 MAGPIE_API_KEY 是否正确。")
            return ModelError("模型认证失败，请检查 DEEPSEEK_API_KEY 是否正确。")
        if isinstance(exc, openai.RateLimitError):
            logger.warning("模型请求被限流 status=%s", getattr(exc, "status_code", None))
            return ModelError("模型请求被限流，请稍后重试。")
        if isinstance(exc, openai.APITimeoutError):
            logger.warning("模型请求超时")
            return ModelError("模型请求超时，请稍后重试。")
        if isinstance(exc, openai.APIConnectionError):
            logger.warning("模型连接失败 type=%s", type(exc).__name__)
            if is_magpie:
                return ModelError("无法连接本地 Magpie 网关，请确认 Magpie 正在运行。")
            return ModelError("无法连接模型服务，请检查 DEEPSEEK_BASE_URL 与网络。")
        if isinstance(exc, openai.APIError):
            status = getattr(exc, "status_code", None)
            logger.warning("模型接口错误 status=%s", status)
            return ModelError(
                f"模型请求失败（HTTP {status}）。" if status else "模型请求失败。"
            )
        logger.warning("模型调用异常 type=%s", type(exc).__name__)
        return ModelError(f"模型调用异常：{type(exc).__name__}")


class DeepSeekClient(OpenAICompatClient):
    def __init__(self, settings: Settings) -> None:
        if not settings.model_ready:
            raise ModelError(settings.config_error or "模型配置不完整。")
        assert settings.api_key is not None
        assert settings.base_url is not None
        assert settings.model is not None
        main_endpoint = EndpointConfig(
            base_url=settings.base_url,
            api_key=settings.api_key,
            model=settings.model,
            source="direct",
            owned_by="deepseek",
            reasoning=True,
            reasoning_levels=("low", "high", "max"),
        )
        compaction_endpoint = (
            EndpointConfig(
                base_url=settings.base_url,
                api_key=settings.api_key,
                model=settings.compaction_model,
                source="direct",
                owned_by="deepseek",
                reasoning=True,
                reasoning_levels=("low", "high", "max"),
            )
            if settings.compaction_model
            else main_endpoint
        )
        title_endpoint = (
            EndpointConfig(
                base_url=settings.base_url,
                api_key=settings.api_key,
                model=settings.title_model,
                source="direct",
                owned_by="deepseek",
                reasoning=True,
                reasoning_levels=("low", "high", "max"),
            )
            if settings.title_model
            else main_endpoint
        )
        super().__init__(
            main_endpoint=main_endpoint,
            compaction_endpoint=compaction_endpoint,
            title_endpoint=title_endpoint,
            reasoning_effort=settings.reasoning_effort,
        )

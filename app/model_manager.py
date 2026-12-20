"""多模型目录管理、Magpie 网关发现与主模型/双辅助模型选择持久化。"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import Settings, load_user_config, update_user_config, user_config_file
from app.context_usage import DEFAULT_CONTEXT_WINDOW, resolve_context_window
from app.magpie import (
    DEFAULT_MAGPIE_API_KEY,
    MagpieCatalog,
    ModelInfo,
    fetch_magpie_catalog,
)
from app.model import EndpointConfig, ModelError, OpenAICompatClient


logger = logging.getLogger("myagent.models")

PREFERRED_DEFAULT_MAGPIE_MODELS = ("deepseek/deepseek-flash",)
_EFFORT_PRIORITY = ("high", "medium", "max", "xhigh", "low")
_FALLBACK_EFFORT_LEVELS = ("none", "low", "medium", "high", "xhigh", "max")


def _model_key(source: str, model_id: str) -> str:
    return f"{source}::{model_id}"


@dataclass(frozen=True)
class ModelSelection:
    main_source: str | None = None
    main_model: str | None = None
    reasoning_effort: str | None = None
    compaction_mode: str = "follow"
    compaction_source: str | None = None
    compaction_model: str | None = None
    title_mode: str = "follow"
    title_source: str | None = None
    title_model: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "main_source": self.main_source,
            "main_model": self.main_model,
            "reasoning_effort": self.reasoning_effort,
            "compaction_mode": self.compaction_mode,
            "compaction_source": self.compaction_source,
            "compaction_model": self.compaction_model,
            "title_mode": self.title_mode,
            "title_source": self.title_source,
            "title_model": self.title_model,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any] | None) -> "ModelSelection | None":
        if not isinstance(payload, dict):
            return None
        main_source = str(payload.get("main_source") or "").strip() or None
        main_model = str(payload.get("main_model") or "").strip() or None
        reasoning_effort = str(payload.get("reasoning_effort") or "").strip().lower() or None
        auxiliary: dict[str, str | None] = {}
        for group in ("compaction", "title"):
            legacy_prefix = "summary" if group == "compaction" else group
            prefix = group if any(key.startswith(f"{group}_") for key in payload) else legacy_prefix
            mode = str(payload.get(f"{prefix}_mode") or "follow").strip().lower()
            source = str(payload.get(f"{prefix}_source") or "").strip() or None
            model = str(payload.get(f"{prefix}_model") or "").strip() or None
            if mode not in ("follow", "custom") or not model:
                mode, source, model = "follow", None, None
            auxiliary[f"{group}_mode"] = mode
            auxiliary[f"{group}_source"] = source
            auxiliary[f"{group}_model"] = model
        if not main_model and auxiliary["compaction_mode"] == "follow" and auxiliary["title_mode"] == "follow":
            return None
        return cls(
            main_source=main_source,
            main_model=main_model,
            reasoning_effort=reasoning_effort,
            **auxiliary,
        )


class ModelManager:
    """统一管理 Magpie 模型目录、.env 直连回退及主模型/双辅助模型热切换。"""

    def __init__(
        self,
        settings: Settings,
        config_file: Path | None = None,
    ) -> None:
        self.settings = settings
        self.config_file = config_file or user_config_file()
        self.catalog = MagpieCatalog(enabled=settings.magpie_enabled)
        self._refreshed = False
        self._model_efforts: dict[str, str] = {}
        self._client_cache: dict[
            tuple[EndpointConfig, EndpointConfig, EndpointConfig, str | None, int | None],
            OpenAICompatClient,
        ] = {}
        self._saved_selection = self._load_saved_selection()
        self.selection = self._resolve_selection(self._saved_selection)

    def _load_saved_selection(self) -> ModelSelection:
        payload = load_user_config(self.config_file).get("model_selection")
        if not isinstance(payload, dict):
            return ModelSelection()
        raw_efforts = payload.get("model_efforts")
        if isinstance(raw_efforts, dict):
            for key, value in raw_efforts.items():
                cleaned_key = str(key or "").strip()
                cleaned_val = str(value or "").strip().lower()
                if cleaned_key and cleaned_val:
                    self._model_efforts[cleaned_key] = cleaned_val

        selection = ModelSelection.from_dict(payload)
        if selection is None:
            return ModelSelection()
        main_source, main_model, reasoning_effort = (
            selection.main_source,
            selection.main_model,
            selection.reasoning_effort,
        )
        if main_source and main_model and reasoning_effort:
            self._model_efforts.setdefault(
                _model_key(main_source, main_model), reasoning_effort
            )

        return selection

    def _direct_model_info(self) -> ModelInfo | None:
        if not self.settings.model_ready or not self.settings.model:
            return None
        model_id = self.settings.model
        owned_by = "deepseek" if "deepseek" in model_id.lower() else "direct"
        context_window, context_window_source = resolve_context_window(
            model_id, owned_by=owned_by
        )
        return ModelInfo(
            id=model_id,
            source="direct",
            display_name=model_id,
            label=f"{model_id} · 直连配置",
            owned_by=owned_by,
            reasoning=True,
            reasoning_levels=("none", "low", "high", "max"),
            tool_call=True,
            context_window=context_window,
            context_window_source=context_window_source,
        )

    def available_models(self) -> list[ModelInfo]:
        models: list[ModelInfo] = list(self.catalog.models)
        direct = self._direct_model_info()
        if direct is not None:
            models.append(direct)
        return models

    def _find_model(
        self,
        model_id: str | None,
        source: str | None = None,
    ) -> ModelInfo | None:
        if not model_id:
            return None
        candidates = self.available_models()
        if source:
            for item in candidates:
                if item.source == source and item.id == model_id:
                    return item
            return None
        for item in candidates:
            if item.id == model_id:
                return item
        return None

    def _pick_default_main(self) -> ModelInfo | None:
        magpie_models = list(self.catalog.models)
        if magpie_models:
            by_id = {item.id: item for item in magpie_models}
            for preferred in PREFERRED_DEFAULT_MAGPIE_MODELS:
                if preferred in by_id:
                    return by_id[preferred]
            return magpie_models[0]
        return self._direct_model_info()

    def _default_effort_for(self, info: ModelInfo) -> str | None:
        if not info.reasoning:
            return None
        levels = info.reasoning_levels
        if not levels:
            return self.settings.reasoning_effort
        non_none = [level for level in levels if level != "none"]
        if self.settings.reasoning_effort in non_none:
            return self.settings.reasoning_effort
        for candidate in _EFFORT_PRIORITY:
            if candidate in non_none:
                return candidate
        return levels[-1]

    def effective_effort_for(
        self,
        info: ModelInfo,
        explicit: str | None = None,
    ) -> str | None:
        """返回指定模型当前生效的 effort：显式值 > 该模型持久化记忆 > 默认值。"""
        if not info.reasoning:
            return None
        levels = info.reasoning_levels
        candidates = [
            (explicit or "").strip().lower(),
            self._model_efforts.get(_model_key(info.source, info.id), ""),
        ]
        for value in candidates:
            if not value:
                continue
            if not levels or value in levels:
                return value
        return self._default_effort_for(info)

    def _resolve_selection(self, preferred: ModelSelection) -> ModelSelection:
        main_info = self._find_model(preferred.main_model, preferred.main_source)
        if main_info is None and preferred.main_model and not preferred.main_source:
            main_info = self._find_model(preferred.main_model, None)
        if main_info is None:
            main_info = self._pick_default_main()

        explicit_effort = (
            preferred.reasoning_effort
            if main_info is not None
            and preferred.main_model == main_info.id
            and (
                not preferred.main_source
                or preferred.main_source == main_info.source
            )
            else None
        )
        reasoning_effort = (
            self.effective_effort_for(main_info, explicit=explicit_effort)
            if main_info is not None
            else None
        )

        def resolve_auxiliary(
            mode: str,
            source: str | None,
            model: str | None,
            configured_model: str | None,
        ) -> tuple[str, ModelInfo | None]:
            if mode == "custom" and model:
                info = self._find_model(model, source)
                if info is not None:
                    return "custom", info
                return "follow", None
            if configured_model:
                info = self._find_model(
                    configured_model,
                    main_info.source if main_info else None,
                ) or self._find_model(configured_model, None)
                if info is not None:
                    return "custom", info
            return "follow", None

        compaction_mode, compaction_info = resolve_auxiliary(
            preferred.compaction_mode,
            preferred.compaction_source,
            preferred.compaction_model,
            self.settings.compaction_model,
        )
        title_mode, title_info = resolve_auxiliary(
            preferred.title_mode,
            preferred.title_source,
            preferred.title_model,
            self.settings.title_model,
        )

        return ModelSelection(
            main_source=main_info.source if main_info else None,
            main_model=main_info.id if main_info else None,
            reasoning_effort=reasoning_effort,
            compaction_mode=compaction_mode,
            compaction_source=compaction_info.source if compaction_info else None,
            compaction_model=compaction_info.id if compaction_info else None,
            title_mode=title_mode,
            title_source=title_info.source if title_info else None,
            title_model=title_info.id if title_info else None,
        )

    @property
    def needs_initial_refresh(self) -> bool:
        return self.settings.magpie_enabled and not self._refreshed

    async def refresh(self) -> MagpieCatalog:
        """重新探测 Magpie 网关并刷新可用模型列表。"""
        self.catalog = await fetch_magpie_catalog(self.settings)
        self._refreshed = True
        # 若用户已有持久化/手动选择则优先恢复，否则在首次探测 Magpie 后优先选择 Magpie 模型。
        base = self._saved_selection if self._saved_selection.main_model else ModelSelection()
        self.selection = self._resolve_selection(base)
        return self.catalog

    def resolve_session_selection(
        self, raw: dict[str, Any] | ModelSelection | None
    ) -> ModelSelection:
        """按会话持久化配置解析有效模型选择；未指定时回退全局默认选择。"""
        if raw is None:
            return self.selection
        parsed = raw if isinstance(raw, ModelSelection) else ModelSelection.from_dict(raw)
        if parsed is None:
            return self.selection
        return self._resolve_selection(parsed)

    def compute_updated_selection(
        self,
        base: ModelSelection,
        *,
        main_model: str | None = None,
        main_source: str | None = None,
        reasoning_effort: str | None = None,
        compaction_mode: str | None = None,
        compaction_model: str | None = None,
        compaction_source: str | None = None,
        title_mode: str | None = None,
        title_model: str | None = None,
        title_source: str | None = None,
        persist_default: bool = True,
    ) -> ModelSelection:
        """基于给定配置校验并计算新的模型选择，可选同步更新全局默认偏好。"""
        next_main_info: ModelInfo | None
        if main_model is not None:
            next_main_info = self._find_model(main_model, main_source)
            if next_main_info is None:
                raise ValueError(f"模型不可用或未注册：{main_model}")
        else:
            next_main_info = self._find_model(base.main_model, base.main_source)
            if next_main_info is None:
                next_main_info = self._pick_default_main()
            if next_main_info is None:
                raise ValueError("当前没有可用的主对话模型。")

        next_effort: str | None
        if reasoning_effort is not None:
            cleaned_effort = reasoning_effort.strip().lower()
            if not next_main_info.reasoning:
                if cleaned_effort and cleaned_effort != "none":
                    raise ValueError(f"模型 {next_main_info.id} 不支持设置思考强度。")
                next_effort = None
            elif not cleaned_effort:
                next_effort = self._default_effort_for(next_main_info)
            else:
                allowed = next_main_info.reasoning_levels or _FALLBACK_EFFORT_LEVELS
                if cleaned_effort not in allowed:
                    raise ValueError(
                        f"思考强度 {cleaned_effort} 不受模型 {next_main_info.id} 支持"
                        f"（可选：{' / '.join(allowed)}）。"
                    )
                next_effort = cleaned_effort
                self._model_efforts[
                    _model_key(next_main_info.source, next_main_info.id)
                ] = next_effort
        elif (
            base.main_model == next_main_info.id
            and (not base.main_source or base.main_source == next_main_info.source)
            and base.reasoning_effort
        ):
            next_effort = self.effective_effort_for(
                next_main_info, explicit=base.reasoning_effort
            )
        else:
            next_effort = self.effective_effort_for(next_main_info)

        def resolve_updated_auxiliary(
            group: str,
            label: str,
            mode: str | None,
            model: str | None,
            source: str | None,
        ) -> tuple[str, ModelInfo | None]:
            base_mode = getattr(base, f"{group}_mode")
            base_model = getattr(base, f"{group}_model")
            base_source = getattr(base, f"{group}_source")
            next_mode = base_mode
            next_info = self._find_model(base_model, base_source) if base_mode == "custom" else None
            if mode is None and model is None:
                if base_mode == "custom" and next_info is None:
                    raise ValueError(f"{label}不可用或未注册：{base_model}")
                return next_mode, next_info
            resolved_mode = mode
            if resolved_mode is None:
                resolved_mode = "custom" if (model or "").strip() else "follow"
            if resolved_mode == "follow":
                return "follow", None
            if resolved_mode != "custom":
                raise ValueError(f"{group}_mode 仅支持 follow 或 custom。")
            cleaned_model = (model or "").strip()
            if not cleaned_model:
                raise ValueError(f"选择自定义{label}时，{group}_model 不能为空。")
            next_info = self._find_model(cleaned_model, source)
            if next_info is None:
                raise ValueError(f"{label}不可用或未注册：{cleaned_model}")
            return "custom", next_info

        compaction_mode, compaction_info = resolve_updated_auxiliary(
            "compaction", "压缩模型", compaction_mode, compaction_model, compaction_source
        )
        title_mode, title_info = resolve_updated_auxiliary(
            "title", "标题模型", title_mode, title_model, title_source
        )

        updated = ModelSelection(
            main_source=next_main_info.source,
            main_model=next_main_info.id,
            reasoning_effort=next_effort,
            compaction_mode=compaction_mode,
            compaction_source=compaction_info.source if compaction_info else None,
            compaction_model=compaction_info.id if compaction_info else None,
            title_mode=title_mode,
            title_source=title_info.source if title_info else None,
            title_model=title_info.id if title_info else None,
        )
        if persist_default:
            self.selection = updated
            self._saved_selection = updated
            persisted = updated.to_dict()
            persisted["model_efforts"] = dict(self._model_efforts)
            update_user_config({"model_selection": persisted}, self.config_file)
        return updated

    def update_selection(
        self,
        *,
        main_model: str | None = None,
        main_source: str | None = None,
        reasoning_effort: str | None = None,
        compaction_mode: str | None = None,
        compaction_model: str | None = None,
        compaction_source: str | None = None,
        title_mode: str | None = None,
        title_model: str | None = None,
        title_source: str | None = None,
    ) -> ModelSelection:
        """校验并更新主对话模型、思考强度、压缩模型与标题模型。"""
        return self.compute_updated_selection(
            self.selection,
            main_model=main_model,
            main_source=main_source,
            reasoning_effort=reasoning_effort,
            compaction_mode=compaction_mode,
            compaction_model=compaction_model,
            compaction_source=compaction_source,
            title_mode=title_mode,
            title_model=title_model,
            title_source=title_source,
            persist_default=True,
        )

    @property
    def is_ready(self) -> bool:
        return self._endpoint_for(
            self.selection.main_source, self.selection.main_model
        ) is not None

    @property
    def config_error(self) -> str | None:
        if self.is_ready:
            return None
        if not self.settings.magpie_enabled:
            return self.settings.config_error
        if self.catalog.error:
            return (
                f"{self.catalog.error} "
                "也可在 ~/.myagent/.env 中配置 DEEPSEEK_API_KEY、DEEPSEEK_BASE_URL、DEEPSEEK_MODEL 作为直连回退。"
            )
        return (
            "未检测到可用模型：请启动本地 Magpie 并在其中启用至少一个对话模型，"
            "或在 ~/.myagent/.env 中配置 DEEPSEEK_API_KEY、DEEPSEEK_BASE_URL、DEEPSEEK_MODEL。"
        )

    def _endpoint_for(
        self,
        source: str | None,
        model_id: str | None,
    ) -> EndpointConfig | None:
        info = self._find_model(model_id, source)
        if info is None:
            return None
        if info.source == "magpie":
            if not self.catalog.connected or not self.catalog.base_url:
                return None
            return EndpointConfig(
                base_url=self.catalog.base_url,
                api_key=self.settings.magpie_api_key or DEFAULT_MAGPIE_API_KEY,
                model=info.id,
                source="magpie",
                owned_by=info.owned_by,
                reasoning=info.reasoning,
                reasoning_levels=info.reasoning_levels,
            )
        if info.source == "direct":
            if not self.settings.model_ready:
                return None
            assert self.settings.base_url is not None
            assert self.settings.api_key is not None
            return EndpointConfig(
                base_url=self.settings.base_url,
                api_key=self.settings.api_key,
                model=info.id,
                source="direct",
                owned_by=info.owned_by,
                reasoning=info.reasoning,
                reasoning_levels=info.reasoning_levels,
            )
        return None

    def resolve_model_info(
        self,
        model: str | None = None,
        source: str | None = None,
    ) -> ModelInfo | None:
        """为主模型或子 Agent 解析可用模型信息（支持 source::id、精确 ID、展示名与唯一后缀匹配）。"""
        cleaned = (model or "").strip()
        resolved_source = (source or "").strip().lower() or None
        if not cleaned:
            info = self._find_model(self.selection.main_model, self.selection.main_source)
            return info or self._pick_default_main()

        if "::" in cleaned and not resolved_source:
            prefix, rest = cleaned.split("::", 1)
            prefix_low = prefix.strip().lower()
            if prefix_low in ("magpie", "direct") and rest.strip():
                resolved_source = prefix_low
                cleaned = rest.strip()

        exact = self._find_model(cleaned, resolved_source)
        if exact is not None:
            return exact

        candidates = [
            item
            for item in self.available_models()
            if not resolved_source or item.source == resolved_source
        ]
        low = cleaned.lower()
        for item in candidates:
            if item.id.lower() == low:
                return item
        for item in candidates:
            if item.display_name.lower() == low or item.label.lower() == low:
                return item
        suffix_matches = [
            item
            for item in candidates
            if item.id.rsplit("/", 1)[-1].lower() == low
        ]
        if len(suffix_matches) == 1:
            return suffix_matches[0]
        return None

    def describe_available_models(self) -> list[dict[str, Any]]:
        """返回供主模型系统提示词参考的可用模型目录（确定排序以稳定前缀缓存）。"""
        ordered = sorted(
            self.available_models(),
            key=lambda item: (0 if item.source == "magpie" else 1, item.id),
        )
        entries: list[dict[str, Any]] = []
        for item in ordered:
            entries.append(
                {
                    "id": item.id,
                    "source": item.source,
                    "display_name": item.display_name,
                    "label": item.label,
                    "reasoning": item.reasoning,
                    "reasoning_levels": list(item.reasoning_levels),
                    "active_effort": self.effective_effort_for(item),
                }
            )
        return entries

    def build_subagent_client(
        self,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> tuple[OpenAICompatClient, dict[str, Any]]:
        """按主模型指定的模型与思考强度构造子 Agent 客户端。"""
        requested = (model or "").strip() or None
        info = self.resolve_model_info(requested)
        if info is None:
            available_ids = [item.id for item in self.available_models()]
            if requested:
                avail_hint = (
                    f"当前可用模型：{', '.join(available_ids)}"
                    if available_ids
                    else "当前没有可用的已注册模型。"
                )
                raise ValueError(f"子 Agent 指定的模型不可用或未注册：{requested}。{avail_hint}")
            raise ModelError(self.config_error or "模型未配置，无法启动子 Agent。")

        endpoint = self._endpoint_for(info.source, info.id)
        if endpoint is None:
            raise ModelError(self.config_error or f"模型端点不可用：{info.id}")

        effort: str | None
        if reasoning_effort is not None and reasoning_effort.strip():
            cleaned_effort = reasoning_effort.strip().lower()
            if not info.reasoning:
                if cleaned_effort != "none":
                    raise ValueError(f"模型 {info.id} 不支持设置思考强度。")
                effort = None
            else:
                allowed = info.reasoning_levels or _FALLBACK_EFFORT_LEVELS
                if cleaned_effort not in allowed:
                    raise ValueError(
                        f"思考强度 {cleaned_effort} 不受模型 {info.id} 支持"
                        f"（可选：{' / '.join(allowed)}）。"
                    )
                effort = cleaned_effort
        elif (
            info.id == self.selection.main_model
            and info.source == self.selection.main_source
        ):
            effort = self.selection.reasoning_effort
        else:
            effort = self.effective_effort_for(info)

        client = OpenAICompatClient(
            main_endpoint=endpoint,
            compaction_endpoint=endpoint,
            title_endpoint=endpoint,
            reasoning_effort=effort,
        )
        meta = {
            "model": info.id,
            "model_display": info.label or info.display_name or info.id,
            "model_source": info.source,
            "reasoning_effort": effort,
        }
        return client, meta

    def build_client(self, selection: ModelSelection | None = None) -> OpenAICompatClient:
        """按指定（或当前激活）的主模型与双辅助模型构造并复用客户端连接池。"""
        sel = selection or self.selection
        main_endpoint = self._endpoint_for(sel.main_source, sel.main_model)
        if main_endpoint is None:
            raise ModelError(self.config_error or "模型未配置，无法执行任务。")

        compaction_endpoint = main_endpoint
        title_endpoint = main_endpoint
        if sel.compaction_mode == "custom" and sel.compaction_model:
            resolved_compaction = self._endpoint_for(
                sel.compaction_source, sel.compaction_model
            )
            if resolved_compaction is not None:
                compaction_endpoint = resolved_compaction
        if sel.title_mode == "custom" and sel.title_model:
            resolved_title = self._endpoint_for(sel.title_source, sel.title_model)
            if resolved_title is not None:
                title_endpoint = resolved_title

        try:
            loop_id: int | None = id(asyncio.get_running_loop())
        except RuntimeError:
            loop_id = None
        cache_key = (
            main_endpoint,
            compaction_endpoint,
            title_endpoint,
            sel.reasoning_effort,
            loop_id,
        )
        cached = self._client_cache.get(cache_key)
        if cached is not None:
            return cached

        if len(self._client_cache) >= 8:
            oldest_key = next(iter(self._client_cache))
            self._client_cache.pop(oldest_key, None)

        client = OpenAICompatClient(
            main_endpoint=main_endpoint,
            compaction_endpoint=compaction_endpoint,
            title_endpoint=title_endpoint,
            reasoning_effort=sel.reasoning_effort,
        )
        self._client_cache[cache_key] = client
        return client

    async def aclose(self) -> None:
        """关闭所有已缓存的模型客户端连接池。"""
        clients = list(self._client_cache.values())
        self._client_cache.clear()
        for client in clients:
            await client.aclose()

    def active_model_label(self, selection: ModelSelection | None = None) -> str:
        sel = selection or self.selection
        return sel.main_model or self.settings.model_label

    def active_model_display(self, selection: ModelSelection | None = None) -> str:
        sel = selection or self.selection
        info = self._find_model(sel.main_model, sel.main_source)
        if info is not None:
            return info.label
        return self.active_model_label(sel)

    def active_auxiliary_model_id(
        self, selection: ModelSelection | None = None
    ) -> str | None:
        return self.active_compaction_model_id(selection) or self.active_title_model_id(selection)

    def active_compaction_model_id(
        self, selection: ModelSelection | None = None
    ) -> str | None:
        sel = selection or self.selection
        if sel.compaction_mode == "custom" and sel.compaction_model:
            return sel.compaction_model
        return sel.main_model

    def active_title_model_id(self, selection: ModelSelection | None = None) -> str | None:
        sel = selection or self.selection
        if sel.title_mode == "custom" and sel.title_model:
            return sel.title_model
        return sel.main_model

    def active_compaction_display(self, selection: ModelSelection | None = None) -> str:
        return self._active_auxiliary_display("compaction", selection)

    def active_title_display(self, selection: ModelSelection | None = None) -> str:
        return self._active_auxiliary_display("title", selection)

    def _active_auxiliary_display(
        self, group: str, selection: ModelSelection | None = None
    ) -> str:
        sel = selection or self.selection
        if getattr(sel, f"{group}_mode") == "custom" and getattr(sel, f"{group}_model"):
            info = self._find_model(
                getattr(sel, f"{group}_model"), getattr(sel, f"{group}_source")
            )
            return info.label if info is not None else getattr(sel, f"{group}_model")
        if sel.main_model:
            return f"跟随主模型（{self.active_model_display(sel)}）"
        return "跟随主模型"

    def active_context_window(
        self, selection: ModelSelection | None = None
    ) -> tuple[int, str]:
        """返回指定（或当前激活）主模型的上下文窗口上限及解析来源。"""
        sel = selection or self.selection
        info = self._find_model(sel.main_model, sel.main_source)
        if info is not None:
            return info.context_window, info.context_window_source
        if self.settings.model:
            return resolve_context_window(self.settings.model)
        return DEFAULT_CONTEXT_WINDOW, "default"

    def models_payload(self, selection: ModelSelection | None = None) -> dict[str, Any]:
        sel = selection or self.selection
        available = self.available_models()
        active_info = self._find_model(sel.main_model, sel.main_source)
        context_window, context_window_source = self.active_context_window(sel)
        models_list: list[dict[str, Any]] = []
        model_efforts: dict[str, str] = {}
        for item in available:
            eff = self.effective_effort_for(item)
            if (
                active_info is not None
                and item.id == active_info.id
                and item.source == active_info.source
                and sel.reasoning_effort
            ):
                eff = sel.reasoning_effort
            entry = item.to_dict()
            entry["active_effort"] = eff
            models_list.append(entry)
            if eff is not None:
                model_efforts[_model_key(item.source, item.id)] = eff
        return {
            "model": self.active_model_label(sel),
            "model_display": self.active_model_display(sel),
            "model_source": sel.main_source,
            "context_window": context_window,
            "context_window_source": context_window_source,
            "reasoning_effort": sel.reasoning_effort,
            "reasoning_levels": (
                list(active_info.reasoning_levels) if active_info is not None else []
            ),
            "model_efforts": model_efforts,
            "compaction_model": self.active_compaction_model_id(sel) or "未配置",
            "compaction_model_display": self.active_compaction_display(sel),
            "compaction_follows_main": sel.compaction_mode != "custom",
            "title_model": self.active_title_model_id(sel) or "未配置",
            "title_model_display": self.active_title_display(sel),
            "title_follows_main": sel.title_mode != "custom",
            "config_error": self.config_error,
            "magpie": {
                "enabled": self.settings.magpie_enabled,
                "connected": self.catalog.connected,
                "addr": self.catalog.addr if self.settings.magpie_enabled else None,
                "version": self.catalog.version,
                "model_count": len(self.catalog.models),
                "error": self.catalog.error if self.settings.magpie_enabled else None,
            },
            "selection": sel.to_dict(),
            "models": models_list,
        }

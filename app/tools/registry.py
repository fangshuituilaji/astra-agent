from __future__ import annotations

import asyncio
import copy
import json
import logging
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Awaitable, Callable, Iterable

from pydantic import BaseModel, ValidationError

from app.schemas import ToolError as ToolErrorModel
from app.schemas import ToolResult
from app.tools.base import ToolContext, ToolError


logger = logging.getLogger("myagent.tools")

Handler = Callable[[Any, ToolContext], Awaitable[dict[str, Any]]]


@lru_cache(maxsize=None)
def _model_json_schema(model_cls: type[BaseModel]) -> dict[str, Any]:
    return model_cls.model_json_schema()


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    args_model: type[BaseModel]
    handler: Handler
    json_schema: dict[str, Any] | None = None

    def raw_schema(self) -> dict[str, Any]:
        if self.json_schema is not None:
            return self.json_schema
        return _model_json_schema(self.args_model)

    @property
    def parameters(self) -> dict[str, Any]:
        return copy.deepcopy(self.raw_schema())


def _canonicalize_json(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _canonicalize_json(value[k]) for k in sorted(value)}
    if isinstance(value, list):
        return [_canonicalize_json(item) for item in value]
    return value


class ToolRegistry:
    def __init__(self, specs: Iterable[ToolSpec] = ()) -> None:
        self._specs: dict[str, ToolSpec] = {}
        self._cached_definitions: list[dict[str, Any]] | None = None
        for spec in specs:
            self.register(spec)

    def register(self, spec: ToolSpec) -> None:
        if spec.name in self._specs:
            raise ValueError(f"工具已注册：{spec.name}")
        self._specs[spec.name] = spec
        self._cached_definitions = None

    @property
    def names(self) -> list[str]:
        return list(self._specs)

    def get(self, name: str) -> ToolSpec | None:
        return self._specs.get(name)

    def clone(self, *, exclude_names: Iterable[str] = ()) -> "ToolRegistry":
        excluded = set(exclude_names)
        return ToolRegistry(
            spec for name, spec in self._specs.items() if name not in excluded
        )

    def definitions(self) -> list[dict[str, Any]]:
        if self._cached_definitions is None:
            self._cached_definitions = [
                {
                    "type": "function",
                    "function": {
                        "name": spec.name,
                        "description": spec.description,
                        "parameters": _canonicalize_json(spec.raw_schema()),
                    },
                }
                for spec in self._specs.values()
            ]
        return copy.deepcopy(self._cached_definitions)

    def describe(self) -> list[dict[str, str]]:
        return [
            {"name": spec.name, "description": spec.description}
            for spec in self._specs.values()
        ]

    async def execute(
        self,
        name: str,
        raw_arguments: str | dict[str, Any],
        ctx: ToolContext,
    ) -> ToolResult:
        started = time.perf_counter()
        spec = self.get(name)

        def elapsed_ms() -> int:
            return int((time.perf_counter() - started) * 1000)

        if spec is None:
            return ToolResult(
                ok=False,
                error=ToolErrorModel(code="unknown_tool", message=f"未知工具：{name}"),
                duration_ms=elapsed_ms(),
            )

        try:
            arguments = self._parse_arguments(raw_arguments)
            params = spec.args_model.model_validate(arguments)
            data = await spec.handler(params, ctx)
            return ToolResult(ok=True, data=data, duration_ms=elapsed_ms())
        except ToolError as exc:
            logger.info("工具失败 name=%s code=%s", name, exc.code)
            return ToolResult(
                ok=False,
                data=exc.data,
                error=ToolErrorModel(code=exc.code, message=exc.message),
                duration_ms=elapsed_ms(),
            )
        except asyncio.CancelledError:
            raise
        except ValidationError as exc:
            message = self._format_validation_error(exc)
            logger.info("工具参数无效 name=%s", name)
            return ToolResult(
                ok=False,
                error=ToolErrorModel(code="invalid_arguments", message=message),
                duration_ms=elapsed_ms(),
            )
        except Exception as exc:
            logger.warning("工具异常 name=%s type=%s", name, type(exc).__name__)
            return ToolResult(
                ok=False,
                error=ToolErrorModel(
                    code="internal_error",
                    message=f"工具执行异常：{type(exc).__name__}",
                ),
                duration_ms=elapsed_ms(),
            )

    @staticmethod
    def _parse_arguments(raw_arguments: str | dict[str, Any]) -> dict[str, Any]:
        if isinstance(raw_arguments, dict):
            return raw_arguments
        if raw_arguments is None or not str(raw_arguments).strip():
            return {}
        try:
            parsed = json.loads(raw_arguments)
        except json.JSONDecodeError as exc:
            raise ToolError("invalid_arguments", f"工具参数不是合法的 JSON：{exc.msg}") from exc
        if not isinstance(parsed, dict):
            raise ToolError("invalid_arguments", "工具参数必须是 JSON 对象。")
        return parsed

    @staticmethod
    def _format_validation_error(exc: ValidationError) -> str:
        parts = []
        for item in exc.errors()[:5]:
            location = ".".join(str(part) for part in item.get("loc", ())) or "参数"
            parts.append(f"{location}: {item.get('msg', '无效')}")
        return "工具参数无效：" + "；".join(parts)


def clone_with_specs(
    base: ToolRegistry,
    extra_specs: Iterable[ToolSpec] = (),
    *,
    exclude_names: Iterable[str] = (),
) -> ToolRegistry:
    excluded = set(exclude_names)
    cloned = base.clone(exclude_names=excluded)
    for spec in extra_specs:
        if spec.name in excluded or cloned.get(spec.name) is not None:
            continue
        cloned.register(spec)
    return cloned


def build_subagent_registry() -> ToolRegistry:
    from app.tools.commands import (
        COMMAND_STATUS_SPEC,
        RUN_COMMAND_SPEC,
        STOP_COMMAND_SPEC,
    )
    from app.tools.files import LIST_FILES_SPEC, READ_FILE_SPEC, WRITE_FILE_SPEC
    from app.tools.search import GLOB_SPEC, GREP_SPEC, PATCH_FILE_SPEC
    from app.tools.web import FETCH_URL_SPEC, WEB_SEARCH_SPEC

    return ToolRegistry(
        [
            READ_FILE_SPEC,
            WRITE_FILE_SPEC,
            LIST_FILES_SPEC,
            RUN_COMMAND_SPEC,
            COMMAND_STATUS_SPEC,
            STOP_COMMAND_SPEC,
            WEB_SEARCH_SPEC,
            FETCH_URL_SPEC,
            GREP_SPEC,
            GLOB_SPEC,
            PATCH_FILE_SPEC,
        ]
    )


def build_default_registry() -> ToolRegistry:
    from app.tools.commands import (
        COMMAND_STATUS_SPEC,
        RUN_COMMAND_SPEC,
        STOP_COMMAND_SPEC,
    )
    from app.tools.files import LIST_FILES_SPEC, READ_FILE_SPEC, WRITE_FILE_SPEC
    from app.tools.search import GLOB_SPEC, GREP_SPEC, PATCH_FILE_SPEC
    from app.tools.skills import LOAD_SKILL_SPEC, READ_SKILL_RESOURCE_SPEC
    from app.tools.subagents import (
        RUN_SUBAGENT_SPEC,
        STOP_SUBAGENT_SPEC,
        SUBAGENT_STATUS_SPEC,
    )
    from app.tools.web import FETCH_URL_SPEC, WEB_SEARCH_SPEC

    return ToolRegistry(
        [
            READ_FILE_SPEC,
            WRITE_FILE_SPEC,
            LIST_FILES_SPEC,
            RUN_COMMAND_SPEC,
            COMMAND_STATUS_SPEC,
            STOP_COMMAND_SPEC,
            RUN_SUBAGENT_SPEC,
            SUBAGENT_STATUS_SPEC,
            STOP_SUBAGENT_SPEC,
            LOAD_SKILL_SPEC,
            READ_SKILL_RESOURCE_SPEC,
            WEB_SEARCH_SPEC,
            FETCH_URL_SPEC,
            GREP_SPEC,
            GLOB_SPEC,
            PATCH_FILE_SPEC,
        ]
    )

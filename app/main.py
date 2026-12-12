"""FastAPI 入口、路由、SSE 与静态页面。"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import hashlib
import logging
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.agent import AgentRunner
from app.config import (
    PROJECT_ROOT,
    RESOURCE_ROOT,
    Settings,
    load_settings,
    user_config_file,
    user_home_dir,
    user_sessions_dir,
)
from app.model import ModelClient, ModelError
from app.model_manager import ModelManager
from app.schemas import ModelSelectionRequest, SessionRenameRequest, TaskCreateRequest
from app.sessions import SessionStore
from app.tasks import (
    SessionNotFoundError,
    TaskConflictError,
    TaskManager,
    TaskNotFoundError,
)
from app.thinking import ThinkingConfig
from app.tools.base import ToolError
from app.tools.files import resolve_workspace
from app.tools.registry import ToolRegistry, build_default_registry


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("myagent.api")

STATIC_DIR = RESOURCE_ROOT / "static"
VERSIONED_STATIC_ASSETS = ("styles.css", "markdown.js", "app.js")
MAX_REQUEST_BYTES = 2 * 1024 * 1024
SSE_HEARTBEAT_SECONDS = 15.0


class NoCacheStaticFiles(StaticFiles):
    """本地静态资源禁用磁盘缓存，避免桌面端 WebView2 升级后命中旧脚本。"""

    async def get_response(self, path: str, scope: Any) -> Any:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-store"
        return response


def _asset_version(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    except OSError:
        return "0"


def _render_index_html(static_dir: Path) -> str:
    html = (static_dir / "index.html").read_text(encoding="utf-8")
    for name in VERSIONED_STATIC_ASSETS:
        version = _asset_version(static_dir / name)
        html = html.replace(
            f'"/static/{name}"',
            f'"/static/{name}?v={version}"',
        )
    return html


def _error_detail(message: str) -> dict[str, str]:
    return {"detail": message}


def create_app(
    settings: Settings | None = None,
    model: ModelClient | None = None,
    registry: ToolRegistry | None = None,
    manager: TaskManager | None = None,
    default_workspace: str | Path | None = None,
    sessions_dir: str | Path | None = None,
    config_file: str | Path | None = None,
    model_manager: ModelManager | None = None,
) -> FastAPI:
    resolved_settings = settings or load_settings()
    tool_registry = registry or build_default_registry()
    if manager is not None:
        task_manager = manager
    else:
        store_dir = (
            Path(sessions_dir).resolve()
            if sessions_dir is not None
            else user_sessions_dir()
        )
        task_manager = TaskManager(store=SessionStore(store_dir))
    workspace_default = (
        Path(default_workspace).resolve() if default_workspace else PROJECT_ROOT
    )
    resolved_config_file = (
        Path(config_file).resolve() if config_file is not None else user_config_file()
    )
    resolved_model_manager = model_manager or ModelManager(
        settings=resolved_settings,
        config_file=resolved_config_file,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> Any:
        if resolved_model_manager.needs_initial_refresh:
            await resolved_model_manager.refresh()
        if model is None and resolved_model_manager.config_error:
            logger.warning("模型配置缺失或网关未连接，任务提交将被拒绝。")
        yield

    app = FastAPI(
        title="MyAgent",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )

    app.state.settings = resolved_settings
    app.state.registry = tool_registry
    app.state.manager = task_manager
    app.state.model = model
    app.state.model_manager = resolved_model_manager
    app.state.default_workspace = workspace_default
    thinking_config = ThinkingConfig.from_settings(resolved_settings)

    async def _ensure_models_initialized() -> None:
        if resolved_model_manager.needs_initial_refresh:
            await resolved_model_manager.refresh()

    @app.middleware("http")
    async def limit_request_body(request: Request, call_next: Any) -> Any:
        content_length = request.headers.get("content-length")
        if content_length and content_length.isdigit():
            if int(content_length) > MAX_REQUEST_BYTES:
                return JSONResponse(
                    status_code=413,
                    content=_error_detail(
                        f"请求体超过 {MAX_REQUEST_BYTES // 1024} KB 上限。"
                    ),
                )
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        message = "请求参数无效。"
        errors = exc.errors()
        if errors:
            first = errors[0]
            location = ".".join(str(part) for part in first.get("loc", ())[1:])
            detail = first.get("msg", "无效")
            message = f"请求参数无效：{location or '参数'} - {detail}"
        return JSONResponse(status_code=422, content=_error_detail(message))

    @app.exception_handler(Exception)
    async def handle_unexpected_error(
        request: Request, exc: Exception
    ) -> JSONResponse:
        logger.warning(
            "未处理异常 path=%s type=%s", request.url.path, type(exc).__name__
        )
        return JSONResponse(
            status_code=500,
            content=_error_detail("服务内部错误，请查看本地日志。"),
        )

    if STATIC_DIR.is_dir():
        app.mount(
            "/static",
            NoCacheStaticFiles(directory=str(STATIC_DIR)),
            name="static",
        )

    @app.get("/")
    async def index() -> HTMLResponse:
        return HTMLResponse(
            _render_index_html(STATIC_DIR),
            headers={"Cache-Control": "no-store"},
        )

    def _build_state_payload() -> dict[str, Any]:
        payload = task_manager.state_payload()
        models_info = resolved_model_manager.models_payload()
        payload.update(
            {
                "version": __version__,
                **models_info,
                "tools": tool_registry.describe(),
                "default_workspace": str(app.state.default_workspace),
                "user_home": str(user_home_dir()),
            }
        )
        return payload

    @app.get("/api/state")
    async def get_state() -> dict[str, Any]:
        await _ensure_models_initialized()
        return _build_state_payload()

    @app.get("/api/models")
    async def get_models(refresh: bool = Query(default=False)) -> dict[str, Any]:
        if refresh or resolved_model_manager.needs_initial_refresh:
            await resolved_model_manager.refresh()
        return resolved_model_manager.models_payload()

    @app.patch("/api/models/selection")
    async def update_model_selection(payload: ModelSelectionRequest) -> Any:
        if task_manager.is_running:
            return JSONResponse(
                status_code=409,
                content=_error_detail("任务运行中，暂不可切换模型。请先停止当前任务。"),
            )
        await _ensure_models_initialized()
        try:
            resolved_model_manager.update_selection(
                main_model=payload.main_model,
                main_source=payload.main_source,
                reasoning_effort=payload.reasoning_effort,
                summary_mode=payload.summary_mode,
                summary_model=payload.summary_model,
                summary_source=payload.summary_source,
            )
        except ValueError as exc:
            return JSONResponse(status_code=422, content=_error_detail(str(exc)))
        return resolved_model_manager.models_payload()

    @app.get("/api/sessions")
    async def list_sessions() -> dict[str, Any]:
        return task_manager.list_sessions_payload()

    @app.post("/api/sessions/{session_id}/select")
    async def select_session(session_id: str) -> Any:
        try:
            task_manager.select_session(session_id)
        except TaskConflictError as exc:
            return JSONResponse(status_code=409, content=_error_detail(str(exc)))
        except SessionNotFoundError as exc:
            return JSONResponse(status_code=404, content=_error_detail(str(exc)))
        return _build_state_payload()

    @app.patch("/api/sessions/{session_id}")
    async def rename_session(session_id: str, payload: SessionRenameRequest) -> Any:
        try:
            summary = task_manager.rename_session(session_id, payload.title)
        except SessionNotFoundError as exc:
            return JSONResponse(status_code=404, content=_error_detail(str(exc)))
        except ValueError as exc:
            return JSONResponse(status_code=422, content=_error_detail(str(exc)))
        return {
            "session": summary,
            **task_manager.list_sessions_payload(),
        }

    @app.delete("/api/sessions/{session_id}")
    async def delete_session(session_id: str) -> Any:
        try:
            task_manager.delete_session(session_id)
        except TaskConflictError as exc:
            return JSONResponse(status_code=409, content=_error_detail(str(exc)))
        except SessionNotFoundError as exc:
            return JSONResponse(status_code=404, content=_error_detail(str(exc)))
        return _build_state_payload()

    @app.post("/api/tasks", status_code=202)
    async def create_task(payload: TaskCreateRequest) -> Any:
        active_model = app.state.model
        if active_model is None:
            await _ensure_models_initialized()
            try:
                active_model = resolved_model_manager.build_client()
            except ModelError as exc:
                return JSONResponse(
                    status_code=503,
                    content=_error_detail(exc.message),
                )
        try:
            workspace = resolve_workspace(payload.workspace)
        except ToolError as exc:
            return JSONResponse(
                status_code=400,
                content=_error_detail(exc.message),
            )
        try:
            task = task_manager.create_task(payload.prompt, workspace)
        except TaskConflictError as exc:
            return JSONResponse(
                status_code=409,
                content=_error_detail(str(exc)),
            )

        runner = AgentRunner(
            task=task,
            session=task_manager.session,
            model=active_model,
            registry=tool_registry,
            thinking_config=thinking_config,
            on_auto_title=task_manager.apply_auto_title,
        )
        task_manager.start_runner(task, runner.run())
        return {
            "task_id": task.id,
            "status": task.state.value,
            "session": task_manager.session.summary(),
        }

    @app.get("/api/tasks/{task_id}/events")
    async def stream_task_events(task_id: str, request: Request) -> StreamingResponse:
        try:
            task = task_manager.get_task(task_id)
        except TaskNotFoundError as exc:
            return JSONResponse(status_code=404, content=_error_detail(str(exc)))

        start_index = 0
        last_event_id = request.headers.get("last-event-id")
        if last_event_id:
            try:
                start_index = max(int(last_event_id) + 1, 0)
            except ValueError:
                start_index = 0

        async def event_stream() -> Any:
            index = min(start_index, len(task.events))
            yield "retry: 2000\n\n"
            while True:
                async with task.condition:
                    if index >= len(task.events) and not task.terminal_event_sent:
                        try:
                            await asyncio.wait_for(
                                task.condition.wait(), timeout=SSE_HEARTBEAT_SECONDS
                            )
                        except asyncio.TimeoutError:
                            pass
                    batch = task.events[index:]
                    finished = task.terminal_event_sent and index >= len(task.events)
                if batch:
                    for event in batch:
                        yield event.to_sse()
                    index += len(batch)
                    continue
                if finished:
                    break
                yield ": ping\n\n"

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.post("/api/tasks/{task_id}/stop")
    async def stop_task(task_id: str) -> Any:
        try:
            task = await task_manager.stop_task(task_id)
        except TaskNotFoundError as exc:
            return JSONResponse(status_code=404, content=_error_detail(str(exc)))
        return {
            "task_id": task.id,
            "status": task.state.value,
            "stop_requested": task.stop_requested,
        }

    @app.post("/api/session/new")
    async def new_session() -> Any:
        try:
            task_manager.reset_session()
        except TaskConflictError as exc:
            return JSONResponse(status_code=409, content=_error_detail(str(exc)))
        return {"ok": True, **_build_state_payload()}

    return app


app = create_app()


def main() -> None:
    import uvicorn

    settings = load_settings()
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()

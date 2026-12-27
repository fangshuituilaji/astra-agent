from __future__ import annotations

import asyncio
import base64
from contextlib import asynccontextmanager
import hashlib
import logging
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from fastapi import Body, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import __version__
from app.agent import AgentRunner, build_system_prompt
from app.attachments import (
    MAX_IMAGE_BYTES,
    AttachmentError,
    AttachmentStore,
    detect_image_info,
)
from app.background_jobs import BackgroundJobManager
from app.compaction import (
    build_handover_messages,
    calculate_compaction_threshold,
    compute_compaction_metrics,
    load_compaction_config,
    minimum_valid_fixed_tokens,
    save_compaction_config,
    serialize_history_for_compaction,
)
from app.config import (
    PROJECT_ROOT,
    RESOURCE_ROOT,
    Settings,
    clear_deepseek_api_key,
    load_default_permission_mode,
    load_settings,
    normalize_permission_mode,
    save_deepseek_api_key,
    save_default_permission_mode,
    user_attachments_dir,
    user_config_file,
    user_home_dir,
    user_jobs_dir,
    user_mcp_config_file,
    user_sessions_dir,
    web_tools_config_status,
)
from app.context_usage import (
    build_context_usage_snapshot,
    estimate_system_baseline_tokens,
)
from app.mcp import McpManager
from app.model import ModelClient, ModelError
from app.projects import (
    ProjectNotFoundError,
    ProjectStore,
    validate_project_workspace,
)
from app.model_manager import ModelManager, ModelSelection
from app.schemas import (
    PERMISSION_MODE_BYPASS,
    CompactionConfigPayload,
    DefaultPermissionConfigRequest,
    McpImportRequest,
    McpPromptGetRequest,
    McpServerPayload,
    McpServerToggleRequest,
    ModelSelectionRequest,
    PermissionModeRequest,
    SessionCompactRequest,
    SessionRenameRequest,
    SkillToggleRequest,
    TaskCreateRequest,
    TaskSteerRequest,
)
from app.sessions import SessionStore, normalize_workspace_key
from app.skills import SkillManager
from app.subagents import SubAgentManager, SubAgentModelFactory
from app.tasks import (
    SessionNotFoundError,
    TaskAlreadyFinishedError,
    TaskConflictError,
    TaskManager,
    TaskNotFoundError,
)
from app.thinking import ThinkingConfig
from app.tools.base import ToolError
from app.tools.files import resolve_path, resolve_workspace
from app.tools.registry import ToolRegistry, build_default_registry, clone_with_specs


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("myagent.api")

STATIC_DIR = RESOURCE_ROOT / "static"
VERSIONED_STATIC_ASSETS = (
    "vendor/katex/katex.min.css",
    "vendor/katex/katex.min.js",
    "styles.css",
    "markdown.js",
    "app.js",
)
MAX_REQUEST_BYTES = 2 * 1024 * 1024
MAX_ATTACHMENT_REQUEST_BYTES = int(MAX_IMAGE_BYTES * 1.4) + 64 * 1024
MAX_PDF_PREVIEW_BYTES = 100 * 1024 * 1024
PDF_STREAM_CHUNK_BYTES = 256 * 1024
PDF_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$", re.IGNORECASE)
SSE_HEARTBEAT_SECONDS = 15.0


class NoCacheStaticFiles(StaticFiles):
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


def _parse_pdf_range(range_header: str | None, size: int) -> tuple[int, int] | None:
    if range_header is None:
        return None
    match = PDF_RANGE_RE.fullmatch(range_header.strip())
    if not match:
        raise ValueError("非法的 Range 格式。")
    start_text, end_text = match.groups()
    if size <= 0 or (not start_text and not end_text):
        raise ValueError("无法满足的 Range。")
    if not start_text:
        suffix = int(end_text)
        if suffix <= 0:
            raise ValueError("suffix-length 必须大于 0。")
        start = max(0, size - suffix)
        end = size - 1
    else:
        start = int(start_text)
        if start >= size:
            raise ValueError("Range start 越界。")
        end = size - 1 if not end_text else min(int(end_text), size - 1)
        if end < start:
            raise ValueError("Range 区间倒序。")
    return start, end


class WebToolsConfigPayload(BaseModel):
    api_key: str = ""


def create_app(
    settings: Settings | None = None,
    model: ModelClient | None = None,
    registry: ToolRegistry | None = None,
    manager: TaskManager | None = None,
    default_workspace: str | Path | None = None,
    sessions_dir: str | Path | None = None,
    config_file: str | Path | None = None,
    model_manager: ModelManager | None = None,
    attachments_dir: str | Path | None = None,
    jobs_dir: str | Path | None = None,
    global_skills_dir: str | Path | None = None,
    skill_manager: SkillManager | None = None,
    mcp_config_file: str | Path | None = None,
    mcp_manager: McpManager | None = None,
    desktop_bridge: Any = None,
    projects_file: str | Path | None = None,
) -> FastAPI:
    resolved_settings = settings or load_settings()
    tool_registry = registry or build_default_registry()
    resolved_config_file = (
        Path(config_file).resolve() if config_file is not None else user_config_file()
    )
    if projects_file is not None:
        resolved_projects_file = Path(projects_file).resolve()
    elif sessions_dir is not None:
        resolved_projects_file = (
            Path(sessions_dir).resolve().parent / "projects.json"
        )
    else:
        resolved_projects_file = user_home_dir() / "projects.json"
    project_store = ProjectStore(resolved_projects_file)
    if manager is not None:
        task_manager = manager
        task_manager.project_store = project_store
        if not hasattr(task_manager, "active_project_key"):
            task_manager.active_project_key = None
    else:
        store_dir = (
            Path(sessions_dir).resolve()
            if sessions_dir is not None
            else user_sessions_dir()
        )
        task_manager = TaskManager(
            store=SessionStore(store_dir),
            default_permission_provider=lambda: load_default_permission_mode(
                config_file=resolved_config_file
            ),
            project_store=project_store,
        )
    workspace_default = (
        Path(default_workspace).resolve() if default_workspace else PROJECT_ROOT
    )
    resolved_model_manager = model_manager or ModelManager(
        settings=resolved_settings,
        config_file=resolved_config_file,
    )
    resolved_attachments_dir = (
        Path(attachments_dir).resolve()
        if attachments_dir is not None
        else user_attachments_dir()
    )
    resolved_jobs_dir = (
        Path(jobs_dir).resolve()
        if jobs_dir is not None
        else user_jobs_dir()
    )
    resolved_mcp_config_file = (
        Path(mcp_config_file).resolve()
        if mcp_config_file is not None
        else user_mcp_config_file()
    )
    attachment_store = AttachmentStore(resolved_attachments_dir)

    def _resolve_attachments(att_ids: list[str]) -> list[dict[str, Any]] | JSONResponse:
        resolved: list[dict[str, Any]] = []
        for att_id in att_ids:
            info = attachment_store.get_meta(att_id)
            if info is None:
                return JSONResponse(
                    status_code=400,
                    content=_error_detail(f"图片附件不存在或已失效：{att_id}"),
                )
            resolved.append(info.to_dict())
        return resolved

    job_manager = BackgroundJobManager(resolved_jobs_dir)
    resolved_mcp_manager = mcp_manager or McpManager(
        config_file=resolved_mcp_config_file,
        attachment_store=attachment_store,
    )
    subagent_manager = SubAgentManager(
        job_manager=job_manager,
        attachment_store=attachment_store,
        mcp_manager=resolved_mcp_manager,
    )
    resolved_skill_manager = skill_manager or SkillManager(
        config_file=resolved_config_file,
        global_skills_dir=global_skills_dir,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> Any:
        if resolved_model_manager.needs_initial_refresh:
            await resolved_model_manager.refresh()
        if model is None and resolved_model_manager.config_error:
            logger.warning("模型配置缺失或网关未连接，任务提交将被拒绝。")
        await resolved_mcp_manager.startup()
        try:
            yield
        finally:
            await task_manager.stop_all_tasks()
            await subagent_manager.stop_all()
            await job_manager.stop_all()
            await resolved_mcp_manager.shutdown()
            await resolved_model_manager.aclose()

    app = FastAPI(
        title="Astra",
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
    app.state.attachment_store = attachment_store
    app.state.job_manager = job_manager
    app.state.mcp_manager = resolved_mcp_manager
    app.state.subagent_manager = subagent_manager
    app.state.skill_manager = resolved_skill_manager
    app.state.default_workspace = workspace_default
    thinking_config = ThinkingConfig.from_settings(resolved_settings)
    task_registries: dict[str, ToolRegistry] = {}

    async def _ensure_models_initialized() -> None:
        if resolved_model_manager.needs_initial_refresh:
            await resolved_model_manager.refresh()

    @app.middleware("http")
    async def limit_request_body(request: Request, call_next: Any) -> Any:
        limit = (
            MAX_ATTACHMENT_REQUEST_BYTES
            if request.url.path == "/api/attachments"
            else MAX_REQUEST_BYTES
        )
        content_length = request.headers.get("content-length")
        if content_length and content_length.isdigit():
            if int(content_length) > limit:
                return JSONResponse(
                    status_code=413,
                    content=_error_detail(
                        f"请求体超过 {limit // 1024} KB 上限。"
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

    def _session_selection(session_obj: Any) -> ModelSelection:
        raw = getattr(session_obj, "model_selection", None) if session_obj is not None else None
        return resolved_model_manager.resolve_session_selection(raw)

    def _resolve_skills_workspace(
        workspace: str | None = None,
        session_obj: Any = None,
    ) -> str:
        cleaned = (workspace or "").strip()
        if cleaned:
            return cleaned
        target_session = session_obj if session_obj is not None else task_manager.session
        session_ws = (getattr(target_session, "workspace", None) or "").strip()
        if session_ws:
            return session_ws
        return str(app.state.default_workspace)

    def _build_state_payload(session_id: str | None = None) -> dict[str, Any]:
        payload = task_manager.state_payload(session_id=session_id)
        session_obj = (
            task_manager.get_session_by_id(session_id)
            if session_id
            else task_manager.session
        )
        if session_obj is None:
            session_obj = task_manager.session
        sel = _session_selection(session_obj)
        models_info = resolved_model_manager.models_payload(selection=sel)
        context_window, context_window_source = resolved_model_manager.active_context_window(
            selection=sel
        )
        current_task_info = payload.get("task")
        active_registry = None
        if (
            isinstance(current_task_info, dict)
            and payload.get("running")
            and current_task_info.get("task_id") in task_registries
        ):
            active_registry = task_registries[current_task_info["task_id"]]
        if active_registry is None:
            active_registry = resolved_mcp_manager.augment_registry(tool_registry)
        ws_skills = _resolve_skills_workspace(session_obj=session_obj)
        scanned_skills = resolved_skill_manager.scan(ws_skills)
        skills_payload = [skill.to_dict() for skill in scanned_skills]
        prompt_skills = [
            {
                "name": skill.name,
                "description": skill.description,
                "scope": skill.scope,
            }
            for skill in scanned_skills
            if skill.is_active
        ]
        sys_prompt = session_obj.system_prompt or build_system_prompt(
            ws_skills,
            resolved_model_manager.describe_available_models(),
            available_skills=prompt_skills,
            permission_mode=session_obj.permission_mode,
        )
        context_usage = build_context_usage_snapshot(
            messages=session_obj.messages,
            system_prompt=sys_prompt,
            tool_definitions=active_registry.definitions(),
            last_usage=session_obj.last_usage,
            context_window=context_window,
            context_window_source=context_window_source,
            model=models_info.get("model") or "",
            model_display=models_info.get("model_display") or "",
            streaming=bool(payload.get("running")),
        )
        payload.update(
            {
                "version": __version__,
                **models_info,
                "permission_mode": session_obj.permission_mode,
                "default_permission_mode": load_default_permission_mode(
                    config_file=resolved_config_file
                ),
                "context_usage": context_usage,
                "compaction_config": load_compaction_config(config_file=resolved_config_file),
                "tools": active_registry.describe(),
                "skills": skills_payload,
                "mcp_servers": resolved_mcp_manager.list_servers(),
                "jobs": job_manager.list_jobs(),
                "subagents": subagent_manager.list_for_session(session_obj),
                "default_workspace": str(app.state.default_workspace),
                "user_home": str(user_home_dir()),
                "update_capable": bool(desktop_bridge is not None),
                "update_state": (
                    desktop_bridge.get_update_state()
                    if desktop_bridge is not None
                    else {"status": "unsupported", "available": False, "update_capable": False}
                ),
            }
        )
        return payload

    @app.get("/api/state")
    async def get_state(session_id: str | None = Query(default=None)) -> Any:
        await _ensure_models_initialized()
        try:
            return _build_state_payload(session_id=session_id)
        except SessionNotFoundError as exc:
            return JSONResponse(status_code=404, content=_error_detail(str(exc)))

    @app.get("/api/skills")
    async def list_skills(workspace: str | None = Query(default=None)) -> dict[str, Any]:
        ws = _resolve_skills_workspace(workspace=workspace)
        return resolved_skill_manager.skills_payload(ws)

    @app.post("/api/skills/refresh")
    async def refresh_skills(
        workspace: str | None = Query(default=None),
    ) -> dict[str, Any]:
        ws = _resolve_skills_workspace(workspace=workspace)
        return resolved_skill_manager.refresh(ws)

    @app.patch("/api/skills/{name}")
    async def toggle_skill(
        name: str,
        payload: SkillToggleRequest,
        workspace: str | None = Query(default=None),
    ) -> Any:
        ws = _resolve_skills_workspace(workspace=workspace)
        updated, all_skills, err = resolved_skill_manager.set_enabled(
            name, payload.enabled, workspace=ws
        )
        if err == "not_found":
            return JSONResponse(
                status_code=404,
                content=_error_detail(f"技能不存在：{name}"),
            )
        if err:
            return JSONResponse(
                status_code=400,
                content=_error_detail(err),
            )
        return {
            "skill": updated,
            "skills": all_skills,
            "global_dir": str(resolved_skill_manager.global_skills_dir),
            "project_dir": str(resolved_skill_manager.project_skills_dir(ws) or ""),
        }

    @app.get("/api/models")
    async def get_models(
        refresh: bool = Query(default=False),
        session_id: str | None = Query(default=None),
    ) -> Any:
        if refresh or resolved_model_manager.needs_initial_refresh:
            await resolved_model_manager.refresh()
        if session_id:
            target_session = task_manager.get_session_by_id(session_id)
            if target_session is None:
                return JSONResponse(
                    status_code=404,
                    content=_error_detail(f"会话不存在：{session_id}"),
                )
        else:
            target_session = task_manager.session
        return resolved_model_manager.models_payload(
            selection=_session_selection(target_session)
        )

    @app.patch("/api/models/selection")
    async def update_model_selection(payload: ModelSelectionRequest) -> Any:
        if payload.session_id:
            target_session = task_manager.get_session_by_id(payload.session_id)
            if target_session is None:
                return JSONResponse(
                    status_code=404,
                    content=_error_detail(f"会话不存在：{payload.session_id}"),
                )
        else:
            target_session = task_manager.session
        if task_manager.is_session_running(target_session.id):
            return JSONResponse(
                status_code=409,
                content=_error_detail(
                    "当前会话任务运行中，暂不可切换模型。请先停止当前任务，或新建/切换其他会话后再切换模型。"
                ),
            )
        await _ensure_models_initialized()
        base_sel = _session_selection(target_session)
        try:
            updated = resolved_model_manager.compute_updated_selection(
                base_sel,
                main_model=payload.main_model,
                main_source=payload.main_source,
                reasoning_effort=payload.reasoning_effort,
                compaction_mode=payload.compaction_mode,
                compaction_model=payload.compaction_model,
                compaction_source=payload.compaction_source,
                title_mode=payload.title_mode,
                title_model=payload.title_model,
                title_source=payload.title_source,
                persist_default=True,
            )
            task_manager.set_session_model_selection(
                target_session.id if payload.session_id else None,
                updated.to_dict(),
            )
        except TaskConflictError as exc:
            return JSONResponse(status_code=409, content=_error_detail(str(exc)))
        except SessionNotFoundError as exc:
            return JSONResponse(status_code=404, content=_error_detail(str(exc)))
        except ValueError as exc:
            return JSONResponse(status_code=422, content=_error_detail(str(exc)))
        return resolved_model_manager.models_payload(selection=updated)

    @app.post("/api/attachments", status_code=201)
    async def upload_attachment(request: Request) -> Any:
        content_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        raw_filename = unquote(request.headers.get("x-filename") or "")
        body = await request.body()
        if len(body) > MAX_ATTACHMENT_REQUEST_BYTES:
            return JSONResponse(
                status_code=413,
                content=_error_detail(
                    f"单张图片不能超过 {MAX_IMAGE_BYTES // (1024 * 1024)} MB。"
                ),
            )

        if content_type == "application/json":
            try:
                payload = await request.json()
            except ValueError:
                return JSONResponse(status_code=400, content=_error_detail("无效的 JSON 请求体。"))
            if not isinstance(payload, dict):
                return JSONResponse(status_code=400, content=_error_detail("无效的图片上传参数。"))
            raw_filename = str(payload.get("filename") or raw_filename)
            b64 = str(payload.get("data_base64") or "")
            if "," in b64 and b64.startswith("data:"):
                b64 = b64.split(",", 1)[1]
            try:
                data = base64.b64decode(b64, validate=True)
            except (ValueError, TypeError):
                return JSONResponse(status_code=400, content=_error_detail("图片 Base64 数据无效。"))
        else:
            data = body

        try:
            info = attachment_store.save_bytes(data, filename=raw_filename or None)
        except AttachmentError as exc:
            status_code = 413 if exc.code == "image_too_large" else 400
            return JSONResponse(status_code=status_code, content=_error_detail(exc.message))
        return info.to_dict()

    @app.get("/api/attachments/{attachment_id}")
    async def get_attachment(attachment_id: str) -> Any:
        found = attachment_store.get_file(attachment_id)
        if found is None:
            return JSONResponse(status_code=404, content=_error_detail("图片附件不存在。"))
        blob_path, info = found
        return FileResponse(
            path=blob_path,
            media_type=info.mime_type,
            headers={"Cache-Control": "private, max-age=3600"},
        )

    @app.get("/api/workspace/file")
    async def get_workspace_image_file(
        path: str = Query(..., min_length=1, max_length=1000),
        workspace: str | None = Query(default=None),
        session_id: str | None = Query(default=None, max_length=64),
        v: str | None = Query(default=None, max_length=64),
    ) -> Any:
        del v
        target_session = (
            task_manager.get_session_by_id(session_id)
            if session_id
            else task_manager.session
        )
        if session_id and target_session is None:
            return JSONResponse(
                status_code=404,
                content=_error_detail(f"会话不存在：{session_id}"),
            )
        ws_root = (
            (workspace or "").strip()
            or (getattr(target_session, "workspace", "") or "").strip()
            or (task_manager.session.workspace or "").strip()
            or str(app.state.default_workspace)
        )
        allow_outside = (
            getattr(target_session, "permission_mode", "auto") == PERMISSION_MODE_BYPASS
        )
        try:
            target = resolve_path(
                ws_root,
                path,
                allow_outside_workspace=allow_outside,
            )
        except ToolError as exc:
            status_code = 403 if exc.code == "path_outside_workspace" else 400
            return JSONResponse(status_code=status_code, content=_error_detail(exc.message))

        if not os.path.isfile(target):
            return JSONResponse(status_code=404, content=_error_detail("图片文件不存在。"))
        try:
            size = os.path.getsize(target)
            if size > MAX_IMAGE_BYTES:
                return JSONResponse(
                    status_code=413,
                    content=_error_detail(
                        f"图片文件超过 {MAX_IMAGE_BYTES // (1024 * 1024)} MB 上限，无法预览。"
                    ),
                )
            with open(target, "rb") as handle:
                raw_bytes = handle.read(MAX_IMAGE_BYTES + 1)
        except OSError:
            return JSONResponse(status_code=404, content=_error_detail("无法读取图片文件。"))

        if len(raw_bytes) > MAX_IMAGE_BYTES:
            return JSONResponse(
                status_code=413,
                content=_error_detail(
                    f"图片文件超过 {MAX_IMAGE_BYTES // (1024 * 1024)} MB 上限，无法预览。"
                ),
            )

        detected = detect_image_info(raw_bytes[:64])
        if detected is None:
            return JSONResponse(
                status_code=415,
                content=_error_detail("仅支持内嵌预览 PNG/JPEG/WEBP/GIF/BMP 格式的真实图片文件。"),
            )
        mime_type, _ext, _w, _h = detected
        return Response(
            content=raw_bytes,
            media_type=mime_type,
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.get("/api/workspace/pdf")
    async def get_workspace_pdf_file(
        request: Request,
        path: str = Query(..., min_length=1, max_length=1000),
        session_id: str | None = Query(default=None, max_length=64),
        v: str | None = Query(default=None, max_length=64),
    ) -> Any:
        del v
        target_session = (
            task_manager.get_session_by_id(session_id)
            if session_id
            else task_manager.session
        )
        if session_id and target_session is None:
            return JSONResponse(
                status_code=404,
                content=_error_detail(f"会话不存在：{session_id}"),
            )
        ws_root = (
            (getattr(target_session, "workspace", "") or "").strip()
            or (getattr(task_manager.session, "workspace", "") or "").strip()
            or str(app.state.default_workspace)
        )
        allow_outside = (
            getattr(target_session, "permission_mode", "auto") == PERMISSION_MODE_BYPASS
        )
        try:
            target = resolve_path(
                ws_root,
                path,
                allow_outside_workspace=allow_outside,
            )
        except ToolError as exc:
            status_code = 403 if exc.code == "path_outside_workspace" else 400
            return JSONResponse(status_code=status_code, content=_error_detail(exc.message))

        if not os.path.isfile(target):
            return JSONResponse(status_code=404, content=_error_detail("PDF 文件不存在。"))
        base_headers = {
            "Content-Type": "application/pdf",
            "Accept-Ranges": "bytes",
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0",
            "X-Content-Type-Options": "nosniff",
        }
        try:
            size = os.path.getsize(target)
            if size > MAX_PDF_PREVIEW_BYTES:
                return JSONResponse(
                    status_code=413,
                    content=_error_detail(
                        f"PDF 文件超过 {MAX_PDF_PREVIEW_BYTES // (1024 * 1024)} MB 上限，无法预览。"
                    ),
                )
            with open(target, "rb") as handle:
                magic = handle.read(5)
        except OSError:
            return JSONResponse(status_code=404, content=_error_detail("无法读取 PDF 文件。"))
        if magic != b"%PDF-":
            return JSONResponse(
                status_code=415,
                content=_error_detail("目标文件不是有效的 PDF 文件。"),
            )

        try:
            byte_range = _parse_pdf_range(request.headers.get("range"), size)
        except ValueError:
            return JSONResponse(
                status_code=416,
                content=_error_detail("无法满足或非法的 Range 请求。"),
                headers={
                    **base_headers,
                    "Content-Range": f"bytes */{size}",
                },
            )

        status_code = 200
        if byte_range is None:
            start, end = 0, size - 1
        else:
            start, end = byte_range
            status_code = 206
        content_length = end - start + 1
        response_headers = dict(base_headers)
        response_headers["Content-Length"] = str(content_length)
        if status_code == 206:
            response_headers["Content-Range"] = f"bytes {start}-{end}/{size}"

        def _iter_pdf_bytes() -> Any:
            handle = open(target, "rb")
            try:
                handle.seek(start)
                remaining = content_length
                while remaining > 0:
                    chunk = handle.read(min(PDF_STREAM_CHUNK_BYTES, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk
            finally:
                handle.close()

        return StreamingResponse(
            _iter_pdf_bytes(),
            status_code=status_code,
            headers=response_headers,
            media_type="application/pdf",
        )

    def _mcp_error_response(exc: Exception) -> JSONResponse:
        if isinstance(exc, KeyError):
            return JSONResponse(status_code=404, content=_error_detail(str(exc)))
        return JSONResponse(
            status_code=422,
            content=_error_detail(resolved_mcp_manager.sanitize_text(str(exc))),
        )

    @app.get("/api/mcp")
    async def list_mcp_servers() -> dict[str, Any]:
        return resolved_mcp_manager.state_payload()

    @app.post("/api/mcp/servers", status_code=201)
    async def create_mcp_server(payload: McpServerPayload) -> Any:
        server_id = (payload.server_id or "").strip()
        if not server_id:
            return JSONResponse(status_code=422, content=_error_detail("server_id 不能为空。"))
        raw_entry = payload.model_dump(exclude={"server_id"}, exclude_unset=True)
        try:
            server = await resolved_mcp_manager.upsert_server(
                server_id, raw_entry, must_exist=False
            )
        except FileExistsError as exc:
            return JSONResponse(status_code=409, content=_error_detail(str(exc)))
        except ValueError as exc:
            return _mcp_error_response(exc)
        return {"server": server, **resolved_mcp_manager.state_payload()}

    @app.put("/api/mcp/servers/{server_id}")
    async def update_mcp_server(server_id: str, payload: McpServerPayload) -> Any:
        raw_entry = payload.model_dump(exclude={"server_id"}, exclude_unset=True)
        try:
            server = await resolved_mcp_manager.upsert_server(
                server_id, raw_entry, must_exist=True
            )
        except (KeyError, ValueError) as exc:
            return _mcp_error_response(exc)
        return {"server": server, **resolved_mcp_manager.state_payload()}

    @app.delete("/api/mcp/servers/{server_id}")
    async def delete_mcp_server(server_id: str) -> Any:
        try:
            await resolved_mcp_manager.delete_server(server_id)
        except KeyError as exc:
            return _mcp_error_response(exc)
        return {"ok": True, **resolved_mcp_manager.state_payload()}

    @app.patch("/api/mcp/servers/{server_id}/toggle")
    async def toggle_mcp_server(
        server_id: str, payload: McpServerToggleRequest
    ) -> Any:
        try:
            server = await resolved_mcp_manager.toggle_server(server_id, payload.enabled)
        except (KeyError, ValueError) as exc:
            return _mcp_error_response(exc)
        return {"server": server, **resolved_mcp_manager.state_payload()}

    @app.post("/api/mcp/servers/{server_id}/reconnect")
    async def reconnect_mcp_server(server_id: str) -> Any:
        try:
            server = await resolved_mcp_manager.reconnect_server(server_id)
        except (KeyError, ValueError) as exc:
            return _mcp_error_response(exc)
        return {"server": server, **resolved_mcp_manager.state_payload()}

    @app.post("/api/mcp/import")
    async def import_mcp_servers(payload: McpImportRequest) -> Any:
        servers_dict = payload.mcpServers
        if servers_dict is None and payload.raw_json:
            import json as _json

            try:
                parsed = _json.loads(payload.raw_json)
            except ValueError as exc:
                return JSONResponse(
                    status_code=422,
                    content=_error_detail(f"导入 JSON 解析失败：{exc}"),
                )
            if isinstance(parsed, dict) and isinstance(parsed.get("mcpServers"), dict):
                servers_dict = parsed["mcpServers"]
            elif isinstance(parsed, dict):
                servers_dict = parsed
        if not isinstance(servers_dict, dict):
            return JSONResponse(
                status_code=422,
                content=_error_detail("请提供有效的 mcpServers JSON 对象。"),
            )
        if not servers_dict:
            return JSONResponse(
                status_code=422,
                content=_error_detail(
                    '导入的 mcpServers 不能为空对象，请按 {"mcpServers": {"服务名": {"command": "...", "args": [...]}}} 格式粘贴。'
                ),
            )
        if any(not isinstance(val, dict) for val in servers_dict.values()):
            if any(k in servers_dict for k in ("command", "url", "transport", "type")):
                return JSONResponse(
                    status_code=422,
                    content=_error_detail(
                        '导入 JSON 缺少服务名称外层，请按 {"mcpServers": {"服务名": {"command": "...", "args": [...]}}} 格式粘贴，或点「+ 添加 MCP」填写。'
                    ),
                )
            if any(k in servers_dict for k in ("entry", "lang", "name")):
                return JSONResponse(
                    status_code=422,
                    content=_error_detail(
                        '该 JSON 不是标准 mcpServers 配置（检测到项目清单字段如 name/entry/lang）。请改用 {"mcpServers": {"服务名": {"command": "...", "args": [...]}}} 格式，或点「+ 添加 MCP」手动填写启动命令、参数与工作目录。'
                    ),
                )
            return JSONResponse(
                status_code=422,
                content=_error_detail(
                    '导入 JSON 格式不正确：mcpServers 下每个服务的值必须是配置对象，例如 {"mcpServers": {"Deepseek MCP": {"command": "python", "args": ["-m", "deepseek_mcp"]}}}。'
                ),
            )
        try:
            imported = await resolved_mcp_manager.import_servers(
                servers_dict, overwrite=payload.overwrite
            )
        except ValueError as exc:
            return _mcp_error_response(exc)
        return {"imported": imported, **resolved_mcp_manager.state_payload()}

    @app.post("/api/mcp/servers/{server_id}/prompts/{prompt_name}")
    async def get_mcp_prompt(
        server_id: str,
        prompt_name: str,
        payload: McpPromptGetRequest | None = Body(default=None),
    ) -> Any:
        args = payload.arguments if payload is not None else {}
        try:
            return await resolved_mcp_manager.get_prompt(
                server_id=server_id,
                prompt_name=prompt_name,
                arguments=args,
            )
        except KeyError as exc:
            return JSONResponse(status_code=404, content=_error_detail(str(exc)))
        except ToolError as exc:
            status_code = (
                503
                if exc.code in ("mcp_unavailable", "mcp_server_disabled")
                else 400
            )
            return JSONResponse(status_code=status_code, content=_error_detail(exc.message))

    @app.get("/api/jobs")
    async def list_jobs() -> dict[str, Any]:
        return {"jobs": job_manager.list_jobs()}

    @app.get("/api/jobs/{job_id}/log")
    async def get_job_log(
        job_id: str,
        tail_lines: int = Query(default=120, ge=1, le=1000),
        offset: int | None = Query(default=None, ge=0),
    ) -> Any:
        job = job_manager.get(job_id)
        if job is None:
            return JSONResponse(status_code=404, content=_error_detail(f"后台任务不存在：{job_id}"))
        log_info = job_manager.read_log(job_id, tail_lines=tail_lines, offset=offset)
        return {
            "job": job.snapshot(),
            **log_info,
        }

    @app.post("/api/jobs/{job_id}/stop")
    async def stop_job(job_id: str) -> Any:
        try:
            job = await job_manager.stop(job_id)
        except KeyError as exc:
            return JSONResponse(status_code=404, content=_error_detail(str(exc)))
        return {
            "job": job.snapshot(),
            "jobs": job_manager.list_jobs(),
        }

    @app.get("/api/subagents")
    async def list_subagents(session_id: str | None = Query(default=None)) -> Any:
        if session_id:
            target_session = task_manager.get_session_by_id(session_id)
            if target_session is None:
                return JSONResponse(
                    status_code=404,
                    content=_error_detail(f"会话不存在：{session_id}"),
                )
        else:
            target_session = task_manager.session
        current_task = task_manager.get_session_task(target_session.id)
        return {
            "subagents": subagent_manager.list_for_session(target_session),
            "task_id": current_task.id if current_task is not None else None,
            "task_status": current_task.state.value if current_task is not None else None,
        }

    @app.get("/api/subagents/{subagent_id}")
    async def get_subagent_detail(
        subagent_id: str, session_id: str | None = Query(default=None)
    ) -> Any:
        target_session = (
            task_manager.get_session_by_id(session_id)
            if session_id
            else task_manager.session
        )
        detail = subagent_manager.get_detail(subagent_id, session=target_session)
        if detail is None:
            return JSONResponse(
                status_code=404,
                content=_error_detail(f"子 Agent 不存在：{subagent_id}"),
            )
        return {"subagent": detail}

    @app.get("/api/sessions")
    async def list_sessions() -> dict[str, Any]:
        return task_manager.list_sessions_payload()

    @app.get("/api/projects")
    async def list_projects() -> dict[str, Any]:
        return task_manager.list_projects_payload()

    @app.post("/api/projects")
    async def add_project(payload: dict[str, Any] | None = Body(default=None)) -> Any:
        if payload is None or not isinstance(payload, dict):
            return JSONResponse(
                status_code=400,
                content=_error_detail("请求体必须是包含工作目录的 JSON 对象。"),
            )
        try:
            workspace = validate_project_workspace(payload.get("workspace"))
            project = project_store.add(workspace)
        except ValueError as exc:
            return JSONResponse(status_code=400, content=_error_detail(str(exc)))
        projects_payload = task_manager.list_projects_payload()
        merged_project = next(
            (
                item
                for item in projects_payload["projects"]
                if item["workspace_key"] == project["workspace_key"]
            ),
            {**project, "sessions": []},
        )
        return {
            "ok": True,
            "project": merged_project,
            **projects_payload,
        }

    @app.post("/api/projects/select")
    async def select_project(payload: dict[str, Any] | None = Body(default=None)) -> Any:
        if payload is None or not isinstance(payload, dict):
            return JSONResponse(
                status_code=400,
                content=_error_detail("请求体必须是包含项目目录或键的 JSON 对象。"),
            )
        raw_key = payload.get("workspace_key")
        raw_workspace = payload.get("workspace")
        if raw_key is not None and not isinstance(raw_key, str):
            return JSONResponse(
                status_code=400, content=_error_detail("项目键 workspace_key 必须是字符串。")
            )
        if raw_workspace is not None and not isinstance(raw_workspace, str):
            return JSONResponse(
                status_code=400, content=_error_detail("项目工作目录 workspace 必须是字符串。")
            )
        workspace_key = normalize_workspace_key(raw_key or "")
        workspace = (raw_workspace or "").strip()
        if not workspace_key and not workspace:
            return JSONResponse(
                status_code=400,
                content=_error_detail("请选择要打开的项目工作目录。"),
            )
        try:
            task_manager.select_project(
                workspace_key=workspace_key or None,
                workspace=workspace or None,
            )
        except ValueError as exc:
            return JSONResponse(status_code=400, content=_error_detail(str(exc)))
        except ProjectNotFoundError as exc:
            return JSONResponse(status_code=404, content=_error_detail(str(exc)))
        except TaskConflictError as exc:
            return JSONResponse(status_code=409, content=_error_detail(str(exc)))
        return {"ok": True, **_build_state_payload()}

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
        except TaskConflictError as exc:
            return JSONResponse(status_code=409, content=_error_detail(str(exc)))
        except SessionNotFoundError as exc:
            return JSONResponse(status_code=404, content=_error_detail(str(exc)))
        except ValueError as exc:
            return JSONResponse(status_code=422, content=_error_detail(str(exc)))
        return {
            "session": summary,
            **task_manager.list_sessions_payload(),
        }

    @app.patch("/api/sessions/{session_id}/permission")
    async def set_session_permission(
        session_id: str, payload: PermissionModeRequest
    ) -> Any:
        if task_manager.get_session_by_id(session_id) is None:
            return JSONResponse(
                status_code=404,
                content=_error_detail(f"会话不存在：{session_id}"),
            )
        if payload.permission_mode == PERMISSION_MODE_BYPASS and not payload.confirmed:
            return JSONResponse(
                status_code=422,
                content=_error_detail("切换到 Bypass Permission 无限制模式需要先完成二次确认。"),
            )
        try:
            updated = task_manager.set_session_permission_mode(
                session_id,
                payload.permission_mode,
            )
        except TaskConflictError as exc:
            return JSONResponse(status_code=409, content=_error_detail(str(exc)))
        except SessionNotFoundError as exc:
            return JSONResponse(status_code=404, content=_error_detail(str(exc)))
        except ValueError as exc:
            return JSONResponse(status_code=422, content=_error_detail(str(exc)))
        return {
            "session": updated.summary(),
            "session_id": updated.id,
            "permission_mode": updated.permission_mode,
            "default_permission_mode": load_default_permission_mode(
                config_file=resolved_config_file
            ),
        }

    @app.get("/api/permissions/default")
    async def get_default_permission() -> dict[str, Any]:
        return {
            "default_permission_mode": load_default_permission_mode(
                config_file=resolved_config_file
            )
        }

    @app.put("/api/permissions/default")
    async def update_default_permission(payload: DefaultPermissionConfigRequest) -> Any:
        if (
            payload.default_permission_mode == PERMISSION_MODE_BYPASS
            and not payload.confirmed
        ):
            return JSONResponse(
                status_code=422,
                content=_error_detail("将新会话默认权限模式设为 Bypass Permission 需要先完成二次确认。"),
            )
        try:
            saved = save_default_permission_mode(
                payload.default_permission_mode,
                config_file=resolved_config_file,
            )
        except ValueError as exc:
            return JSONResponse(status_code=422, content=_error_detail(str(exc)))
        task_manager.sync_untouched_draft_permission(saved)
        return {"default_permission_mode": saved}

    @app.get("/api/compaction/config")
    async def get_compaction_config() -> dict[str, Any]:
        return {
            "compaction_config": load_compaction_config(config_file=resolved_config_file)
        }

    @app.put("/api/compaction/config")
    async def update_compaction_config(payload: CompactionConfigPayload) -> Any:
        if payload.mode == "ratio" and not (10 <= payload.ratio_percent <= 95):
            return JSONResponse(
                status_code=422,
                content=_error_detail("窗口比例必须在 10% 到 95% 之间。"),
            )
        ws_skills = _resolve_skills_workspace(session_obj=task_manager.session)
        active_registry = resolved_mcp_manager.augment_registry(tool_registry)
        sys_prompt = task_manager.session.system_prompt or build_system_prompt(
            ws_skills,
            resolved_model_manager.describe_available_models(),
            available_skills=resolved_skill_manager.prompt_index(ws_skills),
            permission_mode=task_manager.session.permission_mode,
        )
        baseline = estimate_system_baseline_tokens(sys_prompt, active_registry.definitions())
        min_required = minimum_valid_fixed_tokens(baseline)
        sel = _session_selection(task_manager.session)
        context_window, _src = resolved_model_manager.active_context_window(selection=sel)
        if payload.enabled:
            if payload.mode == "tokens" and payload.max_tokens < min_required:
                return JSONResponse(
                    status_code=422,
                    content=_error_detail(
                        f"固定压缩阈值（{payload.max_tokens} tokens）过低：当前系统提示词与工具定义本身已占约 "
                        f"{baseline} tokens，请至少设为 {min_required} 以上（推荐 32K–512K）。"
                    ),
                )
            if payload.mode == "ratio":
                effective = calculate_compaction_threshold(context_window, payload.model_dump())
                if effective < min_required:
                    return JSONResponse(
                        status_code=422,
                        content=_error_detail(
                            f"窗口比例 {payload.ratio_percent}%（约 {effective} tokens）低于最小安全阈值 "
                            f"{min_required} tokens（基础系统与工具占用约 {baseline} tokens），请调高比例。"
                        ),
                    )
        saved = save_compaction_config(
            payload.model_dump(),
            config_file=resolved_config_file,
        )
        return {"compaction_config": saved}

    @app.get("/api/web-tools/config")
    async def get_web_tools_config() -> dict[str, Any]:
        return web_tools_config_status()

    @app.put("/api/web-tools/config")
    async def update_web_tools_config(payload: WebToolsConfigPayload) -> Any:
        try:
            save_deepseek_api_key(payload.api_key)
        except ValueError as exc:
            return JSONResponse(status_code=422, content=_error_detail(str(exc)))
        except OSError:
            return JSONResponse(
                status_code=500,
                content=_error_detail("写入 ~/.astra/.env 失败，请检查文件权限。"),
            )
        return web_tools_config_status()

    @app.delete("/api/web-tools/config")
    async def delete_web_tools_config() -> Any:
        try:
            clear_deepseek_api_key()
        except OSError:
            return JSONResponse(
                status_code=500,
                content=_error_detail("更新 ~/.astra/.env 失败，请检查文件权限。"),
            )
        return web_tools_config_status()

    @app.post("/api/sessions/{session_id}/compact")
    async def compact_session(
        session_id: str,
        payload: SessionCompactRequest | None = Body(default=None),
    ) -> Any:
        session_obj = task_manager.get_session_by_id(session_id)
        if session_obj is None:
            return JSONResponse(status_code=404, content=_error_detail(f"会话不存在：{session_id}"))
        if task_manager.is_session_running(session_obj.id):
            return JSONResponse(
                status_code=409,
                content=_error_detail("任务运行中暂不支持手动 /compact，请等待本轮结束或先停止任务。"),
            )
        if not session_obj.messages:
            return JSONResponse(
                status_code=422,
                content=_error_detail("当前会话暂无可压缩的对话历史。"),
            )

        if not task_manager.begin_session_compaction(session_obj.id):
            return JSONResponse(
                status_code=409,
                content=_error_detail("当前会话正在压缩上下文，请稍候。"),
            )

        try:
            sel = _session_selection(session_obj)
            active_model = app.state.model
            if active_model is None:
                await _ensure_models_initialized()
                sel = _session_selection(session_obj)
                try:
                    active_model = resolved_model_manager.build_client(selection=sel)
                except ModelError as exc:
                    return JSONResponse(status_code=503, content=_error_detail(exc.message))

            compact_fn = getattr(active_model, "compact_history", None)
            if not callable(compact_fn):
                return JSONResponse(
                    status_code=422,
                    content=_error_detail("当前模型客户端不支持上下文压缩。"),
                )

            extra_instructions = (payload.instructions if payload is not None else None) or None
            prior_messages = list(session_obj.messages)
            payload_text = serialize_history_for_compaction(
                prior_messages,
                extra_instructions=extra_instructions,
            )
            if not payload_text:
                return JSONResponse(
                    status_code=422,
                    content=_error_detail("当前会话暂无可压缩的对话内容。"),
                )

            try:
                summary_text = await compact_fn(
                    payload_text,
                    extra_instructions=extra_instructions,
                )
            except ModelError as exc:
                return JSONResponse(status_code=422, content=_error_detail(exc.message))

            models_info = resolved_model_manager.models_payload(selection=sel)
            context_window, context_window_source = resolved_model_manager.active_context_window(
                selection=sel
            )
            active_registry = resolved_mcp_manager.augment_registry(tool_registry)
            system_prompt = session_obj.system_prompt or ""
            new_messages = build_handover_messages(summary_text, continue_mode=False)
            meta, after_snap = compute_compaction_metrics(
                before_messages=prior_messages,
                after_messages=new_messages,
                system_prompt=system_prompt,
                tool_definitions=active_registry.definitions(),
                before_last_usage=session_obj.last_usage,
                context_window=context_window,
                context_window_source=context_window_source,
                model=models_info.get("model") or "",
                model_display=models_info.get("model_display") or "",
                summary_text=summary_text,
            )
            session_obj.messages = new_messages
            session_obj.last_usage = None
            session_obj.compaction_epoch = (
                int(getattr(session_obj, "compaction_epoch", 0) or 0) + 1
            )
            summary_display = resolved_model_manager.active_compaction_display(selection=sel)
            comp_record = session_obj.record_compaction(
                before_tokens=meta["before_tokens"],
                after_tokens=meta["after_tokens"],
                freed_percent=meta["freed_percent"],
                compressed_message_count=meta["compressed_message_count"],
                summary=summary_text,
                summary_model=summary_display,
                trigger="manual",
            )
            return {
                "compaction": comp_record,
                "context_usage": after_snap,
                "session": session_obj.summary(),
            }
        finally:
            task_manager.end_session_compaction(session_obj.id)

    @app.delete("/api/sessions/{session_id}")
    async def delete_session(session_id: str) -> Any:
        try:
            task_manager.delete_session(session_id)
        except TaskConflictError as exc:
            return JSONResponse(status_code=409, content=_error_detail(str(exc)))
        except SessionNotFoundError as exc:
            return JSONResponse(status_code=404, content=_error_detail(str(exc)))
        return _build_state_payload()

    async def _submit_task(payload: TaskCreateRequest, *, internal: bool = False) -> Any:
        try:
            peeked_session = task_manager.peek_target_session(
                session_id=payload.session_id,
                create_new_session=payload.new_session,
            )
        except SessionNotFoundError as exc:
            return JSONResponse(
                status_code=404,
                content=_error_detail(str(exc)),
            )
        task_selection = _session_selection(peeked_session)

        active_model = app.state.model
        if active_model is None:
            await _ensure_models_initialized()
            task_selection = _session_selection(peeked_session)
            try:
                active_model = resolved_model_manager.build_client(
                    selection=task_selection
                )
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

        resolved_attachments = _resolve_attachments(payload.attachments)
        if isinstance(resolved_attachments, JSONResponse):
            return resolved_attachments

        try:
            task = task_manager.create_task(
                payload.prompt,
                workspace,
                attachments=resolved_attachments,
                session_id=payload.session_id,
                create_new_session=payload.new_session,
                internal=internal,
            )
        except SessionNotFoundError as exc:
            return JSONResponse(
                status_code=404,
                content=_error_detail(str(exc)),
            )
        except TaskConflictError as exc:
            return JSONResponse(
                status_code=409,
                content=_error_detail(str(exc)),
            )

        task_session = task_manager.get_task_session(task)
        task_permission_mode = normalize_permission_mode(task_session.permission_mode)
        if task_session.model_selection is None and task_selection.main_model:
            task_session.model_selection = task_selection.to_dict()
            task_session.save()

        subagent_model_factory: SubAgentModelFactory
        if app.state.model is not None:
            injected_factory = getattr(app.state.model, "build_subagent_client", None)
            if callable(injected_factory):
                subagent_model_factory = injected_factory
            else:
                model_label_snap = resolved_model_manager.active_model_label(
                    selection=task_selection
                )

                def _injected_subagent_factory(
                    requested_model: str | None,
                    requested_effort: str | None,
                ) -> tuple[ModelClient, dict[str, Any]]:
                    label = (requested_model or "").strip() or model_label_snap
                    return app.state.model, {
                        "model": label,
                        "model_display": label,
                        "model_source": "direct",
                        "reasoning_effort": (
                            (requested_effort or "").strip().lower() or None
                        ),
                    }

                subagent_model_factory = _injected_subagent_factory
        else:
            snapshot_main_key = (
                f"{task_selection.main_source}::{task_selection.main_model}"
                if task_selection.main_source and task_selection.main_model
                else task_selection.main_model
            )
            snapshot_effort = task_selection.reasoning_effort

            def _snapshot_subagent_factory(
                requested_model: str | None,
                requested_effort: str | None,
            ) -> tuple[ModelClient, dict[str, Any]]:
                cleaned_model = (requested_model or "").strip() or None
                cleaned_effort = (requested_effort or "").strip().lower() or None
                if cleaned_model is None:
                    return resolved_model_manager.build_subagent_client(
                        snapshot_main_key,
                        cleaned_effort or snapshot_effort,
                    )
                return resolved_model_manager.build_subagent_client(
                    cleaned_model,
                    cleaned_effort,
                )

            subagent_model_factory = _snapshot_subagent_factory

        context_window, context_window_source = resolved_model_manager.active_context_window(
            selection=task_selection
        )
        mcp_specs = resolved_mcp_manager.active_tool_specs()
        task_registry = clone_with_specs(tool_registry, mcp_specs)
        subagent_snapshot_registry = subagent_manager.build_registry(task_registry)
        task_registries[task.id] = task_registry
        if len(task_registries) > 200:
            for old_tid in list(task_registries)[:-200]:
                task_registries.pop(old_tid, None)
        runner = AgentRunner(
            task=task,
            session=task_session,
            model=active_model,
            registry=task_registry,
            thinking_config=thinking_config,
            on_auto_title=task_manager.apply_auto_title,
            job_manager=job_manager,
            attachment_store=attachment_store,
            subagent_manager=subagent_manager,
            subagent_model_factory=subagent_model_factory,
            skill_manager=resolved_skill_manager,
            subagent_registry=subagent_snapshot_registry,
            available_models=resolved_model_manager.describe_available_models(),
            context_window=context_window,
            context_window_source=context_window_source,
            model_label=resolved_model_manager.active_model_label(selection=task_selection),
            model_display=resolved_model_manager.active_model_display(selection=task_selection),
            compaction_config=load_compaction_config(config_file=resolved_config_file),
            summary_model_display=resolved_model_manager.active_compaction_display(selection=task_selection),
            permission_mode=task_permission_mode,
        )
        task_manager.start_runner(task, runner.run())
        return {
            "task_id": task.id,
            "status": task.state.value,
            "session": task_session.summary(),
            "attachments": resolved_attachments,
        }

    @app.post("/api/tasks", status_code=202)
    async def create_task(payload: TaskCreateRequest) -> Any:
        return await _submit_task(payload, internal=False)

    def _format_background_subagent_notification(record: Any) -> str:
        if record.status == "completed":
            result = str(record.result or "").strip() or "（子 Agent 未返回文本内容）"
            return (
                "【后台子 Agent 完成通知】\n"
                f"子 Agent：{record.name}（{record.subagent_id}）\n"
                "状态：已完成\n"
                f"最终输出：\n{result}\n\n"
                "请基于以上结果继续完成当前任务，并直接向用户给出后续回复；不要重复派发同一子任务。"
            )
        error = str(record.error or "子 Agent 执行失败。").strip()
        return (
            "【后台子 Agent 失败通知】\n"
            f"子 Agent：{record.name}（{record.subagent_id}）\n"
            "状态：执行失败\n"
            f"错误：{error}\n\n"
            "请向用户说明失败情况，并根据需要决定后续处理；不要伪造成功结果。"
        )

    wake_locks: dict[str, asyncio.Lock] = {}

    async def _deliver_background_subagent_finished(
        record: Any,
        parent_task: Any,
        session: Any,
    ) -> None:
        session_id = record.session_id or session.id
        message = _format_background_subagent_notification(record)
        for _attempt in range(2):
            current_task = task_manager.get_session_task(session_id)
            if (
                current_task is not None
                and not current_task.state.is_terminal
                and not current_task.stop_requested
            ):
                current_task.enqueue_notification(message)
                return
            target_session = task_manager.get_session_by_id(session_id)
            if target_session is None:
                logger.info(
                    "后台子 Agent 完成但会话已不存在，跳过自动续跑 session=%s",
                    session_id,
                )
                return
            workspace = record.workspace or target_session.workspace
            if not workspace:
                logger.warning(
                    "后台子 Agent 完成但会话缺少工作目录，跳过自动续跑 session=%s",
                    session_id,
                )
                return
            payload = TaskCreateRequest.model_construct(
                prompt=message,
                workspace=workspace,
                attachments=[],
                session_id=session_id,
                new_session=False,
            )
            response = await _submit_task(payload, internal=True)
            if not isinstance(response, JSONResponse):
                return
        logger.warning(
            "后台子 Agent 完成但自动续跑失败 session=%s subagent=%s",
            session_id,
            record.subagent_id,
        )

    async def _handle_background_subagent_finished(
        record: Any,
        parent_task: Any,
        session: Any,
    ) -> None:
        if not record.background or record.status not in ("completed", "failed"):
            return
        if parent_task.stop_requested:
            return
        session_id = record.session_id or session.id
        lock = wake_locks.setdefault(session_id, asyncio.Lock())
        async with lock:
            await _deliver_background_subagent_finished(record, parent_task, session)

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

    @app.post("/api/tasks/{task_id}/steer", status_code=202)
    async def steer_task(task_id: str, payload: TaskSteerRequest) -> Any:
        resolved_attachments = _resolve_attachments(payload.attachments)
        if isinstance(resolved_attachments, JSONResponse):
            return resolved_attachments
        try:
            task, steer = await task_manager.steer_task(
                task_id,
                payload.prompt,
                attachments=resolved_attachments,
            )
        except TaskNotFoundError as exc:
            return JSONResponse(status_code=404, content=_error_detail(str(exc)))
        except TaskAlreadyFinishedError as exc:
            return JSONResponse(
                status_code=409,
                content={"detail": str(exc), "code": "task_finished"},
            )
        return {
            "task_id": task.id,
            "steer_id": steer.id,
            "status": task.state.value,
            "attachments": resolved_attachments,
        }

    @app.post("/api/tasks/{task_id}/stop")
    async def stop_task(task_id: str) -> Any:
        try:
            task = await task_manager.stop_task(task_id)
        except TaskNotFoundError as exc:
            return JSONResponse(status_code=404, content=_error_detail(str(exc)))
        await subagent_manager.stop_for_session(task.session_id)
        return {
            "task_id": task.id,
            "status": task.state.value,
            "stop_requested": task.stop_requested,
        }

    @app.post("/api/session/new")
    async def new_session(payload: dict[str, Any] | None = Body(default=None)) -> Any:
        workspace: str | None = None
        if isinstance(payload, dict):
            raw_workspace = payload.get("workspace")
            if raw_workspace is not None:
                if not isinstance(raw_workspace, str):
                    return JSONResponse(
                        status_code=400,
                        content=_error_detail("工作目录必须是字符串。"),
                    )
                cleaned = raw_workspace.strip()
                if cleaned:
                    try:
                        workspace = resolve_workspace(cleaned)
                    except ToolError as exc:
                        return JSONResponse(
                            status_code=400,
                            content=_error_detail(exc.message),
                        )
        try:
            task_manager.reset_session(workspace=workspace)
        except TaskConflictError as exc:
            return JSONResponse(status_code=409, content=_error_detail(str(exc)))
        return {"ok": True, **_build_state_payload()}

    subagent_manager.background_finished_handler = _handle_background_subagent_finished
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

"""桌面启动器：把本地服务装进原生窗口。"""

from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import uvicorn

from app.config import (
    Settings,
    data_root,
    load_settings,
    load_user_config,
    migrate_legacy_user_files,
    resource_root,
    update_user_config,
    user_home_dir,
)


WINDOW_TITLE = "Astra"
WINDOW_BACKGROUND = "#f5f6f8"
MIN_WINDOW_WIDTH = 1024
MIN_WINDOW_HEIGHT = 640
WINDOW_WIDTH_RATIO = 0.8
WINDOW_HEIGHT_RATIO = 0.8
DEFAULT_SCREEN_SIZE = (1600, 1000)
STARTUP_TIMEOUT_SECONDS = 20.0
READY_POLL_INTERVAL_SECONDS = 0.1
SERVER_STOP_TIMEOUT_SECONDS = 5.0

logger = logging.getLogger("astra.desktop")


def desktop_gui_backend(sys_platform: str = sys.platform) -> str:
    """Windows 固定使用 WebView2，macOS 固定使用系统 WKWebView。"""
    backends = {"win32": "edgechromium", "darwin": "cocoa"}
    try:
        return backends[sys_platform]
    except KeyError as exc:
        raise ValueError(f"暂不支持的桌面平台：{sys_platform}") from exc


def user_data_root() -> Path:
    """返回用户数据根目录，默认 ~/.astra。"""
    return user_home_dir()


@dataclass(frozen=True)
class DesktopPaths:
    data_dir: Path
    config_file: Path
    log_file: Path
    webview_storage: Path
    env_file: Path | None = None
    sessions_dir: Path | None = None

    @property
    def resolved_env_file(self) -> Path:
        return self.env_file or (self.data_dir / ".env")

    @property
    def resolved_sessions_dir(self) -> Path:
        return self.sessions_dir or (self.data_dir / "sessions")


def desktop_paths(root: Path | None = None) -> DesktopPaths:
    base = root or user_data_root()
    return DesktopPaths(
        data_dir=base,
        config_file=base / "config.json",
        log_file=base / "logs" / "astra.log",
        webview_storage=base / "webview",
        env_file=base / ".env",
        sessions_dir=base / "sessions",
    )


def load_saved_workspace(config_file: Path) -> str | None:
    """读取上次选择的工作目录；配置缺失、损坏或目录不存在时返回 None。"""
    payload = load_user_config(config_file)
    value = payload.get("workspace")
    if not isinstance(value, str) or not value.strip():
        return None
    candidate = Path(value).expanduser()
    if not candidate.is_dir():
        return None
    return str(candidate.resolve())


def save_workspace(config_file: Path, workspace: str | Path) -> str:
    """保存工作目录并返回规范化后的绝对路径（保留其他配置字段）。"""
    resolved = Path(workspace).expanduser().resolve()
    update_user_config({"workspace": str(resolved)}, config_file)
    return str(resolved)


def compute_window_size(screen_width: int, screen_height: int) -> tuple[int, int]:
    """按屏幕尺寸计算默认窗口大小，保证不低于最小尺寸。"""
    width = max(MIN_WINDOW_WIDTH, min(int(screen_width * WINDOW_WIDTH_RATIO), screen_width))
    height = max(
        MIN_WINDOW_HEIGHT, min(int(screen_height * WINDOW_HEIGHT_RATIO), screen_height)
    )
    return width, height


def primary_screen_size(webview_module: Any) -> tuple[int, int]:
    """读取主屏可用区域尺寸；任何异常都回退到保守的默认值。"""
    try:
        screens = list(getattr(webview_module, "screens", None) or [])
        if screens:
            primary = next(
                (
                    screen
                    for screen in screens
                    if int(getattr(screen, "x", -1)) == 0
                    and int(getattr(screen, "y", -1)) == 0
                ),
                screens[0],
            )
            frame = getattr(primary, "frame", None)
            width = int(
                getattr(frame, "Width", 0)
                or getattr(primary, "width", 0)
                or 0
            )
            height = int(
                getattr(frame, "Height", 0)
                or getattr(primary, "height", 0)
                or 0
            )
            if width > 0 and height > 0:
                return width, height
    except Exception:  # noqa: BLE001 - 屏幕信息仅用于窗口尺寸
        logger.warning("读取屏幕尺寸失败，使用默认尺寸。", exc_info=True)
    return DEFAULT_SCREEN_SIZE


def pick_port(host: str, preferred: int) -> int:
    """优先使用配置端口，被占用时返回系统分配的空闲端口。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind((host, preferred))
            return int(probe.getsockname()[1])
        except OSError:
            logger.info("端口 %s 不可用，改用空闲端口。", preferred)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind((host, 0))
        return int(probe.getsockname()[1])


class DesktopServer:
    """在后台线程运行 Uvicorn，并提供就绪等待与优雅关闭。"""

    def __init__(self, app: Any, host: str, port: int) -> None:
        self.host = host
        self.port = port
        self._config = uvicorn.Config(
            app,
            host=host,
            port=port,
            log_config=None,
            access_log=False,
            lifespan="on",
        )
        self._server = uvicorn.Server(self._config)
        self._thread = threading.Thread(
            target=self._server.run,
            name="astra-uvicorn",
            daemon=True,
        )

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/"

    def start(self) -> None:
        self._thread.start()

    def wait_until_ready(self, timeout: float = STARTUP_TIMEOUT_SECONDS) -> None:
        deadline = time.monotonic() + timeout
        state_url = f"http://{self.host}:{self.port}/api/state"
        last_error = "服务未返回 200 响应"
        while time.monotonic() < deadline:
            if not self._thread.is_alive():
                raise RuntimeError("后台服务已退出，无法打开桌面窗口。")
            try:
                with urllib.request.urlopen(state_url, timeout=1.0) as response:
                    if response.status == 200:
                        return
                    last_error = f"HTTP {response.status}"
            except (urllib.error.URLError, OSError) as exc:
                last_error = str(getattr(exc, "reason", None) or exc)
                time.sleep(READY_POLL_INTERVAL_SECONDS)
        logger.error("后台服务启动超时（%.1fs，最后错误：%s）", timeout, last_error)
        raise RuntimeError("后台服务启动超时。")

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=SERVER_STOP_TIMEOUT_SECONDS)


def schedule_window_close(window: Any, delay: float = 0.3) -> threading.Timer:
    """延迟关闭窗口，让 pywebview 的 JS API 调用先完成响应回传。"""
    timer = threading.Timer(delay, window.destroy)
    timer.daemon = True
    timer.start()
    return timer


class DesktopBridge:
    """暴露给前端的桌面能力：工作目录状态、原生目录选择与任务结束提醒。"""

    def __init__(
        self,
        app: Any,
        workspace: str,
        needs_selection: bool,
        config_file: Path,
        dialog_factory: Callable[[str], Any] | None = None,
        notifier: Callable[[str, str, str], bool] | None = None,
        update_service: Any = None,
        app_restarter: Callable[[], None] | None = None,
    ) -> None:
        self._app = app
        self.workspace = workspace
        self.needs_selection = needs_selection
        self._config_file = config_file
        self._dialog_factory = dialog_factory
        self._notifier = notifier
        self._update_service = update_service
        self._app_restarter = app_restarter
        if self._update_service is not None:
            self._update_service.task_running_provider = self._has_active_work

    def _has_active_work(self) -> bool:
        state = getattr(self._app, "state", None)
        if state is None:
            return False
        manager = getattr(state, "manager", None) or getattr(state, "task_manager", None)
        if manager is not None:
            if bool(getattr(manager, "has_any_running", False)):
                return True
            if bool(getattr(manager, "has_pending_persistence", lambda: False)()):
                return True
            compacting = getattr(manager, "_compacting_sessions", None)
            if compacting:
                return True
        jobs = getattr(state, "job_manager", None)
        if jobs is not None:
            running_jobs = getattr(jobs, "_running_count", 0)
            if bool(running_jobs() if callable(running_jobs) else running_jobs):
                return True
            list_jobs = getattr(jobs, "list_jobs", None)
            if callable(list_jobs) and any(item.get("status") == "running" for item in list_jobs() if isinstance(item, dict)):
                return True
        subagents = getattr(state, "subagent_manager", None)
        if subagents is not None:
            running_subagents = getattr(subagents, "_running_count", 0)
            if bool(running_subagents() if callable(running_subagents) else running_subagents):
                return True
            session = getattr(manager, "session", None)
            list_subagents = getattr(subagents, "list_for_session", None)
            if callable(list_subagents) and any(item.get("status") in ("pending", "running") for item in list_subagents(session) if isinstance(item, dict)):
                return True
        return False

    def get_update_state(self) -> dict[str, Any]:
        if self._update_service is None:
            return {"update_capable": False, "status": "unsupported", "available": False}
        return self._update_service.get_status()

    def check_for_updates(self, startup: bool = False) -> dict[str, Any]:
        if self._update_service is None:
            return {"update_capable": False, "status": "unsupported", "available": False}
        return self._update_service.check_for_updates(startup=startup)

    def install_update(self) -> dict[str, Any]:
        if self._update_service is None:
            return {"update_capable": False, "status": "unsupported", "available": False}
        manager = getattr(self._app.state, "manager", None) or getattr(self._app.state, "task_manager", None)
        try:
            return self._update_service.install_update(task_running_provider=self._has_active_work)
        except Exception as exc:
            fallback = self._update_service.get_status() if hasattr(self._update_service, "get_status") else {}
            return {
                **fallback,
                "error": str(exc),
                "error_code": getattr(exc, "code", "update_failed"),
            }

    def restart_application(self) -> dict[str, Any]:
        if self._app_restarter is None:
            return {"restarted": False, "error": "当前应用不支持自动重启"}
        self._app_restarter()
        return {"restarted": True}

    def get_workspace_state(self) -> dict[str, Any]:
        return {
            "workspace": self.workspace,
            "needs_selection": self.needs_selection,
            "desktop": True,
        }

    def choose_workspace(self) -> dict[str, Any]:
        selected: Any = None
        if self._dialog_factory is not None:
            try:
                selected = self._dialog_factory(self.workspace)
            except Exception:  # noqa: BLE001 - 对话框失败不应让窗口崩溃
                logger.warning("打开目录选择框失败。", exc_info=True)
                selected = None
        if selected:
            candidate = Path(selected[0]).expanduser()
            if candidate.is_dir():
                self.workspace = save_workspace(self._config_file, candidate)
                self.needs_selection = False
                try:
                    self._app.state.default_workspace = Path(self.workspace)
                except Exception:  # noqa: BLE001 - 状态更新失败不影响选择结果
                    logger.debug("更新默认工作目录失败。", exc_info=True)
                return {"workspace": self.workspace, "cancelled": False}
            logger.warning("选择的目录不存在：%s", candidate)
        return {"workspace": self.workspace, "cancelled": True}

    def notify_task_finished(
        self,
        title: str,
        body: str,
        status: str = "completed",
    ) -> dict[str, Any]:
        if str(status).strip().lower() == "stopped":
            return {"notified": False}
        clean_title = (str(title or "Astra").strip() or "Astra")[:60]
        clean_body = (str(body or "").strip() or "会话任务已结束")[:240]
        clean_status = "failed" if str(status).strip().lower() == "failed" else "completed"
        if self._notifier is not None:
            try:
                notified = bool(self._notifier(clean_title, clean_body, clean_status))
            except Exception:  # noqa: BLE001 - 系统通知失败不应影响桌面运行
                logger.debug("调用桌面通知回调失败。", exc_info=True)
                notified = False
            return {"notified": notified}

        if os.name == "nt":
            notifier = send_windows_task_notification
        elif sys.platform == "darwin":
            notifier = send_macos_task_notification
        else:
            return {"notified": False}
        try:
            threading.Thread(
                target=notifier,
                args=(clean_title, clean_body, clean_status),
                name="astra-notify",
                daemon=True,
            ).start()
        except Exception:  # noqa: BLE001 - 通知线程启动失败不影响桌面运行
            logger.debug("启动桌面通知线程失败。", exc_info=True)
            return {"notified": False}
        return {"notified": True}


def send_macos_task_notification(
    title: str,
    body: str,
    status: str = "completed",
) -> bool:
    """macOS 下通过系统 osascript 发送通知，异常时静默降级。"""
    if sys.platform != "darwin":
        return False
    state = "❌ 任务失败" if str(status).strip().lower() == "failed" else "✅ 任务已完成"
    script = (
        "on run argv\n"
        "display notification (item 1 of argv) "
        "with title (item 2 of argv) subtitle (item 3 of argv)\n"
        "end run"
    )
    try:
        result = subprocess.run(
            ["/usr/bin/osascript", "-e", script, str(body), str(title), state],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if result.returncode != 0:
            logger.debug("macOS 系统通知失败：%s", result.stderr.strip())
        return result.returncode == 0
    except Exception:  # noqa: BLE001 - 权限拒绝或系统 API 不可用时安全降级
        logger.debug("发送 macOS 系统通知失败。", exc_info=True)
        return False


def send_windows_task_notification(
    title: str,
    body: str,
    status: str = "completed",
    icon_path: Path | None = None,
) -> bool:
    """Windows 下零依赖发送任务栏闪烁与系统气球通知，异常时静默降级。"""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32
        kernel32 = ctypes.windll.kernel32

        class FLASHWINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.UINT),
                ("hwnd", wintypes.HWND),
                ("dwFlags", wintypes.DWORD),
                ("uCount", wintypes.UINT),
                ("dwTimeout", wintypes.DWORD),
            ]

        WNDPROC = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t,
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        )

        class WNDCLASSEXW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.UINT),
                ("style", wintypes.UINT),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
                ("hIconSm", wintypes.HICON),
            ]

        class NOTIFYICONDATAW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("hWnd", wintypes.HWND),
                ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT),
                ("hIcon", wintypes.HICON),
                ("szTip", wintypes.WCHAR * 128),
                ("dwState", wintypes.DWORD),
                ("dwStateMask", wintypes.DWORD),
                ("szInfo", wintypes.WCHAR * 256),
                ("uVersion", wintypes.UINT),
                ("szInfoTitle", wintypes.WCHAR * 64),
                ("dwInfoFlags", wintypes.DWORD),
                ("guidItem", ctypes.c_byte * 16),
                ("hBalloonIcon", wintypes.HICON),
            ]

        user32.DefWindowProcW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        user32.DefWindowProcW.restype = ctypes.c_ssize_t

        # 1. 若当前前台窗口不是 Astra，则触发任务栏闪烁提醒
        target_hwnd = user32.FindWindowW(None, WINDOW_TITLE)
        if target_hwnd:
            fg_hwnd = user32.GetForegroundWindow()
            if fg_hwnd != target_hwnd:
                flash_info = FLASHWINFO(
                    cbSize=ctypes.sizeof(FLASHWINFO),
                    hwnd=target_hwnd,
                    dwFlags=0x00000003 | 0x0000000C,  # FLASHW_ALL | FLASHW_TIMERNOFG
                    uCount=3,
                    dwTimeout=0,
                )
                user32.FlashWindowEx(ctypes.byref(flash_info))

        # 2. 通过临时隐藏窗口发送系统托盘通知（NIF_INFO）
        hinstance = kernel32.GetModuleHandleW(None)
        class_name = f"AstraNotifyWindow_{threading.get_ident()}"

        @WNDPROC
        def _wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            return int(user32.DefWindowProcW(hwnd, msg, wparam, lparam))

        wnd_class = WNDCLASSEXW()
        wnd_class.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wnd_class.lpfnWndProc = _wnd_proc
        wnd_class.hInstance = hinstance
        wnd_class.lpszClassName = class_name
        atom = user32.RegisterClassExW(ctypes.byref(wnd_class))
        if not atom:
            return False

        hwnd = user32.CreateWindowExW(
            0,
            class_name,
            "AstraNotify",
            0,
            0,
            0,
            0,
            0,
            None,
            None,
            hinstance,
            None,
        )
        if not hwnd:
            user32.UnregisterClassW(class_name, hinstance)
            return False

        resolved_icon = icon_path or (resource_root() / "assets" / "icon.ico")
        hicon = None
        loaded_custom_icon = False
        if resolved_icon.is_file():
            hicon = user32.LoadImageW(
                None,
                str(resolved_icon),
                1,  # IMAGE_ICON
                0,
                0,
                0x00000010 | 0x00000040,  # LR_LOADFROMFILE | LR_DEFAULTSIZE
            )
            loaded_custom_icon = bool(hicon)
        if not hicon:
            hicon = user32.LoadIconW(None, ctypes.c_wchar_p(32512))  # IDI_APPLICATION

        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = 0x00000002 | 0x00000004 | 0x00000010  # NIF_ICON | NIF_TIP | NIF_INFO
        nid.hIcon = hicon
        nid.szTip = WINDOW_TITLE
        nid.szInfo = (body or "")[:250]
        nid.szInfoTitle = (title or WINDOW_TITLE)[:60]
        nid.dwInfoFlags = 0x00000003 if status == "failed" else 0x00000001  # NIIF_ERROR / NIIF_INFO

        try:
            added = bool(shell32.Shell_NotifyIconW(0x00000000, ctypes.byref(nid)))  # NIM_ADD
            if added:
                time.sleep(5.0)
                shell32.Shell_NotifyIconW(0x00000002, ctypes.byref(nid))  # NIM_DELETE
            return added
        finally:
            if loaded_custom_icon and hicon:
                user32.DestroyIcon(hicon)
            user32.DestroyWindow(hwnd)
            user32.UnregisterClassW(class_name, hinstance)
    except Exception:  # noqa: BLE001
        logger.debug("发送 Windows 桌面通知失败，已静默忽略。", exc_info=True)
        return False


def configure_desktop_logging(log_file: Path) -> Path:
    """桌面模式日志落盘；无控制台时也能排查启动问题。"""
    log_file.parent.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    for handler in list(root.handlers):
        if getattr(handler, "_astra_desktop_file", False):
            root.removeHandler(handler)
            handler.close()
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    file_handler._astra_desktop_file = True  # type: ignore[attr-defined]
    root.addHandler(file_handler)
    has_console = any(
        isinstance(handler, logging.StreamHandler)
        and not isinstance(handler, logging.FileHandler)
        for handler in root.handlers
    )
    if not has_console:
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(formatter)
        stream_handler._astra_desktop_console = True  # type: ignore[attr-defined]
        root.addHandler(stream_handler)
    return log_file


def main(
    webview_module: Any = None,
    settings: Settings | None = None,
    paths: DesktopPaths | None = None,
) -> None:
    """启动后台服务并打开原生桌面窗口，窗口关闭后退出。"""
    if "--astra-update-worker" in sys.argv:
        from app.updates import run_update_worker

        run_update_worker(Path(sys.argv[sys.argv.index("--astra-update-worker") + 1]))
        return
    resolved_paths = paths or desktop_paths()
    if paths is None:
        migrate_legacy_user_files(resolved_paths.data_dir)
    configure_desktop_logging(resolved_paths.log_file)
    resolved_settings = settings or load_settings()

    if webview_module is None:
        import webview as webview_module  # noqa: PLC0415 - 延迟导入，便于测试注入

    # 在导入 app.main 之前完成日志配置，避免无控制台环境下 stderr 不可用。
    from app.main import create_app  # noqa: PLC0415 - 延迟导入，确保日志先就绪

    from app import __version__
    from app.updates import UpdateService, resolve_desktop_root, run_update_worker

    saved_workspace = load_saved_workspace(resolved_paths.config_file)
    workspace = saved_workspace or str(data_root().resolve())
    holder: dict[str, Any] = {}
    app_root = resolve_desktop_root(Path(sys.executable), sys.platform, bool(getattr(sys, "frozen", False)))

    def restart_application() -> None:
        if "window" in holder:
            schedule_window_close(holder["window"])

    bridge = DesktopBridge(
        app=None,
        workspace=workspace,
        needs_selection=saved_workspace is None,
        config_file=resolved_paths.config_file,
        dialog_factory=lambda initial: holder["window"].create_file_dialog(
            getattr(webview_module, "FOLDER_DIALOG", "FOLDER_DIALOG"),
            directory=initial,
            allow_multiple=False,
        ),
        update_service=UpdateService(
            resolved_paths.config_file.with_name("update-state.json"),
            __version__,
            desktop_root=app_root,
            restarter=restart_application,
        ),
        app_restarter=restart_application,
    )
    app = create_app(
        settings=resolved_settings,
        default_workspace=workspace,
        sessions_dir=resolved_paths.resolved_sessions_dir,
        config_file=resolved_paths.config_file,
        attachments_dir=resolved_paths.data_dir / "attachments",
        jobs_dir=resolved_paths.data_dir / "jobs",
        mcp_config_file=resolved_paths.data_dir / "mcp.json",
        desktop_bridge=bridge,
    )
    bridge._app = app

    port = pick_port(resolved_settings.host, resolved_settings.port)
    server = DesktopServer(app, resolved_settings.host, port)
    server.start()

    screen_width, screen_height = primary_screen_size(webview_module)
    width, height = compute_window_size(screen_width, screen_height)
    resolved_paths.webview_storage.mkdir(parents=True, exist_ok=True)

    try:
        server.wait_until_ready()
        logger.info("桌面服务已就绪：%s", server.url)
        window = webview_module.create_window(
            WINDOW_TITLE,
            server.url,
            width=width,
            height=height,
            min_size=(MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT),
            background_color=WINDOW_BACKGROUND,
            text_select=True,
            js_api=bridge,
        )
        holder["window"] = window
        webview_module.start(
            gui=desktop_gui_backend(),
            private_mode=False,
            storage_path=str(resolved_paths.webview_storage),
        )
    finally:
        server.stop()
        logger.info("桌面窗口已关闭，服务停止。")


if __name__ == "__main__":
    main()

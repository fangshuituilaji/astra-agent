"""桌面启动器、工作目录配置与窗口装配测试。"""

from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fastapi.testclient import TestClient

import app.desktop as desktop_module
from app.config import Settings
from app.desktop import (
    DEFAULT_SCREEN_SIZE,
    DesktopBridge,
    DesktopPaths,
    compute_window_size,
    desktop_paths,
    load_saved_workspace,
    main,
    pick_port,
    primary_screen_size,
    save_workspace,
)
from app.main import create_app


class FakeScreen:
    def __init__(
        self,
        x: int,
        y: int,
        width: int,
        height: int,
        frame_width: int | None = None,
        frame_height: int | None = None,
    ) -> None:
        self.x = x
        self.y = y
        self.width = width
        self.height = height
        self.frame = SimpleNamespace(
            Width=frame_width or width,
            Height=frame_height or height,
        )


class FakeWindow:
    def __init__(self, dialog_result: list[str] | None) -> None:
        self.dialog_result = dialog_result
        self.dialog_calls: list[dict[str, object]] = []

    def create_file_dialog(
        self,
        dialog_type: object,
        directory: str | None = None,
        allow_multiple: bool = False,
    ) -> list[str] | None:
        self.dialog_calls.append(
            {
                "type": dialog_type,
                "directory": directory,
                "allow_multiple": allow_multiple,
            }
        )
        return self.dialog_result


class FakeWebview:
    FOLDER_DIALOG = "FOLDER_DIALOG"

    def __init__(
        self,
        dialog_result: list[str] | None = None,
        screens: list[FakeScreen] | None = None,
    ) -> None:
        self.screens = (
            screens
            if screens is not None
            else [FakeScreen(0, 0, 1920, 1080, 1920, 1032)]
        )
        self.dialog_result = dialog_result
        self.window: FakeWindow | None = None
        self.window_kwargs: dict[str, object] | None = None
        self.start_kwargs: dict[str, object] | None = None
        self.http_status: int | None = None
        self.page_status: int | None = None
        self.page_text = ""
        self.initial_state: dict[str, object] | None = None
        self.chosen: dict[str, object] | None = None
        self.url: str | None = None

    def create_window(self, title: str, url: str, **kwargs: object) -> FakeWindow:
        self.window_kwargs = {"title": title, "url": url, **kwargs}
        self.window = FakeWindow(self.dialog_result)
        return self.window

    def start(self, **kwargs: object) -> None:
        assert self.window_kwargs is not None
        self.start_kwargs = kwargs
        api = self.window_kwargs["js_api"]
        self.initial_state = api.get_workspace_state()
        if self.initial_state["needs_selection"]:
            self.chosen = api.choose_workspace()
        self.url = str(self.window_kwargs["url"])
        with urllib.request.urlopen(self.url + "api/state", timeout=2) as response:
            self.http_status = response.status
        with urllib.request.urlopen(self.url, timeout=2) as response:
            self.page_status = response.status
            self.page_text = response.read().decode("utf-8")


class DesktopUtilsTests(unittest.TestCase):
    def test_update_window_close_is_delayed_until_after_js_api_response(self):
        calls: list[str] = []

        class FakeTimer:
            def __init__(self, delay, callback):
                self.delay = delay
                self.callback = callback

            def start(self):
                calls.append("scheduled")

        window = SimpleNamespace(destroy=lambda: calls.append("destroyed"))
        with mock.patch.object(desktop_module.threading, "Timer", FakeTimer):
            timer = desktop_module.schedule_window_close(window)

        self.assertEqual(calls, ["scheduled"])
        self.assertGreater(timer.delay, 0)
        timer.callback()
        self.assertEqual(calls, ["scheduled", "destroyed"])

    def test_desktop_window_brand_is_astra(self):
        self.assertEqual(desktop_module.WINDOW_TITLE, "Astra")

    def test_native_gui_backend_matches_windows_and_macos(self):
        self.assertEqual(desktop_module.desktop_gui_backend("win32"), "edgechromium")
        self.assertEqual(desktop_module.desktop_gui_backend("darwin"), "cocoa")

    def test_pywebview_dependency_covers_windows_and_macos(self):
        requirements = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text(
            encoding="utf-8"
        )
        pywebview_lines = [
            line.strip()
            for line in requirements.splitlines()
            if line.strip().lower().startswith("pywebview")
        ]
        self.assertEqual(len(pywebview_lines), 1)
        self.assertIn("sys_platform", pywebview_lines[0])
        self.assertIn("win32", pywebview_lines[0])
        self.assertIn("darwin", pywebview_lines[0])

    def test_compute_window_size_uses_screen_ratio(self):
        self.assertEqual(compute_window_size(1920, 1032), (1536, 825))
        self.assertEqual(compute_window_size(2560, 1400), (2048, 1120))

    def test_compute_window_size_respects_minimum(self):
        self.assertEqual(compute_window_size(1366, 768), (1092, 640))
        self.assertEqual(compute_window_size(1024, 600), (1024, 640))

    def test_primary_screen_prefers_origin_and_work_area(self):
        webview = FakeWebview(
            screens=[
                FakeScreen(1920, 0, 1707, 1067, 1707, 1019),
                FakeScreen(0, 0, 1920, 1080, 1920, 1032),
            ]
        )
        self.assertEqual(primary_screen_size(webview), (1920, 1032))

    def test_primary_screen_falls_back_without_screens(self):
        self.assertEqual(primary_screen_size(FakeWebview(screens=[])), DEFAULT_SCREEN_SIZE)

    def test_pick_port_falls_back_when_preferred_is_busy(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
            blocker.bind(("127.0.0.1", 0))
            blocker.listen(1)
            busy_port = int(blocker.getsockname()[1])
            fallback_port = pick_port("127.0.0.1", busy_port)
            self.assertNotEqual(fallback_port, busy_port)
            self.assertGreater(fallback_port, 0)

    def test_workspace_config_round_trip(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            workspace = root / "project"
            workspace.mkdir()
            config_file = root / "config.json"
            saved = save_workspace(config_file, workspace)
            self.assertEqual(saved, str(workspace.resolve()))
            self.assertEqual(load_saved_workspace(config_file), saved)
            payload = json.loads(config_file.read_text(encoding="utf-8"))
            self.assertEqual(payload["workspace"], saved)

    def test_workspace_config_ignores_invalid_content(self):
        with tempfile.TemporaryDirectory() as temp:
            config_file = Path(temp) / "config.json"
            config_file.write_text("{broken", encoding="utf-8")
            self.assertIsNone(load_saved_workspace(config_file))
            config_file.write_text(
                json.dumps({"workspace": str(Path(temp) / "missing")}),
                encoding="utf-8",
            )
            self.assertIsNone(load_saved_workspace(config_file))

    def test_desktop_paths_root_override(self):
        root = Path(tempfile.gettempdir()) / "myagent-desktop-test"
        paths = desktop_paths(root)
        self.assertEqual(paths.config_file, root / "config.json")
        self.assertEqual(paths.log_file, root / "logs" / "astra.log")
        self.assertEqual(paths.webview_storage, root / "webview")
        self.assertEqual(paths.resolved_env_file, root / ".env")
        self.assertEqual(paths.resolved_sessions_dir, root / "sessions")

    def test_desktop_paths_uses_astra_user_home_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch("app.config.Path.home", return_value=Path(tmp)), mock.patch.dict(
                os.environ, {}, clear=True
            ):
                paths = desktop_paths()
            expected = (Path(tmp) / ".astra").resolve()
            self.assertEqual(paths.data_dir, expected)
            self.assertEqual(paths.config_file, expected / "config.json")
            self.assertEqual(paths.log_file, expected / "logs" / "astra.log")
            self.assertEqual(paths.webview_storage, expected / "webview")
            self.assertEqual(paths.resolved_env_file, expected / ".env")
            self.assertEqual(paths.resolved_sessions_dir, expected / "sessions")


class DesktopBridgeTests(unittest.TestCase):
    def test_empty_notification_title_falls_back_to_astra(self):
        calls: list[tuple[str, str, str]] = []
        bridge = DesktopBridge(
            app=SimpleNamespace(state=SimpleNamespace(default_workspace=Path("/tmp"))),
            workspace="/tmp",
            needs_selection=False,
            config_file=Path("/tmp/astra-notification-brand-config.json"),
            notifier=lambda title, body, status: calls.append((title, body, status)) or True,
        )

        for title in ("", "   "):
            with self.subTest(title=title):
                self.assertEqual(
                    bridge.notify_task_finished(title, "任务完成", "completed"),
                    {"notified": True},
                )
        self.assertEqual(
            calls,
            [("Astra", "任务完成", "completed"), ("Astra", "任务完成", "completed")],
        )

    def test_macos_notifier_uses_osascript_without_shell_or_script_interpolation(self):
        send_notification = getattr(desktop_module, "send_macos_task_notification")
        title = '任务" & do shell script "echo injected" & "'
        body = "正文\\\"\n第二行 ' & display notification \"injected\" & '"

        with mock.patch.object(desktop_module.sys, "platform", "darwin"), mock.patch.object(
            desktop_module.subprocess, "run", return_value=SimpleNamespace(returncode=0)
        ) as run:
            self.assertTrue(send_notification(title, body, "completed"))

        run.assert_called_once()
        args, kwargs = run.call_args
        command = args[0]
        self.assertEqual(command[:2], ["/usr/bin/osascript", "-e"])
        self.assertEqual(command.count("-e"), 1)
        self.assertIsInstance(command, list)
        self.assertFalse(kwargs.get("shell", False))
        self.assertGreater(kwargs.get("timeout", 0), 0)
        self.assertNotIn(title, command[2])
        self.assertNotIn(body, command[2])
        self.assertIn(title, command[3:])
        self.assertIn(body, command[3:])

    def test_macos_notifier_maps_failed_status_and_degrades_on_system_errors(self):
        send_notification = getattr(desktop_module, "send_macos_task_notification")
        completed_arguments: list[list[str]] = []
        failed_arguments: list[list[str]] = []

        def successful_run(command, **kwargs):
            self.assertEqual(command[:2], ["/usr/bin/osascript", "-e"])
            self.assertFalse(kwargs.get("shell", False))
            return SimpleNamespace(returncode=0)

        with mock.patch.object(desktop_module.sys, "platform", "darwin"), mock.patch.object(
            desktop_module.subprocess, "run", side_effect=successful_run
        ) as run:
            self.assertTrue(send_notification("Astra", "完成正文", "completed"))
            completed_arguments.append(run.call_args.args[0])
            self.assertTrue(send_notification("Astra", "失败正文", "failed"))
            failed_arguments.append(run.call_args.args[0])

        self.assertNotEqual(completed_arguments[0], failed_arguments[0])
        self.assertIn("失败正文", failed_arguments[0])

        for error in (
            FileNotFoundError("osascript unavailable"),
            subprocess.TimeoutExpired("/usr/bin/osascript", 2),
            RuntimeError("notification denied"),
        ):
            with self.subTest(error=type(error).__name__), mock.patch.object(
                desktop_module.sys, "platform", "darwin"
            ), mock.patch.object(desktop_module.subprocess, "run", side_effect=error):
                self.assertFalse(send_notification("Astra", "正文", "failed"))

        with mock.patch.object(desktop_module.sys, "platform", "darwin"), mock.patch.object(
            desktop_module.subprocess, "run", return_value=SimpleNamespace(returncode=1)
        ):
            self.assertFalse(send_notification("MyAgent", "权限被拒绝", "completed"))

    def test_macos_bridge_dispatches_to_native_notification_on_background_thread(self):
        entered = threading.Event()
        release = threading.Event()
        calls: list[tuple[list[str], dict[str, object]]] = []

        def blocked_run(command, **kwargs):
            calls.append((command, kwargs))
            entered.set()
            if not release.wait(3):
                raise RuntimeError("测试未释放通知线程")
            return SimpleNamespace(returncode=0)

        bridge = DesktopBridge(
            app=SimpleNamespace(state=SimpleNamespace(default_workspace=Path("/tmp"))),
            workspace="/tmp",
            needs_selection=False,
            config_file=Path("/tmp/myagent-macos-notify-test-config.json"),
        )
        try:
            with mock.patch.object(
                desktop_module.sys, "platform", "darwin"
            ), mock.patch.object(subprocess, "run", side_effect=blocked_run):
                result = bridge.notify_task_finished("Astra", "后台任务完成", "completed")
                self.assertEqual(result, {"notified": True})
                self.assertTrue(
                    entered.wait(1),
                    "macOS 通知必须真实分派给后台线程中的 osascript",
                )
                self.assertEqual(calls[0][0][:2], ["/usr/bin/osascript", "-e"])
                release.set()
        finally:
            release.set()

    def test_bridge_rejects_stopped_before_any_platform_notification(self):
        bridge = DesktopBridge(
            app=SimpleNamespace(state=SimpleNamespace(default_workspace=Path("/tmp"))),
            workspace="/tmp",
            needs_selection=False,
            config_file=Path("/tmp/myagent-stopped-notify-test-config.json"),
        )
        with mock.patch.object(desktop_module, "send_windows_task_notification") as windows, mock.patch.object(
            subprocess, "run"
        ) as macos:
            self.assertEqual(
                bridge.notify_task_finished("Astra", "用户已停止", "stopped"),
                {"notified": False},
            )
        windows.assert_not_called()
        macos.assert_not_called()

    def test_windows_bridge_keeps_native_background_dispatch(self):
        bridge = DesktopBridge(
            app=SimpleNamespace(state=SimpleNamespace(default_workspace=Path("/tmp"))),
            workspace="/tmp",
            needs_selection=False,
            config_file=Path("/tmp/myagent-windows-notify-test-config.json"),
        )
        created: list[tuple[str, tuple[str, str, str]]] = []

        class CapturingThread:
            def __init__(self, *, target, args, name, daemon):
                created.append((name, args))
                self.target = target
                self.daemon = daemon

            def start(self):
                self.target(*created[0][1])

        with mock.patch.object(
            desktop_module,
            "os",
            SimpleNamespace(name="nt"),
        ), mock.patch.object(
            desktop_module.threading, "Thread", CapturingThread
        ), mock.patch.object(
            desktop_module,
            "send_windows_task_notification",
            return_value=True,
        ) as windows, mock.patch.object(subprocess, "run") as macos:
            self.assertEqual(
                bridge.notify_task_finished("Astra", "任务完成", "completed"),
                {"notified": True},
            )
        windows.assert_called_once_with("Astra", "任务完成", "completed")
        macos.assert_not_called()
        self.assertEqual(created, [("astra-notify", ("Astra", "任务完成", "completed"))])

    def test_choose_workspace_saves_path_and_updates_default(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            workspace = root / "chosen"
            workspace.mkdir()
            config_file = root / "config.json"
            app = SimpleNamespace(
                state=SimpleNamespace(default_workspace=root)
            )
            bridge = DesktopBridge(
                app=app,
                workspace=str(root),
                needs_selection=True,
                config_file=config_file,
                dialog_factory=lambda initial: [str(workspace)],
            )
            result = bridge.choose_workspace()
            self.assertEqual(result, {"workspace": str(workspace.resolve()), "cancelled": False})
            self.assertFalse(bridge.needs_selection)
            self.assertEqual(app.state.default_workspace, workspace.resolve())
            self.assertEqual(load_saved_workspace(config_file), str(workspace.resolve()))

    def test_choose_workspace_cancel_keeps_state(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config_file = root / "config.json"
            bridge = DesktopBridge(
                app=SimpleNamespace(state=SimpleNamespace(default_workspace=root)),
                workspace=str(root),
                needs_selection=True,
                config_file=config_file,
                dialog_factory=lambda initial: None,
            )
            result = bridge.choose_workspace()
            self.assertTrue(result["cancelled"])
            self.assertEqual(result["workspace"], str(root))
            self.assertTrue(bridge.needs_selection)
            self.assertFalse(config_file.exists())

    def test_choose_workspace_survives_dialog_error(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)

            def broken_dialog(initial: str) -> None:
                raise RuntimeError("dialog failed")

            bridge = DesktopBridge(
                app=SimpleNamespace(state=SimpleNamespace(default_workspace=root)),
                workspace=str(root),
                needs_selection=True,
                config_file=root / "config.json",
                dialog_factory=broken_dialog,
            )
            result = bridge.choose_workspace()
            self.assertTrue(result["cancelled"])

    def test_notify_task_finished_invokes_notifier_and_tolerates_errors(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            calls: list[tuple[str, str, str]] = []

            def fake_notifier(title: str, body: str, status: str) -> bool:
                calls.append((title, body, status))
                return True

            bridge = DesktopBridge(
                app=SimpleNamespace(state=SimpleNamespace(default_workspace=root)),
                workspace=str(root),
                needs_selection=False,
                config_file=root / "config.json",
                notifier=fake_notifier,
            )
            res = bridge.notify_task_finished("Astra", "会话任务已完成", "completed")
            self.assertEqual(res, {"notified": True})
            self.assertEqual(calls, [("Astra", "会话任务已完成", "completed")])

            def broken_notifier(title: str, body: str, status: str) -> bool:
                raise RuntimeError("notify failed")

            broken_bridge = DesktopBridge(
                app=SimpleNamespace(state=SimpleNamespace(default_workspace=root)),
                workspace=str(root),
                needs_selection=False,
                config_file=root / "config.json",
                notifier=broken_notifier,
            )
            self.assertEqual(
                broken_bridge.notify_task_finished("Astra", "任务失败", "failed"),
                {"notified": False},
            )


class DesktopMainTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)
        self.paths = DesktopPaths(
            data_dir=self.root / "data",
            config_file=self.root / "data" / "config.json",
            log_file=self.root / "data" / "logs" / "astra.log",
            webview_storage=self.root / "data" / "webview",
        )
        self.settings = Settings(host="127.0.0.1", port=0)

    def tearDown(self):
        root_logger = logging.getLogger()
        for handler in list(root_logger.handlers):
            if getattr(handler, "_myagent_desktop_file", False) or getattr(
                handler, "_myagent_desktop_console", False
            ):
                root_logger.removeHandler(handler)
                handler.close()
        self._temp.cleanup()

    def test_main_opens_window_selects_workspace_and_stops_server(self):
        chosen = self.root / "chosen"
        chosen.mkdir()
        fake = FakeWebview(dialog_result=[str(chosen)])

        with mock.patch("app.desktop.desktop_gui_backend", return_value="edgechromium"):
            main(webview_module=fake, settings=self.settings, paths=self.paths)

        assert fake.window_kwargs is not None
        self.assertEqual(fake.window_kwargs["title"], "Astra")
        self.assertEqual(fake.window_kwargs["width"], 1536)
        self.assertEqual(fake.window_kwargs["height"], 825)
        self.assertEqual(fake.window_kwargs["min_size"], (1024, 640))
        self.assertTrue(fake.window_kwargs["text_select"])
        self.assertEqual(fake.start_kwargs["gui"], "edgechromium")
        self.assertFalse(fake.start_kwargs["private_mode"])
        self.assertEqual(fake.http_status, 200)
        self.assertEqual(fake.page_status, 200)
        self.assertIn("<title>Astra · 本地工作台</title>", fake.page_text)
        self.assertNotIn("MyAgent", fake.page_text)
        self.assertTrue(fake.initial_state["needs_selection"])
        self.assertEqual(fake.chosen["workspace"], str(chosen.resolve()))

        stored = json.loads(self.paths.config_file.read_text(encoding="utf-8"))
        self.assertEqual(stored["workspace"], str(chosen.resolve()))
        self.assertTrue(self.paths.log_file.is_file())
        self.assertIn("桌面服务已就绪", self.paths.log_file.read_text(encoding="utf-8"))

        assert fake.url is not None
        port = int(fake.url.rstrip("/").rsplit(":", 1)[1])
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            self.assertNotEqual(probe.connect_ex(("127.0.0.1", port)), 0)

    def test_main_uses_selected_macos_native_backend(self):
        chosen = self.root / "chosen-macos"
        chosen.mkdir()
        fake = FakeWebview(dialog_result=[str(chosen)])

        with mock.patch("app.desktop.desktop_gui_backend", return_value="cocoa"):
            main(webview_module=fake, settings=self.settings, paths=self.paths)

        assert fake.start_kwargs is not None
        self.assertEqual(fake.window_kwargs["title"], "Astra")
        self.assertEqual(fake.start_kwargs["gui"], "cocoa")
        self.assertEqual(fake.http_status, 200)
        self.assertEqual(fake.page_status, 200)
        self.assertIn("Astra", fake.page_text)
        self.assertNotIn("MyAgent", fake.page_text)
        assert fake.url is not None
        port = int(fake.url.rstrip("/").rsplit(":", 1)[1])
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            self.assertNotEqual(probe.connect_ex(("127.0.0.1", port)), 0)

    def test_main_reuses_saved_workspace_without_prompt(self):
        workspace = self.root / "saved"
        workspace.mkdir()
        self.paths.config_file.parent.mkdir(parents=True, exist_ok=True)
        save_workspace(self.paths.config_file, workspace)
        fake = FakeWebview(dialog_result=None)

        main(webview_module=fake, settings=self.settings, paths=self.paths)

        self.assertFalse(fake.initial_state["needs_selection"])
        self.assertIsNone(fake.chosen)
        self.assertEqual(fake.initial_state["workspace"], str(workspace.resolve()))

    def test_create_app_exposes_custom_default_workspace(self):
        workspace = self.root / "default"
        workspace.mkdir()
        app = create_app(
            settings=self.settings,
            default_workspace=workspace,
            sessions_dir=self.root / "sessions",
        )
        with TestClient(app) as client:
            payload = client.get("/api/state").json()
        self.assertEqual(payload["default_workspace"], str(workspace.resolve()))

    def test_main_migrates_legacy_home_before_building_astra_paths(self):
        home = self.root / "home"
        legacy = home / ".myagent"
        workspace = self.root / "legacy-workspace"
        workspace.mkdir()
        payloads = {
            "config.json": json.dumps(
                {"workspace": str(workspace), "model_selection": "legacy-model"}
            ),
            ".env": "DEEPSEEK_MODEL=legacy-model\n",
            "mcp.json": '{"mcpServers": {"legacy": {"command": "legacy-server"}}}',
            "sessions/nested/session.json": '{"messages": ["legacy"]}',
            "attachments/nested/report.txt": "legacy attachment",
            "jobs/nested/job.log": "legacy job",
            "logs/nested/legacy.log": "legacy log",
            "webview/nested/cache.bin": "legacy cache",
        }
        for relative, payload in payloads.items():
            target = legacy / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(payload, encoding="utf-8")
        (legacy / "empty-directory").mkdir()
        legacy_directories = {
            path.relative_to(legacy) for path in legacy.rglob("*") if path.is_dir()
        }
        fake = FakeWebview(dialog_result=None)

        with mock.patch("app.config.Path.home", return_value=home), mock.patch.dict(
            os.environ, {}, clear=True
        ):
            main(webview_module=fake, settings=self.settings)

        expected = (home / ".astra").resolve()
        self.assertEqual(fake.window_kwargs["title"], "Astra")
        self.assertEqual(fake.page_status, 200)
        self.assertIn("<title>Astra · 本地工作台</title>", fake.page_text)
        self.assertIn("Astra", fake.page_text)
        self.assertNotIn("MyAgent", fake.page_text)
        self.assertEqual(fake.initial_state["needs_selection"], False)
        self.assertEqual(fake.initial_state["workspace"], str(workspace.resolve()))
        self.assertEqual(fake.start_kwargs["storage_path"], str(expected / "webview"))
        for relative, payload in payloads.items():
            self.assertEqual((expected / relative).read_text(encoding="utf-8"), payload)
            self.assertEqual((legacy / relative).read_text(encoding="utf-8"), payload)
        target_directories = {
            path.relative_to(expected) for path in expected.rglob("*") if path.is_dir()
        }
        self.assertEqual(target_directories, legacy_directories)
        self.assertIn(
            "桌面服务已就绪",
            (expected / "logs" / "astra.log").read_text(encoding="utf-8"),
        )

    def test_main_uses_existing_astra_home_without_merging_legacy_data(self):
        home = self.root / "home"
        legacy = home / ".myagent"
        current = home / ".astra"
        legacy_workspace = self.root / "legacy-workspace"
        current_workspace = self.root / "current-workspace"
        legacy_workspace.mkdir()
        current_workspace.mkdir()
        home.mkdir()
        legacy.mkdir()
        current.mkdir()
        (legacy / "config.json").write_text(
            json.dumps({"workspace": str(legacy_workspace), "model_selection": "legacy-model"}),
            encoding="utf-8",
        )
        (legacy / "sessions").mkdir()
        (legacy / "sessions" / "legacy.json").write_text("legacy", encoding="utf-8")
        (current / "config.json").write_text(
            json.dumps({"workspace": str(current_workspace), "model_selection": "current-model"}),
            encoding="utf-8",
        )
        (current / "sessions").mkdir()
        (current / "sessions" / "current.json").write_text("current", encoding="utf-8")
        fake = FakeWebview(dialog_result=None)

        with mock.patch("app.config.Path.home", return_value=home), mock.patch.dict(
            os.environ, {}, clear=True
        ):
            main(webview_module=fake, settings=self.settings)

        expected = (home / ".astra").resolve()
        self.assertEqual(fake.initial_state["needs_selection"], False)
        self.assertEqual(fake.initial_state["workspace"], str(current_workspace.resolve()))
        self.assertEqual(fake.start_kwargs["storage_path"], str(expected / "webview"))
        self.assertEqual(
            (expected / "config.json").read_text(encoding="utf-8"),
            json.dumps({"workspace": str(current_workspace), "model_selection": "current-model"}),
        )
        self.assertFalse((expected / "sessions" / "legacy.json").exists())
        self.assertEqual(
            (legacy / "sessions" / "legacy.json").read_text(encoding="utf-8"),
            "legacy",
        )


if __name__ == "__main__":
    unittest.main()

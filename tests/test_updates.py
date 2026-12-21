"""桌面在线更新的版本、资产、下载校验与安装回退防回归测试。"""

from __future__ import annotations

import hashlib
import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from app import updates


AVAILABLE_UPDATE_FOR_BRIDGE = {
    "update_capable": True,
    "status": "available",
    "available": True,
    "current_version": "0.11.0",
    "latest_version": "0.11.1",
    "reminder_visible": False,
}


def release_payload(
    tag: str = "v0.11.1",
    *,
    draft: bool = False,
    prerelease: bool = False,
    assets: list[dict] | None = None,
    notes: str = "修复与改进",
) -> dict:
    if assets is None:
        assets = [
            {
                "name": "Astra-macOS-arm64.dmg",
                "size": 3,
                "browser_download_url": "https://github.com/fangshuituilaji/astra-agent/releases/download/"
                + tag
                + "/Astra-macOS-arm64.dmg",
            },
            {
                "name": "Astra-Setup.exe",
                "size": 3,
                "browser_download_url": "https://github.com/fangshuituilaji/astra-agent/releases/download/"
                + tag
                + "/Astra-Setup.exe",
            },
            {
                "name": "Astra-update.json",
                "size": 1,
                "browser_download_url": "https://github.com/fangshuituilaji/astra-agent/releases/download/"
                + tag
                + "/Astra-update.json",
            },
        ]
    return {
        "tag_name": tag,
        "draft": draft,
        "prerelease": prerelease,
        "published_at": "2026-12-22T00:00:00Z",
        "html_url": "https://github.com/fangshuituilaji/astra-agent/releases/tag/" + tag,
        "body": notes,
        "assets": assets,
    }


def manifest_payload(payload: bytes = b"dmg") -> dict:
    return {
        "version": "0.11.1",
        "assets": {
            "Astra-macOS-arm64.dmg": {
                "size": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
            },
            "Astra-Setup.exe": {
                "size": len(payload),
                "sha256": hashlib.sha256(payload).hexdigest(),
            },
        },
    }


class UpdateReleaseTests(unittest.TestCase):
    def test_semantic_version_compare_handles_prefix_build_and_validation(self):
        self.assertEqual(updates.parse_version("v0.11.1"), (0, 11, 1))
        self.assertEqual(updates.parse_version("0.11.1-beta.2"), (0, 11, 1))
        self.assertGreater(updates.compare_versions("0.11.1", "0.10.9"), 0)
        self.assertLess(updates.compare_versions("v0.9.9", "v0.10.0"), 0)
        self.assertEqual(updates.compare_versions("v0.10.1", "0.10.1"), 0)
        with self.assertRaises(ValueError):
            updates.parse_version("not-a-version")

    def test_latest_stable_release_ignores_drafts_prereleases_and_bad_versions(self):
        releases = [
            release_payload("v0.12.0", prerelease=True),
            release_payload("v0.13.0", draft=True),
            release_payload("broken"),
            release_payload("v0.11.1"),
            release_payload("v0.11.0"),
        ]
        selected = updates.select_latest_stable_release(releases)
        self.assertEqual(selected.tag_name, "v0.11.1")

    def test_platform_asset_selection_never_crosses_platforms(self):
        release = updates.ReleaseInfo.from_dict(release_payload())
        mac = updates.select_asset(release, "darwin", "arm64")
        windows = updates.select_asset(release, "win32", "AMD64")
        self.assertEqual(mac.name, "Astra-macOS-arm64.dmg")
        self.assertEqual(windows.name, "Astra-Setup.exe")
        self.assertIsNone(updates.select_asset(release, "linux", "x86_64"))
        release.assets = [windows]
        self.assertIsNone(updates.select_asset(release, "darwin", "arm64"))

    def test_fetch_latest_release_uses_real_http_and_filters_response(self):
        payloads = [release_payload("v0.12.0", prerelease=True), release_payload()]
        requests: list[str] = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - stdlib callback
                requests.append(self.path)
                body = json.dumps(payloads).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, _format: str, *_args: object) -> None:
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            release = updates.fetch_latest_release(
                transport=lambda url: updates.urlopen_bytes(
                    f"http://127.0.0.1:{server.server_port}/repos/fangshuituilaji/astra-agent/releases",
                    timeout=2.0,
                )
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual(release.tag_name, "v0.11.1")
        self.assertEqual(len(requests), 1)


class UpdateDownloadTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.payload = b"verified-dmg"
        self.release = updates.ReleaseInfo.from_dict(release_payload())
        self.asset = updates.select_asset(self.release, "darwin", "arm64")
        self.manifest = updates.UpdateAsset.from_dict(
            {
                "name": "Astra-update.json",
                "browser_download_url": "https://github.com/fangshuituilaji/astra-agent/releases/download/v0.11.1/Astra-update.json",
                **manifest_payload(self.payload)["assets"]["Astra-macOS-arm64.dmg"],
            }
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_download_checks_size_and_sha256_and_reports_progress(self):
        destination = self.root / "downloads" / "Astra-macOS-arm64.dmg"
        progress: list[int] = []

        result = updates.download_asset(
            self.asset,
            destination,
            transport=lambda _url, timeout=30.0: self.payload,
            expected_size=len(self.payload),
            expected_sha256=hashlib.sha256(self.payload).hexdigest(),
            progress_cb=progress.append,
        )

        self.assertEqual(result, destination)
        self.assertEqual(destination.read_bytes(), self.payload)
        self.assertTrue(progress)
        self.assertEqual(progress[-1], 100)

    def test_truncated_download_is_rejected_and_partial_file_removed(self):
        destination = self.root / "Astra-macOS-arm64.dmg"
        with self.assertRaises(updates.UpdateError) as caught:
            updates.download_asset(
                self.asset,
                destination,
                transport=lambda _url, timeout=30.0: self.payload[:-1],
                expected_size=len(self.payload),
                expected_sha256=hashlib.sha256(self.payload).hexdigest(),
            )
        self.assertEqual(caught.exception.code, "size_mismatch")
        self.assertFalse(destination.exists())

    def test_checksum_mismatch_is_rejected_and_partial_file_removed(self):
        destination = self.root / "Astra-macOS-arm64.dmg"
        with self.assertRaises(updates.UpdateError) as caught:
            updates.download_asset(
                self.asset,
                destination,
                transport=lambda _url, timeout=30.0: self.payload,
                expected_size=len(self.payload),
                expected_sha256="0" * 64,
            )
        self.assertEqual(caught.exception.code, "checksum_mismatch")
        self.assertFalse(destination.exists())

    def test_missing_manifest_entry_is_an_explicit_error(self):
        with self.assertRaises(updates.UpdateError) as caught:
            updates.asset_checksum(self.manifest, "Astra-macOS-arm64.dmg")
        self.assertEqual(caught.exception.code, "manifest_missing")


class UpdateServiceTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.state_file = self.root / "update-state.json"
        self.release = updates.ReleaseInfo.from_dict(release_payload())
        self.payload = b"dmg"
        self.install_calls: list[str] = []
        self.restart_calls: list[str] = []

    def tearDown(self):
        self._tmp.cleanup()

    def make_service(self, **overrides):
        def transport(url, timeout=30.0):
            if url.endswith("Astra-update.json"):
                return json.dumps(manifest_payload(self.payload)).encode("utf-8")
            return self.payload

        kwargs = {
            "state_file": self.state_file,
            "current_version": "0.11.0",
            "platform": "darwin",
            "arch": "arm64",
            "desktop_root": self.root,
            "release_provider": lambda: self.release,
            "installer": lambda asset, destination: self.install_calls.append(destination.name),
            "restarter": lambda: self.restart_calls.append("restart"),
            "transport": transport,
        }
        kwargs.update(overrides)
        return updates.UpdateService(**kwargs)

    def status_dict(self, status):
        return status.to_dict() if hasattr(status, "to_dict") else dict(status)

    def test_startup_prompts_once_per_version_and_keeps_available_status(self):
        service = self.make_service()
        first = self.status_dict(service.check_for_updates(startup=True))
        second = self.status_dict(service.check_for_updates(startup=True))
        manual = self.status_dict(service.check_for_updates(startup=False))

        self.assertEqual(first["status"], "available")
        self.assertTrue(first["reminder_visible"])
        self.assertFalse(second["reminder_visible"])
        self.assertFalse(manual["reminder_visible"])
        self.assertTrue(manual["available"])
        self.assertEqual(manual["latest_version"], "0.11.1")
        self.assertTrue(self.state_file.is_file())
        self.assertEqual(json.loads(self.state_file.read_text(encoding="utf-8"))["reminded_version"], "0.11.1")

    def test_new_version_reminds_again_even_after_previous_version_was_dismissed(self):
        service = self.make_service()
        service.check_for_updates(startup=True)
        newer = updates.ReleaseInfo.from_dict(release_payload("v0.11.2"))
        service = self.make_service(release_provider=lambda: newer)
        result = self.status_dict(service.check_for_updates(startup=True))
        self.assertTrue(result["reminder_visible"])
        self.assertEqual(result["latest_version"], "0.11.2")

    def test_no_update_or_older_server_never_prompts_or_downgrades(self):
        for tag in ("v0.11.0", "v0.10.9"):
            with self.subTest(tag=tag):
                service = self.make_service(
                    current_version="0.11.0",
                    release_provider=lambda tag=tag: updates.ReleaseInfo.from_dict(release_payload(tag)),
                )
                result = self.status_dict(service.check_for_updates(startup=True))
                self.assertFalse(result["available"])
                self.assertFalse(result["reminder_visible"])
                self.assertEqual(self.restart_calls, [])

    def test_network_failure_preserves_previous_available_state(self):
        service = self.make_service()
        service.check_for_updates(startup=True)

        def fail():
            raise OSError("offline")

        result = self.status_dict(service.check_for_updates(startup=True, release_provider=fail))
        self.assertEqual(result["status"], "error")
        self.assertTrue(result["available"])
        self.assertIn("offline", result["error"])

    def test_install_downloads_verified_asset_then_installs_and_restarts_once(self):
        service = self.make_service()
        service.check_for_updates(startup=True)
        result = self.status_dict(service.install_update())
        self.assertEqual(result["status"], "restart_required")
        self.assertTrue(result["restart_required"])
        self.assertEqual(self.install_calls, ["Astra-macOS-arm64.dmg"])
        self.assertEqual(self.restart_calls, ["restart"])

    def test_install_refuses_while_any_task_is_running(self):
        service = self.make_service()
        service.check_for_updates(startup=True)
        with self.assertRaises(updates.UpdateError) as caught:
            service.install_update(task_running=True)
        self.assertEqual(caught.exception.code, "task_running")
        self.assertEqual(self.install_calls, [])
        self.assertEqual(self.restart_calls, [])

    def test_missing_platform_asset_never_downloads_or_installs(self):
        service = self.make_service(platform="linux")
        service.check_for_updates(startup=True)
        with self.assertRaises(updates.UpdateError) as caught:
            service.install_update()
        self.assertEqual(caught.exception.code, "asset_missing")
        self.assertEqual(self.install_calls, [])
        self.assertEqual(self.restart_calls, [])

    def test_install_failure_keeps_current_version_and_allows_retry(self):
        def fail(_asset, _destination):
            raise OSError("installer failed")

        service = self.make_service(installer=fail)
        service.check_for_updates(startup=True)
        with self.assertRaises(updates.UpdateError) as caught:
            service.install_update()
        self.assertEqual(caught.exception.code, "install_failed")
        status = self.status_dict(service.get_status())
        self.assertTrue(status["available"])
        self.assertEqual(status["current_version"], "0.11.0")
        self.assertEqual(self.restart_calls, [])
        self.assertTrue(status["error"])

    def test_concurrent_install_requests_have_only_one_side_effect(self):
        started = threading.Event()
        release = threading.Event()
        calls: list[str] = []

        def slow_install(_asset, destination):
            calls.append(destination.name)
            started.set()
            self.assertTrue(release.wait(2))

        service = self.make_service(installer=slow_install)
        service.check_for_updates(startup=True)
        errors: list[Exception] = []

        def install():
            try:
                service.install_update()
            except Exception as exc:  # noqa: BLE001 - test captures concurrent rejection
                errors.append(exc)

        threads = [threading.Thread(target=install) for _ in range(2)]
        threads[0].start()
        self.assertTrue(started.wait(2))
        threads[1].start()
        time.sleep(0.05)
        release.set()
        for thread in threads:
            thread.join(timeout=3)
        self.assertEqual(calls, ["Astra-macOS-arm64.dmg"])
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], updates.UpdateError)
        self.assertEqual(errors[0].code, "busy")

    def test_source_runtime_is_not_update_capable(self):
        service = self.make_service(desktop_root=None, frozen=False)
        result = self.status_dict(service.check_for_updates(startup=True))
        self.assertFalse(result["update_capable"])
        self.assertEqual(result["status"], "unsupported")

    def test_manifest_payload_selects_checksum_for_each_platform_asset(self):
        manifest = updates.checksum_manifest(manifest_payload(self.payload))
        self.assertEqual(manifest["Astra-macOS-arm64.dmg"]["size"], len(self.payload))
        self.assertEqual(manifest["Astra-Setup.exe"]["sha256"], hashlib.sha256(self.payload).hexdigest())


class DesktopUpdateBridgeTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()

    def tearDown(self):
        self._tmp.cleanup()

    def test_bridge_exposes_state_and_serializes_update_operations(self):
        calls: list[tuple[str, bool]] = []

        class FakeService:
            def check_for_updates(self, startup=False):
                calls.append(("check", startup))
                return {**AVAILABLE_UPDATE_FOR_BRIDGE, "reminder_visible": startup}

            def get_status(self):
                return dict(AVAILABLE_UPDATE_FOR_BRIDGE)

            def install_update(self, task_running=False):
                calls.append(("install", task_running))
                if task_running:
                    raise updates.UpdateError("请先等待任务结束", code="task_running")
                return {**AVAILABLE_UPDATE_FOR_BRIDGE, "status": "restart_required", "restart_required": True}

        from app.desktop import DesktopBridge

        bridge = DesktopBridge(
            app=SimpleNamespace(state=SimpleNamespace(default_workspace=self.root)),
            workspace=str(self.root),
            needs_selection=False,
            config_file=self.root / "config.json",
            update_service=FakeService(),
        )
        self.assertTrue(bridge.get_update_state()["available"])
        self.assertTrue(bridge.check_for_updates(startup=True)["reminder_visible"])
        self.assertTrue(bridge.install_update()["restart_required"])
        self.assertEqual(calls, [("check", True), ("install", False)])

    def test_bridge_refuses_install_when_backend_has_running_tasks(self):
        class FakeService:
            def install_update(self, task_running=False):
                self.task_running = task_running
                if task_running:
                    raise updates.UpdateError("请先等待任务结束", code="task_running")
                return {}

        from app.desktop import DesktopBridge

        service = FakeService()
        app = SimpleNamespace(
            state=SimpleNamespace(
                default_workspace=self.root,
                manager=SimpleNamespace(has_any_running=True),
            )
        )
        bridge = DesktopBridge(
            app=app,
            workspace=str(self.root),
            needs_selection=False,
            config_file=self.root / "config.json",
            update_service=service,
        )
        result = bridge.install_update()
        self.assertTrue(service.task_running)
        self.assertEqual(result["error_code"], "task_running")
        self.assertIn("任务", result["error"])

    def test_state_payload_only_enables_updates_for_injected_desktop_bridge(self):
        from fastapi.testclient import TestClient

        from app.config import Settings
        from app.main import create_app

        common = {
            "settings": Settings(magpie_enabled=False),
            "default_workspace": self.root,
            "sessions_dir": self.root / "sessions",
            "config_file": self.root / "config.json",
            "attachments_dir": self.root / "attachments",
            "jobs_dir": self.root / "jobs",
        }
        web_app = create_app(**common)
        with TestClient(web_app) as client:
            payload = client.get("/api/state").json()
        self.assertFalse(payload["update_capable"])
        self.assertEqual(payload["update_state"]["status"], "unsupported")

        bridge = SimpleNamespace(
            get_update_state=lambda: {
                "update_capable": True,
                "status": "available",
                "available": True,
                "latest_version": "0.11.1",
            }
        )
        desktop_app = create_app(**common, desktop_bridge=bridge)
        with TestClient(desktop_app) as client:
            payload = client.get("/api/state").json()
        self.assertTrue(payload["update_capable"])
        self.assertEqual(payload["update_state"]["latest_version"], "0.11.1")


class UpdateInstallerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.dmg = self.root / "Astra-macOS-arm64.dmg"
        self.dmg.write_bytes(b"dmg")

    def tearDown(self):
        self._tmp.cleanup()

    def test_macos_update_replaces_bundle_and_preserves_user_data(self):
        app = self.root / "Applications" / "Astra.app"
        (app / "Contents").mkdir(parents=True)
        (app / "Contents" / "old.txt").write_text("old", encoding="utf-8")
        user_home = self.root / "home" / ".astra"
        user_home.mkdir(parents=True)
        (user_home / "config.json").write_text('{"keep":true}', encoding="utf-8")
        mount = self.root / "mounted"
        (mount / "Astra.app" / "Contents").mkdir(parents=True)
        (mount / "Astra.app" / "Contents" / "new.txt").write_text("new", encoding="utf-8")
        commands: list[list[str]] = []

        def runner(command, **kwargs):
            commands.append(command)
            self.assertTrue(kwargs.get("check"))
            if command[0].endswith("hdiutil") and "attach" in command:
                return SimpleNamespace(returncode=0, stdout=str(mount))
            if not command[0].endswith("hdiutil"):
                import shutil

                shutil.copytree(mount / "Astra.app", app, dirs_exist_ok=True)
            return SimpleNamespace(returncode=0, stdout="")

        updates.install_macos_update(
            self.dmg,
            app,
            user_home=user_home,
            command_runner=runner,
            mount_root=self.root / "mounts",
        )
        self.assertTrue((app / "Contents" / "new.txt").is_file())
        self.assertFalse((app / "Contents" / "old.txt").exists())
        self.assertEqual((user_home / "config.json").read_text(encoding="utf-8"), '{"keep":true}')
        self.assertTrue(any("hdiutil" in command[0] for command in commands))

    def test_macos_failure_restores_original_bundle_and_cleans_mount(self):
        app = self.root / "Applications" / "Astra.app"
        (app / "Contents").mkdir(parents=True)
        (app / "Contents" / "old.txt").write_text("old", encoding="utf-8")
        mount = self.root / "mounted"
        (mount / "Astra.app" / "Contents").mkdir(parents=True)
        (mount / "Astra.app" / "Contents" / "new.txt").write_text("new", encoding="utf-8")
        mount_root = self.root / "mounts"

        def runner(command, **kwargs):
            self.assertTrue(kwargs.get("check"))
            if command[0].endswith("hdiutil") and "attach" in command:
                return SimpleNamespace(returncode=0, stdout=str(mount))
            if not command[0].endswith("hdiutil"):
                import shutil

                shutil.copytree(mount / "Astra.app", app, dirs_exist_ok=True)
                raise OSError("copy failed")
            return SimpleNamespace(returncode=0, stdout="")

        with self.assertRaises(updates.UpdateError) as caught:
            updates.install_macos_update(
                self.dmg,
                app,
                command_runner=runner,
                mount_root=mount_root,
            )
        self.assertEqual(caught.exception.code, "install_failed")
        self.assertTrue((app / "Contents" / "old.txt").is_file())
        self.assertFalse((app / "Contents" / "new.txt").exists())
        if mount_root.exists():
            self.assertEqual(list(mount_root.iterdir()), [])

    def test_windows_update_targets_existing_install_and_rolls_back_on_failure(self):
        install_dir = self.root / "Programs" / "Astra"
        install_dir.mkdir(parents=True)
        (install_dir / "Astra.exe").write_bytes(b"old")
        (install_dir / "install_meta.json").write_text(
            json.dumps({"app": "Astra", "version": "0.11.0", "install_dir": str(install_dir)}),
            encoding="utf-8",
        )
        user_home = self.root / "home" / ".astra"
        user_home.mkdir(parents=True)
        (user_home / "config.json").write_text('{"keep":true}', encoding="utf-8")
        setup = self.root / "Astra-Setup.exe"
        setup.write_bytes(b"setup")
        commands: list[list[str]] = []

        def fail_runner(command, **kwargs):
            commands.append(command)
            self.assertIn("--silent", command)
            self.assertIn(str(install_dir), command)
            self.assertTrue(kwargs.get("check"))
            (install_dir / "Astra.exe").write_bytes(b"partially-installed")
            raise OSError("setup failed")

        with self.assertRaises(updates.UpdateError) as caught:
            updates.install_windows_update(
                setup,
                install_dir,
                user_home,
                command_runner=fail_runner,
            )
        self.assertEqual(caught.exception.code, "install_failed")
        self.assertEqual((install_dir / "Astra.exe").read_bytes(), b"old")
        self.assertTrue((install_dir / "install_meta.json").is_file())
        self.assertEqual((user_home / "config.json").read_text(encoding="utf-8"), '{"keep":true}')
        self.assertEqual(len(commands), 1)


if __name__ == "__main__":
    unittest.main()

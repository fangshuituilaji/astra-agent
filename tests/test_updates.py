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
from unittest import mock
from urllib.parse import urlparse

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


def write_astra_app(app: Path, *, bundle_id: str = "com.astra.desktop", marker: str = "old") -> None:
    import plistlib

    contents = app / "Contents"
    contents.mkdir(parents=True, exist_ok=True)
    (contents / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleIdentifier": bundle_id,
        "CFBundleShortVersionString": "0.11.1",
    }))
    (contents / f"{marker}.txt").write_text(marker, encoding="utf-8")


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

    def test_asset_url_must_belong_to_same_official_release_tag(self):
        asset = updates.UpdateAsset(
            name="Astra-macOS-arm64.dmg",
            browser_download_url="https://github.com/fangshuituilaji/astra-agent/releases/download/v0.12.0/Astra-macOS-arm64.dmg",
            size=3,
        )
        with self.assertRaises(updates.UpdateError) as caught:
            updates.asset_release_url(asset, "v0.11.1")
        self.assertEqual(caught.exception.code, "unsafe_url")

    def test_official_asset_url_for_matching_tag_is_accepted(self):
        asset = updates.select_asset(updates.ReleaseInfo.from_dict(release_payload()), "darwin", "arm64")
        self.assertEqual(
            updates.asset_release_url(asset, "v0.11.1"),
            asset.browser_download_url,
        )

    def test_macos_package_requires_astra_bundle_identifier(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            app = root / "Applications" / "Astra.app"
            write_astra_app(app)
            dmg = root / "Astra-macOS-arm64.dmg"
            dmg.write_bytes(b"dmg")
            mount = root / "mounted"
            write_astra_app(mount / "Astra.app", bundle_id="com.example.other", marker="new")

            def runner(command, **kwargs):
                if command[0].endswith("hdiutil") and "attach" in command:
                    return SimpleNamespace(returncode=0, stdout=str(mount))
                return SimpleNamespace(returncode=0, stdout="")

            with self.assertRaises(updates.UpdateError) as caught:
                updates.install_macos_update(
                    dmg,
                    app,
                    command_runner=runner,
                    mount_root=root / "mounts",
                )
            self.assertEqual(caught.exception.code, "invalid_package")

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

    def test_streaming_download_reports_intermediate_progress_and_verifies_bytes(self):
        destination = self.root / "streamed.dmg"
        progress: list[int] = []
        payload = self.payload * 40000

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - stdlib callback
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                for start in range(0, len(payload), 4096):
                    self.wfile.write(payload[start:start + 4096])
                    self.wfile.flush()

            def log_message(self, _format: str, *_args: object) -> None:
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        real_urlopen = updates.urllib.request.urlopen

        def route_to_local(request, timeout=30.0):
            return real_urlopen(f"http://127.0.0.1:{server.server_port}/asset", timeout=timeout)

        try:
            with mock.patch.object(updates.urllib.request, "urlopen", side_effect=route_to_local):
                result = updates.download_asset(
                    self.asset,
                    destination,
                    stream=True,
                    expected_size=len(payload),
                    expected_sha256=hashlib.sha256(payload).hexdigest(),
                    progress_cb=progress.append,
                )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual(result.read_bytes(), payload)
        self.assertTrue(any(0 < value < 100 for value in progress), progress)
        self.assertEqual(progress[-1], 100)

    def test_streaming_download_rejects_truncated_chunks(self):
        destination = self.root / "truncated.dmg"
        class Response:
            def __init__(self, payload):
                self.payload = payload
                self.sent = False

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _size):
                if self.sent:
                    return b""
                self.sent = True
                return self.payload[:-1]

        response = Response(self.payload)
        with mock.patch.object(updates.urllib.request, "urlopen", return_value=response):
            with self.assertRaises(updates.UpdateError) as caught:
                updates.download_asset(
                    self.asset,
                    destination,
                    stream=True,
                    expected_size=len(self.payload),
                    expected_sha256=hashlib.sha256(self.payload).hexdigest(),
                )
        self.assertEqual(caught.exception.code, "size_mismatch")
        self.assertFalse(destination.exists())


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
        service._release = self.release

        def fail():
            raise OSError("offline")

        result = self.status_dict(service.check_for_updates(startup=True, release_provider=fail))
        self.assertEqual(result["status"], "error")
        self.assertTrue(result["available"])
        self.assertIn("offline", result["error"])

    def test_offline_without_release_does_not_claim_update_available(self):
        service = self.make_service()
        result = self.status_dict(service.check_for_updates(startup=True, release_provider=lambda: (_ for _ in ()).throw(OSError("offline"))))
        self.assertEqual(result["status"], "error")
        self.assertFalse(result["available"])
        self.assertFalse(result["reminder_visible"])

    def test_missing_platform_asset_is_not_available_and_never_reminds(self):
        payload = release_payload()
        payload["assets"] = [asset for asset in payload["assets"] if asset["name"] != "Astra-macOS-arm64.dmg"]
        service = self.make_service(release_provider=lambda: updates.ReleaseInfo.from_dict(payload))
        result = self.status_dict(service.check_for_updates(startup=True))
        self.assertFalse(result["available"])
        self.assertFalse(result["reminder_visible"])
        self.assertEqual(result["status"], "asset_missing")

    def test_get_status_returns_progress_while_download_is_blocked(self):
        started = threading.Event()
        release = threading.Event()
        progress: list[int] = []

        def transport(url, timeout=30.0):
            if url.endswith("Astra-update.json"):
                return json.dumps(manifest_payload(self.payload)).encode("utf-8")
            started.set()
            self.assertTrue(release.wait(2))
            return self.payload

        service = self.make_service(transport=transport)
        service.check_for_updates(startup=True)
        thread = threading.Thread(target=lambda: service.install_update())
        thread.start()
        self.assertTrue(started.wait(2))
        status = service.get_status()
        self.assertEqual(status["status"], "downloading")
        release.set()
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())

    def test_task_started_during_download_prevents_staging_or_exit(self):
        started = threading.Event()
        release = threading.Event()
        staged: list[object] = []
        task_running = {"value": False}

        def transport(url, timeout=30.0):
            if url.endswith("Astra-update.json"):
                return json.dumps(manifest_payload(self.payload)).encode("utf-8")
            started.set()
            self.assertTrue(release.wait(2))
            return self.payload

        service = self.make_service(
            transport=transport,
            worker_stager=lambda *args, **kwargs: staged.append((args, kwargs)),
        )
        service.check_for_updates(startup=True)

        def install():
            with self.assertRaises(updates.UpdateError) as caught:
                service.install_update(task_running_provider=lambda: task_running["value"])
            self.assertEqual(caught.exception.code, "task_running")

        thread = threading.Thread(target=install)
        thread.start()
        self.assertTrue(started.wait(2))
        task_running["value"] = True
        release.set()
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(staged, [])
        self.assertEqual(self.restart_calls, [])
        self.assertEqual(self.install_calls, [])

    def test_manifest_version_mismatch_rejects_before_download_or_install(self):
        def transport(url, timeout=30.0):
            if url.endswith("Astra-update.json"):
                payload = manifest_payload(self.payload)
                payload["version"] = "0.12.0"
                return json.dumps(payload).encode("utf-8")
            return self.payload

        service = self.make_service(transport=transport)
        service.check_for_updates(startup=True)
        with self.assertRaises(updates.UpdateError) as caught:
            service.install_update()
        self.assertIn(caught.exception.code, ("version_mismatch", "invalid_manifest"))
        self.assertEqual(self.install_calls, [])
        self.assertEqual(self.restart_calls, [])

    def test_install_downloads_verified_asset_then_installs_and_restarts_once(self):
        service = self.make_service()
        service.check_for_updates(startup=True)
        result = self.status_dict(service.install_update())
        self.assertEqual(result["status"], "restart_required")
        self.assertTrue(result["restart_required"])
        self.assertEqual(self.install_calls, ["Astra-macOS-arm64.dmg"])
        self.assertEqual(self.restart_calls, ["restart"])

    def test_install_update_clears_reminder_visible_in_downloading_installing_and_restart_required(self):
        started = threading.Event()
        release_download = threading.Event()
        observed: dict[str, object] = {}
        errors: list[Exception] = []

        def transport(url, timeout=30.0):
            if url.endswith("Astra-update.json"):
                return json.dumps(manifest_payload(self.payload)).encode("utf-8")
            started.set()
            self.assertTrue(release_download.wait(2))
            return self.payload

        def installer(_asset, _destination):
            installing = self.status_dict(service.get_status())
            observed["installing_status"] = installing["status"]
            observed["installing_reminder_visible"] = installing["reminder_visible"]

        service = self.make_service(transport=transport, installer=installer)
        self.assertTrue(service.check_for_updates(startup=True)["reminder_visible"])

        def run_install():
            try:
                service.install_update()
            except Exception as exc:  # noqa: BLE001 - test captures install failure
                errors.append(exc)

        thread = threading.Thread(target=run_install)
        thread.start()
        try:
            self.assertTrue(started.wait(2))
            downloading = self.status_dict(service.get_status())
            self.assertEqual(downloading["status"], "downloading")
            observed["downloading_reminder_visible"] = downloading["reminder_visible"]
        finally:
            release_download.set()
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        final = self.status_dict(service.get_status())
        self.assertEqual(final["status"], "restart_required")
        self.assertFalse(observed["downloading_reminder_visible"], "进入 downloading 时必须清除 reminder_visible")
        self.assertEqual(observed["installing_status"], "installing")
        self.assertFalse(observed["installing_reminder_visible"], "进入 installing 时必须清除 reminder_visible")
        self.assertFalse(final["reminder_visible"], "进入 restart_required 时必须清除 reminder_visible")

    def test_install_failure_clears_reminder_visible_and_keeps_retry_available(self):
        for failure in ("download_checksum", "installer"):
            with self.subTest(failure=failure):
                state_file = self.root / f"failure-{failure}.json"
                if failure == "download_checksum":
                    def transport(url, timeout=30.0):
                        if url.endswith("Astra-update.json"):
                            return json.dumps(manifest_payload(self.payload)).encode("utf-8")
                        return b"bad"

                    service = self.make_service(state_file=state_file, transport=transport)
                else:
                    def installer(_asset, _destination):
                        raise OSError("installer failed")

                    service = self.make_service(state_file=state_file, installer=installer)
                self.assertTrue(service.check_for_updates(startup=True)["reminder_visible"])
                with self.assertRaises(updates.UpdateError):
                    service.install_update()
                status = self.status_dict(service.get_status())
                self.assertEqual(status["status"], "error")
                self.assertTrue(status["available"], "失败后应保留可重试状态")
                self.assertFalse(status["reminder_visible"], "更新失败后必须清除 reminder_visible")

    def test_frozen_install_stages_independent_worker_only_after_verified_download(self):
        staged: list[dict[str, object]] = []

        def stager(destination, state_file, install_dir, user_home, *, wait_for_pid, expected_version):
            self.assertEqual(updates.parse_version(expected_version), (0, 11, 1))
            self.assertEqual(destination.read_bytes(), self.payload)
            staged.append({
                "destination": destination,
                "state_file": state_file,
                "install_dir": install_dir,
                "user_home": user_home,
                "wait_for_pid": wait_for_pid,
            })
            return state_file

        app_root = self.root / "Astra.app"
        service = self.make_service(
            desktop_root=app_root,
            frozen=True,
            worker_stager=stager,
            installer=lambda _asset, _destination: self.install_calls.append("sync-installer"),
        )
        service.check_for_updates(startup=True)
        with mock.patch.object(updates.os, "getpid", return_value=4321), mock.patch.object(
            updates.sys, "frozen", True, create=True
        ):
            result = self.status_dict(service.install_update())
        self.assertEqual(result["status"], "restart_required")
        self.assertEqual(self.install_calls, [], "冻结版不得在旧进程中同步安装")
        self.assertEqual(self.restart_calls, ["restart"], "旧应用应退出，由独立 worker 接管")
        self.assertEqual(len(staged), 1)
        self.assertEqual(staged[0]["wait_for_pid"], 4321)
        self.assertEqual(staged[0]["install_dir"], app_root)
        self.assertEqual(staged[0]["destination"].name, "Astra-macOS-arm64.dmg")
        self.assertTrue(staged[0]["destination"].is_file())

    def test_invalid_download_never_stages_worker_or_exits_application(self):
        staged: list[object] = []

        def transport(url, timeout=30.0):
            if url.endswith("Astra-update.json"):
                return json.dumps(manifest_payload(self.payload)).encode("utf-8")
            return b"bad"

        service = self.make_service(
            transport=transport,
            frozen=True,
            worker_stager=lambda *args, **kwargs: staged.append((args, kwargs)),
        )
        service.check_for_updates(startup=True)
        with self.assertRaises(updates.UpdateError) as caught:
            with mock.patch.object(updates.sys, "frozen", True, create=True):
                service.install_update()
        self.assertEqual(caught.exception.code, "checksum_mismatch")
        self.assertEqual(staged, [])
        self.assertEqual(self.restart_calls, [])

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
        self.assertIn(caught.exception.code, ("asset_missing", "no_update"))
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

    def test_new_version_after_successful_worker_does_not_restore_available_state(self):
        self.state_file.write_text(
            json.dumps({
                "reminded_version": "0.11.1",
                "available": True,
                "latest_version": "0.11.1",
                "asset_name": "Astra-macOS-arm64.dmg",
                "asset_size": 3,
                "sha256": "a" * 64,
                "release_notes": "已安装版本",
                "published_at": "2026-12-22T00:00:00Z",
            }),
            encoding="utf-8",
        )
        service = self.make_service(current_version="0.11.1")
        initial = self.status_dict(service.get_status())
        self.assertFalse(initial["available"])
        self.assertEqual(initial["status"], "current")
        checked = self.status_dict(service.check_for_updates(startup=True))
        self.assertFalse(checked["available"])
        self.assertFalse(checked["reminder_visible"])
        self.assertEqual(checked["status"], "current")

    def test_persisted_available_without_loaded_release_is_not_installable(self):
        self.state_file.write_text(
            json.dumps({
                "available": True,
                "latest_version": "0.11.1",
                "asset_name": "Astra-macOS-arm64.dmg",
                "asset_size": 3,
                "sha256": "a" * 64,
            }),
            encoding="utf-8",
        )
        service = self.make_service()
        initial = self.status_dict(service.get_status())
        self.assertFalse(initial["available"])
        self.assertIsNone(service._release)
        with self.assertRaises(updates.UpdateError) as caught:
            service.install_update()
        self.assertEqual(caught.exception.code, "no_update")
        self.assertEqual(self.install_calls, [])
        self.assertEqual(self.restart_calls, [])

    def test_completed_worker_state_is_cleaned_and_does_not_resurrect_errors(self):
        worker_file = Path(updates._worker_state_path(self.state_file))
        worker_file.write_text(
            json.dumps({"status": "completed", "latest_version": "0.11.1"}),
            encoding="utf-8",
        )
        self.state_file.write_text(
            json.dumps({
                "available": False,
                "latest_version": "0.11.1",
                "current_version": "0.11.1",
                "error": "old error",
                "error_code": "install_failed",
            }),
            encoding="utf-8",
        )
        service = self.make_service(current_version="0.11.1")
        status = service.check_for_updates(startup=True)
        self.assertEqual(status["status"], "current")
        self.assertFalse(status["available"])
        self.assertEqual(status["error"], "")
        self.assertFalse(worker_file.exists())

    def test_manifest_payload_selects_checksum_for_each_platform_asset(self):
        manifest = updates.checksum_manifest(manifest_payload(self.payload))
        self.assertEqual(manifest["Astra-macOS-arm64.dmg"]["size"], len(self.payload))
        self.assertEqual(manifest["Astra-Setup.exe"]["sha256"], hashlib.sha256(self.payload).hexdigest())

    def test_concurrent_check_returns_busy_without_overwriting_active_result(self):
        started = threading.Event()
        release = threading.Event()
        results: list[dict] = []

        def slow_provider():
            started.set()
            self.assertTrue(release.wait(2))
            return self.release

        service = self.make_service(release_provider=slow_provider)
        first_thread = threading.Thread(target=lambda: results.append(service.check_for_updates(startup=True)))
        first_thread.start()
        self.assertTrue(started.wait(2))
        busy = service.check_for_updates(startup=True)
        self.assertEqual(busy["error_code"], "busy")
        release.set()
        first_thread.join(timeout=3)
        self.assertEqual(results[0]["status"], "available")
        self.assertEqual(service.get_status()["status"], "available")
        self.assertEqual(service.get_status().get("error_code"), "")

    def test_failed_check_can_be_retried_without_stale_busy_state(self):
        service = self.make_service(release_provider=lambda: (_ for _ in ()).throw(OSError("offline")))
        self.assertEqual(service.check_for_updates(startup=True)["error_code"], "check_failed")
        retry = service.check_for_updates(startup=True, release_provider=lambda: self.release)
        self.assertEqual(retry["status"], "available")
        self.assertEqual(retry["error_code"], "")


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

            def install_update(self, task_running=False, task_running_provider=None):
                active = bool(task_running_provider and task_running_provider())
                calls.append(("install", active))
                if active:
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
            def install_update(self, task_running=False, task_running_provider=None):
                self.task_running = bool(task_running_provider and task_running_provider())
                if self.task_running:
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

    def test_bridge_detects_background_jobs_subagents_and_compaction_without_stopping_them(self):
        from app.desktop import DesktopBridge

        for source in ("jobs", "subagents", "compaction"):
            with self.subTest(source=source):
                service = SimpleNamespace(
                    task_running_provider=None,
                    get_status=lambda: {"update_capable": True, "available": True},
                    install_update=lambda task_running=False, task_running_provider=None: (_ for _ in ()).throw(
                        updates.UpdateError("请先等待任务结束", code="task_running")
                    ) if (task_running_provider and task_running_provider()) else {"status": "restart_required"},
                )
                state = SimpleNamespace(
                    default_workspace=self.root,
                    manager=SimpleNamespace(has_any_running=False, _compacting_sessions=set()),
                    job_manager=SimpleNamespace(_running_count=lambda: 0, list_jobs=lambda: []),
                    subagent_manager=SimpleNamespace(_running_count=lambda: 0),
                )
                if source == "jobs":
                    state.job_manager = SimpleNamespace(
                        _running_count=lambda: 0,
                        list_jobs=lambda: [{"job_id": "job_live", "status": "running"}],
                    )
                elif source == "subagents":
                    state.subagent_manager = SimpleNamespace(
                        _running_count=lambda: 1,
                        list_for_session=lambda *_args, **_kwargs: [],
                    )
                else:
                    state.manager._compacting_sessions.add("sess_compacting")
                bridge = DesktopBridge(
                    app=SimpleNamespace(state=state),
                    workspace=str(self.root),
                    needs_selection=False,
                    config_file=self.root / "config.json",
                    update_service=service,
                )
                result = bridge.install_update()
                self.assertEqual(result["error_code"], "task_running")
                self.assertTrue(service.task_running_provider())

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

    def test_desktop_main_injects_update_bridge_before_first_state_request(self):
        import app.desktop as desktop_module
        from app.config import Settings

        service = SimpleNamespace(
            get_status=lambda: {
                "update_capable": True,
                "status": "available",
                "available": True,
                "latest_version": "0.11.1",
            },
            check_for_updates=lambda startup=False: {
                "update_capable": True,
                "status": "available",
                "available": True,
                "latest_version": "0.11.1",
            },
        )
        webview = SimpleNamespace(
            FOLDER_DIALOG="FOLDER_DIALOG",
            screens=[],
            create_window=lambda *_args, **_kwargs: SimpleNamespace(destroy=lambda: None),
            start=lambda **_kwargs: None,
        )
        paths = desktop_module.DesktopPaths(
            data_dir=self.root,
            config_file=self.root / "config.json",
            log_file=self.root / "logs" / "astra.log",
            webview_storage=self.root / "webview",
            sessions_dir=self.root / "sessions",
        )
        import app.main as main_module

        original_create_app = main_module.create_app
        captured: dict[str, object] = {}
        first_state: dict[str, object] = {}

        def create_app(**kwargs):
            captured.update(kwargs)
            app_instance = original_create_app(**kwargs)
            captured["app_instance"] = app_instance
            return app_instance

        def start(**_kwargs):
            bridge = captured["desktop_bridge"]
            first_state["bridge_update_capable"] = bridge.get_update_state()["update_capable"]
            from fastapi.testclient import TestClient

            with TestClient(captured["app_instance"]) as client:
                first_state["payload"] = client.get("/api/state").json()

        webview.start = start

        with mock.patch.object(desktop_module.sys, "frozen", True, create=True), mock.patch.object(
            desktop_module.sys, "executable", str(self.root / "Astra.app" / "Contents" / "MacOS" / "Astra")
        ), mock.patch("app.updates.UpdateService", return_value=service), mock.patch(
            "app.main.create_app", side_effect=create_app
        ):
            desktop_module.main(
                webview_module=webview,
                settings=Settings(magpie_enabled=False),
                paths=paths,
            )
        bridge = captured.get("desktop_bridge")
        self.assertIsNotNone(bridge)
        self.assertTrue(bridge.get_update_state()["update_capable"])
        self.assertTrue(first_state["bridge_update_capable"])
        self.assertTrue(first_state["payload"]["update_capable"])
        self.assertEqual(first_state["payload"]["update_state"]["latest_version"], "0.11.1")


class DesktopRootAndWorkerTests(unittest.TestCase):
    def test_windows_worker_schedules_delayed_self_cleanup_instead_of_removing_live_bundle(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            worker_root = root / "home" / ".astra" / "updates" / "123"
            worker_root.mkdir(parents=True)
            live_file = worker_root / "AstraUpdater.exe"
            live_file.write_bytes(b"worker")
            commands: list[list[str]] = []
            processes: list[object] = []

            def popen(command, **kwargs):
                commands.append(command)
                process = SimpleNamespace(pid=9876)
                processes.append(process)
                return process

            with mock.patch.object(updates.subprocess, "Popen", side_effect=popen):
                updates.schedule_worker_cleanup(worker_root)
            self.assertEqual(len(commands), 1)
            command = commands[0]
            self.assertTrue(command[0].lower().endswith("cmd.exe") or command[0].lower() == "cmd")
            self.assertIn(str(worker_root), " ".join(command))
            self.assertIn("rd", " ".join(command).lower())
            self.assertTrue(live_file.exists(), "运行中的worker目录不能被同步删除")

    def test_stale_nonterminal_worker_without_live_pid_recovers_to_retryable_error(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            state_file = root / "update-state.json"
            worker_file = Path(updates._worker_state_path(state_file))
            worker_file.write_text(json.dumps({
                "status": "installing",
                "wait_for_pid": 99999999,
                "worker_pid": 99999999,
                "started_at": "2000-01-01T00:00:00Z",
                "expected_version": "0.11.1",
                "error": "",
            }), encoding="utf-8")
            service = updates.UpdateService(
                state_file,
                "0.11.0",
                desktop_root=root,
                platform="darwin",
                frozen=False,
            )
            status = service.get_status()
            self.assertEqual(status["status"], "error")
            self.assertTrue(status["available"])
            self.assertIn(status["error_code"], ("worker_failed", "worker_stopped"))
            self.assertFalse(worker_file.exists())

    def test_worker_persists_terminal_state_before_launching_either_version(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            install = root / "Applications" / "Astra.app"
            write_astra_app(install)
            mount = root / "mounted"
            write_astra_app(mount / "Astra.app", marker="new")
            download_dir = root / "update-download"
            download_dir.mkdir()
            asset = download_dir / "Astra-macOS-arm64.dmg"
            asset.write_bytes(b"dmg")
            state = root / "worker.json"
            main_state = root / "update-state.json"
            main_state.write_text(json.dumps({"latest_version": "0.11.1", "available": True}), encoding="utf-8")
            state.write_text(json.dumps({
                "state_file": str(main_state),
                "wait_for_pid": 4321,
                "worker_pid": 5432,
                "started_at": "2026-12-22T00:00:00Z",
                "expected_version": "0.11.1",
                "platform": "darwin",
                "asset_path": str(asset),
                "install_dir": str(install),
                "user_home": str(root / "home"),
                "status": "waiting_exit",
                "error": "",
            }), encoding="utf-8")
            observed: list[tuple[str, str, str]] = []

            def runner(command, **kwargs):
                if command[0] == "open":
                    observed.append((
                        "launch",
                        json.loads(state.read_text(encoding="utf-8"))["status"],
                        json.loads(main_state.read_text(encoding="utf-8"))["status"],
                    ))
                if command[0].endswith("hdiutil") and "attach" in command:
                    return SimpleNamespace(returncode=0, stdout=str(mount))
                if command[0].endswith("ditto"):
                    import shutil

                    shutil.copytree(mount / "Astra.app", Path(command[2]), symlinks=True)
                return SimpleNamespace(returncode=0, stdout="")

            with mock.patch.object(updates, "wait_for_process_exit"):
                result = updates.run_update_worker(state, command_runner=runner)
            self.assertEqual(result["status"], "completed")
            self.assertEqual(observed, [("launch", "completed", "current")])

    def test_frozen_mac_executable_resolves_to_app_bundle_root(self):
        executable = Path("/Applications/Astra.app/Contents/MacOS/Astra")
        self.assertEqual(
            updates.resolve_desktop_root(executable, "darwin", True),
            Path("/Applications/Astra.app"),
        )
        self.assertIsNone(updates.resolve_desktop_root(executable, "darwin", False))

    def test_frozen_windows_executable_resolves_to_install_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            executable = Path(temp).resolve() / "Astra.exe"
            self.assertEqual(
                updates.resolve_desktop_root(executable, "win32", True),
                executable.parent,
            )
            self.assertIsNone(updates.resolve_desktop_root(executable, "win32", False))

    def test_windows_worker_is_renamed_so_setup_taskkill_cannot_kill_it(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            install = root / "Programs" / "Astra"
            install.mkdir(parents=True)
            (install / "Astra.exe").write_bytes(b"old")
            (install / "install_meta.json").write_text(
                json.dumps({"app": "Astra", "version": "0.11.0", "install_dir": str(install)}),
                encoding="utf-8",
            )
            user_home = root / "home" / ".astra"
            user_home.mkdir(parents=True)
            asset = root / "Astra-Setup.exe"
            asset.write_bytes(b"setup")
            state = user_home / "update-state.json"
            commands: list[list[str]] = []

            with mock.patch.object(updates.sys, "frozen", True, create=True), mock.patch.object(
                updates.sys, "executable", str(install / "Astra.exe")
            ), mock.patch.object(updates.sys, "platform", "win32"):
                worker_state = updates.stage_update_worker(
                    asset,
                    state,
                    install,
                    user_home,
                    wait_for_pid=4321,
                    expected_version="0.11.1",
                    spawner=commands.append,
                )
            self.assertTrue(worker_state.is_file())
            self.assertEqual(len(commands), 1)
            worker_executable = Path(commands[0][0])
            self.assertEqual(worker_executable.name, "AstraUpdater.exe")
            self.assertNotEqual(worker_executable.name, "Astra.exe")
            self.assertTrue(worker_executable.is_file())
            payload = json.loads(worker_state.read_text(encoding="utf-8"))
            self.assertEqual(payload["wait_for_pid"], 4321)
            self.assertEqual(payload["status"], "waiting_exit")

    def test_worker_waits_for_old_pid_before_installing_and_launches_new_app(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            install = root / "Applications" / "Astra.app"
            write_astra_app(install)
            mount = root / "mounted"
            write_astra_app(mount / "Astra.app", marker="new")
            asset = root / "Astra-macOS-arm64.dmg"
            asset.write_bytes(b"dmg")
            state = root / "worker.json"
            state.write_text(
                json.dumps({
                    "state_file": str(root / "update-state.json"),
                    "wait_for_pid": 4321,
                    "platform": "darwin",
                    "asset_path": str(asset),
                    "install_dir": str(install),
                    "user_home": str(root / "home"),
                    "status": "waiting_exit",
                    "error": "",
                }),
                encoding="utf-8",
            )
            order: list[object] = []

            def wait(pid):
                order.append(("wait", pid))

            def runner(command, **kwargs):
                order.append(("command", command[0]))
                if command[0].endswith("hdiutil") and "attach" in command:
                    return SimpleNamespace(returncode=0, stdout=str(mount))
                if command[0].endswith("ditto"):
                    import shutil

                    shutil.copytree(mount / "Astra.app", Path(command[2]), symlinks=True)
                return SimpleNamespace(returncode=0, stdout="")

            with mock.patch.object(updates, "wait_for_process_exit", side_effect=wait):
                result = updates.run_update_worker(state, command_runner=runner)
            self.assertEqual(result["status"], "completed")
            self.assertEqual(order[0], ("wait", 4321))
            self.assertIn(("command", "open"), order)
            self.assertTrue((install / "Contents" / "new.txt").is_file())
            self.assertEqual(json.loads(state.read_text(encoding="utf-8"))["status"], "completed")

    def test_worker_install_failure_restores_old_bundle_and_records_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            install = root / "Applications" / "Astra.app"
            write_astra_app(install)
            mount = root / "mounted"
            write_astra_app(mount / "Astra.app", marker="new")
            asset = root / "Astra-macOS-arm64.dmg"
            asset.write_bytes(b"dmg")
            state = root / "worker.json"
            state.write_text(
                json.dumps({
                    "state_file": str(root / "update-state.json"),
                    "wait_for_pid": 4321,
                    "platform": "darwin",
                    "asset_path": str(asset),
                    "install_dir": str(install),
                    "user_home": str(root / "home"),
                    "status": "waiting_exit",
                    "error": "",
                }),
                encoding="utf-8",
            )

            def runner(command, **kwargs):
                if command[0].endswith("hdiutil") and "attach" in command:
                    return SimpleNamespace(returncode=0, stdout=str(mount))
                if command[0].endswith("ditto"):
                    raise OSError("copy failed")
                return SimpleNamespace(returncode=0, stdout="")

            with mock.patch.object(updates, "wait_for_process_exit"):
                result = updates.run_update_worker(state, command_runner=runner)
            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["error_code"], "install_failed")
            self.assertTrue((install / "Contents" / "old.txt").is_file())
            self.assertFalse((install / "Contents" / "new.txt").exists())

    def test_worker_cleans_download_directory_after_success_and_failure(self):
        for succeeds in (True, False):
            with self.subTest(succeeds=succeeds), tempfile.TemporaryDirectory() as temp:
                root = Path(temp).resolve()
                install = root / "Applications" / "Astra.app"
                write_astra_app(install)
                mount = root / "mounted"
                write_astra_app(mount / "Astra.app", marker="new")
                download_dir = root / "update-download"
                download_dir.mkdir()
                asset = download_dir / "Astra-macOS-arm64.dmg"
                asset.write_bytes(b"dmg")
                state = root / "worker.json"
                state.write_text(json.dumps({
                    "state_file": str(root / "update-state.json"),
                    "wait_for_pid": 4321,
                    "platform": "darwin",
                    "asset_path": str(asset),
                    "install_dir": str(install),
                    "user_home": str(root / "home"),
                    "status": "waiting_exit",
                    "error": "",
                }), encoding="utf-8")

                def runner(command, **kwargs):
                    if not succeeds and command[0].endswith("ditto"):
                        raise OSError("copy failed")
                    if command[0].endswith("hdiutil") and "attach" in command:
                        return SimpleNamespace(returncode=0, stdout=str(mount))
                    if command[0].endswith("ditto"):
                        import shutil

                        shutil.copytree(mount / "Astra.app", Path(command[2]), symlinks=True)
                    return SimpleNamespace(returncode=0, stdout="")

                with mock.patch.object(updates, "wait_for_process_exit"):
                    result = updates.run_update_worker(state, command_runner=runner)
                self.assertEqual(result["status"], "completed" if succeeds else "failed")
                self.assertFalse(download_dir.exists())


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
        write_astra_app(app)
        user_home = self.root / "home" / ".astra"
        user_home.mkdir(parents=True)
        (user_home / "config.json").write_text('{"keep":true}', encoding="utf-8")
        mount = self.root / "mounted"
        write_astra_app(mount / "Astra.app", marker="new")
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

    def test_macos_update_reads_real_hdiutil_tab_separated_mount_output(self):
        app = self.root / "Applications" / "Astra.app"
        write_astra_app(app, marker="old")
        mount = self.root / "mounted"
        write_astra_app(mount / "Astra.app", marker="new")

        def runner(command, **kwargs):
            if command[0].endswith("hdiutil") and "attach" in command:
                return SimpleNamespace(
                    returncode=0,
                    stdout=f"/dev/disk5s1\t41504653-0000-11AA-AA11-0030654\t{mount}\n",
                )
            if command[0].endswith("ditto"):
                import shutil

                shutil.copytree(mount / "Astra.app", Path(command[2]), symlinks=True)
            return SimpleNamespace(returncode=0, stdout="")

        updates.install_macos_update(
            self.dmg,
            app,
            command_runner=runner,
            mount_root=self.root / "mounts",
        )
        self.assertTrue((app / "Contents" / "new.txt").is_file())
        self.assertFalse((app / "Contents" / "old.txt").exists())

    def test_macos_failure_restores_original_bundle_and_cleans_mount(self):
        app = self.root / "Applications" / "Astra.app"
        write_astra_app(app)
        mount = self.root / "mounted"
        write_astra_app(mount / "Astra.app", marker="new")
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

    def test_windows_backup_copy_failure_never_changes_existing_install(self):
        install_dir = self.root / "Programs" / "Astra"
        install_dir.mkdir(parents=True)
        (install_dir / "Astra.exe").write_bytes(b"old")
        (install_dir / "install_meta.json").write_text(
            json.dumps({"app": "Astra", "version": "0.11.0", "install_dir": str(install_dir)}),
            encoding="utf-8",
        )
        user_home = self.root / "home" / ".astra"
        user_home.mkdir(parents=True)
        setup = self.root / "Astra-Setup.exe"
        setup.write_bytes(b"setup")

        def fail_copy(source, destination, **kwargs):
            Path(destination).mkdir(parents=True, exist_ok=True)
            (Path(destination) / "partial").write_bytes(b"partial")
            raise OSError("backup disk full")

        with mock.patch.object(updates.shutil, "copytree", side_effect=fail_copy):
            with self.assertRaises(updates.UpdateError) as caught:
                updates.install_windows_update(setup, install_dir, user_home)
        self.assertEqual(caught.exception.code, "install_failed")
        self.assertEqual((install_dir / "Astra.exe").read_bytes(), b"old")
        self.assertTrue((install_dir / "install_meta.json").is_file())
        self.assertFalse((install_dir / "partial").exists())

    def test_windows_install_metadata_version_mismatch_restores_old_install(self):
        install_dir = self.root / "Programs" / "Astra"
        install_dir.mkdir(parents=True)
        (install_dir / "Astra.exe").write_bytes(b"old")
        (install_dir / "install_meta.json").write_text(
            json.dumps({"app": "Astra", "version": "0.11.0", "install_dir": str(install_dir)}),
            encoding="utf-8",
        )
        user_home = self.root / "home" / ".astra"
        user_home.mkdir(parents=True)
        setup = self.root / "Astra-Setup.exe"
        setup.write_bytes(b"setup")

        def runner(command, **kwargs):
            (install_dir / "Astra.exe").write_bytes(b"new")
            (install_dir / "install_meta.json").write_text(
                json.dumps({"app": "Astra", "version": "0.11.0", "install_dir": str(install_dir)}),
                encoding="utf-8",
            )
            return SimpleNamespace(returncode=0)

        with self.assertRaises(updates.UpdateError) as caught:
            updates.install_windows_update(
                setup,
                install_dir,
                user_home,
                command_runner=runner,
                expected_version="0.11.1",
            )
        self.assertEqual(caught.exception.code, "version_mismatch")
        self.assertEqual((install_dir / "Astra.exe").read_bytes(), b"old")

    def test_macos_plist_version_mismatch_restores_old_bundle(self):
        import plistlib

        app = self.root / "Applications" / "Astra.app"
        write_astra_app(app)
        mount = self.root / "mounted"
        write_astra_app(mount / "Astra.app", marker="new")
        info_path = mount / "Astra.app" / "Contents" / "Info.plist"
        info = plistlib.loads(info_path.read_bytes())
        info["CFBundleShortVersionString"] = "0.11.0"
        info_path.write_bytes(plistlib.dumps(info))

        def runner(command, **kwargs):
            if command[0].endswith("hdiutil") and "attach" in command:
                return SimpleNamespace(returncode=0, stdout=str(mount))
            if command[0].endswith("ditto"):
                import shutil

                shutil.copytree(mount / "Astra.app", Path(command[2]), symlinks=True)
            return SimpleNamespace(returncode=0, stdout="")

        with self.assertRaises(updates.UpdateError) as caught:
            updates.install_macos_update(
                self.dmg,
                app,
                command_runner=runner,
                mount_root=self.root / "mounts",
                expected_version="0.11.1",
            )
        self.assertEqual(caught.exception.code, "version_mismatch")
        self.assertTrue((app / "Contents" / "old.txt").is_file())
        self.assertFalse((app / "Contents" / "new.txt").exists())


class UpdateBuildConsistencyTests(unittest.TestCase):
    OLD_COMMIT = "1111111111111111111111111111111111111111"
    NEW_COMMIT = "2222222222222222222222222222222222222222"
    AHEAD_COMMIT = "3333333333333333333333333333333333333333"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.state_file = self.root / "update-state.json"

    def tearDown(self):
        self._tmp.cleanup()

    def _release_dict(
        self,
        tag: str = "v0.12.0",
        *,
        published_at: str = "2026-12-22T00:00:00Z",
        draft: bool = False,
        prerelease: bool = False,
        notes: str = "构建更新",
        mac_payload: bytes = b"mac-v2",
        win_payload: bytes = b"win-v2",
    ) -> dict:
        return {
            "tag_name": tag,
            "draft": draft,
            "prerelease": prerelease,
            "published_at": published_at,
            "html_url": f"https://github.com/fangshuituilaji/astra-agent/releases/tag/{tag}",
            "body": notes,
            "assets": [
                {
                    "name": "Astra-macOS-arm64.dmg",
                    "size": len(mac_payload),
                    "browser_download_url": (
                        f"https://github.com/fangshuituilaji/astra-agent/releases/download/{tag}/Astra-macOS-arm64.dmg"
                    ),
                },
                {
                    "name": "Astra-Setup.exe",
                    "size": len(win_payload),
                    "browser_download_url": (
                        f"https://github.com/fangshuituilaji/astra-agent/releases/download/{tag}/Astra-Setup.exe"
                    ),
                },
                {
                    "name": "Astra-update.json",
                    "size": 128,
                    "browser_download_url": (
                        f"https://github.com/fangshuituilaji/astra-agent/releases/download/{tag}/Astra-update.json"
                    ),
                },
            ],
        }

    def _manifest_dict(
        self,
        *,
        version: str = "0.12.0",
        mac_payload: bytes = b"mac-v2",
        win_payload: bytes = b"win-v2",
        commit: str | None = NEW_COMMIT,
        built_at: str = "2026-12-22T12:00:00Z",
    ) -> dict:
        data: dict = {
            "version": version,
            "assets": {
                "Astra-macOS-arm64.dmg": {
                    "size": len(mac_payload),
                    "sha256": hashlib.sha256(mac_payload).hexdigest(),
                },
                "Astra-Setup.exe": {
                    "size": len(win_payload),
                    "sha256": hashlib.sha256(win_payload).hexdigest(),
                },
            },
        }
        if commit is not None:
            data["commit"] = commit
            data["built_at"] = built_at
            data["assets"]["Astra-macOS-arm64.dmg"]["commit"] = commit
            data["assets"]["Astra-macOS-arm64.dmg"]["built_at"] = built_at
            data["assets"]["Astra-Setup.exe"]["commit"] = commit
            data["assets"]["Astra-Setup.exe"]["built_at"] = built_at
        return data

    def _make_win_install(self, name: str = "AstraWin", *, version: str = "0.12.0", commit: str | None = None, asset_sha256: str | None = None) -> Path:
        install_dir = self.root / name
        (install_dir / "_internal").mkdir(parents=True, exist_ok=True)
        (install_dir / "Astra.exe").write_bytes(b"old-exe")
        meta = {
            "app": "Astra",
            "version": version,
            "install_dir": str(install_dir.resolve()),
        }
        if commit is not None:
            meta["commit"] = commit
        if asset_sha256 is not None:
            meta["asset_sha256"] = asset_sha256
        (install_dir / "install_meta.json").write_text(
            json.dumps(meta, ensure_ascii=False), encoding="utf-8"
        )
        return install_dir

    def _make_mac_bundle(self, name: str = "Astra.app", *, version: str = "0.12.0", commit: str | None = None) -> Path:
        app_dir = self.root / name
        write_astra_app(app_dir, marker="old")
        import plistlib

        info_path = app_dir / "Contents" / "Info.plist"
        info = plistlib.loads(info_path.read_bytes())
        info["CFBundleShortVersionString"] = version
        info_path.write_bytes(plistlib.dumps(info))
        (app_dir / "Contents" / "MacOS").mkdir(parents=True, exist_ok=True)
        (app_dir / "Contents" / "MacOS" / "Astra").write_bytes(b"bin")
        if commit is not None:
            res_dir = app_dir / "Contents" / "Resources"
            res_dir.mkdir(parents=True, exist_ok=True)
            (res_dir / "build_info.json").write_text(
                json.dumps({"version": version, "commit": commit, "short_commit": commit[:7], "dirty": False, "built_at": "2026-12-20T00:00:00Z"}),
                encoding="utf-8",
            )
        return app_dir

    def test_select_latest_stable_release_picks_newest_published_at_for_same_version(self):
        older = self._release_dict("0.12.0", published_at="2026-12-20T00:00:00Z", notes="旧构建")
        newer = self._release_dict("v0.12.0", published_at="2026-12-22T12:00:00Z", notes="最新构建")
        draft = self._release_dict("v0.13.0", draft=True, published_at="2026-12-25T00:00:00Z")
        prerelease = self._release_dict("v0.12.1", prerelease=True, published_at="2026-12-24T00:00:00Z")

        for order in ([older, draft, prerelease, newer], [newer, prerelease, draft, older]):
            with self.subTest(first_tag=order[0]["tag_name"]):
                selected = updates.select_latest_stable_release(order)
                self.assertEqual(selected.tag_name, "v0.12.0")
                self.assertEqual(selected.published_at, "2026-12-22T12:00:00Z")
                self.assertEqual(selected.body, "最新构建")

    def test_same_version_commit_mismatch_marks_available_and_allows_reinstall(self):
        mac_payload = b"mac-new-build"
        win_payload = b"win-new-build"
        release = updates.ReleaseInfo.from_dict(
            self._release_dict("v0.12.0", mac_payload=mac_payload, win_payload=win_payload)
        )

        # 1) 显式 local_build_info commit 不一致
        install_calls: list[str] = []
        manifest_with_commit = self._manifest_dict(mac_payload=mac_payload, win_payload=win_payload, commit=self.NEW_COMMIT)
        service = updates.UpdateService(
            self.state_file,
            "0.12.0",
            platform="darwin",
            arch="arm64",
            desktop_root=self._make_mac_bundle("MacExplicit.app"),
            local_build_info={"version": "0.12.0", "commit": self.OLD_COMMIT},
            release_provider=lambda: release,
            master_commit_provider=lambda: self.NEW_COMMIT,
            installer=lambda _asset, dst: install_calls.append(dst.name),
            restarter=lambda: None,
            transport=lambda url, timeout=30.0: (
                json.dumps(manifest_with_commit).encode("utf-8")
                if url.endswith("Astra-update.json")
                else mac_payload
            ),
        )
        res = service.check_for_updates(startup=True)
        self.assertTrue(res["available"])
        self.assertEqual(res["status"], "available")
        self.assertEqual(res["update_reason"], "build_mismatch")
        self.assertTrue(res["reminder_visible"])
        installed = service.install_update()
        self.assertEqual(installed["status"], "restart_required")
        self.assertEqual(install_calls, ["Astra-macOS-arm64.dmg"])

        # 2) Windows 磁盘 _internal/build_info.json + 清单无 commit 时通过 tag_commit_provider 核对
        win_root = self._make_win_install("WinDisk", version="0.12.0")
        (win_root / "_internal" / "build_info.json").write_text(
            json.dumps({"version": "0.12.0", "commit": self.OLD_COMMIT}),
            encoding="utf-8",
        )
        manifest_no_commit = self._manifest_dict(mac_payload=mac_payload, win_payload=win_payload, commit=None)
        win_calls: list[str] = []
        win_service = updates.UpdateService(
            self.root / "win-state.json",
            "0.12.0",
            platform="win32",
            arch="AMD64",
            desktop_root=win_root,
            release_provider=lambda: release,
            tag_commit_provider=lambda tag: self.NEW_COMMIT if tag == "v0.12.0" else None,
            master_commit_provider=lambda: self.NEW_COMMIT,
            installer=lambda _asset, dst: win_calls.append(dst.name),
            transport=lambda url, timeout=30.0: (
                json.dumps(manifest_no_commit).encode("utf-8")
                if url.endswith("Astra-update.json")
                else win_payload
            ),
        )
        win_res = win_service.check_for_updates(startup=True)
        self.assertTrue(win_res["available"])
        self.assertEqual(win_res["status"], "available")
        self.assertEqual(win_res["update_reason"], "build_mismatch")
        win_installed = win_service.install_update()
        self.assertEqual(win_installed["status"], "restart_required")
        self.assertEqual(win_calls, ["Astra-Setup.exe"])

    def test_same_version_asset_sha256_mismatch_triggers_build_mismatch_even_with_matching_commit(self):
        win_payload = b"win-rebuilt-binary"
        release = updates.ReleaseInfo.from_dict(self._release_dict("v0.12.0", win_payload=win_payload))
        manifest = self._manifest_dict(win_payload=win_payload, commit=self.NEW_COMMIT)
        win_root = self._make_win_install(
            "WinShaMismatch",
            version="0.12.0",
            commit=self.NEW_COMMIT,
            asset_sha256="a" * 64,
        )
        (win_root / "_internal" / "build_info.json").write_text(
            json.dumps({"version": "0.12.0", "commit": self.NEW_COMMIT}),
            encoding="utf-8",
        )
        calls: list[str] = []
        service = updates.UpdateService(
            self.state_file,
            "0.12.0",
            platform="win32",
            arch="AMD64",
            desktop_root=win_root,
            release_provider=lambda: release,
            master_commit_provider=lambda: self.NEW_COMMIT,
            installer=lambda _asset, dst: calls.append(dst.name),
            transport=lambda url, timeout=30.0: (
                json.dumps(manifest).encode("utf-8")
                if url.endswith("Astra-update.json")
                else win_payload
            ),
        )
        res = service.check_for_updates(startup=True)
        self.assertTrue(res["available"])
        self.assertEqual(res["status"], "available")
        self.assertEqual(res["update_reason"], "build_mismatch")
        self.assertEqual(service.install_update()["status"], "restart_required")
        self.assertEqual(calls, ["Astra-Setup.exe"])

    def test_same_version_legacy_frozen_build_without_fingerprint_is_updatable(self):
        mac_payload = b"mac-fingerprinted"
        release = updates.ReleaseInfo.from_dict(self._release_dict("v0.12.0", mac_payload=mac_payload))
        manifest = self._manifest_dict(mac_payload=mac_payload, commit=self.NEW_COMMIT)
        legacy_mac = self._make_mac_bundle("LegacyMac.app", version="0.12.0", commit=None)
        staged: list[Path] = []

        service = updates.UpdateService(
            self.state_file,
            "0.12.0",
            platform="darwin",
            arch="arm64",
            desktop_root=legacy_mac,
            frozen=True,
            release_provider=lambda: release,
            master_commit_provider=lambda: self.NEW_COMMIT,
            worker_stager=lambda destination, state_file, *_args, **_kwargs: staged.append(destination) or state_file,
            restarter=lambda: None,
            transport=lambda url, timeout=30.0: (
                json.dumps(manifest).encode("utf-8")
                if url.endswith("Astra-update.json")
                else mac_payload
            ),
        )
        res = service.check_for_updates(startup=True)
        self.assertTrue(res["available"])
        self.assertEqual(res["status"], "available")
        self.assertIn(res["update_reason"], ("build_mismatch", "unverified_local_build"))
        self.assertTrue(res["reminder_visible"])
        installed = service.install_update()
        self.assertEqual(installed["status"], "restart_required")
        self.assertEqual(len(staged), 1)

    def test_reminder_deduplicates_by_version_and_build_fingerprint(self):
        payload_a = b"mac-build-a"
        payload_b = b"mac-build-b"
        release_a = updates.ReleaseInfo.from_dict(self._release_dict("v0.12.0", mac_payload=payload_a))
        manifest_a = self._manifest_dict(mac_payload=payload_a, commit=self.NEW_COMMIT)

        service_a = updates.UpdateService(
            self.state_file,
            "0.12.0",
            platform="darwin",
            arch="arm64",
            desktop_root=self._make_mac_bundle("ReminderMac.app", commit=self.OLD_COMMIT),
            release_provider=lambda: release_a,
            master_commit_provider=lambda: self.NEW_COMMIT,
            transport=lambda url, timeout=30.0: (
                json.dumps(manifest_a).encode("utf-8")
                if url.endswith("Astra-update.json")
                else payload_a
            ),
        )
        first = service_a.check_for_updates(startup=True)
        second = service_a.check_for_updates(startup=True)
        self.assertTrue(first["available"])
        self.assertTrue(first["reminder_visible"])
        self.assertTrue(second["available"])
        self.assertFalse(second["reminder_visible"])

        # 重启后同一构建仍不再重复弹提醒
        service_a_restart = updates.UpdateService(
            self.state_file,
            "0.12.0",
            platform="darwin",
            arch="arm64",
            desktop_root=self.root / "ReminderMac.app",
            release_provider=lambda: release_a,
            master_commit_provider=lambda: self.NEW_COMMIT,
            transport=lambda url, timeout=30.0: (
                json.dumps(manifest_a).encode("utf-8")
                if url.endswith("Astra-update.json")
                else payload_a
            ),
        )
        self.assertFalse(service_a_restart.check_for_updates(startup=True)["reminder_visible"])

        # 同版本号发布新构建（不同 commit/sha256）首次启动仍应提醒一次
        release_b = updates.ReleaseInfo.from_dict(self._release_dict("v0.12.0", mac_payload=payload_b))
        manifest_b = self._manifest_dict(mac_payload=payload_b, commit=self.AHEAD_COMMIT)
        service_b = updates.UpdateService(
            self.state_file,
            "0.12.0",
            platform="darwin",
            arch="arm64",
            desktop_root=self.root / "ReminderMac.app",
            release_provider=lambda: release_b,
            master_commit_provider=lambda: self.AHEAD_COMMIT,
            transport=lambda url, timeout=30.0: (
                json.dumps(manifest_b).encode("utf-8")
                if url.endswith("Astra-update.json")
                else payload_b
            ),
        )
        third = service_b.check_for_updates(startup=True)
        fourth = service_b.check_for_updates(startup=True)
        self.assertTrue(third["available"])
        self.assertTrue(third["reminder_visible"])
        self.assertFalse(fourth["reminder_visible"])

    def test_post_install_same_version_records_fingerprints_and_verifies_current_after_restart(self):
        mac_payload = b"mac-aligned-v2"
        expected_sha = hashlib.sha256(mac_payload).hexdigest()
        release = updates.ReleaseInfo.from_dict(self._release_dict("v0.12.0", mac_payload=mac_payload))
        manifest = self._manifest_dict(mac_payload=mac_payload, commit=self.NEW_COMMIT)

        # 1) install_update 路径写入 installed_commit / installed_asset_sha256
        mac_app = self._make_mac_bundle("AlignMac.app", version="0.12.0", commit=self.OLD_COMMIT)

        def sync_install(_asset, _dst):
            (mac_app / "Contents" / "Resources" / "build_info.json").write_text(
                json.dumps({"version": "0.12.0", "commit": self.NEW_COMMIT}),
                encoding="utf-8",
            )

        service = updates.UpdateService(
            self.state_file,
            "0.12.0",
            platform="darwin",
            arch="arm64",
            desktop_root=mac_app,
            release_provider=lambda: release,
            master_commit_provider=lambda: self.NEW_COMMIT,
            installer=sync_install,
            transport=lambda url, timeout=30.0: (
                json.dumps(manifest).encode("utf-8")
                if url.endswith("Astra-update.json")
                else mac_payload
            ),
        )
        self.assertTrue(service.check_for_updates(startup=True)["available"])
        service.install_update()

        persisted = json.loads(self.state_file.read_text(encoding="utf-8"))
        self.assertEqual(persisted["installed_commit"], self.NEW_COMMIT)
        self.assertEqual(persisted["installed_asset_sha256"], expected_sha)

        restarted = updates.UpdateService(
            self.state_file,
            "0.12.0",
            platform="darwin",
            arch="arm64",
            desktop_root=mac_app,
            release_provider=lambda: release,
            master_commit_provider=lambda: self.NEW_COMMIT,
            transport=lambda url, timeout=30.0: (
                json.dumps(manifest).encode("utf-8")
                if url.endswith("Astra-update.json")
                else mac_payload
            ),
        )
        after = restarted.check_for_updates(startup=True)
        self.assertEqual(after["status"], "current")
        self.assertFalse(after["available"])
        self.assertTrue(after["build_verified"])
        self.assertFalse(after["reminder_visible"])

        # 2) worker 路径：旧冻结包无 build_info.json 时通过 installed_commit + installed_asset_sha256 对齐
        worker_state_file = self.root / "worker-main-state.json"
        legacy_app = self._make_mac_bundle("LegacyWorker.app", version="0.12.0", commit=None)
        mount = self.root / "mounted_new"
        mounted_app = mount / "Astra.app"
        write_astra_app(mounted_app, marker="aligned")
        import plistlib

        info_path = mounted_app / "Contents" / "Info.plist"
        info = plistlib.loads(info_path.read_bytes())
        info["CFBundleShortVersionString"] = "0.12.0"
        info_path.write_bytes(plistlib.dumps(info))

        spawned_commands: list[list[str]] = []
        frozen_service = updates.UpdateService(
            worker_state_file,
            "0.12.0",
            platform="darwin",
            arch="arm64",
            desktop_root=legacy_app,
            frozen=True,
            release_provider=lambda: release,
            master_commit_provider=lambda: self.NEW_COMMIT,
            worker_stager=lambda destination, state_file, install_dir, user_home, **kwargs: updates.stage_update_worker(
                destination,
                state_file,
                install_dir,
                user_home,
                spawner=spawned_commands.append,
                **kwargs,
            ),
            transport=lambda url, timeout=30.0: (
                json.dumps(manifest).encode("utf-8")
                if url.endswith("Astra-update.json")
                else mac_payload
            ),
        )
        self.assertTrue(frozen_service.check_for_updates(startup=True)["available"])
        with mock.patch.object(updates.sys, "frozen", True, create=True), mock.patch.object(
            updates.sys, "platform", "darwin"
        ), mock.patch.object(
            updates.sys, "executable", str(legacy_app / "Contents" / "MacOS" / "Astra")
        ), mock.patch("app.updates.user_home_dir", return_value=self.root / "home"):
            frozen_service.install_update()

        self.assertEqual(len(spawned_commands), 1)
        worker_json_path = Path(spawned_commands[0][-1])

        def runner(command, **kwargs):
            if command[0].endswith("hdiutil") and "attach" in command:
                return SimpleNamespace(returncode=0, stdout=str(mount))
            if command[0].endswith("ditto"):
                import shutil

                shutil.copytree(mount / "Astra.app", Path(command[2]), symlinks=True)
            return SimpleNamespace(returncode=0, stdout="")

        with mock.patch.object(updates, "wait_for_process_exit"):
            worker_result = updates.run_update_worker(worker_json_path, command_runner=runner)
        self.assertEqual(worker_result["status"], "completed")

        worker_main_persisted = json.loads(worker_state_file.read_text(encoding="utf-8"))
        self.assertEqual(worker_main_persisted["installed_commit"], self.NEW_COMMIT)
        self.assertEqual(worker_main_persisted["installed_asset_sha256"], expected_sha)

        restarted_legacy = updates.UpdateService(
            worker_state_file,
            "0.12.0",
            platform="darwin",
            arch="arm64",
            desktop_root=legacy_app,
            frozen=True,
            release_provider=lambda: release,
            master_commit_provider=lambda: self.NEW_COMMIT,
            transport=lambda url, timeout=30.0: (
                json.dumps(manifest).encode("utf-8")
                if url.endswith("Astra-update.json")
                else mac_payload
            ),
        )
        restarted_res = restarted_legacy.check_for_updates(startup=True)
        self.assertEqual(restarted_res["status"], "current")
        self.assertFalse(restarted_res["available"])
        self.assertTrue(restarted_res["build_verified"])
        self.assertFalse(restarted_res["reminder_visible"])

    def test_master_ahead_never_reports_current_and_refuses_install(self):
        mac_payload = b"mac-release"
        release_sha = hashlib.sha256(mac_payload).hexdigest()
        release = updates.ReleaseInfo.from_dict(self._release_dict("v0.12.0", mac_payload=mac_payload))
        manifest = self._manifest_dict(mac_payload=mac_payload, commit=self.NEW_COMMIT)
        self.state_file.write_text(
            json.dumps(
                {
                    "installed_commit": self.NEW_COMMIT,
                    "installed_asset_sha256": release_sha,
                    "latest_version": "0.12.0",
                }
            ),
            encoding="utf-8",
        )
        mac_app = self._make_mac_bundle("MasterAhead.app", version="0.12.0", commit=self.NEW_COMMIT)

        for master_value in (self.AHEAD_COMMIT, {"sha": self.AHEAD_COMMIT}):
            with self.subTest(master_type=type(master_value).__name__):
                service = updates.UpdateService(
                    self.state_file,
                    "0.12.0",
                    platform="darwin",
                    arch="arm64",
                    desktop_root=mac_app,
                    release_provider=lambda: release,
                    master_commit_provider=lambda mv=master_value: mv,
                    transport=lambda url, timeout=30.0: (
                        json.dumps(manifest).encode("utf-8")
                        if url.endswith("Astra-update.json")
                        else mac_payload
                    ),
                )
                res = service.check_for_updates(startup=True)
                self.assertEqual(res["status"], "master_ahead")
                self.assertNotEqual(res["status"], "current")
                self.assertFalse(res["available"])
                self.assertTrue(res["master_ahead"])
                self.assertFalse(res["build_verified"])
                self.assertEqual(res["update_reason"], "master_ahead")
                self.assertFalse(res["reminder_visible"])
                with self.assertRaises(updates.UpdateError):
                    service.install_update()

    def test_master_commit_provider_error_returns_unverified_and_preserves_release_conclusion(self):
        mac_payload = b"mac-release"
        release_sha = hashlib.sha256(mac_payload).hexdigest()
        release = updates.ReleaseInfo.from_dict(self._release_dict("v0.12.0", mac_payload=mac_payload))
        manifest = self._manifest_dict(mac_payload=mac_payload, commit=self.NEW_COMMIT)

        # 1) Release 已匹配但 master 核验失败/限流 -> status="unverified"，绝不返回 "current"
        self.state_file.write_text(
            json.dumps(
                {
                    "installed_commit": self.NEW_COMMIT,
                    "installed_asset_sha256": release_sha,
                    "latest_version": "0.12.0",
                }
            ),
            encoding="utf-8",
        )
        matched_app = self._make_mac_bundle("MasterErrorMatched.app", version="0.12.0", commit=self.NEW_COMMIT)

        def rate_limit_error():
            raise updates.UpdateError("GitHub API rate limit exceeded", code="rate_limited")

        service = updates.UpdateService(
            self.state_file,
            "0.12.0",
            platform="darwin",
            arch="arm64",
            desktop_root=matched_app,
            release_provider=lambda: release,
            master_commit_provider=rate_limit_error,
            transport=lambda url, timeout=30.0: (
                json.dumps(manifest).encode("utf-8")
                if url.endswith("Astra-update.json")
                else mac_payload
            ),
        )
        res = service.check_for_updates(startup=False)
        self.assertEqual(res["status"], "unverified")
        self.assertNotEqual(res["status"], "current")
        self.assertFalse(res["available"])
        self.assertFalse(res["build_verified"])
        self.assertEqual(res["update_reason"], "master_unverified")
        self.assertTrue(bool(res["master_verification_error"]))
        self.assertEqual(res["latest_version"], "0.12.0")

        # 2) 本地本身存在构建差异时，master 请求异常不得掩盖 Release 可更新结论
        outdated_app = self._make_mac_bundle("MasterErrorMismatch.app", version="0.12.0", commit=self.OLD_COMMIT)
        calls: list[str] = []
        mismatch_service = updates.UpdateService(
            self.root / "mismatch-state.json",
            "0.12.0",
            platform="darwin",
            arch="arm64",
            desktop_root=outdated_app,
            release_provider=lambda: release,
            master_commit_provider=lambda: (_ for _ in ()).throw(OSError("network timeout")),
            installer=lambda _asset, dst: calls.append(dst.name),
            transport=lambda url, timeout=30.0: (
                json.dumps(manifest).encode("utf-8")
                if url.endswith("Astra-update.json")
                else mac_payload
            ),
        )
        mismatch_res = mismatch_service.check_for_updates(startup=True)
        self.assertTrue(mismatch_res["available"])
        self.assertEqual(mismatch_res["status"], "available")
        self.assertEqual(mismatch_res["update_reason"], "build_mismatch")
        self.assertEqual(mismatch_service.install_update()["status"], "restart_required")
        self.assertEqual(calls, ["Astra-macOS-arm64.dmg"])

    def test_real_http_end_to_end_verification_and_official_url_guard(self):
        # 1) 非官方域名与非法路径必须被 _validate_official_url 拦截
        for bad_url in (
            "https://evil.example.com/repos/fangshuituilaji/astra-agent/commits/master",
            "https://evil.example.com/Astra-update.json",
            "https://api.github.com/repos/attacker/astra-agent/commits/master",
            "https://api.github.com/repos/fangshuituilaji/astra-agent/tarball/master",
            "http://api.github.com/repos/fangshuituilaji/astra-agent/commits/master",
        ):
            with self.subTest(bad_url=bad_url):
                with self.assertRaises(updates.UpdateError) as caught:
                    updates._validate_official_url(bad_url)
                self.assertEqual(caught.exception.code, "unsafe_url")

        updates._validate_official_url(
            "https://api.github.com/repos/fangshuituilaji/astra-agent/commits/master"
        )

        # 2) 使用 ThreadingHTTPServer 进行端到端只读官方路径与多维核验测试
        mac_payload = b"real-http-dmg-payload"
        release_data = [self._release_dict("v0.12.0", mac_payload=mac_payload)]
        manifest_data = self._manifest_dict(mac_payload=mac_payload, commit=self.NEW_COMMIT)
        server_state = {"master_sha": self.NEW_COMMIT}
        requested_paths: list[str] = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - stdlib callback
                path = urlparse(self.path).path
                requested_paths.append(path)
                if path == "/repos/fangshuituilaji/astra-agent/releases":
                    body = json.dumps(release_data).encode("utf-8")
                    ctype = "application/json"
                elif path == "/fangshuituilaji/astra-agent/releases/download/v0.12.0/Astra-update.json":
                    body = json.dumps(manifest_data).encode("utf-8")
                    ctype = "application/json"
                elif path == "/repos/fangshuituilaji/astra-agent/commits/master":
                    body = json.dumps({"sha": server_state["master_sha"]}).encode("utf-8")
                    ctype = "application/json"
                elif path.startswith("/repos/fangshuituilaji/astra-agent/commits/"):
                    body = json.dumps({"sha": manifest_data["commit"]}).encode("utf-8")
                    ctype = "application/json"
                elif path == "/fangshuituilaji/astra-agent/releases/download/v0.12.0/Astra-macOS-arm64.dmg":
                    body = mac_payload
                    ctype = "application/octet-stream"
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, _format: str, *_args: object) -> None:
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        real_urlopen = updates.urllib.request.urlopen
        observed_urls: list[str] = []

        def official_local_router(request, timeout=30.0):
            url = request.full_url if hasattr(request, "full_url") else str(request)
            observed_urls.append(url)
            parsed = urlparse(url)
            self.assertEqual(parsed.scheme, "https")
            self.assertIn(parsed.hostname, ("api.github.com", "github.com"))
            self.assertEqual(getattr(request, "get_method", lambda: "GET")(), "GET")
            local_url = f"http://127.0.0.1:{server.server_port}{parsed.path}"
            if parsed.query:
                local_url += f"?{parsed.query}"
            return real_urlopen(local_url, timeout=timeout)

        mac_app = self._make_mac_bundle("HttpMac.app", version="0.12.0", commit=self.OLD_COMMIT)

        def apply_mac_build(_asset, _dst):
            (mac_app / "Contents" / "Resources" / "build_info.json").write_text(
                json.dumps({"version": "0.12.0", "commit": self.NEW_COMMIT}),
                encoding="utf-8",
            )

        try:
            with mock.patch.object(updates.urllib.request, "urlopen", side_effect=official_local_router):
                service = updates.UpdateService(
                    self.state_file,
                    "0.12.0",
                    platform="darwin",
                    arch="arm64",
                    desktop_root=mac_app,
                    installer=apply_mac_build,
                )
                first = service.check_for_updates(startup=True)
                self.assertTrue(first["available"])
                self.assertEqual(first["status"], "available")
                self.assertEqual(first["update_reason"], "build_mismatch")
                self.assertIn("/repos/fangshuituilaji/astra-agent/releases", requested_paths)
                self.assertIn(
                    "/fangshuituilaji/astra-agent/releases/download/v0.12.0/Astra-update.json",
                    requested_paths,
                )
                self.assertIn("/repos/fangshuituilaji/astra-agent/commits/master", requested_paths)

                installed = service.install_update()
                self.assertEqual(installed["status"], "restart_required")

                # master 领先时不得报 current
                server_state["master_sha"] = self.AHEAD_COMMIT
                restarted = updates.UpdateService(
                    self.state_file,
                    "0.12.0",
                    platform="darwin",
                    arch="arm64",
                    desktop_root=mac_app,
                )
                ahead_res = restarted.check_for_updates(startup=False)
                self.assertEqual(ahead_res["status"], "master_ahead")
                self.assertFalse(ahead_res["available"])
                self.assertTrue(ahead_res["master_ahead"])
                self.assertFalse(ahead_res["build_verified"])

                # master 与 Release 一致时才报 current
                server_state["master_sha"] = self.NEW_COMMIT
                synced_res = restarted.check_for_updates(startup=False)
                self.assertEqual(synced_res["status"], "current")
                self.assertFalse(synced_res["available"])
                self.assertTrue(synced_res["build_verified"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        self.assertTrue(
            all(
                url.startswith("https://api.github.com/repos/fangshuituilaji/astra-agent/")
                or url.startswith("https://github.com/fangshuituilaji/astra-agent/releases/download/")
                for url in observed_urls
            ),
            observed_urls,
        )

        # 3) 恶意第三方 manifest URL 必须在检查阶段就被拒绝
        evil_release_dict = self._release_dict("v0.12.0")
        evil_release_dict["assets"][-1]["browser_download_url"] = "https://evil.example.com/Astra-update.json"
        evil_release = updates.ReleaseInfo.from_dict(evil_release_dict)
        evil_service = updates.UpdateService(
            self.root / "evil-state.json",
            "0.12.0",
            platform="darwin",
            arch="arm64",
            desktop_root=mac_app,
            release_provider=lambda: evil_release,
            master_commit_provider=lambda: self.NEW_COMMIT,
            transport=lambda url, timeout=30.0: (_ for _ in ()).throw(AssertionError(f"不得请求非官方地址: {url}")),
        )
        evil_res = evil_service.check_for_updates(startup=True)
        self.assertEqual(evil_res["status"], "error")
        self.assertEqual(evil_res["error_code"], "unsafe_url")
        self.assertFalse(evil_res["available"])

    def test_app_js_renders_build_verification_statuses_and_disables_uninstallable_states(self):
        from tests.test_scroll_bottom import run_app_js_scenario

        base_state = {
            "update_capable": True,
            "current_version": "0.12.0",
            "latest_version": "0.12.0",
            "asset_name": "Astra-Setup.exe",
            "asset_size": 1024 * 1024,
            "published_at": "2026-12-22T12:00:00Z",
            "release_notes": "构建校验",
            "progress": 0,
            "error": "",
            "error_code": "",
            "restart_required": False,
        }

        # 1) master_ahead: 不得报最新，显示主分支领先并禁用更新按钮与徽标
        run_app_js_scenario(
            """
            h.clickElement(h.doc.getElementById("openToolsBtn"));
            h.clickElement(h.doc.getElementById("toolsTabBtnAbout"));
            const text = h.doc.getElementById("updateStatusText").textContent;
            h.assert.ok(!text.includes("当前已是最新版本"), text);
            h.assert.ok(text.includes("master") || text.includes("主分支"), text);
            h.assert.strictEqual(h.doc.getElementById("updateBadge").hidden, true);
            h.assert.strictEqual(h.doc.getElementById("updateInstallBtn").disabled, true);
            h.assert.strictEqual(h.doc.getElementById("updateNotifyDialog").hidden, true);
            """,
            initial_state={"version": "0.12.0", "update_capable": True},
            desktop_notifications=True,
            desktop_update_state={
                **base_state,
                "status": "master_ahead",
                "available": False,
                "master_ahead": True,
                "build_verified": False,
                "update_reason": "master_ahead",
                "master_short_commit": "f9e8d7c",
                "master_commit": self.AHEAD_COMMIT,
                "reminder_visible": False,
            },
        )

        # 2) unverified: 主分支核验失败/限流时绝不假装最新，禁用更新按钮
        run_app_js_scenario(
            """
            h.clickElement(h.doc.getElementById("openToolsBtn"));
            h.clickElement(h.doc.getElementById("toolsTabBtnAbout"));
            const text = h.doc.getElementById("updateStatusText").textContent;
            h.assert.ok(!text.includes("当前已是最新版本"), text);
            h.assert.ok(text.includes("核验") || text.includes("未完成") || text.includes("校验"), text);
            h.assert.strictEqual(h.doc.getElementById("updateBadge").hidden, true);
            h.assert.strictEqual(h.doc.getElementById("updateInstallBtn").disabled, true);
            h.assert.strictEqual(h.doc.getElementById("updateNotifyDialog").hidden, true);
            """,
            initial_state={"version": "0.12.0", "update_capable": True},
            desktop_notifications=True,
            desktop_update_state={
                **base_state,
                "status": "unverified",
                "available": False,
                "build_verified": False,
                "update_reason": "master_unverified",
                "master_verification_error": "GitHub API rate limit exceeded",
                "reminder_visible": False,
            },
        )

        # 3) build_mismatch 与 unverified_local_build: 允许同版本最新构建安装并展示徽标与首次提醒
        for reason in ("build_mismatch", "unverified_local_build"):
            with self.subTest(reason=reason):
                run_app_js_scenario(
                    """
                    h.assert.strictEqual(h.doc.getElementById("updateNotifyDialog").hidden, false);
                    h.assert.strictEqual(h.doc.getElementById("updateBadge").hidden, false);
                    h.clickElement(h.doc.getElementById("openToolsBtn"));
                    h.clickElement(h.doc.getElementById("toolsTabBtnAbout"));
                    const text = h.doc.getElementById("updateStatusText").textContent;
                    h.assert.ok(!text.includes("当前已是最新版本"), text);
                    h.assert.ok(text.includes("构建") || text.includes("同版本") || text.includes("指纹"), text);
                    h.assert.strictEqual(h.doc.getElementById("updateInstallBtn").disabled, false);
                    """,
                    initial_state={"version": "0.12.0", "update_capable": True},
                    desktop_notifications=True,
                    desktop_update_state={
                        **base_state,
                        "status": "available",
                        "available": True,
                        "update_reason": reason,
                        "local_short_commit": "1111111",
                        "remote_short_commit": "2222222",
                        "reminder_visible": True,
                    },
                    desktop_check_result={
                        **base_state,
                        "status": "available",
                        "available": True,
                        "update_reason": reason,
                        "local_short_commit": "1111111",
                        "remote_short_commit": "2222222",
                        "reminder_visible": True,
                    },
                )

        # 4) current: 仅核验一致时显示当前已是最新版本并禁用更新按钮
        run_app_js_scenario(
            """
            h.clickElement(h.doc.getElementById("openToolsBtn"));
            h.clickElement(h.doc.getElementById("toolsTabBtnAbout"));
            const text = h.doc.getElementById("updateStatusText").textContent;
            h.assert.ok(text.includes("当前已是最新版本"), text);
            h.assert.strictEqual(h.doc.getElementById("updateBadge").hidden, true);
            h.assert.strictEqual(h.doc.getElementById("updateInstallBtn").disabled, true);
            h.assert.strictEqual(h.doc.getElementById("updateNotifyDialog").hidden, true);
            """,
            initial_state={"version": "0.12.0", "update_capable": True},
            desktop_notifications=True,
            desktop_update_state={
                **base_state,
                "status": "current",
                "available": False,
                "build_verified": True,
                "local_short_commit": "2222222",
                "remote_short_commit": "2222222",
                "reminder_visible": False,
            },
        )


if __name__ == "__main__":
    unittest.main()

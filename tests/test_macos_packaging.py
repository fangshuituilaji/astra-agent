"""跨平台原生构建入口与零密钥、静态资源交付契约测试。"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from PIL import Image

from tools import build_desktop, build_installer, make_icon


class NativePackagingContractTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name).resolve()
        self.dist = self.root / "dist"
        self.dist.mkdir()
        self.static = self.root / "static"
        self.static.mkdir()
        (self.static / "app.js").write_text("console.log('current');", encoding="utf-8")

    def tearDown(self):
        self._temp.cleanup()

    def test_update_manifest_merges_both_platforms_for_same_version(self):
        manifest = self.dist / "Astra-update.json"
        dmg = self.dist / "Astra-macOS-arm64.dmg"
        setup = self.dist / "Astra-Setup.exe"
        dmg.write_bytes(b"mac-package")
        setup.write_bytes(b"windows-package")
        build_installer.write_update_manifest(version="0.11.0", artifact=dmg, asset_name=dmg.name, output_path=manifest)
        build_installer.write_update_manifest(version="v0.11.0", artifact=setup, asset_name=setup.name, output_path=manifest)
        payload = json.loads(manifest.read_text(encoding="utf-8"))
        self.assertEqual(payload["version"], "0.11.0")
        self.assertEqual(set(payload["assets"]), {dmg.name, setup.name})
        self.assertEqual(payload["assets"][dmg.name]["sha256"], hashlib.sha256(dmg.read_bytes()).hexdigest())
        self.assertEqual(payload["assets"][setup.name]["sha256"], hashlib.sha256(setup.read_bytes()).hexdigest())

    def test_update_manifest_rejects_mixed_versions(self):
        manifest = self.dist / "Astra-update.json"
        dmg = self.dist / "Astra-macOS-arm64.dmg"
        dmg.write_bytes(b"mac-package")
        build_installer.write_update_manifest(version="0.11.0", artifact=dmg, asset_name=dmg.name, output_path=manifest)
        original = manifest.read_bytes()
        with self.assertRaises(ValueError):
            build_installer.write_update_manifest(version="0.11.1", artifact=dmg, asset_name=dmg.name, output_path=manifest)
        self.assertEqual(manifest.read_bytes(), original)

    def test_update_manifest_replaces_asset_hash_when_package_changes(self):
        manifest = self.dist / "Astra-update.json"
        dmg = self.dist / "Astra-macOS-arm64.dmg"
        dmg.write_bytes(b"first-build")
        build_installer.write_update_manifest(version="0.11.0", artifact=dmg, asset_name=dmg.name, output_path=manifest)
        first_digest = json.loads(manifest.read_text(encoding="utf-8"))["assets"][dmg.name]["sha256"]
        dmg.write_bytes(b"second-build")
        build_installer.write_update_manifest(version="0.11.0", artifact=dmg, asset_name=dmg.name, output_path=manifest)
        payload = json.loads(manifest.read_text(encoding="utf-8"))
        self.assertNotEqual(payload["assets"][dmg.name]["sha256"], first_digest)
        self.assertEqual(payload["assets"][dmg.name]["sha256"], hashlib.sha256(dmg.read_bytes()).hexdigest())

    def test_astra_build_artifact_constants_and_spec_files(self):
        source_root = Path(__file__).resolve().parents[1]
        self.assertEqual(build_desktop.DIST_DIR, source_root / "dist" / "Astra")
        self.assertEqual(build_desktop.EXE_PATH, source_root / "dist" / "Astra" / "Astra.exe")
        self.assertEqual(build_desktop.APP_PATH, source_root / "dist" / "Astra.app")
        self.assertEqual(build_installer.PAYLOAD_ZIP.name, "Astra-payload.zip")
        self.assertEqual(build_installer.INSTALLER_EXE, source_root / "dist" / "Astra-Setup.exe")
        self.assertEqual(build_installer.APP_PATH, source_root / "dist" / "Astra.app")
        self.assertEqual(build_installer.DMG_PATH, source_root / "dist" / "Astra-macOS-arm64.dmg")
        for spec_name in ("Astra.spec", "Astra-Setup.spec", "Astra-macOS.spec"):
            self.assertTrue((source_root / spec_name).is_file(), spec_name)
        for old_spec in ("MyAgent.spec", "MyAgent-Setup.spec", "MyAgent-macOS.spec"):
            self.assertFalse((source_root / old_spec).exists(), old_spec)

    @unittest.skipUnless(sys.platform == "darwin", "仅在 macOS 上验证真实 ICNS")
    def test_macos_icon_is_standard_icns_and_round_trips_with_iconutil(self):
        iconutil = shutil.which("iconutil")
        if not iconutil:
            self.skipTest("macOS 未提供 iconutil")
        icon_path = self.root / "assets" / "icon.icns"
        expected_iconset_files = {
            "icon_16x16.png": 16,
            "icon_16x16@2x.png": 32,
            "icon_32x32.png": 32,
            "icon_32x32@2x.png": 64,
            "icon_128x128.png": 128,
            "icon_128x128@2x.png": 256,
            "icon_256x256.png": 256,
            "icon_256x256@2x.png": 512,
            "icon_512x512.png": 512,
            "icon_512x512@2x.png": 1024,
        }
        extracted_iconset = self.root / "extracted" / "icon.iconset"

        with mock.patch.object(make_icon, "MACOS_ICON_PATH", icon_path):
            generated_path = make_icon.build_macos_icon()

        self.assertEqual(generated_path, icon_path)
        self.assertTrue(icon_path.is_file())
        self.assertGreater(icon_path.stat().st_size, 8)
        conversion = subprocess.run(
            [
                iconutil,
                "--convert",
                "iconset",
                "--output",
                str(extracted_iconset),
                str(icon_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            conversion.returncode,
            0,
            f"iconutil 无法反解标准 ICNS：{conversion.stderr or conversion.stdout}",
        )
        self.assertTrue(extracted_iconset.is_dir())
        actual_names = {path.name for path in extracted_iconset.glob("*.png")}
        self.assertEqual(actual_names, set(expected_iconset_files))
        for filename, pixel_size in expected_iconset_files.items():
            with self.subTest(filename=filename):
                with Image.open(extracted_iconset / filename) as image:
                    self.assertEqual(image.format, "PNG")
                    self.assertEqual(image.size, (pixel_size, pixel_size))

    def test_macos_desktop_build_returns_app_bundle_and_uses_macos_spec(self):
        app_bundle = self.dist / "Astra.app"
        app_bundle.mkdir()
        (app_bundle / "Contents").mkdir()
        (app_bundle / "Contents" / "Resources" / "static").mkdir(parents=True)
        (app_bundle / "Contents" / "Resources" / "static" / "app.js").write_bytes(
            (self.static / "app.js").read_bytes()
        )
        command_calls: list[list[str]] = []

        def fake_run(command, **kwargs):
            command_calls.append(command)
            self.assertEqual(kwargs.get("cwd"), build_desktop.ROOT)
            self.assertTrue(kwargs.get("check"))
            return SimpleNamespace(returncode=0)

        with mock.patch.object(build_desktop.sys, "platform", "darwin"), mock.patch.object(
            build_desktop, "ROOT", self.root
        ), mock.patch.object(build_desktop, "DIST_DIR", self.dist), mock.patch.object(
            build_desktop, "APP_PATH", app_bundle, create=True
        ), mock.patch.object(
            build_desktop, "ensure_icon", return_value=self.root / "assets" / "icon.icns"
        ), mock.patch.object(build_desktop.subprocess, "run", side_effect=fake_run):
            result = build_desktop.build()

        self.assertEqual(result, app_bundle)
        self.assertTrue(command_calls)
        pyinstaller_command = next(
            command for command in command_calls if "PyInstaller" in command
        )
        self.assertEqual(pyinstaller_command[-1], str(self.root / "Astra-macOS.spec"))

    def test_macos_desktop_build_cleans_source_and_historical_real_env(self):
        app_bundle = self.dist / "Astra.app"
        packed_static = app_bundle / "Contents" / "Resources" / "static"
        packed_static.mkdir(parents=True)
        (packed_static / "app.js").write_bytes((self.static / "app.js").read_bytes())
        (self.root / ".env").write_text("ASTRA_HOME=/private/real-home", encoding="utf-8")
        (self.root / ".env.example").write_text(
            "ASTRA_HOST=127.0.0.1\nASTRA_PORT=8000\n", encoding="utf-8"
        )
        stale_env = app_bundle / "Contents" / "Resources" / ".env"
        stale_env.write_text("DEEPSEEK_API_KEY=stale-secret", encoding="utf-8")

        def fake_run(command, **kwargs):
            return SimpleNamespace(returncode=0)

        with mock.patch.object(build_desktop.sys, "platform", "darwin"), mock.patch.object(
            build_desktop, "ROOT", self.root
        ), mock.patch.object(build_desktop, "APP_PATH", app_bundle), mock.patch.object(
            build_desktop, "ensure_icon", return_value=self.root / "assets" / "icon.icns"
        ), mock.patch.object(build_desktop.subprocess, "run", side_effect=fake_run):
            result = build_desktop.build()

        self.assertEqual(result, app_bundle)
        self.assertFalse(stale_env.exists())
        self.assertFalse(any(path.name == ".env" for path in app_bundle.rglob("*")))
        self.assertEqual(
            (app_bundle / ".env.example").read_text(encoding="utf-8"),
            (self.root / ".env.example").read_text(encoding="utf-8"),
        )
        self.assertEqual(
            hashlib.sha256((packed_static / "app.js").read_bytes()).hexdigest(),
            hashlib.sha256((self.static / "app.js").read_bytes()).hexdigest(),
        )

    def test_macos_installer_build_returns_arm64_dmg_and_uses_hdiutil(self):
        dmg_path = self.dist / "Astra-macOS-arm64.dmg"
        dmg_path.write_bytes(b"fake-dmg")
        (self.dist / "Astra.app").mkdir()
        command_calls: list[list[str]] = []

        def fake_run(command, **kwargs):
            command_calls.append(command)
            self.assertTrue(kwargs.get("check"))
            return SimpleNamespace(returncode=0)

        with mock.patch.object(build_installer.sys, "platform", "darwin"), mock.patch.object(
            build_installer, "ROOT", self.root
        ), mock.patch.object(
            build_installer, "DIST_DIR", self.dist, create=True
        ), mock.patch.object(
            build_installer, "DMG_PATH", dmg_path, create=True
        ), mock.patch.object(
            build_installer, "APP_PATH", self.dist / "Astra.app", create=True
        ), mock.patch.object(
            build_installer, "build_desktop"
        ) as desktop_builder, mock.patch.object(
            build_installer, "create_payload_zip"
        ), mock.patch.object(
            build_installer, "ensure_icon", return_value=self.root / "assets" / "icon.icns", create=True
        ), mock.patch.object(
            build_installer.subprocess, "run", side_effect=fake_run
        ):
            result = build_installer.build()

        self.assertEqual(result, dmg_path)
        desktop_builder.assert_not_called()
        self.assertTrue(any(command[0].endswith("hdiutil") for command in command_calls))
        self.assertFalse(any("Astra-Setup.spec" in command for command in command_calls))

    @unittest.skipUnless(sys.platform == "darwin", "仅在 macOS 上验证真实文件复制与符号链接")
    def test_macos_dmg_source_copies_app_and_pairs_it_with_applications_alias(self):
        app_bundle = self.dist / "Astra.app"
        (app_bundle / "Contents").mkdir(parents=True)
        marker = app_bundle / "Contents" / "marker.txt"
        marker.write_text("independent-app-copy", encoding="utf-8")
        with tempfile.TemporaryDirectory() as temp_dir:
            source = build_installer._prepare_macos_dmg_source(app_bundle, Path(temp_dir))
            self.assertEqual(
                {path.name for path in source.iterdir()},
                {"Astra.app", "Applications"},
            )
            self.assertFalse((source / "Astra.app").is_symlink())
            self.assertEqual(
                (source / "Astra.app" / "Contents" / "marker.txt").read_text(encoding="utf-8"),
                "independent-app-copy",
            )
            marker.unlink()
            self.assertTrue((source / "Astra.app" / "Contents" / "marker.txt").is_file())
            self.assertTrue((source / "Applications").is_symlink())
            self.assertEqual((source / "Applications").readlink(), Path("/Applications"))

    def test_macos_installer_refuses_sensitive_bundle_content_before_hdiutil(self):
        sensitive_relative_paths = (
            ".env",
            "config.json",
            "mcp.json",
            "sessions/session.json",
            "attachments/image.png",
            "logs/astra.log",
            "webview/storage.json",
        )
        for sensitive_path in sensitive_relative_paths:
            for nested in (False, True):
                with self.subTest(sensitive_path=sensitive_path, nested=nested):
                    app_bundle = self.root / f"{sensitive_path.replace('/', '_')}_{nested}.app"
                    packed_static = app_bundle / "Contents" / "Resources" / "static"
                    packed_static.mkdir(parents=True)
                    (packed_static / "app.js").write_bytes(
                        (self.static / "app.js").read_bytes()
                    )
                    (app_bundle / ".env.example").write_text(
                        "REPLACE_ME=1", encoding="utf-8"
                    )
                    sensitive_parent = app_bundle
                    if nested:
                        sensitive_parent = app_bundle / "Contents" / "Resources" / "user-data"
                    sensitive_file = sensitive_parent / sensitive_path
                    sensitive_file.parent.mkdir(parents=True, exist_ok=True)
                    sensitive_file.write_text("real-secret-must-not-ship", encoding="utf-8")
                    dmg_path = app_bundle.with_suffix(".dmg")
                    command_calls: list[list[str]] = []

                    def fake_run(command, **kwargs):
                        command_calls.append(command)
                        dmg_path.write_bytes(b"fake-dmg")
                        return SimpleNamespace(returncode=0)

                    with mock.patch.object(build_installer.sys, "platform", "darwin"), mock.patch.object(
                        build_installer, "ROOT", self.root
                    ), mock.patch.object(
                        build_desktop, "ROOT", self.root
                    ), mock.patch.object(
                        build_installer, "APP_PATH", app_bundle, create=True
                    ), mock.patch.object(
                        build_installer, "DMG_PATH", dmg_path, create=True
                    ), mock.patch.object(
                        build_installer.subprocess, "run", side_effect=fake_run
                    ):
                        with self.assertRaises(SystemExit):
                            build_installer.build(rebuild_desktop=False)

                    self.assertFalse(
                        any(command[0].endswith("hdiutil") for command in command_calls),
                        f"敏感内容 {sensitive_path} 必须在 hdiutil 之前被拒绝",
                    )
                    self.assertTrue(
                        sensitive_file.is_file(),
                        f"敏感内容 {sensitive_path} 不得在校验前被删除或静默过滤",
                    )
                    self.assertFalse(dmg_path.exists())

    def test_macos_installer_accepts_clean_bundle_with_env_example_and_static_hashes(self):
        app_bundle = self.dist / "Astra.app"
        packed_static = app_bundle / "Contents" / "Resources" / "static"
        packed_static.mkdir(parents=True)
        (packed_static / "app.js").write_bytes((self.static / "app.js").read_bytes())
        (app_bundle / ".env.example").write_text("REPLACE_ME=1", encoding="utf-8")
        (app_bundle / "Contents" / "Info.plist").write_text(
            "<plist></plist>", encoding="utf-8"
        )
        dmg_path = self.dist / "Astra-macOS-arm64.dmg"
        command_calls: list[list[str]] = []
        source_snapshots: list[tuple[bool, bool]] = []

        def fake_run(command, **kwargs):
            command_calls.append(command)
            self.assertTrue(kwargs.get("check"))
            if "-srcfolder" in command:
                source = Path(command[command.index("-srcfolder") + 1])
                source_snapshots.append(
                    (
                        (source / "Astra.app").is_dir() and not (source / "Astra.app").is_symlink(),
                        (source / "Applications").is_symlink(),
                    )
                )
            dmg_path.write_bytes(b"fake-dmg")
            return SimpleNamespace(returncode=0)

        with mock.patch.object(build_installer.sys, "platform", "darwin"), mock.patch.object(
            build_installer, "ROOT", self.root
        ), mock.patch.object(
            build_desktop, "ROOT", self.root
        ), mock.patch.object(
            build_installer, "APP_PATH", app_bundle, create=True
        ), mock.patch.object(
            build_installer, "DMG_PATH", dmg_path, create=True
        ), mock.patch.object(
            build_installer.subprocess, "run", side_effect=fake_run
        ):
            result = build_installer.build(rebuild_desktop=False)

        self.assertEqual(result, dmg_path)
        self.assertTrue((app_bundle / ".env.example").is_file())
        self.assertFalse((app_bundle / ".env").exists())
        self.assertEqual(
            (app_bundle / ".env.example").read_text(encoding="utf-8"), "REPLACE_ME=1"
        )
        self.assertEqual(
            hashlib.sha256((packed_static / "app.js").read_bytes()).hexdigest(),
            hashlib.sha256((self.static / "app.js").read_bytes()).hexdigest(),
        )
        hdiutil_commands = [
            command for command in command_calls if command[0].endswith("hdiutil")
        ]
        self.assertEqual(len(hdiutil_commands), 1)
        self.assertEqual(source_snapshots, [(True, True)])

    def test_windows_desktop_build_still_returns_green_exe(self):
        exe_path = self.dist / "Astra" / "Astra.exe"
        exe_path.parent.mkdir()
        exe_path.write_bytes(b"fake-exe")
        packed_static = exe_path.parent / "_internal" / "static"
        packed_static.mkdir(parents=True)
        (packed_static / "app.js").write_bytes((self.static / "app.js").read_bytes())
        self._write_windows_webview_runtime(exe_path.parent / "_internal")
        command_calls: list[list[str]] = []

        def fake_run(command, **kwargs):
            command_calls.append(command)
            return SimpleNamespace(returncode=0)

        with mock.patch.object(build_desktop.sys, "platform", "win32"), mock.patch.object(
            build_desktop, "ROOT", self.root
        ), mock.patch.object(build_desktop, "DIST_DIR", exe_path.parent), mock.patch.object(
            build_desktop, "EXE_PATH", exe_path
        ), mock.patch.object(
            build_desktop, "ensure_icon", return_value=self.root / "assets" / "icon.ico"
        ), mock.patch.object(
            build_desktop, "sync_dist_env_files"
        ) as sync_env, mock.patch.object(
            build_desktop.subprocess, "run", side_effect=fake_run
        ):
            result = build_desktop.build()

        self.assertEqual(result, exe_path)
        sync_env.assert_called_once_with()
        self.assertTrue(
            any(str(self.root / "Astra.spec") in command for command in command_calls)
        )

    def _write_windows_webview_runtime(self, internal_dir: Path) -> None:
        internal_dir.mkdir(parents=True, exist_ok=True)
        for name in build_desktop.WINDOWS_WEBVIEW_ROOT_FILES:
            (internal_dir / name).write_bytes(b"managed-dll")
        for relative in build_desktop.WINDOWS_WEBVIEW_NATIVE_FILES:
            target = internal_dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"native-dll")

    def test_windows_artifact_requires_webview2_root_dlls_and_native_loaders(self):
        green_dir = self.dist / "Astra"
        internal_dir = green_dir / "_internal"
        self._write_windows_webview_runtime(internal_dir)
        build_desktop.validate_windows_artifact_content(green_dir)

        core_dll = internal_dir / "Microsoft.Web.WebView2.Core.dll"
        core_dll.unlink()
        with self.assertRaises(SystemExit) as captured:
            build_desktop.validate_windows_artifact_content(green_dir)
        self.assertIn("Microsoft.Web.WebView2.Core.dll", str(captured.exception))

        core_dll.write_bytes(b"managed-dll")
        loader = (
            internal_dir
            / "webview"
            / "lib"
            / "runtimes"
            / "win-x64"
            / "native"
            / "WebView2Loader.dll"
        )
        loader.unlink()
        with self.assertRaises(SystemExit) as captured:
            build_desktop.validate_windows_artifact_content(green_dir)
        self.assertIn("WebView2Loader.dll", str(captured.exception))

    def test_windows_spec_stages_webview2_managed_dlls_for_frozen_fallback(self):
        source_root = Path(__file__).resolve().parents[1]
        spec_text = (source_root / "Astra.spec").read_text(encoding="utf-8")
        for dll_name in build_desktop.WINDOWS_WEBVIEW_ROOT_FILES:
            self.assertIn(dll_name, spec_text)
        self.assertIn('get_package_paths("webview")', spec_text)
        self.assertIn('binaries.append((os.path.join(webview_lib, dll_name), "."))', spec_text)

    def test_windows_desktop_build_cleans_source_and_nested_historical_real_env(self):
        exe_path = self.dist / "Astra" / "Astra.exe"
        packed_static = exe_path.parent / "_internal" / "static"
        packed_static.mkdir(parents=True)
        (exe_path).write_bytes(b"fake-exe")
        (packed_static / "app.js").write_bytes((self.static / "app.js").read_bytes())
        self._write_windows_webview_runtime(exe_path.parent / "_internal")
        (self.root / ".env").write_text("DEEPSEEK_API_KEY=source-secret", encoding="utf-8")
        (self.root / ".env.example").write_text("ASTRA_PORT=8000\n", encoding="utf-8")
        stale_env = exe_path.parent / "_internal" / "legacy" / ".env"
        stale_env.parent.mkdir()
        stale_env.write_text("DEEPSEEK_API_KEY=stale-secret", encoding="utf-8")

        def fake_run(command, **kwargs):
            return SimpleNamespace(returncode=0)

        with mock.patch.object(build_desktop.sys, "platform", "win32"), mock.patch.object(
            build_desktop, "ROOT", self.root
        ), mock.patch.object(build_desktop, "DIST_DIR", exe_path.parent), mock.patch.object(
            build_desktop, "EXE_PATH", exe_path
        ), mock.patch.object(
            build_desktop, "ensure_icon", return_value=self.root / "assets" / "icon.ico"
        ), mock.patch.object(build_desktop.subprocess, "run", side_effect=fake_run):
            result = build_desktop.build()

        self.assertEqual(result, exe_path)
        self.assertFalse(stale_env.exists())
        self.assertFalse(any(path.name == ".env" for path in exe_path.parent.rglob("*")))
        self.assertEqual(
            (exe_path.parent / ".env.example").read_text(encoding="utf-8"),
            (self.root / ".env.example").read_text(encoding="utf-8"),
        )

    def test_astra_validation_checks_legacy_myagent_residue_without_skipping(self):
        app_bundle = self.dist / "Astra.app"
        packed_static = app_bundle / "Contents" / "Resources" / "static"
        packed_static.mkdir(parents=True)
        source_content = (self.static / "app.js").read_bytes()
        (packed_static / "app.js").write_bytes(source_content)
        (app_bundle / ".env.example").write_text("ASTRA_HOST=127.0.0.1\n", encoding="utf-8")
        legacy_dist = self.root / "dist" / "MyAgent"
        legacy_env = legacy_dist / ".env"
        legacy_env.parent.mkdir(parents=True)
        legacy_env.write_text("DEEPSEEK_API_KEY=legacy-secret", encoding="utf-8")

        with mock.patch.object(build_desktop, "ROOT", self.root):
            build_desktop.validate_macos_artifact_content(app_bundle)
            build_desktop._validate_macos_static_assets(app_bundle)
        self.assertTrue(legacy_env.is_file())
        self.assertEqual(
            hashlib.sha256((packed_static / "app.js").read_bytes()).hexdigest(),
            hashlib.sha256(source_content).hexdigest(),
        )

        legacy_residue = app_bundle / "Contents" / "Resources" / "MyAgent" / ".env"
        legacy_residue.parent.mkdir()
        legacy_residue.write_text("DEEPSEEK_API_KEY=legacy-secret", encoding="utf-8")
        with self.assertRaises(SystemExit):
            build_desktop.validate_macos_artifact_content(app_bundle)
        self.assertTrue(legacy_residue.is_file())

    def test_windows_installer_build_still_returns_setup_exe(self):
        setup_path = self.dist / "Astra-Setup.exe"
        setup_path.write_bytes(b"fake-setup")
        desktop_exe = self.dist / "Astra" / "Astra.exe"
        desktop_exe.parent.mkdir()
        desktop_exe.write_bytes(b"fake-desktop")
        command_calls: list[list[str]] = []

        def fake_run(command, **kwargs):
            command_calls.append(command)
            return SimpleNamespace(returncode=0)

        with mock.patch.object(build_installer.sys, "platform", "win32"), mock.patch.object(
            build_installer, "ROOT", self.root
        ), mock.patch.object(
            build_installer, "DIST_DIR", self.dist, create=True
        ), mock.patch.object(
            build_installer, "INSTALLER_EXE", setup_path
        ), mock.patch.object(
            build_installer, "PAYLOAD_ZIP", self.root / "payload.zip"
        ), mock.patch.object(
            build_desktop, "DIST_DIR", desktop_exe.parent
        ), mock.patch.object(
            build_installer, "create_payload_zip"
        ) as create_payload, mock.patch.object(
            build_installer, "validate_windows_payload_zip"
        ) as validate_payload, mock.patch.object(
            build_desktop, "EXE_PATH", desktop_exe
        ), mock.patch.object(
            build_installer, "ensure_icon", return_value=self.root / "assets" / "icon.ico", create=True
        ), mock.patch.object(
            build_installer.subprocess, "run", side_effect=fake_run
        ):
            result = build_installer.build(rebuild_desktop=False)

        self.assertEqual(result, setup_path)
        create_payload.assert_called_once_with()
        validate_payload.assert_called_once_with()
        self.assertTrue(
            any(str(self.root / "Astra-Setup.spec") in command for command in command_calls)
        )

    def test_payload_excludes_real_env_at_every_level_and_keeps_example(self):
        green = self.dist / "Astra"
        (green / "_internal" / "static").mkdir(parents=True)
        (green / "Astra.exe").write_bytes(b"exe")
        (green / ".env").write_text("REAL_SECRET=must-not-ship", encoding="utf-8")
        (green / ".env.example").write_text("REPLACE_ME=1", encoding="utf-8")
        (green / "_internal" / ".env").write_text("NESTED_SECRET=must-not-ship", encoding="utf-8")
        (green / "_internal" / "static" / "app.js").write_text("current", encoding="utf-8")
        output_zip = self.root / "payload.zip"

        build_installer.create_payload_zip(green, output_zip)

        with zipfile.ZipFile(output_zip) as archive:
            names = {name.lower() for name in archive.namelist()}
        self.assertNotIn(".env", names)
        self.assertNotIn("_internal/.env", names)
        self.assertIn(".env.example", names)
        self.assertIn("_internal/static/app.js", names)

    def test_payload_excludes_root_and_nested_user_secrets_and_data_directories(self):
        green = self.dist / "Astra"
        green.mkdir()
        (green / "Astra.exe").write_bytes(b"exe")
        (green / ".env.example").write_text("REPLACE_ME=1", encoding="utf-8")
        (green / "config.json").write_text('{"secret": "must-not-ship"}', encoding="utf-8")
        (green / "mcp.json").write_text('{"token": "must-not-ship"}', encoding="utf-8")
        for directory_name in ("sessions", "attachments", "logs", "webview"):
            (green / directory_name).mkdir()
            (green / directory_name / "secret.txt").write_text(
                "user-data-must-not-ship", encoding="utf-8"
            )
        (green / "_internal" / "user-data").mkdir(parents=True)
        (green / "_internal" / ".env").write_text("REAL_SECRET=must-not-ship", encoding="utf-8")
        for filename in ("config.json", "mcp.json"):
            (green / "_internal" / "user-data" / filename).write_text(
                "nested-secret-must-not-ship", encoding="utf-8"
            )
        for directory_name in ("sessions", "attachments", "logs", "webview"):
            nested_directory = green / "_internal" / "user-data" / directory_name
            nested_directory.mkdir()
            (nested_directory / "secret.txt").write_text(
                "nested-user-data-must-not-ship", encoding="utf-8"
            )
        (green / "_internal" / "static").mkdir()
        (green / "_internal" / "static" / "app.js").write_text("current", encoding="utf-8")
        output_zip = self.root / "secret_payload.zip"

        build_installer.create_payload_zip(green, output_zip)

        with zipfile.ZipFile(output_zip) as archive:
            payload_names = archive.namelist()
            self.assertEqual(
                {name.lower() for name in payload_names},
                {"astra.exe", ".env.example", "_internal/static/app.js"},
            )
            for name in payload_names:
                self.assertNotIn("must-not-ship", archive.read(name).decode("utf-8"))

    def test_windows_payload_keeps_pywebview_runtime_package_but_excludes_user_webview_data(self):
        green = self.dist / "Astra"
        (green / "_internal").mkdir(parents=True)
        (green / "Astra.exe").write_bytes(b"exe")
        self._write_windows_webview_runtime(green / "_internal")
        package_js = green / "_internal" / "webview" / "js" / "api.js"
        package_js.parent.mkdir(parents=True)
        package_js.write_text("// pywebview runtime", encoding="utf-8")
        user_cache = green / "webview" / "Cache" / "secret.bin"
        user_cache.parent.mkdir(parents=True)
        user_cache.write_bytes(b"user-data-must-not-ship")
        nested_user_cache = green / "_internal" / "user-data" / "webview" / "Cache" / "secret.bin"
        nested_user_cache.parent.mkdir(parents=True)
        nested_user_cache.write_bytes(b"user-data-must-not-ship")
        output_zip = self.root / "windows-runtime-payload.zip"

        build_installer.create_payload_zip(green, output_zip)
        build_installer.validate_windows_payload_zip(output_zip)

        with zipfile.ZipFile(output_zip) as archive:
            names = set(archive.namelist())
        self.assertIn("_internal/Microsoft.Web.WebView2.Core.dll", names)
        self.assertIn(
            "_internal/webview/lib/runtimes/win-x64/native/WebView2Loader.dll",
            names,
        )
        self.assertIn("_internal/webview/js/api.js", names)
        self.assertNotIn("webview/Cache/secret.bin", names)
        self.assertNotIn("_internal/user-data/webview/Cache/secret.bin", names)

    def test_windows_payload_validation_fails_without_webview2_runtime(self):
        output_zip = self.root / "incomplete-payload.zip"
        with zipfile.ZipFile(output_zip, "w") as archive:
            archive.writestr("Astra.exe", b"exe")
        with self.assertRaises(SystemExit) as captured:
            build_installer.validate_windows_payload_zip(output_zip)
        self.assertIn("Microsoft.Web.WebView2.Core.dll", str(captured.exception))

    def test_astra_payload_uses_public_env_example_and_rejects_legacy_residue(self):
        source_root = Path(__file__).resolve().parents[1]
        green = self.dist / "Astra"
        (green / "_internal" / "static").mkdir(parents=True)
        (green / "Astra.exe").write_bytes(b"exe")
        shutil.copy2(source_root / ".env.example", green / ".env.example")
        shutil.copy2(source_root / ".env.example", green / "_internal" / ".env.example")
        (green / "_internal" / "static" / "app.js").write_text("current", encoding="utf-8")
        legacy_residue = green / "MyAgent" / ".env"
        legacy_residue.parent.mkdir()
        legacy_residue.write_text("DEEPSEEK_API_KEY=legacy-secret", encoding="utf-8")
        output_zip = self.root / "legacy_residue_payload.zip"

        build_installer.create_payload_zip(green, output_zip)

        with zipfile.ZipFile(output_zip) as archive:
            self.assertEqual(
                {name.lower() for name in archive.namelist()},
                {
                    "astra.exe",
                    ".env.example",
                    "_internal/.env.example",
                    "_internal/static/app.js",
                },
            )
            self.assertEqual(
                archive.read(".env.example"),
                (source_root / ".env.example").read_bytes(),
            )

    def test_pywebview_runtime_package_is_not_misclassified_as_user_data(self):
        app_bundle = self.dist / "Astra.app"
        for prefix in (
            Path("Contents/Frameworks/webview"),
            Path("Contents/Resources/webview"),
        ):
            package_file = app_bundle / prefix / "window.py"
            package_file.parent.mkdir(parents=True, exist_ok=True)
            package_file.write_text("# pywebview runtime", encoding="utf-8")

        build_desktop.validate_macos_artifact_content(app_bundle)

        nested_user_data = app_bundle / "nested" / "webview" / "Cache"
        nested_user_data.mkdir(parents=True)
        with self.assertRaises(SystemExit):
            build_desktop.validate_macos_artifact_content(app_bundle)

    def test_static_asset_hash_matches_source_for_windows_payload(self):
        green = self.dist / "Astra"
        (green / "_internal" / "static").mkdir(parents=True)
        (green / "Astra.exe").write_bytes(b"exe")
        source_content = (self.static / "app.js").read_bytes()
        (green / "_internal" / "static" / "app.js").write_bytes(source_content)
        output_zip = self.root / "static_payload.zip"

        build_installer.create_payload_zip(green, output_zip)

        with zipfile.ZipFile(output_zip) as archive:
            packed_content = archive.read("_internal/static/app.js")
        self.assertEqual(
            hashlib.sha256(packed_content).hexdigest(),
            hashlib.sha256(source_content).hexdigest(),
        )


if __name__ == "__main__":
    unittest.main()

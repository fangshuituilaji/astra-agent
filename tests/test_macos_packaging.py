"""跨平台原生构建入口与零密钥、静态资源交付契约测试。"""

from __future__ import annotations

import hashlib
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tools import build_desktop, build_installer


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

    def test_macos_desktop_build_returns_app_bundle_and_uses_macos_spec(self):
        app_bundle = self.dist / "MyAgent.app"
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
        self.assertEqual(pyinstaller_command[-1], str(self.root / "MyAgent-macOS.spec"))

    def test_macos_installer_build_returns_arm64_dmg_and_uses_hdiutil(self):
        dmg_path = self.dist / "MyAgent-macOS-arm64.dmg"
        dmg_path.write_bytes(b"fake-dmg")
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
            build_installer, "APP_PATH", self.dist / "MyAgent.app", create=True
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
        self.assertFalse(any("MyAgent-Setup.spec" in command for command in command_calls))

    def test_windows_desktop_build_still_returns_green_exe(self):
        exe_path = self.dist / "MyAgent.exe"
        exe_path.write_bytes(b"fake-exe")
        packed_static = self.dist / "_internal" / "static"
        packed_static.mkdir(parents=True)
        (packed_static / "app.js").write_bytes((self.static / "app.js").read_bytes())
        command_calls: list[list[str]] = []

        def fake_run(command, **kwargs):
            command_calls.append(command)
            return SimpleNamespace(returncode=0)

        with mock.patch.object(build_desktop.sys, "platform", "win32"), mock.patch.object(
            build_desktop, "ROOT", self.root
        ), mock.patch.object(build_desktop, "DIST_DIR", self.dist), mock.patch.object(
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
            any(str(self.root / "MyAgent.spec") in command for command in command_calls)
        )

    def test_windows_installer_build_still_returns_setup_exe(self):
        setup_path = self.dist / "MyAgent-Setup.exe"
        setup_path.write_bytes(b"fake-setup")
        desktop_exe = self.dist / "MyAgent" / "MyAgent.exe"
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
        ), mock.patch.object(
            build_desktop, "EXE_PATH", desktop_exe
        ), mock.patch.object(
            build_installer, "ensure_icon", return_value=self.root / "assets" / "icon.ico", create=True
        ), mock.patch.object(
            build_installer.subprocess, "run", side_effect=fake_run
        ):
            result = build_installer.build(rebuild_desktop=False)

        self.assertEqual(result, setup_path)
        self.assertTrue(
            any(str(self.root / "MyAgent-Setup.spec") in command for command in command_calls)
        )

    def test_payload_excludes_real_env_at_every_level_and_keeps_example(self):
        green = self.dist / "MyAgent"
        (green / "_internal" / "static").mkdir(parents=True)
        (green / "MyAgent.exe").write_bytes(b"exe")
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

    def test_static_asset_hash_matches_source_for_windows_payload(self):
        green = self.dist / "MyAgent"
        (green / "_internal" / "static").mkdir(parents=True)
        (green / "MyAgent.exe").write_bytes(b"exe")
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

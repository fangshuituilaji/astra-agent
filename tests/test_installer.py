"""Windows 安装包载荷、安装、覆盖升级、数据保留与卸载测试。"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tools import build_desktop
from tools.build_installer import PAYLOAD_ZIP, create_payload_zip, write_update_manifest
from tools.installer_app import (
    META_FILE_NAME,
    UNINSTALLER_EXE_NAME,
    default_user_home,
    delete_install_registry,
    ensure_user_home_initialized,
    install_application,
    read_install_registry,
    run_install_gui,
    run_uninstall_gui,
    uninstall_application,
    write_install_registry,
)


TEST_REG_SUBKEY = r"Software\AstraInstallerUnitTest"
LEGACY_TEST_REG_SUBKEY = r"Software\MyAgentInstallerUnitTest"


class _FakeWindowsRegistry:
    HKEY_CURRENT_USER = object()
    REG_SZ = 1
    REG_DWORD = 4

    def __init__(self):
        self.values: dict[str, dict[str, object]] = {}
        self.deleted: list[str] = []
        self._open_subkey: str | None = None

    def _key(self, subkey: str | None):
        if subkey not in (TEST_REG_SUBKEY, LEGACY_TEST_REG_SUBKEY):
            raise AssertionError(f"测试不得访问非隔离注册表键：{subkey}")
        return self.values.setdefault(subkey, {})

    def CreateKey(self, root, subkey):
        self._open_subkey = subkey
        self._key(subkey)
        return self

    def OpenKey(self, root, subkey):
        if subkey not in self.values:
            raise FileNotFoundError(subkey)
        self._open_subkey = subkey
        return self

    def SetValueEx(self, key, name, reserved, value_type, value):
        self._key(self._open_subkey)[name] = value

    def QueryValueEx(self, key, name):
        values = self._key(self._open_subkey)
        if name not in values:
            raise FileNotFoundError(name)
        return values[name], self.REG_SZ

    def DeleteKey(self, root, subkey):
        self._key(subkey)
        self.values.pop(subkey, None)
        self.deleted.append(subkey)
        self._open_subkey = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()

    def tearDown(self):
        if os.name == "nt":
            delete_install_registry(TEST_REG_SUBKEY)
            delete_install_registry(LEGACY_TEST_REG_SUBKEY)
        self._tmp.cleanup()

    def _make_fake_dist(self, version_marker: str) -> Path:
        dist_dir = self.root / f"dist_{version_marker}"
        (dist_dir / "_internal" / "static").mkdir(parents=True)
        (dist_dir / "Astra.exe").write_text(f"exe-{version_marker}", encoding="utf-8")
        (dist_dir / "_internal" / "static" / "app.js").write_text(
            f"console.log('{version_marker}');", encoding="utf-8"
        )
        (dist_dir / ".env").write_text("DEEPSEEK_API_KEY=real-secret-must-not-pack\n", encoding="utf-8")
        (dist_dir / ".env.example").write_text(
            "DEEPSEEK_API_KEY=sk-replace-me\nDEEPSEEK_MODEL=deepseek-flash\n",
            encoding="utf-8",
        )
        return dist_dir

    def _make_valid_install(
        self,
        name: str = "installed",
        *,
        app_name: str = "Astra",
        exe_name: str = "Astra.exe",
    ) -> tuple[Path, dict[str, object]]:
        install_dir = self.root / name
        install_dir.mkdir()
        (install_dir / exe_name).write_bytes(b"program")
        (install_dir / UNINSTALLER_EXE_NAME).write_bytes(b"uninstaller")
        (install_dir / "_internal").mkdir()
        (install_dir / "_internal" / "runtime.dll").write_bytes(b"runtime")
        meta = {
            "app": app_name,
            "version": "0.10.0",
            "install_dir": str(install_dir.resolve()),
            "shortcuts": [],
        }
        (install_dir / META_FILE_NAME).write_text(
            json.dumps(meta, ensure_ascii=False), encoding="utf-8"
        )
        return install_dir, meta

    def _isolated_shortcut_paths(self) -> tuple[Path, Path]:
        return self.root / "test_desktop" / "Astra.lnk", self.root / "test_start_menu" / "Astra"

    def test_payload_zip_excludes_real_env_secret(self):
        dist_dir = self._make_fake_dist("v1")
        zip_path = self.root / "payload.zip"
        create_payload_zip(dist_dir, zip_path)
        with zipfile.ZipFile(zip_path, "r") as archive:
            names = set(archive.namelist())
        self.assertIn("Astra.exe", names)
        self.assertIn(".env.example", names)
        self.assertIn("_internal/static/app.js", names)
        self.assertNotIn(".env", names)

    def test_env_example_uses_astra_public_config_and_documents_legacy_names(self):
        source_root = Path(__file__).resolve().parents[1]
        example_text = (source_root / ".env.example").read_text(encoding="utf-8")
        assignments = {}
        for line in example_text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            name, separator, value = stripped.partition("=")
            self.assertTrue(separator, f"无效的环境变量配置行：{line}")
            assignments[name] = value

        for public_name in ("ASTRA_HOST", "ASTRA_PORT"):
            with self.subTest(public_name=public_name):
                self.assertIn(public_name, assignments)
                self.assertTrue(assignments[public_name].strip())
        for astra_name in ("ASTRA_HOME", "ASTRA_SKILLS_DIR"):
            with self.subTest(astra_name=astra_name):
                self.assertIn(astra_name, example_text)
        self.assertFalse(any(name.startswith("MYAGENT_") for name in assignments))
        for legacy_name in (
            "MYAGENT_HOST",
            "MYAGENT_PORT",
            "MYAGENT_HOME",
            "MYAGENT_SKILLS_DIR",
        ):
            with self.subTest(legacy_name=legacy_name):
                self.assertIn(legacy_name, example_text)
                self.assertTrue(
                    re.search(rf"^#.*{legacy_name}", example_text, re.MULTILINE),
                    f"旧变量 {legacy_name} 必须仅以兼容说明出现",
                )
        self.assertIn("兼容", example_text)
        self.assertIsNone(
            re.search(r"sk-[A-Za-z0-9_-]{20,}", example_text),
            ".env.example 不得包含看似真实的 API 密钥",
        )

    def test_default_user_home_prefers_astra_and_falls_back_to_legacy_override(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(
            Path, "home", return_value=self.root / "profile"
        ):
            self.assertEqual(default_user_home(), self.root / "profile" / ".astra")

        astra_home = self.root / "astra-override"
        legacy_home = self.root / "legacy-override"
        with mock.patch.dict(
            os.environ,
            {"ASTRA_HOME": str(astra_home), "MYAGENT_HOME": str(legacy_home)},
            clear=True,
        ):
            self.assertEqual(default_user_home(), astra_home)
        with mock.patch.dict(os.environ, {"MYAGENT_HOME": str(legacy_home)}, clear=True):
            self.assertEqual(default_user_home(), legacy_home)

    def test_install_upgrade_from_legacy_metadata_removes_both_owned_exes_and_preserves_data(self):
        install_dir, _ = self._make_valid_install(
            "legacy_app",
            app_name="MyAgent",
            exe_name="MyAgent.exe",
        )
        current_exe = install_dir / "Astra.exe"
        current_exe.write_bytes(b"old-current-executable")
        keep_file = install_dir / "keep.txt"
        keep_file.write_text("用户文件", encoding="utf-8")
        user_home = self.root / ".astra"
        user_home.mkdir()
        env_file = user_home / ".env"
        env_file.write_text("DEEPSEEK_API_KEY=real-user-key", encoding="utf-8")
        session = user_home / "sessions" / "keep.json"
        session.parent.mkdir()
        session.write_text('{"keep": true}', encoding="utf-8")
        payload = create_payload_zip(
            self._make_fake_dist("upgrade"), self.root / "legacy_upgrade.zip"
        )

        meta = install_application(
            payload,
            install_dir,
            user_home=user_home,
            registry_subkey=None,
            create_desktop_shortcut=False,
            create_start_menu_shortcut=False,
            installer_exe=self.root / "fake-setup.exe",
            stop_running=False,
        )

        self.assertEqual(meta["app"], "Astra")
        self.assertEqual((install_dir / "Astra.exe").read_text(encoding="utf-8"), "exe-upgrade")
        self.assertFalse((install_dir / "MyAgent.exe").exists())
        self.assertEqual(keep_file.read_text(encoding="utf-8"), "用户文件")
        self.assertEqual(env_file.read_text(encoding="utf-8"), "DEEPSEEK_API_KEY=real-user-key")
        self.assertEqual(session.read_text(encoding="utf-8"), '{"keep": true}')

    def test_uninstall_accepts_legacy_metadata_and_removes_both_owned_exes(self):
        install_dir, _ = self._make_valid_install(
            "legacy_uninstall",
            app_name="MyAgent",
            exe_name="MyAgent.exe",
        )
        (install_dir / "Astra.exe").write_bytes(b"current-program")
        keep_file = install_dir / "keep.txt"
        keep_file.write_text("保留", encoding="utf-8")
        user_home = self.root / ".myagent"
        user_home.mkdir()
        session = user_home / "sessions" / "legacy.json"
        session.parent.mkdir()
        session.write_text("旧会话", encoding="utf-8")

        uninstall_application(
            install_dir,
            user_home=user_home,
            registry_subkey=None,
            desktop_lnk=self._isolated_shortcut_paths()[0],
            start_menu_folder=self._isolated_shortcut_paths()[1],
            stop_running=False,
        )

        self.assertTrue(keep_file.is_file())
        self.assertEqual({item.name for item in install_dir.iterdir()}, {"keep.txt"})
        self.assertEqual(session.read_text(encoding="utf-8"), "旧会话")

    def test_install_upgrade_preserves_user_home_and_uninstall_cleans_up(self):
        dist_v1 = self._make_fake_dist("v1")
        zip_v1 = create_payload_zip(dist_v1, self.root / "payload_v1.zip")
        dist_v2 = self._make_fake_dist("v2")
        zip_v2 = create_payload_zip(dist_v2, self.root / "payload_v2.zip")

        install_dir = self.root / "installed_app"
        user_home = self.root / "user_dot_myagent"
        desktop_lnk = self.root / "desktop" / "Astra.lnk"
        start_menu = self.root / "start_menu" / "Astra"
        fake_setup_exe = self.root / "FakeSetup.exe"
        fake_setup_exe.write_bytes(b"setup-binary")

        # 1. 首次安装
        meta1 = install_application(
            zip_v1,
            install_dir,
            version="0.2.0",
            create_desktop_shortcut=True,
            create_start_menu_shortcut=True,
            user_home=user_home,
            registry_subkey=TEST_REG_SUBKEY if os.name == "nt" else None,
            desktop_lnk=desktop_lnk,
            start_menu_folder=start_menu,
            installer_exe=fake_setup_exe,
            stop_running=False,
            migrate_legacy=False,
        )
        self.assertEqual(meta1["version"], "0.2.0")
        self.assertEqual((install_dir / "Astra.exe").read_text(encoding="utf-8"), "exe-v1")
        self.assertTrue((install_dir / "Uninstall.exe").is_file())
        self.assertTrue((install_dir / META_FILE_NAME).is_file())
        self.assertTrue(desktop_lnk.is_file())
        self.assertTrue((start_menu / "Astra.lnk").is_file())
        self.assertTrue((start_menu / "卸载 Astra.lnk").is_file())
        self.assertTrue((user_home / ".env").is_file())
        self.assertTrue((user_home / "sessions").is_dir())
        if os.name == "nt":
            reg = read_install_registry(TEST_REG_SUBKEY)
            assert reg is not None
            self.assertEqual(reg["DisplayVersion"], "0.2.0")
            self.assertEqual(reg["InstallLocation"], str(install_dir.resolve()))

        # 模拟用户在 ~/.astra 下配置了真实密钥、工作目录和历史会话
        (user_home / ".env").write_text("DEEPSEEK_API_KEY=my-real-key\n", encoding="utf-8")
        (user_home / "config.json").write_text('{"workspace": "C:/Work"}', encoding="utf-8")
        saved_session = user_home / "sessions" / "sess00001111.json"
        saved_session.write_text('{"id": "sess00001111", "title": "保留我"}', encoding="utf-8")

        # 2. 覆盖更新至 v0.3.0：程序文件应更新，~/.astra 数据必须 100% 完整保留
        install_application(
            zip_v2,
            install_dir,
            version="0.3.0",
            create_desktop_shortcut=True,
            create_start_menu_shortcut=True,
            user_home=user_home,
            registry_subkey=TEST_REG_SUBKEY if os.name == "nt" else None,
            desktop_lnk=desktop_lnk,
            start_menu_folder=start_menu,
            installer_exe=fake_setup_exe,
            stop_running=False,
            migrate_legacy=False,
        )
        self.assertEqual((install_dir / "Astra.exe").read_text(encoding="utf-8"), "exe-v2")
        self.assertIn("v2", (install_dir / "_internal" / "static" / "app.js").read_text(encoding="utf-8"))
        self.assertIn("my-real-key", (user_home / ".env").read_text(encoding="utf-8"))
        self.assertIn("C:/Work", (user_home / "config.json").read_text(encoding="utf-8"))
        self.assertTrue(saved_session.is_file())
        if os.name == "nt":
            reg = read_install_registry(TEST_REG_SUBKEY)
            assert reg is not None
            self.assertEqual(reg["DisplayVersion"], "0.3.0")

        # 3. 卸载（默认保留用户数据）
        uninstall_application(
            install_dir,
            remove_user_data=False,
            user_home=user_home,
            registry_subkey=TEST_REG_SUBKEY if os.name == "nt" else None,
            desktop_lnk=desktop_lnk,
            start_menu_folder=start_menu,
            stop_running=False,
        )
        self.assertFalse(install_dir.exists())
        self.assertFalse(desktop_lnk.exists())
        self.assertFalse(start_menu.exists())
        if os.name == "nt":
            self.assertIsNone(read_install_registry(TEST_REG_SUBKEY))
        # ~/.astra 用户数据仍被保留
        self.assertTrue(saved_session.is_file())
        self.assertIn("my-real-key", (user_home / ".env").read_text(encoding="utf-8"))

    def test_ensure_user_home_migrates_legacy_config_without_overwriting(self):
        legacy = self.root / "legacy_localappdata"
        legacy.mkdir()
        (legacy / "config.json").write_text(
            json.dumps({"workspace": "C:/LegacyDir"}), encoding="utf-8"
        )
        home = self.root / "new_dot_myagent"
        ensure_user_home_initialized(home, migrate_legacy=True, legacy_dir=legacy)
        migrated = json.loads((home / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(migrated["workspace"], "C:/LegacyDir")

    def test_install_and_uninstall_gui_render_without_tcl_errors(self):
        # 真实实例化 tkinter 安装与卸载向导并自动关闭，拦截字号/属性等 TclError。
        install_rc = run_install_gui(initial_dir=self.root / "gui_target", auto_close_ms=80)
        self.assertEqual(install_rc, 0)
        uninstall_rc = run_uninstall_gui(target_dir=self.root / "gui_target", auto_close_ms=80)
        self.assertEqual(uninstall_rc, 0)

    def test_desktop_sync_env_excludes_and_removes_real_env(self):
        self.assertNotIn(".env", build_desktop.ENV_FILES)
        self.assertIn(".env.example", build_desktop.ENV_FILES)

        fake_root = self.root / "repo"
        fake_root.mkdir()
        (fake_root / ".env").write_text("DEEPSEEK_API_KEY=real-secret\n", encoding="utf-8")
        (fake_root / ".env.example").write_text("DEEPSEEK_API_KEY=sk-example\n", encoding="utf-8")

        fake_dist = self.root / "dist_myagent"
        fake_dist.mkdir()
        (fake_dist / ".env").write_text("DEEPSEEK_API_KEY=stale-secret\n", encoding="utf-8")

        build_desktop.sync_dist_env_files(root=fake_root, dist_dir=fake_dist)
        self.assertFalse((fake_dist / ".env").exists())
        self.assertTrue((fake_dist / ".env.example").is_file())
        self.assertIn("sk-example", (fake_dist / ".env.example").read_text(encoding="utf-8"))

    def test_existing_dist_and_payload_do_not_contain_real_env(self):
        if build_desktop.DIST_DIR.is_dir():
            self.assertFalse(
                (build_desktop.DIST_DIR / ".env").exists(),
                f"绿色版目录不得包含真实 .env：{build_desktop.DIST_DIR / '.env'}",
            )
        if PAYLOAD_ZIP.is_file():
            with zipfile.ZipFile(PAYLOAD_ZIP, "r") as archive:
                names = {name.lower() for name in archive.namelist()}
            self.assertNotIn(".env", names)

    def test_uninstall_preserves_unrelated_file_and_nonempty_install_directory(self):
        install_dir, _ = self._make_valid_install()
        keep_file = install_dir / "keep.txt"
        keep_file.write_text("用户自有文件", encoding="utf-8")
        progress: list[int] = []

        uninstall_application(
            install_dir,
            registry_subkey=None,
            stop_running=False,
            desktop_lnk=self._isolated_shortcut_paths()[0],
            start_menu_folder=self._isolated_shortcut_paths()[1],
            progress_cb=lambda percent, message: progress.append(percent),
        )

        self.assertEqual(progress[-1], 100)
        self.assertTrue(install_dir.is_dir())
        self.assertEqual(keep_file.read_text(encoding="utf-8"), "用户自有文件")
        self.assertEqual({item.name for item in install_dir.iterdir()}, {"keep.txt"})

    def test_uninstall_removes_empty_valid_install_directory(self):
        install_dir, _ = self._make_valid_install()

        desktop_lnk, menu_dir = self._isolated_shortcut_paths()
        uninstall_application(
            install_dir,
            registry_subkey=None,
            desktop_lnk=desktop_lnk,
            start_menu_folder=menu_dir,
            stop_running=False,
        )

        self.assertFalse(install_dir.exists())

    def test_uninstall_rejects_unrecognized_or_dangerous_targets_before_rmtree(self):
        fake_home = self.root / "fake_home"
        fake_home.mkdir()
        unrelated = self.root / "unrelated"
        unrelated.mkdir()
        sentinel = unrelated / "keep.txt"
        sentinel.write_text("不得删除", encoding="utf-8")
        wrong_identity = self.root / "wrong_identity"
        wrong_identity.mkdir()
        (wrong_identity / META_FILE_NAME).write_text(
            json.dumps({"app": "OtherApp", "install_dir": str(wrong_identity)}),
            encoding="utf-8",
        )

        for target in (unrelated, wrong_identity, self.root, Path(self.root.anchor), fake_home):
            with self.subTest(target=str(target)), mock.patch.object(
                Path, "home", return_value=fake_home
            ), mock.patch("tools.installer_app.shutil.rmtree") as rmtree:
                with self.assertRaises(ValueError):
                    uninstall_application(
                        target,
                        registry_subkey=None,
                        desktop_lnk=self._isolated_shortcut_paths()[0],
                        start_menu_folder=self._isolated_shortcut_paths()[1],
                        stop_running=False,
                        defer_self_delete=True,
                    )
                rmtree.assert_not_called()
                self.assertTrue(sentinel.is_file())

    def test_uninstall_ignores_metadata_shortcuts_outside_allowed_locations(self):
        install_dir, meta = self._make_valid_install()
        external_file = self.root / "external-important.txt"
        external_file.write_text("外部数据", encoding="utf-8")
        external_myagent_link = self.root / "outside" / "Astra.lnk"
        external_myagent_link.parent.mkdir()
        external_myagent_link.write_text("外部同名快捷方式", encoding="utf-8")
        meta["shortcuts"] = [str(external_file), str(external_myagent_link)]
        (install_dir / META_FILE_NAME).write_text(
            json.dumps(meta, ensure_ascii=False), encoding="utf-8"
        )
        desktop_lnk = self.root / "Desktop" / "Astra.lnk"
        desktop_lnk.parent.mkdir()
        desktop_lnk.write_text("预期桌面快捷方式", encoding="utf-8")
        menu_dir = self.root / "Start Menu" / "Astra"
        menu_dir.mkdir(parents=True)
        app_link = menu_dir / "Astra.lnk"
        uninstall_link = menu_dir / "卸载 Astra.lnk"
        app_link.write_text("预期开始菜单快捷方式", encoding="utf-8")
        uninstall_link.write_text("预期卸载快捷方式", encoding="utf-8")

        uninstall_application(
            install_dir,
            registry_subkey=None,
            desktop_lnk=desktop_lnk,
            start_menu_folder=menu_dir,
            stop_running=False,
        )

        self.assertTrue(external_file.is_file())
        self.assertTrue(external_myagent_link.is_file())
        self.assertFalse(desktop_lnk.exists())
        self.assertFalse(app_link.exists())
        self.assertFalse(uninstall_link.exists())
        self.assertFalse(install_dir.exists())

    def test_uninstall_cleans_old_and_new_expected_shortcuts_only(self):
        install_dir, meta = self._make_valid_install()
        desktop_dir = self.root / "Desktop"
        desktop_dir.mkdir()
        desktop_astra = desktop_dir / "Astra.lnk"
        desktop_legacy = desktop_dir / "MyAgent.lnk"
        desktop_other = desktop_dir / "Other.lnk"
        desktop_other.write_text("无关快捷方式", encoding="utf-8")
        menu_dir = self.root / "Start Menu" / "Astra"
        menu_dir.mkdir(parents=True)
        expected_links = [
            desktop_astra,
            desktop_legacy,
            menu_dir / "Astra.lnk",
            menu_dir / "卸载 Astra.lnk",
            menu_dir / "MyAgent.lnk",
            menu_dir / "卸载 MyAgent.lnk",
        ]
        for link in expected_links:
            link.write_text("预期快捷方式", encoding="utf-8")
        menu_other = menu_dir / "Other.lnk"
        menu_other.write_text("无关快捷方式", encoding="utf-8")
        external = self.root / "outside" / "Astra.lnk"
        external.parent.mkdir()
        external.write_text("外部快捷方式", encoding="utf-8")
        arbitrary = self.root / "arbitrary.txt"
        arbitrary.write_text("不得删除", encoding="utf-8")
        meta["shortcuts"] = [str(external), str(arbitrary), str(desktop_other)]
        (install_dir / META_FILE_NAME).write_text(
            json.dumps(meta, ensure_ascii=False), encoding="utf-8"
        )

        uninstall_application(
            install_dir,
            registry_subkey=None,
            desktop_lnk=desktop_astra,
            start_menu_folder=menu_dir,
            stop_running=False,
        )

        for link in expected_links:
            self.assertFalse(link.exists(), str(link))
        self.assertTrue(desktop_other.is_file())
        self.assertTrue(menu_other.is_file())
        self.assertTrue(external.is_file())
        self.assertTrue(arbitrary.is_file())

    def test_installer_writes_only_isolated_astra_registry_and_reads_legacy_subkey(self):
        fake_registry = _FakeWindowsRegistry()
        install_dir, _ = self._make_valid_install()
        uninstaller = install_dir / UNINSTALLER_EXE_NAME

        with mock.patch("tools.installer_app.winreg", fake_registry):
            write_install_registry(
                install_dir,
                "0.10.0",
                uninstaller,
                subkey=TEST_REG_SUBKEY,
            )
            current = read_install_registry(TEST_REG_SUBKEY)
            legacy = read_install_registry(LEGACY_TEST_REG_SUBKEY)

        self.assertEqual(current["DisplayName"], "Astra")
        self.assertEqual(current["DisplayVersion"], "0.10.0")
        self.assertEqual(current["InstallLocation"], str(install_dir))
        self.assertEqual(current["DisplayIcon"], str(install_dir / "Astra.exe"))
        self.assertIn(str(uninstaller), current["UninstallString"])
        self.assertIsNone(legacy)
        self.assertEqual(set(fake_registry.values), {TEST_REG_SUBKEY})
        self.assertNotIn("Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\MyAgent", fake_registry.values)

    def test_uninstall_accepts_and_cleans_isolated_legacy_registry_subkey(self):
        fake_registry = _FakeWindowsRegistry()
        fake_registry.values[LEGACY_TEST_REG_SUBKEY] = {
            "DisplayName": "MyAgent",
            "DisplayVersion": "0.9.0",
            "InstallLocation": str(self.root / "legacy"),
            "UninstallString": "legacy-uninstaller",
        }
        install_dir, _ = self._make_valid_install()

        with mock.patch("tools.installer_app.winreg", fake_registry):
            self.assertEqual(
                read_install_registry(LEGACY_TEST_REG_SUBKEY)["DisplayVersion"], "0.9.0"
            )
            uninstall_application(
                install_dir,
                registry_subkey=None,
                legacy_registry_subkey=LEGACY_TEST_REG_SUBKEY,
                desktop_lnk=self._isolated_shortcut_paths()[0],
                start_menu_folder=self._isolated_shortcut_paths()[1],
                stop_running=False,
            )

        self.assertNotIn(LEGACY_TEST_REG_SUBKEY, fake_registry.values)
        self.assertEqual(set(fake_registry.deleted), {LEGACY_TEST_REG_SUBKEY})

    def test_install_upgrade_cleans_isolated_legacy_registry_subkey(self):
        fake_registry = _FakeWindowsRegistry()
        fake_registry.values[LEGACY_TEST_REG_SUBKEY] = {
            "DisplayName": "MyAgent",
            "InstallLocation": str(self.root / "legacy"),
        }
        install_dir, _ = self._make_valid_install()
        payload = create_payload_zip(
            self._make_fake_dist("registry-upgrade"), self.root / "registry_upgrade.zip"
        )

        with mock.patch("tools.installer_app.winreg", fake_registry):
            install_application(
                payload,
                install_dir,
                registry_subkey=TEST_REG_SUBKEY,
                legacy_registry_subkey=LEGACY_TEST_REG_SUBKEY,
                create_desktop_shortcut=False,
                create_start_menu_shortcut=False,
                stop_running=False,
            )

        self.assertNotIn(LEGACY_TEST_REG_SUBKEY, fake_registry.values)
        self.assertIn(TEST_REG_SUBKEY, fake_registry.values)
        self.assertEqual(fake_registry.values[TEST_REG_SUBKEY]["DisplayName"], "Astra")

    def test_remove_user_data_allows_isolated_myagent_but_rejects_dangerous_paths(self):
        for danger in ("root", "home", "install", "ancestor"):
            with self.subTest(danger=danger):
                install_dir, _ = self._make_valid_install(f"install_{danger}")
                fake_home = self.root / f"home_{danger}"
                fake_home.mkdir()
                legal_home = self.root / f"data_{danger}" / ".astra"
                legal_home.mkdir(parents=True)
                (legal_home / "config.json").write_text("{}", encoding="utf-8")
                danger_paths = {
                    "root": Path(self.root.anchor),
                    "home": fake_home,
                    "install": install_dir,
                    "ancestor": install_dir.parent,
                }

                with mock.patch.object(
                    Path, "home", return_value=fake_home
                ), mock.patch("tools.installer_app.shutil.rmtree") as rmtree:
                    with self.assertRaises(ValueError):
                        uninstall_application(
                            install_dir,
                            remove_user_data=True,
                            user_home=danger_paths[danger],
                            registry_subkey=None,
                            desktop_lnk=self._isolated_shortcut_paths()[0],
                            start_menu_folder=self._isolated_shortcut_paths()[1],
                            stop_running=False,
                        )
                    rmtree.assert_not_called()
                    self.assertTrue((install_dir / "Astra.exe").is_file())
                    self.assertTrue(fake_home.is_dir())

                uninstall_application(
                    install_dir,
                    remove_user_data=True,
                    user_home=legal_home,
                    registry_subkey=None,
                    desktop_lnk=self._isolated_shortcut_paths()[0],
                    start_menu_folder=self._isolated_shortcut_paths()[1],
                    stop_running=False,
                )
                self.assertFalse(legal_home.exists())
                self.assertFalse(install_dir.exists())

    def test_remove_user_data_accepts_safe_legacy_myagent_directory(self):
        install_dir, _ = self._make_valid_install()
        legacy_home = self.root / "profile" / ".myagent"
        legacy_home.mkdir(parents=True)
        (legacy_home / "config.json").write_text("{}", encoding="utf-8")

        uninstall_application(
            install_dir,
            remove_user_data=True,
            user_home=legacy_home,
            registry_subkey=None,
            desktop_lnk=self._isolated_shortcut_paths()[0],
            start_menu_folder=self._isolated_shortcut_paths()[1],
            stop_running=False,
        )

        self.assertFalse(legacy_home.exists())
        self.assertFalse(install_dir.exists())

    def test_default_uninstall_preserves_user_data_even_for_installed_myagent(self):
        install_dir, _ = self._make_valid_install()
        user_home = self.root / "isolated" / ".astra"
        user_home.mkdir(parents=True)
        session = user_home / "sessions" / "keep.json"
        session.parent.mkdir()
        session.write_text('{"keep": true}', encoding="utf-8")

        uninstall_application(
            install_dir,
            user_home=user_home,
            registry_subkey=None,
            desktop_lnk=self._isolated_shortcut_paths()[0],
            start_menu_folder=self._isolated_shortcut_paths()[1],
            stop_running=False,
        )

        self.assertEqual(session.read_text(encoding="utf-8"), '{"keep": true}')

    def test_install_refuses_to_replace_unrecognized_legacy_internal_directory(self):
        install_dir = self.root / "unknown_legacy"
        internal = install_dir / "_internal"
        internal.mkdir(parents=True)
        legacy_exe = internal / "Astra.exe"
        legacy_exe.write_bytes(b"unknown-program")
        old_root_exe = install_dir / "Astra.exe"
        old_root_exe.write_bytes(b"unknown-root-program")
        payload = create_payload_zip(
            self._make_fake_dist("new"), self.root / "unknown_upgrade.zip"
        )

        with mock.patch("tools.installer_app.shutil.rmtree") as rmtree:
            with self.assertRaises(ValueError):
                install_application(
                    payload,
                    install_dir,
                    user_home=self.root / "unknown_user_home",
                    create_desktop_shortcut=False,
                    create_start_menu_shortcut=False,
                    registry_subkey=None,
                    stop_running=False,
                )
            rmtree.assert_not_called()

        self.assertEqual(legacy_exe.read_bytes(), b"unknown-program")
        self.assertEqual(old_root_exe.read_bytes(), b"unknown-root-program")
        self.assertFalse((install_dir / META_FILE_NAME).exists())

    def test_defer_self_delete_removes_only_uninstaller_and_keeps_unrelated_file(self):
        install_dir, _ = self._make_valid_install()
        keep_file = install_dir / "keep.txt"
        keep_file.write_text("用户自有文件", encoding="utf-8")
        self_exe = install_dir / UNINSTALLER_EXE_NAME

        with mock.patch(
            "tools.installer_app.os", SimpleNamespace(name="nt", environ=os.environ)
        ), mock.patch.object(
            sys, "frozen", True, create=True
        ), mock.patch.object(
            Path, "home", return_value=self.root / "fake_home"
        ), mock.patch.object(
            sys, "executable", str(self_exe)
        ), mock.patch(
            "tools.installer_app.subprocess.Popen"
        ) as popen:
            uninstall_application(
                install_dir,
                registry_subkey=None,
                desktop_lnk=self._isolated_shortcut_paths()[0],
                start_menu_folder=self._isolated_shortcut_paths()[1],
                stop_running=False,
                defer_self_delete=True,
            )

        popen.assert_called_once()
        command = popen.call_args.args[0]
        delayed_command = command[-1]
        self.assertIn(str(self_exe), delayed_command)
        self.assertLess(delayed_command.index("del "), delayed_command.index("rmdir "))
        self.assertNotIn("rmdir /s", delayed_command)
        self.assertNotIn("rmdir /q", delayed_command)
        self.assertTrue(self_exe.is_file())
        self.assertTrue(keep_file.is_file())
        self.assertEqual(
            {item.name for item in install_dir.iterdir()},
            {"keep.txt", UNINSTALLER_EXE_NAME},
        )

        self_exe.unlink()
        self.assertEqual({item.name for item in install_dir.iterdir()}, {"keep.txt"})

    def test_defer_self_delete_schedules_exact_uninstaller_delete_before_empty_dir_rmdir(self):
        install_dir, _ = self._make_valid_install()
        self_exe = install_dir / UNINSTALLER_EXE_NAME

        with mock.patch(
            "tools.installer_app.os", SimpleNamespace(name="nt", environ=os.environ)
        ), mock.patch.object(
            sys, "frozen", True, create=True
        ), mock.patch.object(
            Path, "home", return_value=self.root / "fake_home"
        ), mock.patch.object(
            sys, "executable", str(self_exe)
        ), mock.patch(
            "tools.installer_app.subprocess.Popen"
        ) as popen:
            uninstall_application(
                install_dir,
                registry_subkey=None,
                desktop_lnk=self._isolated_shortcut_paths()[0],
                start_menu_folder=self._isolated_shortcut_paths()[1],
                stop_running=False,
                defer_self_delete=True,
            )

        delayed_command = popen.call_args.args[0][-1]
        self.assertIn(f'del /f /q "{self_exe}"', delayed_command)
        self.assertIn(f'rmdir "{install_dir}"', delayed_command)
        self.assertLess(delayed_command.index("del /f /q"), delayed_command.index("rmdir "))
        self.assertNotIn("/s", delayed_command)
        self.assertNotIn("/q", delayed_command.split("rmdir", 1)[1])
        self.assertEqual({item.name for item in install_dir.iterdir()}, {UNINSTALLER_EXE_NAME})


class BuildInfoAndManifestMetadataTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()

    def tearDown(self):
        self._tmp.cleanup()

    def _init_git_repo(self, path: Path) -> str:
        path.mkdir(parents=True, exist_ok=True)
        (path / "README.md").write_text("astra\n", encoding="utf-8")
        subprocess.run(["git", "init"], cwd=path, check=True, capture_output=True, text=True)
        subprocess.run(
            ["git", "config", "user.name", "Astra Test"],
            cwd=path,
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            ["git", "config", "user.email", "test@astra.local"],
            cwd=path,
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(["git", "add", "README.md"], cwd=path, check=True, capture_output=True, text=True)
        subprocess.run(
            ["git", "commit", "-m", "initial commit"],
            cwd=path,
            check=True,
            capture_output=True,
            text=True,
        )
        return subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=path,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def _write_windows_webview_runtime(self, internal_dir: Path) -> None:
        internal_dir.mkdir(parents=True, exist_ok=True)
        for name in build_desktop.WINDOWS_WEBVIEW_ROOT_FILES:
            (internal_dir / name).write_bytes(b"managed-dll")
        for relative in build_desktop.WINDOWS_WEBVIEW_NATIVE_FILES:
            target = internal_dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"native-dll")

    def test_collect_and_write_build_info_from_git_repo_clean_dirty_and_non_git(self):
        repo = self.root / "repo"
        head_sha = self._init_git_repo(repo)

        clean_info = build_desktop.collect_build_info(version="0.12.0", root=repo)
        self.assertEqual(clean_info["version"], "0.12.0")
        self.assertEqual(clean_info["commit"], head_sha)
        self.assertTrue(len(clean_info["short_commit"]) >= 7)
        self.assertTrue(head_sha.startswith(clean_info["short_commit"]))
        self.assertIs(clean_info["dirty"], False)
        self.assertTrue(isinstance(clean_info["built_at"], str) and bool(clean_info["built_at"]))

        (repo / "README.md").write_text("astra-dirty\n", encoding="utf-8")
        dirty_info = build_desktop.collect_build_info(version="0.12.0", root=repo)
        self.assertEqual(dirty_info["commit"], head_sha)
        self.assertIs(dirty_info["dirty"], True)

        output_path = self.root / "nested" / "build_info.json"
        written = build_desktop.write_build_info(output_path, version="0.12.0", root=repo)
        self.assertEqual(written, output_path)
        self.assertTrue(output_path.is_file())
        parsed = json.loads(output_path.read_text(encoding="utf-8"))
        self.assertEqual(parsed["version"], "0.12.0")
        self.assertEqual(parsed["commit"], head_sha)
        self.assertEqual(parsed["short_commit"], dirty_info["short_commit"])
        self.assertIs(parsed["dirty"], True)
        self.assertTrue(parsed["built_at"])

        non_git = self.root / "non_git"
        non_git.mkdir()
        fallback = build_desktop.collect_build_info(version="0.12.0", root=non_git)
        self.assertEqual(fallback["version"], "0.12.0")
        self.assertEqual(fallback["commit"], "")
        self.assertEqual(fallback["short_commit"], "")
        self.assertTrue(fallback["built_at"])

    def test_build_desktop_embeds_build_info_for_windows_and_macos_without_sensitive_block(self):
        repo = self.root / "repo"
        head_sha = self._init_git_repo(repo)
        (repo / "static").mkdir()
        (repo / "static" / "app.js").write_text("console.log('v0.12.0');", encoding="utf-8")
        (repo / ".env.example").write_text("ASTRA_PORT=8000\n", encoding="utf-8")

        real_run = subprocess.run

        def fake_build_run(command, **kwargs):
            if any("PyInstaller" in str(part) for part in command):
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            return real_run(command, **kwargs)

        # Windows 打包写入 _internal/build_info.json 并保留在 payload zip 中
        win_dist = self.root / "dist_win" / "Astra"
        win_exe = win_dist / "Astra.exe"
        win_static = win_dist / "_internal" / "static"
        win_static.mkdir(parents=True)
        win_exe.write_bytes(b"exe")
        (win_static / "app.js").write_bytes((repo / "static" / "app.js").read_bytes())
        self._write_windows_webview_runtime(win_dist / "_internal")

        with mock.patch.object(build_desktop.sys, "platform", "win32"), mock.patch.object(
            build_desktop, "ROOT", repo
        ), mock.patch.object(build_desktop, "DIST_DIR", win_dist), mock.patch.object(
            build_desktop, "EXE_PATH", win_exe
        ), mock.patch.object(
            build_desktop, "ensure_icon", return_value=repo / "assets" / "icon.ico"
        ), mock.patch.object(build_desktop.subprocess, "run", side_effect=fake_build_run):
            result = build_desktop.build()

        self.assertEqual(result, win_exe)
        win_build_info = win_dist / "_internal" / "build_info.json"
        self.assertTrue(win_build_info.is_file())
        win_meta = json.loads(win_build_info.read_text(encoding="utf-8"))
        self.assertEqual(win_meta["commit"], head_sha)
        self.assertEqual(win_meta["short_commit"], head_sha[: len(win_meta["short_commit"])])
        self.assertIn("built_at", win_meta)
        self.assertIn("dirty", win_meta)
        self.assertFalse(build_desktop.is_sensitive_artifact_path(Path("_internal/build_info.json")))
        self.assertEqual(build_desktop.find_sensitive_artifact_paths(win_dist), [])

        payload_zip = self.root / "payload.zip"
        create_payload_zip(win_dist, payload_zip)
        with zipfile.ZipFile(payload_zip, "r") as archive:
            self.assertIn("_internal/build_info.json", archive.namelist())
            packed_meta = json.loads(archive.read("_internal/build_info.json").decode("utf-8"))
        self.assertEqual(packed_meta["commit"], head_sha)

        # macOS 打包写入 Astra.app/Contents/Resources/build_info.json 且不触发敏感文件拦截
        mac_app = self.root / "dist_mac" / "Astra.app"
        mac_static = mac_app / "Contents" / "Resources" / "static"
        mac_static.mkdir(parents=True)
        (mac_static / "app.js").write_bytes((repo / "static" / "app.js").read_bytes())

        with mock.patch.object(build_desktop.sys, "platform", "darwin"), mock.patch.object(
            build_desktop, "ROOT", repo
        ), mock.patch.object(build_desktop, "APP_PATH", mac_app), mock.patch.object(
            build_desktop, "ensure_icon", return_value=repo / "assets" / "icon.icns"
        ), mock.patch.object(build_desktop.subprocess, "run", side_effect=fake_build_run):
            mac_result = build_desktop.build()

        self.assertEqual(mac_result, mac_app)
        mac_build_info = mac_app / "Contents" / "Resources" / "build_info.json"
        self.assertTrue(mac_build_info.is_file())
        mac_meta = json.loads(mac_build_info.read_text(encoding="utf-8"))
        self.assertEqual(mac_meta["commit"], head_sha)
        self.assertFalse(
            build_desktop.is_sensitive_artifact_path(Path("Contents/Resources/build_info.json"))
        )
        build_desktop.validate_macos_artifact_content(mac_app)

    def test_write_update_manifest_records_top_level_and_per_platform_commit_and_built_at(self):
        manifest = self.root / "Astra-update.json"
        dmg = self.root / "Astra-macOS-arm64.dmg"
        setup = self.root / "Astra-Setup.exe"
        dmg.write_bytes(b"mac-binary")
        setup.write_bytes(b"win-binary")
        mac_commit = "1" * 40
        win_commit = "2" * 40
        mac_built_at = "2026-12-23T01:00:00Z"
        win_built_at = "2026-12-23T02:00:00Z"

        write_update_manifest(
            version="0.12.0",
            artifact=dmg,
            asset_name=dmg.name,
            output_path=manifest,
            commit=mac_commit,
            built_at=mac_built_at,
        )
        first = json.loads(manifest.read_text(encoding="utf-8"))
        self.assertEqual(first["version"], "0.12.0")
        self.assertEqual(first["commit"], mac_commit)
        self.assertEqual(first["built_at"], mac_built_at)
        self.assertEqual(first["assets"][dmg.name]["commit"], mac_commit)
        self.assertEqual(first["assets"][dmg.name]["built_at"], mac_built_at)

        write_update_manifest(
            version="v0.12.0",
            artifact=setup,
            asset_name=setup.name,
            output_path=manifest,
            commit=win_commit,
            built_at=win_built_at,
        )
        merged = json.loads(manifest.read_text(encoding="utf-8"))
        self.assertEqual(merged["version"], "0.12.0")
        self.assertEqual(merged["commit"], win_commit)
        self.assertEqual(merged["built_at"], win_built_at)
        self.assertEqual(merged["assets"][dmg.name]["commit"], mac_commit)
        self.assertEqual(merged["assets"][dmg.name]["built_at"], mac_built_at)
        self.assertEqual(merged["assets"][dmg.name]["size"], len(b"mac-binary"))
        self.assertEqual(merged["assets"][setup.name]["commit"], win_commit)
        self.assertEqual(merged["assets"][setup.name]["built_at"], win_built_at)
        self.assertEqual(merged["assets"][setup.name]["size"], len(b"win-binary"))

    def test_install_application_records_explicit_commit_asset_sha256_and_payload_build_info(self):
        dist_plain = self.root / "dist_plain"
        (dist_plain / "_internal" / "static").mkdir(parents=True)
        (dist_plain / "Astra.exe").write_text("exe-v1", encoding="utf-8")
        (dist_plain / ".env.example").write_text("ASTRA_PORT=8000\n", encoding="utf-8")
        (dist_plain / "_internal" / "static" / "app.js").write_text("v1", encoding="utf-8")
        zip_plain = create_payload_zip(dist_plain, self.root / "plain.zip")

        install_dir = self.root / "installed_astra"
        user_home = self.root / "user_home"
        explicit_commit = "a" * 40
        explicit_sha = "b" * 64

        meta1 = install_application(
            zip_plain,
            install_dir,
            version="0.12.0",
            commit=explicit_commit,
            asset_sha256=explicit_sha,
            create_desktop_shortcut=False,
            create_start_menu_shortcut=False,
            user_home=user_home,
            registry_subkey=None,
            stop_running=False,
            migrate_legacy=False,
        )
        self.assertEqual(meta1["commit"], explicit_commit)
        self.assertEqual(meta1["asset_sha256"], explicit_sha)
        disk_meta1 = json.loads((install_dir / META_FILE_NAME).read_text(encoding="utf-8"))
        self.assertEqual(disk_meta1["commit"], explicit_commit)
        self.assertEqual(disk_meta1["asset_sha256"], explicit_sha)

        # 写入用户数据以验证覆盖更新保留数据且自动读取载荷内 _internal/build_info.json
        (user_home / "config.json").write_text('{"workspace": "C:/Keep"}', encoding="utf-8")
        dist_with_info = self.root / "dist_with_info"
        (dist_with_info / "_internal" / "static").mkdir(parents=True)
        (dist_with_info / "Astra.exe").write_text("exe-v2", encoding="utf-8")
        (dist_with_info / ".env.example").write_text("ASTRA_PORT=8000\n", encoding="utf-8")
        (dist_with_info / "_internal" / "static" / "app.js").write_text("v2", encoding="utf-8")
        embedded_commit = "c" * 40
        (dist_with_info / "_internal" / "build_info.json").write_text(
            json.dumps(
                {
                    "version": "0.12.0",
                    "commit": embedded_commit,
                    "short_commit": embedded_commit[:7],
                    "dirty": False,
                    "built_at": "2026-12-23T03:00:00Z",
                }
            ),
            encoding="utf-8",
        )
        zip_with_info = create_payload_zip(dist_with_info, self.root / "with_info.zip")
        upgrade_sha = "d" * 64

        meta2 = install_application(
            zip_with_info,
            install_dir,
            version="0.12.0",
            asset_sha256=upgrade_sha,
            create_desktop_shortcut=False,
            create_start_menu_shortcut=False,
            user_home=user_home,
            registry_subkey=None,
            stop_running=False,
            migrate_legacy=False,
        )
        self.assertEqual(meta2["commit"], embedded_commit)
        self.assertEqual(meta2["asset_sha256"], upgrade_sha)
        disk_meta2 = json.loads((install_dir / META_FILE_NAME).read_text(encoding="utf-8"))
        self.assertEqual(disk_meta2["commit"], embedded_commit)
        self.assertEqual(disk_meta2["asset_sha256"], upgrade_sha)
        self.assertEqual((user_home / "config.json").read_text(encoding="utf-8"), '{"workspace": "C:/Keep"}')

        # 显式传入 commit 时优先级高于载荷内 build_info.json
        override_commit = "e" * 40
        meta3 = install_application(
            zip_with_info,
            install_dir,
            version="0.12.0",
            commit=override_commit,
            asset_sha256="f" * 64,
            create_desktop_shortcut=False,
            create_start_menu_shortcut=False,
            user_home=user_home,
            registry_subkey=None,
            stop_running=False,
            migrate_legacy=False,
        )
        self.assertEqual(meta3["commit"], override_commit)


if __name__ == "__main__":
    unittest.main()

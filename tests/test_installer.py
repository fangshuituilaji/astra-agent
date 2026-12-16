"""Windows 安装包载荷、安装、覆盖升级、数据保留与卸载测试。"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools import build_desktop
from tools.build_installer import PAYLOAD_ZIP, create_payload_zip
from tools.installer_app import (
    META_FILE_NAME,
    ensure_user_home_initialized,
    install_application,
    read_install_registry,
    run_install_gui,
    run_uninstall_gui,
    uninstall_application,
)


TEST_REG_SUBKEY = r"Software\MyAgentInstallerUnitTest"


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()

    def tearDown(self):
        # 确保测试注册表键被清理
        from tools.installer_app import delete_install_registry

        delete_install_registry(TEST_REG_SUBKEY)
        self._tmp.cleanup()

    def _make_fake_dist(self, version_marker: str) -> Path:
        dist_dir = self.root / f"dist_{version_marker}"
        (dist_dir / "_internal" / "static").mkdir(parents=True)
        (dist_dir / "MyAgent.exe").write_text(f"exe-{version_marker}", encoding="utf-8")
        (dist_dir / "_internal" / "static" / "app.js").write_text(
            f"console.log('{version_marker}');", encoding="utf-8"
        )
        (dist_dir / ".env").write_text("DEEPSEEK_API_KEY=real-secret-must-not-pack\n", encoding="utf-8")
        (dist_dir / ".env.example").write_text(
            "DEEPSEEK_API_KEY=sk-replace-me\nDEEPSEEK_MODEL=deepseek-flash\n",
            encoding="utf-8",
        )
        return dist_dir

    def test_payload_zip_excludes_real_env_secret(self):
        dist_dir = self._make_fake_dist("v1")
        zip_path = self.root / "payload.zip"
        create_payload_zip(dist_dir, zip_path)
        with zipfile.ZipFile(zip_path, "r") as archive:
            names = set(archive.namelist())
        self.assertIn("MyAgent.exe", names)
        self.assertIn(".env.example", names)
        self.assertIn("_internal/static/app.js", names)
        self.assertNotIn(".env", names)

    def test_install_upgrade_preserves_user_home_and_uninstall_cleans_up(self):
        dist_v1 = self._make_fake_dist("v1")
        zip_v1 = create_payload_zip(dist_v1, self.root / "payload_v1.zip")
        dist_v2 = self._make_fake_dist("v2")
        zip_v2 = create_payload_zip(dist_v2, self.root / "payload_v2.zip")

        install_dir = self.root / "installed_app"
        user_home = self.root / "user_dot_myagent"
        desktop_lnk = self.root / "desktop" / "MyAgent.lnk"
        start_menu = self.root / "start_menu" / "MyAgent"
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
        self.assertEqual((install_dir / "MyAgent.exe").read_text(encoding="utf-8"), "exe-v1")
        self.assertTrue((install_dir / "Uninstall.exe").is_file())
        self.assertTrue((install_dir / META_FILE_NAME).is_file())
        self.assertTrue(desktop_lnk.is_file())
        self.assertTrue((start_menu / "MyAgent.lnk").is_file())
        self.assertTrue((start_menu / "卸载 MyAgent.lnk").is_file())
        self.assertTrue((user_home / ".env").is_file())
        self.assertTrue((user_home / "sessions").is_dir())
        if os.name == "nt":
            reg = read_install_registry(TEST_REG_SUBKEY)
            assert reg is not None
            self.assertEqual(reg["DisplayVersion"], "0.2.0")
            self.assertEqual(reg["InstallLocation"], str(install_dir.resolve()))

        # 模拟用户在 ~/.myagent 下配置了真实密钥、工作目录和历史会话
        (user_home / ".env").write_text("DEEPSEEK_API_KEY=my-real-key\n", encoding="utf-8")
        (user_home / "config.json").write_text('{"workspace": "C:/Work"}', encoding="utf-8")
        saved_session = user_home / "sessions" / "sess00001111.json"
        saved_session.write_text('{"id": "sess00001111", "title": "保留我"}', encoding="utf-8")

        # 2. 覆盖更新至 v0.3.0：程序文件应更新，~/.myagent 数据必须 100% 完整保留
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
        self.assertEqual((install_dir / "MyAgent.exe").read_text(encoding="utf-8"), "exe-v2")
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
        # ~/.myagent 用户数据仍被保留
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


if __name__ == "__main__":
    unittest.main()

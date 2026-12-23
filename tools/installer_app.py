"""Astra Windows 图形化安装 / 更新 / 卸载向导（零外部依赖）。

支持：
- 双击运行进入原生 tkinter 图形安装向导，自动检测已有安装目录实现一键覆盖更新；
- 安装完成后在目标目录写入 Uninstall.exe，并注册 Windows 当前用户卸载入口（无需管理员权限）；
- 配置文件与历史会话统一存放在 %USERPROFILE%\\.astra，覆盖更新与默认卸载均完整保留用户数据；
- 命令行静默模式：
    Astra-Setup.exe --silent [--dir <路径>] [--no-shortcuts] [--no-launch]
    Uninstall.exe --silent [--dir <路径>] [--remove-data]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Callable

try:
    import winreg
except ImportError:  # pragma: no cover - 仅非 Windows 环境
    winreg = None  # type: ignore[assignment]


APP_NAME = "Astra"
LEGACY_APP_NAME = "MyAgent"
SUPPORTED_APP_NAMES = (APP_NAME, LEGACY_APP_NAME)
PUBLISHER = "Astra"
UNINSTALL_REG_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Astra"
LEGACY_UNINSTALL_REG_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\MyAgent"
PAYLOAD_ZIP_NAME = "Astra-payload.zip"
UNINSTALLER_EXE_NAME = "Uninstall.exe"
META_FILE_NAME = "install_meta.json"
OWNED_INSTALL_FILES = (
    f"{LEGACY_APP_NAME}.exe",
    f"{APP_NAME}.exe",
    UNINSTALLER_EXE_NAME,
    ".env.example",
    META_FILE_NAME,
)
OWNED_INSTALL_DIRS = ("_internal",)
OWNED_EXE_NAMES = tuple(f"{name}.exe" for name in SUPPORTED_APP_NAMES)
SHORTCUT_FILE_NAMES = tuple(
    shortcut_name
    for name in SUPPORTED_APP_NAMES
    for shortcut_name in (f"{name}.lnk", f"卸载 {name}.lnk")
)
LEGACY_USER_HOME_NAMES = (".astra", ".myagent")


def _load_app_version() -> str:
    try:
        from app import __version__  # noqa: PLC0415

        return str(__version__)
    except Exception:  # noqa: BLE001
        return "0.2.0"


APP_VERSION = _load_app_version()


def bundle_resource_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS).resolve()
    return Path(__file__).resolve().parents[1]


def default_payload_zip() -> Path:
    base = bundle_resource_dir()
    for candidate in (base / PAYLOAD_ZIP_NAME, base / "MyAgent-payload.zip"):
        if candidate.is_file():
            return candidate
    return base / "build" / "installer_payload" / PAYLOAD_ZIP_NAME


def default_icon_path() -> Path | None:
    base = bundle_resource_dir()
    for candidate in (base / "icon.ico", base / "assets" / "icon.ico"):
        if candidate.is_file():
            return candidate
    return None


def default_user_home() -> Path:
    override = os.environ.get("ASTRA_HOME", "").strip() or os.environ.get(
        "MYAGENT_HOME", ""
    ).strip()
    if override:
        return Path(override).expanduser().resolve()
    return (Path.home() / ".astra").resolve()


def default_install_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        return (Path(local_app_data) / "Programs" / APP_NAME).resolve()
    return (Path.home() / APP_NAME).resolve()


def desktop_shortcut_path() -> Path:
    return Path.home() / "Desktop" / f"{APP_NAME}.lnk"


def start_menu_dir() -> Path:
    appdata = os.environ.get("APPDATA", "").strip()
    if appdata:
        return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / APP_NAME
    return Path.home() / "Start Menu" / APP_NAME


def read_install_registry(subkey: str = UNINSTALL_REG_SUBKEY) -> dict[str, str] | None:
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey) as key:
            result: dict[str, str] = {}
            for name in (
                "InstallLocation",
                "DisplayName",
                "DisplayVersion",
                "DisplayIcon",
                "UninstallString",
            ):
                try:
                    value, _ = winreg.QueryValueEx(key, name)
                    if isinstance(value, str):
                        result[name] = value
                except OSError:
                    pass
            return result or None
    except OSError:
        return None


def write_install_registry(
    target_dir: Path,
    version: str,
    uninstaller_path: Path,
    subkey: str = UNINSTALL_REG_SUBKEY,
) -> None:
    if winreg is None:
        return
    exe_path = target_dir / f"{APP_NAME}.exe"
    estimated_kb = max(1, _directory_size_bytes(target_dir) // 1024)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, subkey) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, version)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, PUBLISHER)
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(target_dir))
        winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, str(exe_path))
        winreg.SetValueEx(
            key,
            "UninstallString",
            0,
            winreg.REG_SZ,
            f'"{uninstaller_path}" --uninstall --dir "{target_dir}"',
        )
        winreg.SetValueEx(
            key,
            "QuietUninstallString",
            0,
            winreg.REG_SZ,
            f'"{uninstaller_path}" --uninstall --silent --dir "{target_dir}"',
        )
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, estimated_kb)


def delete_install_registry(subkey: str = UNINSTALL_REG_SUBKEY) -> None:
    if winreg is None:
        return
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, subkey)
    except OSError:
        pass


def _directory_size_bytes(path: Path) -> int:
    total = 0
    if not path.is_dir():
        return 0
    for item in path.rglob("*"):
        if item.is_file():
            try:
                total += item.stat().st_size
            except OSError:
                pass
    return total


def _run_hidden(command: list[str], timeout: float = 15.0) -> subprocess.CompletedProcess[str]:
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=timeout,
        creationflags=creationflags,
    )


def stop_running_myagent() -> None:
    """尝试停止 Astra 与旧 MyAgent 进程，避免覆盖安装或卸载时文件被锁。"""
    if os.name != "nt":
        return
    try:
        for exe_name in OWNED_EXE_NAMES:
            _run_hidden(["taskkill", "/IM", exe_name, "/T"], timeout=5.0)
            time.sleep(0.2)
        for exe_name in OWNED_EXE_NAMES:
            _run_hidden(["taskkill", "/F", "/IM", exe_name, "/T"], timeout=5.0)
        time.sleep(0.3)
    except Exception:  # noqa: BLE001
        pass


def create_windows_shortcut(
    shortcut_path: Path,
    target_path: Path,
    *,
    arguments: str = "",
    working_dir: Path | None = None,
    icon_path: Path | None = None,
    description: str = "",
) -> Path:
    """使用 Windows 内置 WScript.Shell 创建 .lnk 快捷方式。"""
    shortcut_path.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        shortcut_path.write_text(str(target_path), encoding="utf-8")
        return shortcut_path

    def ps_quote(text: str) -> str:
        return "'" + text.replace("'", "''") + "'"

    lines = [
        "$sh = New-Object -ComObject WScript.Shell",
        f"$sc = $sh.CreateShortcut({ps_quote(str(shortcut_path))})",
        f"$sc.TargetPath = {ps_quote(str(target_path))}",
    ]
    if arguments:
        lines.append(f"$sc.Arguments = {ps_quote(arguments)}")
    if working_dir is not None:
        lines.append(f"$sc.WorkingDirectory = {ps_quote(str(working_dir))}")
    if icon_path is not None:
        lines.append(f"$sc.IconLocation = {ps_quote(str(icon_path))}")
    if description:
        lines.append(f"$sc.Description = {ps_quote(description)}")
    lines.append("$sc.Save()")

    proc = _run_hidden(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", "; ".join(lines)],
        timeout=15.0,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"创建快捷方式失败：{proc.stderr.strip() or proc.stdout.strip()}")
    return shortcut_path


def ensure_user_home_initialized(
    user_home: Path,
    env_example: Path | None = None,
    *,
    migrate_legacy: bool = True,
    legacy_dir: Path | None = None,
) -> Path:
    """初始化 ~/.astra 目录；绝不覆盖已存在的用户配置或会话文件。"""
    home = user_home.resolve()
    home.mkdir(parents=True, exist_ok=True)
    (home / "sessions").mkdir(parents=True, exist_ok=True)
    (home / "logs").mkdir(parents=True, exist_ok=True)

    if env_example and env_example.is_file():
        shutil.copy2(env_example, home / ".env.example")
        env_target = home / ".env"
        if not env_target.is_file():
            shutil.copy2(env_example, env_target)

    # 首次安装升级时，若旧版 %LOCALAPPDATA%\MyAgent\config.json 存在则平滑迁移。
    config_target = home / "config.json"
    if migrate_legacy and not config_target.is_file():
        if legacy_dir is None:
            local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
            legacy_dir = Path(local_app_data) / "MyAgent" if local_app_data else None
        legacy_config = legacy_dir / "config.json" if legacy_dir else None
        if legacy_config and legacy_config.is_file():
            try:
                shutil.copy2(legacy_config, config_target)
            except OSError:
                pass
    return home


def _safe_extract_zip(payload_zip: Path, destination: Path) -> None:
    """安全解压 ZIP，拒绝任何目录穿越条目。"""
    dest_root = destination.resolve()
    with zipfile.ZipFile(payload_zip, "r") as archive:
        for member in archive.infolist():
            member_path = (dest_root / member.filename).resolve()
            if member_path != dest_root and dest_root not in member_path.parents:
                raise ValueError(f"压缩包包含非法路径：{member.filename}")
        archive.extractall(dest_root)


def _resolved_path(path: Path) -> Path:
    return Path(path).expanduser().resolve()


def _reject_dangerous_directory(path: Path, *, label: str) -> None:
    home = _resolved_path(Path.home())
    if path == Path(path.anchor) or path == home:
        raise ValueError(f"拒绝操作危险目录（{label}）：{path}")


def _read_valid_install_meta(target_dir: Path) -> dict[str, Any]:
    meta_file = target_dir / META_FILE_NAME
    try:
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"未找到或无法读取有效的 Astra 安装元数据：{meta_file}") from exc
    if not isinstance(meta, dict) or meta.get("app") not in SUPPORTED_APP_NAMES:
        raise ValueError(f"目标目录不是有效的 Astra/MyAgent 安装：{target_dir}")
    install_dir = meta.get("install_dir")
    if not isinstance(install_dir, str) or not install_dir.strip():
        raise ValueError("Astra/MyAgent 安装元数据缺少有效安装目录")
    try:
        recorded_dir = _resolved_path(Path(install_dir))
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError("Astra/MyAgent 安装元数据中的安装目录无效") from exc
    if recorded_dir != target_dir:
        raise ValueError("Astra/MyAgent 安装元数据与目标目录不一致")
    if not any((target_dir / name).exists() for name in (*OWNED_EXE_NAMES, UNINSTALLER_EXE_NAME)):
        if not (target_dir / "_internal").is_dir():
            raise ValueError("目标目录缺少 Astra/MyAgent 程序文件")
    return meta


def _validate_uninstall_target(target_dir: Path) -> dict[str, Any]:
    _reject_dangerous_directory(target_dir, label="安装目录")
    return _read_valid_install_meta(target_dir)


def _validate_user_data_directory(user_home: Path, install_dir: Path) -> None:
    _reject_dangerous_directory(user_home, label="用户数据目录")
    if user_home.name.lower() not in LEGACY_USER_HOME_NAMES:
        raise ValueError(f"拒绝删除非 Astra/MyAgent 用户数据目录：{user_home}")
    if (
        user_home == install_dir
        or user_home in install_dir.parents
        or install_dir in user_home.parents
    ):
        raise ValueError("用户数据目录与安装目录不得相互包含")


def _validate_shortcut_locations(
    desktop_lnk: Path,
    menu_dir: Path,
    install_dir: Path,
) -> tuple[Path, Path]:
    desktop = _resolved_path(desktop_lnk)
    menu = _resolved_path(menu_dir)
    if desktop.name.lower() not in {f"{name}.lnk".lower() for name in SUPPORTED_APP_NAMES}:
        raise ValueError(f"拒绝删除非 Astra/MyAgent 桌面快捷方式：{desktop}")
    if menu.name.lower() not in {name.lower() for name in SUPPORTED_APP_NAMES}:
        raise ValueError(f"拒绝删除非 Astra/MyAgent 开始菜单目录：{menu}")
    if desktop == install_dir or install_dir in desktop.parents or desktop in install_dir.parents:
        raise ValueError("桌面快捷方式不得位于安装目录内")
    if menu == install_dir or install_dir in menu.parents or menu in install_dir.parents:
        raise ValueError("开始菜单目录不得位于安装目录内")
    return desktop, menu


def _remove_owned_path(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _remove_shortcuts(desktop_lnk: Path, menu_dir: Path) -> None:
    desktop_candidates = (desktop_lnk,) + tuple(
        desktop_lnk.with_name(f"{name}.lnk") for name in SUPPORTED_APP_NAMES
    )
    for shortcut in dict.fromkeys(desktop_candidates):
        if shortcut.is_file() or shortcut.is_symlink():
            shortcut.unlink()
    for name in SHORTCUT_FILE_NAMES:
        shortcut = menu_dir / name
        if shortcut.is_file() or shortcut.is_symlink():
            shortcut.unlink()
    if menu_dir.is_dir() and not any(menu_dir.iterdir()):
        menu_dir.rmdir()


def _validate_install_target(target_dir: Path) -> bool:
    _reject_dangerous_directory(target_dir, label="安装目录")
    if not target_dir.exists():
        return False
    if not target_dir.is_dir():
        raise ValueError(f"安装目标不是目录：{target_dir}")
    if not any(target_dir.iterdir()):
        return False
    meta = _read_valid_install_meta(target_dir)
    if meta.get("install_dir") != str(target_dir):
        raise ValueError("Astra/MyAgent 安装元数据与目标目录不一致")
    return True


def _read_extracted_build_commit(target_dir: Path) -> str:
    build_info_path = target_dir / "_internal" / "build_info.json"
    try:
        payload = json.loads(build_info_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if not isinstance(payload, dict):
        return ""
    return str(payload.get("commit") or "").strip()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def install_application(
    payload_zip: Path,
    target_dir: Path,
    *,
    version: str = APP_VERSION,
    commit: str | None = None,
    asset_sha256: str | None = None,
    create_desktop_shortcut: bool = True,
    create_start_menu_shortcut: bool = True,
    user_home: Path | None = None,
    registry_subkey: str | None = UNINSTALL_REG_SUBKEY,
    legacy_registry_subkey: str | None = LEGACY_UNINSTALL_REG_SUBKEY,
    desktop_lnk: Path | None = None,
    start_menu_folder: Path | None = None,
    installer_exe: Path | None = None,
    stop_running: bool = True,
    migrate_legacy: bool = True,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[str, Any]:
    """执行安装或覆盖更新，返回安装摘要。"""
    if not payload_zip.is_file():
        raise FileNotFoundError(f"未找到安装包载荷：{payload_zip}")

    def report(percent: int, message: str) -> None:
        if progress_cb is not None:
            progress_cb(percent, message)

    resolved_target = target_dir.expanduser().resolve()
    resolved_home = (user_home or default_user_home()).expanduser().resolve()
    if (
        resolved_home == resolved_target
        or resolved_home in resolved_target.parents
        or resolved_target in resolved_home.parents
    ):
        raise ValueError("安装目录与用户数据目录不得相互包含")
    is_recognized_upgrade = _validate_install_target(resolved_target)
    shortcut_desktop = desktop_lnk or desktop_shortcut_path()
    shortcut_menu = start_menu_folder or start_menu_dir()
    if create_desktop_shortcut or create_start_menu_shortcut:
        _validate_shortcut_locations(
            shortcut_desktop,
            shortcut_menu,
            resolved_target,
        )

    if stop_running:
        report(10, "正在检查运行中的 Astra/MyAgent 进程…")
        stop_running_myagent()

    report(25, "正在准备安装目录…")
    resolved_target.mkdir(parents=True, exist_ok=True)
    if is_recognized_upgrade:
        for name in OWNED_INSTALL_FILES:
            _remove_owned_path(resolved_target / name)
        for name in OWNED_INSTALL_DIRS:
            _remove_owned_path(resolved_target / name)

    report(50, "正在解压程序文件…")
    _safe_extract_zip(payload_zip, resolved_target)

    exe_path = resolved_target / f"{APP_NAME}.exe"
    if not exe_path.is_file():
        raise RuntimeError(f"解压完成后未找到 {exe_path}")

    report(70, "正在写入卸载程序…")
    uninstaller_path = resolved_target / UNINSTALLER_EXE_NAME
    source_installer = installer_exe
    if source_installer is None and getattr(sys, "frozen", False):
        source_installer = Path(sys.executable).resolve()
    if (
        source_installer is not None
        and source_installer.is_file()
        and source_installer.resolve() != uninstaller_path.resolve()
    ):
        shutil.copy2(source_installer, uninstaller_path)
    elif not uninstaller_path.exists():
        # 源码单测环境：写入占位说明或空卸载器路径引用
        uninstaller_path = exe_path

    report(80, f"正在初始化用户目录 {resolved_home}（保留已有配置与会话）…")
    env_example = resolved_target / ".env.example"
    ensure_user_home_initialized(
        resolved_home,
        env_example=env_example if env_example.is_file() else None,
        migrate_legacy=migrate_legacy,
    )

    shortcuts: list[str] = []
    report(90, "正在创建快捷方式与卸载注册信息…")
    if create_desktop_shortcut:
        lnk = desktop_lnk or desktop_shortcut_path()
        create_windows_shortcut(
            lnk,
            exe_path,
            working_dir=resolved_target,
            icon_path=exe_path,
            description="Astra 本地个人 Agent 工作台",
        )
        shortcuts.append(str(lnk))

    if create_start_menu_shortcut:
        menu_dir = start_menu_folder or start_menu_dir()
        app_lnk = create_windows_shortcut(
            menu_dir / f"{APP_NAME}.lnk",
            exe_path,
            working_dir=resolved_target,
            icon_path=exe_path,
            description="Astra 本地个人 Agent 工作台",
        )
        shortcuts.append(str(app_lnk))
        if uninstaller_path.is_file() and uninstaller_path != exe_path:
            uninst_lnk = create_windows_shortcut(
                menu_dir / f"卸载 {APP_NAME}.lnk",
                uninstaller_path,
                arguments=f'--uninstall --dir "{resolved_target}"',
                working_dir=resolved_target,
                icon_path=exe_path,
                description="卸载 Astra",
            )
            shortcuts.append(str(uninst_lnk))

    if registry_subkey:
        write_install_registry(
            resolved_target,
            version=version,
            uninstaller_path=uninstaller_path,
            subkey=registry_subkey,
        )
    if legacy_registry_subkey and legacy_registry_subkey != registry_subkey:
        delete_install_registry(legacy_registry_subkey)

    resolved_commit = str(commit or "").strip() or _read_extracted_build_commit(resolved_target)
    resolved_asset_sha256 = str(asset_sha256 or "").strip().lower()
    if (
        not resolved_asset_sha256
        and getattr(sys, "frozen", False)
        and source_installer is not None
        and source_installer.is_file()
    ):
        try:
            resolved_asset_sha256 = _sha256_file(source_installer)
        except OSError:
            resolved_asset_sha256 = ""

    meta: dict[str, Any] = {
        "app": APP_NAME,
        "version": version,
        "install_dir": str(resolved_target),
        "user_home": str(resolved_home),
        "shortcuts": shortcuts,
        "installed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    if resolved_commit:
        meta["commit"] = resolved_commit
    if resolved_asset_sha256:
        meta["asset_sha256"] = resolved_asset_sha256
    (resolved_target / META_FILE_NAME).write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    report(100, "安装完成！")
    return meta


def uninstall_application(
    target_dir: Path,
    *,
    remove_user_data: bool = False,
    user_home: Path | None = None,
    registry_subkey: str | None = UNINSTALL_REG_SUBKEY,
    legacy_registry_subkey: str | None = LEGACY_UNINSTALL_REG_SUBKEY,
    desktop_lnk: Path | None = None,
    start_menu_folder: Path | None = None,
    stop_running: bool = True,
    defer_self_delete: bool = False,
    progress_cb: Callable[[int, str], None] | None = None,
) -> None:
    """卸载已安装的程序、快捷方式和卸载注册表项；默认保留 ~/.astra 用户数据。"""
    def report(percent: int, message: str) -> None:
        if progress_cb is not None:
            progress_cb(percent, message)

    resolved_target = target_dir.expanduser().resolve()
    resolved_home = (user_home or default_user_home()).expanduser().resolve()
    meta = _validate_uninstall_target(resolved_target)
    if remove_user_data:
        _validate_user_data_directory(resolved_home, resolved_target)
    desktop_lnk = desktop_lnk or desktop_shortcut_path()
    start_menu_folder = start_menu_folder or start_menu_dir()
    desktop_lnk, start_menu_folder = _validate_shortcut_locations(
        desktop_lnk,
        start_menu_folder,
        resolved_target,
    )

    if stop_running:
        report(15, "正在关闭运行中的 Astra/MyAgent…")
        stop_running_myagent()

    report(40, "正在移除快捷方式…")
    _remove_shortcuts(desktop_lnk, start_menu_folder)

    report(65, "正在移除注册表卸载信息…")
    if registry_subkey:
        delete_install_registry(registry_subkey)
    if legacy_registry_subkey and legacy_registry_subkey != registry_subkey:
        delete_install_registry(legacy_registry_subkey)

    if remove_user_data and resolved_home.is_dir():
        report(80, "正在清理用户数据目录…")
        shutil.rmtree(resolved_home)

    report(90, "正在删除程序文件…")
    if resolved_target.is_dir():
        self_exe = Path(sys.executable).resolve() if getattr(sys, "frozen", False) else None
        for name in OWNED_INSTALL_FILES:
            owned_file = resolved_target / name
            if self_exe is not None and owned_file.resolve() == self_exe:
                continue
            _remove_owned_path(owned_file)
        for name in OWNED_INSTALL_DIRS:
            _remove_owned_path(resolved_target / name)
        if defer_self_delete and os.name == "nt":
            # 延迟命令仅尝试移除空目录，任何无关文件都会使其失败。
            self_delete = (
                f'del /f /q "{self_exe}" & '
                if self_exe is not None
                and self_exe.parent == resolved_target
                and self_exe.name.lower() == UNINSTALLER_EXE_NAME.lower()
                else ""
            )
            cmd = f'timeout /t 2 /nobreak >nul & {self_delete}rmdir "{resolved_target}"'
            subprocess.Popen(
                ["cmd.exe", "/c", cmd],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                close_fds=True,
            )
        elif not any(resolved_target.iterdir()):
            resolved_target.rmdir()

    report(100, "卸载完成！")


def launch_installed_app(target_dir: Path) -> None:
    exe = target_dir / f"{APP_NAME}.exe"
    if not exe.is_file():
        return
    subprocess.Popen([str(exe)], cwd=str(target_dir), close_fds=True)


def run_install_gui(
    initial_dir: Path | None = None,
    *,
    auto_close_ms: int | None = None,
) -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    existing = read_install_registry()
    is_upgrade = existing is not None
    if existing is None:
        existing = read_install_registry(LEGACY_UNINSTALL_REG_SUBKEY)
        is_upgrade = existing is not None
    existing_version = (existing or {}).get("DisplayVersion", "")
    existing_dir_str = (existing or {}).get("InstallLocation", "")
    chosen_default = (
        initial_dir
        or (Path(existing_dir_str) if existing_dir_str else default_install_dir())
    )
    user_home = default_user_home()

    root = tk.Tk()
    root.title(f"{APP_NAME} v{APP_VERSION} {'更新安装程序' if is_upgrade else '安装程序'}")
    root.resizable(False, False)
    root.configure(bg="#f5f6f8")
    icon_file = default_icon_path()
    if icon_file and os.name == "nt":
        try:
            root.iconbitmap(str(icon_file))
        except Exception:  # noqa: BLE001
            pass

    header = tk.Frame(root, bg="#ffffff", padx=24, pady=18)
    header.pack(fill="x")
    title_text = (
        f"更新 {APP_NAME} 至 v{APP_VERSION}"
        if is_upgrade
        else f"安装 {APP_NAME} v{APP_VERSION}"
    )
    tk.Label(
        header,
        text=title_text,
        bg="#ffffff",
        fg="#20242c",
        font=("Microsoft YaHei UI", 14, "bold"),
        anchor="w",
    ).pack(fill="x")
    subtitle_text = (
        f"检测到已安装版本 v{existing_version or '旧版'}，将覆盖更新程序并完整保留用户配置与会话。"
        if is_upgrade
        else "本地运行的个人 Agent 工作台，配置与历史会话统一保存在用户目录 .astra 中。"
    )
    tk.Label(
        header,
        text=subtitle_text,
        bg="#ffffff",
        fg="#667085",
        font=("Microsoft YaHei UI", 9),
        anchor="w",
        wraplength=500,
        justify="left",
    ).pack(fill="x", pady=(4, 0))

    tk.Frame(root, height=1, bg="#e7e9ee").pack(fill="x")

    body = tk.Frame(root, bg="#f5f6f8", padx=24, pady=18)
    body.pack(fill="both", expand=True)

    tk.Label(
        body,
        text="安装目录：",
        bg="#f5f6f8",
        fg="#344054",
        font=("Microsoft YaHei UI", 9, "bold"),
        anchor="w",
    ).pack(fill="x")

    dir_row = tk.Frame(body, bg="#f5f6f8")
    dir_row.pack(fill="x", pady=(6, 12))
    dir_var = tk.StringVar(value=str(chosen_default))
    dir_entry = ttk.Entry(dir_row, textvariable=dir_var)
    dir_entry.pack(side="left", fill="x", expand=True, ipady=3)

    def browse_dir() -> None:
        selected = filedialog.askdirectory(initialdir=dir_var.get() or str(default_install_dir()))
        if selected:
            dir_var.set(str(Path(selected)))

    browse_btn = ttk.Button(dir_row, text="浏览…", command=browse_dir)
    browse_btn.pack(side="left", padx=(8, 0))

    desktop_var = tk.BooleanVar(value=True)
    start_menu_var = tk.BooleanVar(value=True)
    launch_var = tk.BooleanVar(value=True)

    ttk.Checkbutton(body, text="创建桌面快捷方式", variable=desktop_var).pack(anchor="w", pady=2)
    ttk.Checkbutton(body, text="创建开始菜单快捷方式", variable=start_menu_var).pack(anchor="w", pady=2)
    ttk.Checkbutton(body, text="安装完成后立即启动 Astra", variable=launch_var).pack(anchor="w", pady=2)

    tk.Label(
        body,
        text=f"配置与会话保存路径：{user_home}",
        bg="#f5f6f8",
        fg="#6b7280",
        font=("Microsoft YaHei UI", 9),
        anchor="w",
    ).pack(fill="x", pady=(10, 8))

    progress = ttk.Progressbar(body, mode="determinate", maximum=100)
    progress.pack(fill="x", pady=(2, 4))
    status_var = tk.StringVar(value="准备就绪。")
    tk.Label(
        body,
        textvariable=status_var,
        bg="#f5f6f8",
        fg="#4b5563",
        font=("Microsoft YaHei UI", 9),
        anchor="w",
    ).pack(fill="x")

    footer = tk.Frame(root, bg="#ffffff", padx=24, pady=12)
    footer.pack(fill="x", side="bottom")
    tk.Frame(root, height=1, bg="#e7e9ee").pack(fill="x", side="bottom")

    state = {"busy": False, "done": False, "target": chosen_default}

    cancel_btn = ttk.Button(footer, text="取消", command=root.destroy)
    cancel_btn.pack(side="right")

    action_label = "立即更新" if is_upgrade else "开始安装"
    install_btn = ttk.Button(footer, text=action_label)
    install_btn.pack(side="right", padx=(0, 8))

    def set_progress(percent: int, msg: str) -> None:
        root.after(0, lambda: (progress.configure(value=percent), status_var.set(msg)))

    def on_install() -> None:
        if state["done"]:
            if launch_var.get():
                launch_installed_app(state["target"])
            root.destroy()
            return
        if state["busy"]:
            return
        raw_dir = dir_var.get().strip()
        if not raw_dir:
            messagebox.showwarning(APP_NAME, "请先选择有效的安装目录。")
            return
        target = Path(raw_dir).expanduser().resolve()
        state["busy"] = True
        state["target"] = target
        install_btn.configure(state="disabled")
        browse_btn.configure(state="disabled")
        dir_entry.configure(state="disabled")
        cancel_btn.configure(state="disabled")

        def worker() -> None:
            try:
                install_application(
                    default_payload_zip(),
                    target,
                    version=APP_VERSION,
                    create_desktop_shortcut=desktop_var.get(),
                    create_start_menu_shortcut=start_menu_var.get(),
                    user_home=user_home,
                    progress_cb=set_progress,
                )
            except Exception as exc:  # noqa: BLE001
                err_msg = str(exc)

                def on_fail() -> None:
                    state["busy"] = False
                    install_btn.configure(state="normal")
                    browse_btn.configure(state="normal")
                    dir_entry.configure(state="normal")
                    cancel_btn.configure(state="normal")
                    status_var.set(f"安装失败：{err_msg}")
                    messagebox.showerror(f"{APP_NAME} 安装失败", err_msg)

                root.after(0, on_fail)
                return

            def on_done() -> None:
                state["busy"] = False
                state["done"] = True
                install_btn.configure(text="完成", state="normal")
                cancel_btn.configure(text="关闭", state="normal")
                status_var.set("安装完成！点击“完成”退出安装程序。")

            root.after(0, on_done)

        threading.Thread(target=worker, daemon=True).start()

    install_btn.configure(command=on_install)

    # 根据所有控件在高 DPI 下实际所需高度自适应尺寸并居中，防止底部按钮被裁切。
    root.update_idletasks()
    win_w = max(560, root.winfo_reqwidth() + 16)
    win_h = max(430, root.winfo_reqheight() + 16)
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry(f"{win_w}x{win_h}+{max(0, (sw - win_w) // 2)}+{max(0, (sh - win_h) // 2)}")
    if auto_close_ms is not None:
        root.after(auto_close_ms, root.destroy)
    root.mainloop()
    return 0


def run_uninstall_gui(
    target_dir: Path,
    *,
    auto_close_ms: int | None = None,
) -> int:
    import tkinter as tk
    from tkinter import messagebox, ttk

    user_home = default_user_home()
    root = tk.Tk()
    root.title(f"卸载 {APP_NAME}")
    root.resizable(False, False)
    root.configure(bg="#f5f6f8")
    icon_file = default_icon_path()
    if icon_file and os.name == "nt":
        try:
            root.iconbitmap(str(icon_file))
        except Exception:  # noqa: BLE001
            pass

    body = tk.Frame(root, bg="#f5f6f8", padx=24, pady=20)
    body.pack(fill="both", expand=True)

    tk.Label(
        body,
        text=f"确定要卸载 {APP_NAME} 吗？",
        bg="#f5f6f8",
        fg="#20242c",
        font=("Microsoft YaHei UI", 12, "bold"),
        anchor="w",
    ).pack(fill="x")
    tk.Label(
        body,
        text=f"安装目录：{target_dir}",
        bg="#f5f6f8",
        fg="#667085",
        font=("Microsoft YaHei UI", 9),
        anchor="w",
    ).pack(fill="x", pady=(6, 12))

    remove_data_var = tk.BooleanVar(value=False)
    ttk.Checkbutton(
        body,
        text=f"同时删除用户数据（{user_home} 中的配置与历史会话）",
        variable=remove_data_var,
    ).pack(anchor="w", pady=(0, 12))

    progress = ttk.Progressbar(body, mode="determinate", maximum=100)
    progress.pack(fill="x", pady=(0, 4))
    status_var = tk.StringVar(value="默认保留 ~/.astra 中的配置与历史会话。")
    tk.Label(
        body,
        textvariable=status_var,
        bg="#f5f6f8",
        fg="#4b5563",
        font=("Microsoft YaHei UI", 9),
        anchor="w",
    ).pack(fill="x")

    footer = tk.Frame(root, bg="#ffffff", padx=24, pady=12)
    footer.pack(fill="x", side="bottom")
    tk.Frame(root, height=1, bg="#e7e9ee").pack(fill="x", side="bottom")
    cancel_btn = ttk.Button(footer, text="取消", command=root.destroy)
    cancel_btn.pack(side="right")
    action_btn = ttk.Button(footer, text="开始卸载")
    action_btn.pack(side="right", padx=(0, 8))

    def set_progress(percent: int, msg: str) -> None:
        root.after(0, lambda: (progress.configure(value=percent), status_var.set(msg)))

    def on_uninstall() -> None:
        action_btn.configure(state="disabled")
        cancel_btn.configure(state="disabled")

        def worker() -> None:
            try:
                uninstall_application(
                    target_dir,
                    remove_user_data=remove_data_var.get(),
                    user_home=user_home,
                    defer_self_delete=getattr(sys, "frozen", False),
                    progress_cb=set_progress,
                )
            except Exception as exc:  # noqa: BLE001
                err_msg = str(exc)
                root.after(
                    0,
                    lambda: (
                        messagebox.showerror("卸载失败", err_msg),
                        action_btn.configure(state="normal"),
                        cancel_btn.configure(state="normal"),
                    ),
                )
                return
            root.after(
                0,
                lambda: (
                    messagebox.showinfo(APP_NAME, f"{APP_NAME} 已卸载完成。"),
                    root.destroy(),
                ),
            )

        threading.Thread(target=worker, daemon=True).start()

    action_btn.configure(command=on_uninstall)

    root.update_idletasks()
    win_w = max(500, root.winfo_reqwidth() + 16)
    win_h = max(290, root.winfo_reqheight() + 16)
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry(f"{win_w}x{win_h}+{max(0, (sw - win_w) // 2)}+{max(0, (sh - win_h) // 2)}")
    if auto_close_ms is not None:
        root.after(auto_close_ms, root.destroy)
    root.mainloop()
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Astra Windows 安装/卸载程序")
    parser.add_argument("--uninstall", action="store_true", help="运行卸载模式")
    parser.add_argument("--silent", action="store_true", help="静默执行，不弹出图形界面")
    parser.add_argument("--dir", dest="install_dir", default="", help="目标安装目录")
    parser.add_argument("--no-shortcuts", action="store_true", help="不创建桌面和开始菜单快捷方式")
    parser.add_argument("--no-launch", action="store_true", help="安装完成后不自动启动程序")
    parser.add_argument("--remove-data", action="store_true", help="卸载时同时删除 ~/.astra 数据")
    parser.add_argument("--user-home", default="", help="自定义用户数据目录（主要用于测试）")
    parser.add_argument("--reg-key", default=UNINSTALL_REG_SUBKEY, help="卸载注册表子键（主要用于测试）")
    parser.add_argument("--no-registry", action="store_true", help="不写入卸载注册表（主要用于测试）")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    exe_name = Path(sys.executable).name.lower() if getattr(sys, "frozen", False) else ""
    uninstall_mode = args.uninstall or exe_name.startswith("uninstall")
    user_home = Path(args.user_home).expanduser().resolve() if args.user_home else default_user_home()
    reg_key = None if args.no_registry else args.reg_key

    if uninstall_mode:
        existing = None
        registry_candidates = dict.fromkeys(
            filter(None, (reg_key, LEGACY_UNINSTALL_REG_SUBKEY if reg_key == UNINSTALL_REG_SUBKEY else None))
        )
        for candidate in registry_candidates:
            existing = read_install_registry(candidate)
            if existing is not None:
                reg_key = candidate
                break
        if args.install_dir:
            target = Path(args.install_dir).expanduser().resolve()
        elif existing and existing.get("InstallLocation"):
            target = Path(existing["InstallLocation"]).resolve()
        elif getattr(sys, "frozen", False):
            target = Path(sys.executable).resolve().parent
        else:
            target = default_install_dir()

        if args.silent:
            uninstall_application(
                target,
                remove_user_data=args.remove_data,
                user_home=user_home,
                registry_subkey=reg_key,
                legacy_registry_subkey=(
                    LEGACY_UNINSTALL_REG_SUBKEY
                    if reg_key != LEGACY_UNINSTALL_REG_SUBKEY
                    else None
                ),
                defer_self_delete=getattr(sys, "frozen", False)
                and Path(sys.executable).resolve().parent == target,
            )
            return 0
        return run_uninstall_gui(target)

    if args.silent:
        existing = None
        registry_candidates = dict.fromkeys(
            filter(None, (reg_key, LEGACY_UNINSTALL_REG_SUBKEY if reg_key == UNINSTALL_REG_SUBKEY else None))
        )
        for candidate in registry_candidates:
            existing = read_install_registry(candidate)
            if existing is not None:
                reg_key = candidate
                break
        if args.install_dir:
            target = Path(args.install_dir).expanduser().resolve()
        elif existing and existing.get("InstallLocation"):
            target = Path(existing["InstallLocation"]).resolve()
        else:
            target = default_install_dir()
        install_application(
            default_payload_zip(),
            target,
            version=APP_VERSION,
            create_desktop_shortcut=not args.no_shortcuts,
            create_start_menu_shortcut=not args.no_shortcuts,
            user_home=user_home,
            registry_subkey=reg_key,
            legacy_registry_subkey=(
                LEGACY_UNINSTALL_REG_SUBKEY
                if reg_key != LEGACY_UNINSTALL_REG_SUBKEY
                else None
            ),
            migrate_legacy=not bool(args.user_home),
        )
        if not args.no_launch:
            launch_installed_app(target)
        return 0

    initial = Path(args.install_dir).expanduser().resolve() if args.install_dir else None
    return run_install_gui(initial)


if __name__ == "__main__":
    raise SystemExit(main())

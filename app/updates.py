"""官方 GitHub 稳定版检查、校验下载与桌面安装回退。"""

from __future__ import annotations

import hashlib
import json
import os
import platform as runtime_platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from app.config import data_root, user_home_dir
from app.sessions import atomic_write_text


OFFICIAL_REPOSITORY = "fangshuituilaji/astra-agent"
RELEASES_URL = f"https://api.github.com/repos/{OFFICIAL_REPOSITORY}/releases?per_page=100"
MANIFEST_NAME = "Astra-update.json"
MAC_ASSET_NAME = "Astra-macOS-arm64.dmg"
WINDOWS_ASSET_NAME = "Astra-Setup.exe"
_VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-+].*)?$")


class UpdateError(RuntimeError):
    def __init__(self, message: str, *, code: str = "update_failed") -> None:
        super().__init__(message)
        self.code = code


def parse_version(value: str) -> tuple[int, int, int]:
    match = _VERSION_RE.fullmatch(str(value or "").strip())
    if not match:
        raise ValueError(f"无效版本号：{value}")
    return tuple(int(part) for part in match.groups())


def compare_versions(left: str, right: str) -> int:
    left_tuple, right_tuple = parse_version(left), parse_version(right)
    return (left_tuple > right_tuple) - (left_tuple < right_tuple)


def _validate_official_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port not in (None, 443):
        raise UpdateError("更新地址必须使用官方 HTTPS 地址", code="unsafe_url")
    release_prefix = f"/{OFFICIAL_REPOSITORY}/releases/download/"
    if parsed.hostname == "api.github.com":
        if parsed.path != f"/repos/{OFFICIAL_REPOSITORY}/releases":
            raise UpdateError("拒绝非官方更新接口", code="unsafe_url")
    elif parsed.hostname == "github.com":
        if not parsed.path.startswith(release_prefix):
            raise UpdateError("拒绝非官方更新文件", code="unsafe_url")
    else:
        raise UpdateError("拒绝非官方更新来源", code="unsafe_url")


def _validate_official_asset_url(asset: UpdateAsset, release_tag: str, asset_name: str) -> None:
    _validate_official_url(asset.browser_download_url)
    if not release_tag:
        return
    expected = f"/{OFFICIAL_REPOSITORY}/releases/download/{release_tag}/{asset_name}"
    if urlparse(asset.browser_download_url).path != expected:
        raise UpdateError("更新文件与目标版本不匹配", code="unsafe_url")


def asset_release_url(asset: UpdateAsset, release_tag: str) -> str:
    _validate_official_asset_url(asset, release_tag, asset.name)
    return asset.browser_download_url


def urlopen_bytes(url: str, timeout: float = 30.0) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "Astra-Desktop-Updater"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except (OSError, ValueError) as exc:
        raise UpdateError(f"无法读取更新信息：{exc}", code="network_error") from exc


@dataclass
class UpdateAsset:
    name: str
    browser_download_url: str
    size: int = 0

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "UpdateAsset":
        name = str(payload.get("name") or "")
        url = str(payload.get("browser_download_url") or "")
        size = payload.get("size", 0)
        return cls(name=name, browser_download_url=url, size=max(0, int(size or 0)))


@dataclass
class ReleaseInfo:
    tag_name: str
    draft: bool = False
    prerelease: bool = False
    published_at: str = ""
    html_url: str = ""
    body: str = ""
    assets: list[UpdateAsset] = field(default_factory=list)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "ReleaseInfo":
        raw_assets = payload.get("assets")
        assets = [UpdateAsset.from_dict(item) for item in raw_assets if isinstance(item, dict)] if isinstance(raw_assets, list) else []
        return cls(
            tag_name=str(payload.get("tag_name") or ""),
            draft=bool(payload.get("draft")),
            prerelease=bool(payload.get("prerelease")),
            published_at=str(payload.get("published_at") or ""),
            html_url=str(payload.get("html_url") or ""),
            body=str(payload.get("body") or ""),
            assets=assets,
        )


def select_latest_stable_release(releases: list[dict[str, Any]]) -> ReleaseInfo:
    candidates: list[tuple[tuple[int, int, int], ReleaseInfo]] = []
    for payload in releases:
        if not isinstance(payload, dict) or payload.get("draft") or payload.get("prerelease"):
            continue
        release = ReleaseInfo.from_dict(payload)
        try:
            candidates.append((parse_version(release.tag_name), release))
        except ValueError:
            continue
    if not candidates:
        raise UpdateError("未找到稳定正式版本", code="release_missing")
    return max(candidates, key=lambda item: item[0])[1]


def fetch_latest_release(
    transport: Callable[..., bytes] | None = None,
    timeout: float = 10.0,
) -> ReleaseInfo:
    fetch = transport or urlopen_bytes
    if transport is None:
        _validate_official_url(RELEASES_URL)
    try:
        raw = fetch(RELEASES_URL, timeout=timeout)
    except TypeError:
        raw = fetch(RELEASES_URL)
    try:
        payload = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise UpdateError("更新信息格式无效", code="invalid_release") from exc
    if not isinstance(payload, list):
        raise UpdateError("更新信息格式无效", code="invalid_release")
    return select_latest_stable_release(payload)


def select_asset(release: ReleaseInfo, platform: str, arch: str = "arm64") -> UpdateAsset | None:
    expected = ""
    if platform == "darwin" and str(arch).lower() in ("arm64", "aarch64"):
        expected = MAC_ASSET_NAME
    elif platform == "win32":
        expected = WINDOWS_ASSET_NAME
    if not expected:
        return None
    return next((asset for asset in release.assets if asset.name == expected), None)


def checksum_manifest(payload: dict[str, Any] | bytes | str) -> dict[str, dict[str, Any]]:
    if isinstance(payload, bytes):
        payload = payload.decode("utf-8")
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError as exc:
            raise UpdateError("更新校验清单格式无效", code="invalid_manifest") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("assets"), dict):
        raise UpdateError("更新校验清单格式无效", code="invalid_manifest")
    result: dict[str, dict[str, Any]] = {}
    for name, raw in payload["assets"].items():
        if not isinstance(raw, dict):
            continue
        try:
            size = max(0, int(raw.get("size", 0)))
        except (TypeError, ValueError) as exc:
            raise UpdateError("更新校验清单大小无效", code="invalid_manifest") from exc
        digest = str(raw.get("sha256") or "").lower()
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise UpdateError("更新校验清单哈希无效", code="invalid_manifest")
        result[str(name)] = {"size": size, "sha256": digest}
    return result


def asset_checksum(manifest_asset: UpdateAsset, asset_name: str) -> dict[str, Any]:
    digest = getattr(manifest_asset, "sha256", "")
    if not digest:
        raise UpdateError("更新清单缺少本平台文件校验信息", code="manifest_missing")
    manifest = checksum_manifest({"assets": {asset_name: {
        "size": manifest_asset.size,
        "sha256": digest,
    }}})
    entry = manifest.get(asset_name)
    if not entry:
        raise UpdateError("更新清单缺少本平台文件校验信息", code="manifest_missing")
    return entry


def download_asset(
    asset: UpdateAsset,
    destination: Path,
    transport: Callable[..., bytes] | None = None,
    progress_cb: Callable[[int], None] | None = None,
    timeout: float = 30.0,
    expected_size: int | None = None,
    expected_sha256: str | None = None,
    stream: bool = False,
) -> Path:
    _validate_official_url(asset.browser_download_url)
    fetch = transport or urlopen_bytes
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    try:
        if stream and transport is None:
            _validate_official_url(asset.browser_download_url)
            request = urllib.request.Request(asset.browser_download_url, headers={"User-Agent": "Astra-Desktop-Updater"})
            chunks = []
            total = expected_size if expected_size is not None else asset.size
            received = 0
            with urllib.request.urlopen(request, timeout=timeout) as response:
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    chunks.append(chunk)
                    received += len(chunk)
                    if progress_cb:
                        progress_cb(min(99, int(received * 100 / total)) if total else 0)
            payload = b"".join(chunks)
        elif stream and transport is not None:
            payload = b"".join(fetch(asset.browser_download_url, timeout=timeout))
        else:
            payload = fetch(asset.browser_download_url, timeout=timeout)
        size = expected_size if expected_size is not None else asset.size
        if size and len(payload) != size:
            raise UpdateError("更新文件不完整，已取消安装", code="size_mismatch")
        digest = hashlib.sha256(payload).hexdigest()
        if expected_sha256 and digest != expected_sha256.lower():
            raise UpdateError("更新文件校验失败，已取消安装", code="checksum_mismatch")
        partial.write_bytes(payload)
        os.replace(partial, target)
        if progress_cb:
            progress_cb(100)
        return target
    except UpdateError:
        raise
    except (OSError, ValueError) as exc:
        raise UpdateError(f"更新下载失败：{exc}", code="download_failed") from exc
    finally:
        if partial.exists():
            partial.unlink()


def resolve_desktop_root(executable: Path, platform: str, frozen: bool) -> Path | None:
    if not frozen:
        return None
    executable = Path(executable).resolve()
    if platform == "darwin":
        for parent in executable.parents:
            if parent.name == "Astra.app":
                return parent
        return None
    if platform == "win32":
        return executable.parent
    return None


def wait_for_process_exit(pid: int, timeout: float = 60.0) -> None:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.OpenProcess(0x00100000, False, pid)
        if handle:
            try:
                result = kernel32.WaitForSingleObject(handle, int(timeout * 1000))
                if result != 0:
                    raise UpdateError("等待 Astra 退出超时", code="wait_timeout")
            finally:
                kernel32.CloseHandle(handle)
        return
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        except PermissionError:
            return
        time.sleep(0.2)
    raise UpdateError("等待 Astra 退出超时", code="wait_timeout")


def is_process_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            exit_code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == 259
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _worker_state_path(state_file: Path) -> Path:
    return Path(state_file).with_name(state_file.name + ".worker.json")


def stage_update_worker(
    destination: Path,
    state_file: Path,
    install_dir: Path,
    user_home: Path,
    *,
    wait_for_pid: int,
    expected_version: str,
    spawner: Callable[[list[str]], Any] | None = None,
) -> Path:
    if not getattr(sys, "frozen", False):
        raise UpdateError("源码运行不支持独立更新器", code="unsupported")
    executable = Path(sys.executable).resolve()
    worker_root = Path(user_home) / "updates" / str(int(time.time() * 1000))
    worker_root.mkdir(parents=True, exist_ok=False)
    worker_state = _worker_state_path(state_file)
    if sys.platform == "darwin":
        app_path = resolve_desktop_root(executable, "darwin", True)
        if app_path is None:
            raise UpdateError("无法定位 Astra.app", code="invalid_install_target")
        worker_executable = app_path / "Contents" / "MacOS" / "Astra"
        command = [str(worker_executable), "--astra-update-worker", str(worker_state)]
    elif sys.platform == "win32":
        desktop_root = executable.parent
        worker_dir = worker_root / "worker"
        shutil.copytree(desktop_root, worker_dir, symlinks=True)
        worker_executable = worker_dir / "AstraUpdater.exe"
        (worker_dir / "Astra.exe").rename(worker_executable)
        command = [str(worker_executable), "--astra-update-worker", str(worker_state)]
    else:
        raise UpdateError("当前平台不支持独立更新器", code="unsupported")
    payload = {
        "state_file": str(state_file),
        "wait_for_pid": wait_for_pid,
        "expected_version": str(expected_version).lstrip("vV"),
        "platform": sys.platform,
        "asset_path": str(destination),
        "install_dir": str(install_dir),
        "user_home": str(user_home),
        "worker_root": str(worker_root),
        "status": "waiting_exit",
        "error": "",
    }
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    payload.update({"started_at": now, "updated_at": now, "pid": 0})
    _atomic_json(worker_state, payload)
    launch = spawner or (lambda args: subprocess.Popen(args, close_fds=True))
    try:
        process = launch(command)
    except Exception:
        worker_state.unlink(missing_ok=True)
        raise
    if getattr(process, "pid", None):
        payload["pid"] = int(process.pid)
        payload["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        _atomic_json(worker_state, payload)
    return worker_state


def run_update_worker(
    state_file: Path,
    *,
    command_runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    launcher: Callable[[list[str]], Any] | None = None,
) -> dict[str, Any]:
    state_file = Path(state_file)
    payload = json.loads(state_file.read_text(encoding="utf-8"))
    runner = command_runner or _run_command
    result = dict(payload)
    result.update({"pid": os.getpid(), "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S")})
    try:
        wait_for_process_exit(int(payload["wait_for_pid"]))
        result["status"] = "installing"
        _atomic_json(state_file, result)
        asset = Path(payload["asset_path"])
        if payload["platform"] == "darwin":
            install_macos_update(asset, Path(payload["install_dir"]), user_home=Path(payload["user_home"]), expected_version=payload.get("expected_version"), command_runner=runner)
        elif payload["platform"] == "win32":
            install_windows_update(asset, Path(payload["install_dir"]), Path(payload["user_home"]), expected_version=payload.get("expected_version"), command_runner=runner)
        else:
            raise UpdateError("不支持的更新平台", code="unsupported_platform")
        result.update({"status": "completed", "completed_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "error": ""})
    except Exception as exc:
        result.update({"status": "failed", "error": str(exc), "error_code": getattr(exc, "code", "install_failed")})
        result["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        _atomic_json(state_file, result)
        main_state_file = Path(payload["state_file"])
        try:
            main_state = json.loads(main_state_file.read_text(encoding="utf-8"))
            if isinstance(main_state, dict):
                main_state.update({"available": True, "status": "error", "error": result["error"], "error_code": result.get("error_code", "install_failed"), "restart_required": False})
                _atomic_json(main_state_file, main_state)
        except Exception:
            pass
        try:
            if payload["platform"] == "darwin":
                runner(["open", "-n", str(payload["install_dir"])], check=True, capture_output=True, text=True)
            elif payload["platform"] == "win32":
                launch = launcher or (lambda command: subprocess.Popen(command, close_fds=True))
                launch([str(Path(payload["install_dir"]) / "Astra.exe")])
        except Exception:
            result["restart_error"] = "更新失败且旧版本重启失败"
            _atomic_json(state_file, result)
    else:
        result["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        _atomic_json(state_file, result)
        main_state_file = Path(payload["state_file"])
        try:
            main_state = json.loads(main_state_file.read_text(encoding="utf-8"))
            if isinstance(main_state, dict):
                main_state.update({"available": False, "status": "current", "current_version": str(main_state.get("latest_version") or "").lstrip("vV"), "restart_required": False, "error": ""})
                _atomic_json(main_state_file, main_state)
        except (OSError, ValueError):
            pass
        try:
            if payload["platform"] == "darwin":
                runner(["open", "-n", str(payload["install_dir"])], check=True, capture_output=True, text=True)
            elif payload["platform"] == "win32":
                launch = launcher or (lambda command: subprocess.Popen(command, close_fds=True))
                launch([str(Path(payload["install_dir"]) / "Astra.exe")])
        except Exception:
            result["restart_error"] = "更新完成但新版本启动失败"
            _atomic_json(state_file, result)
    worker_root = Path(payload.get("worker_root") or state_file.parent)
    try:
        if payload.get("platform") == "win32" and worker_root.parent.name == "updates":
            schedule_worker_cleanup(worker_root)
        elif worker_root.parent.name == "updates":
            shutil.rmtree(worker_root, ignore_errors=True)
    except OSError:
        pass
    download_dir = main_state_file.parent / "update-download"
    if download_dir.is_dir():
        shutil.rmtree(download_dir, ignore_errors=True)
    return result


def schedule_worker_cleanup(worker_root: Path) -> None:
    root = Path(worker_root)
    if root.parent.name != "updates" or not root.is_dir():
        return
    command = f'ping 1.1.1.1 -n 2 >nul & rd /s /q "{root}"'
    subprocess.Popen(
        ["cmd.exe", "/c", command],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        close_fds=True,
    )


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2))


def _run_command(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
    kwargs.setdefault("check", True)
    kwargs.setdefault("capture_output", True)
    kwargs.setdefault("text", True)
    return subprocess.run(command, **kwargs)


def _validate_app_path(app_path: Path) -> Path:
    app = Path(app_path).expanduser().resolve()
    if app.name != "Astra.app" or not app.is_dir() or app == Path(app.anchor) or app == Path.home().resolve():
        raise UpdateError("无效的 Astra.app 安装位置", code="invalid_install_target")
    home = Path.home().resolve()
    if app == home or app in home.parents:
        raise UpdateError("拒绝更新危险目录", code="unsafe_path")
    try:
        import plistlib

        info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    except (OSError, ValueError) as exc:
        raise UpdateError("Astra.app 元数据无效", code="invalid_install_target") from exc
    if not isinstance(info, dict) or info.get("CFBundleIdentifier") != "com.astra.desktop":
        raise UpdateError("目标不是有效的 Astra.app", code="invalid_install_target")
    return app


def install_macos_update(
    dmg_path: Path,
    app_path: Path,
    *,
    user_home: Path | None = None,
    command_runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    mount_root: Path | None = None,
    expected_version: str | None = None,
) -> None:
    app = _validate_app_path(app_path)
    home = Path(user_home or user_home_dir()).expanduser().resolve()
    if home == app or home in app.parents or app in home.parents:
        raise UpdateError("用户数据目录不得与安装目录相互包含", code="unsafe_path")
    runner = command_runner or _run_command
    backup_root = Path(mount_root) if mount_root else Path(tempfile.mkdtemp(prefix="astra-mac-update-"))
    backup_root.mkdir(parents=True, exist_ok=True)
    backup = backup_root / "Astra.app.backup"
    mounted = backup_root / "mounted"
    backup_created = False
    attached = False
    try:
        shutil.copytree(app, backup, symlinks=True)
        backup_created = True
        mounted.mkdir()
        result = runner([
            "hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", str(mounted), str(dmg_path),
        ], check=True, capture_output=True, text=True)
        attached = True
        mount_output = str(getattr(result, "stdout", "") or "").strip().splitlines()
        reported_mount = mounted
        if mount_output:
            reported_mount = Path(mount_output[-1].split("\t")[-1].strip())
        source = (reported_mount if reported_mount.is_dir() else mounted) / "Astra.app"
        if not source.is_dir():
            raise UpdateError("安装包中缺少 Astra.app", code="invalid_package")
        try:
            import plistlib

            source_info = plistlib.loads((source / "Contents" / "Info.plist").read_bytes())
        except (OSError, ValueError) as exc:
            raise UpdateError("安装包 Astra.app 元数据无效", code="invalid_package") from exc
        if not isinstance(source_info, dict) or source_info.get("CFBundleIdentifier") != "com.astra.desktop":
            raise UpdateError("安装包不是官方 Astra.app", code="invalid_package")
        if expected_version:
            try:
                installed_version = parse_version(str(source_info.get("CFBundleShortVersionString") or ""))
                target_version = parse_version(str(expected_version))
            except ValueError as exc:
                raise UpdateError("安装包版本信息无效", code="invalid_package") from exc
            if installed_version != target_version:
                raise UpdateError("安装包版本与目标版本不一致", code="version_mismatch")
        staged = backup_root / "Astra.app.new"
        runner(["ditto", str(source), str(staged)], check=True, capture_output=True, text=True)
        if not staged.is_dir():
            shutil.copytree(source, staged, symlinks=True)
        if not staged.is_dir():
            raise UpdateError("安装包复制失败", code="install_failed")
        shutil.rmtree(app)
        shutil.copytree(staged, app, symlinks=True)
    except Exception as exc:
        if backup_created:
            if app.exists():
                shutil.rmtree(app)
            shutil.copytree(backup, app, symlinks=True)
        if isinstance(exc, UpdateError):
            raise
        raise UpdateError(f"Mac 更新失败，已恢复旧版本：{exc}", code="install_failed") from exc
    finally:
        if attached:
            try:
                runner(["hdiutil", "detach", str(mounted)], check=True, capture_output=True, text=True)
            except Exception:
                pass
        if backup_root.exists():
            shutil.rmtree(backup_root, ignore_errors=True)


def _validate_windows_install(install_dir: Path, user_home: Path) -> tuple[Path, Path]:
    target = Path(install_dir).expanduser().resolve()
    home = Path(user_home).expanduser().resolve()
    if target == Path(target.anchor) or target == Path.home().resolve():
        raise UpdateError("拒绝更新危险安装目录", code="unsafe_path")
    try:
        meta = json.loads((target / "install_meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise UpdateError("目标不是有效的 Astra 安装", code="invalid_install_target") from exc
    if not isinstance(meta, dict) or meta.get("app") not in ("Astra", "MyAgent") or meta.get("install_dir") != str(target):
        raise UpdateError("Astra 安装元数据与目标目录不一致", code="invalid_install_target")
    if home == target or home in target.parents or target in home.parents:
        raise UpdateError("安装目录不得包含用户数据", code="unsafe_path")
    return target, home


def install_windows_update(
    setup_path: Path,
    install_dir: Path,
    user_home: Path,
    *,
    command_runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    wait_for_pid: int | None = None,
    expected_version: str | None = None,
) -> None:
    target, home = _validate_windows_install(install_dir, user_home)
    runner = command_runner or _run_command
    backup_root = Path(tempfile.mkdtemp(prefix="astra-win-update-"))
    backup = backup_root / "Astra-backup"
    backup_created = False
    try:
        shutil.copytree(target, backup, symlinks=True)
        backup_created = True
        command = [str(setup_path), "--silent", "--dir", str(target), "--user-home", str(home), "--no-launch"]
        if wait_for_pid:
            command.extend(["--wait-for-pid", str(wait_for_pid)])
        runner(command, check=True, capture_output=True, text=True)
        if expected_version:
            try:
                meta = json.loads((target / "install_meta.json").read_text(encoding="utf-8"))
                installed_version = parse_version(str(meta.get("version") or ""))
                target_version = parse_version(str(expected_version))
            except (OSError, ValueError) as exc:
                raise UpdateError("安装后版本信息无效", code="invalid_package") from exc
            if installed_version != target_version:
                raise UpdateError("安装后版本与目标版本不一致", code="version_mismatch")
    except Exception as exc:
        if backup_created:
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(backup, target, symlinks=True)
        if isinstance(exc, UpdateError):
            raise
        raise UpdateError(f"Windows 更新失败，已恢复旧版本：{exc}", code="install_failed") from exc
    finally:
        shutil.rmtree(backup_root, ignore_errors=True)


class UpdateService:
    def __init__(
        self,
        state_file: Path,
        current_version: str,
        *,
        platform: str | None = None,
        arch: str | None = None,
        desktop_root: Path | None = None,
        release_provider: Callable[[], ReleaseInfo] | None = None,
        installer: Callable[[UpdateAsset, Path], None] | None = None,
        restarter: Callable[[], None] | None = None,
        transport: Callable[..., bytes] | None = None,
        frozen: bool | None = None,
        worker_stager: Callable[..., Path] | None = None,
        task_running_provider: Callable[[], bool] | None = None,
    ) -> None:
        self.state_file = Path(state_file)
        self.current_version = current_version
        self.platform = platform or sys.platform
        self.arch = arch or runtime_platform.machine()
        self.desktop_root = Path(desktop_root) if desktop_root is not None else (data_root() if getattr(sys, "frozen", False) else None)
        self.release_provider = release_provider or fetch_latest_release
        self.transport = transport or urlopen_bytes
        self.frozen = bool(getattr(sys, "frozen", False)) if frozen is None else bool(frozen)
        self.restarter = restarter
        self.worker_stager = worker_stager or stage_update_worker
        self.task_running_provider = task_running_provider or (lambda: False)
        self.installer = installer or self._default_installer
        self.lock = threading.Lock()
        self.operation_lock = threading.Lock()
        self._busy = False
        self._status = self._base_status()
        self._release: ReleaseInfo | None = None
        self._load_state()
        self._consume_worker_state()

    def _consume_worker_state(self) -> None:
        worker_file = _worker_state_path(self.state_file)
        try:
            worker = json.loads(worker_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(worker, dict) or worker.get("status") not in ("completed", "failed"):
            return
        worker_file.unlink(missing_ok=True)
        if worker.get("status") == "failed":
            self._status.update({
                "status": "error",
                "available": compare_versions(str(worker.get("expected_version") or "0.0.0"), self.current_version) > 0,
                "error": worker.get("error") or "更新失败",
                "error_code": worker.get("error_code") or "install_failed",
            })
        else:
            self._status.update({"status": "current", "available": False, "error": "", "error_code": "", "reminder_visible": False})
        self._save_state()

    def _worker_is_stale(self, worker: dict[str, Any]) -> bool:
        if worker.get("status") not in ("waiting_exit", "installing"):
            return False
        pid = int(worker.get("pid") or 0)
        return pid <= 0 or not is_process_alive(pid)

    def _base_status(self) -> dict[str, Any]:
        capable = bool(self.desktop_root)
        return {
            "update_capable": capable,
            "status": "idle" if capable else "unsupported",
            "available": False,
            "current_version": self.current_version,
            "latest_version": "",
            "asset_name": "",
            "asset_size": 0,
            "sha256": "",
            "release_notes": "",
            "published_at": "",
            "progress": 0,
            "error": "",
            "error_code": "",
            "reminder_visible": False,
            "restart_required": False,
        }

    def _load_state(self) -> None:
        try:
            payload = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(payload, dict):
            for key in ("latest_version", "asset_name", "asset_size", "sha256", "release_notes", "published_at"):
                if key in payload:
                    self._status[key] = payload[key]
            reminded_version = str(payload.get("reminded_version") or "").lstrip("vV")
            if reminded_version:
                self._status["reminded_version"] = reminded_version
            latest_version = str(payload.get("latest_version") or "").lstrip("vV")
            if latest_version:
                try:
                    if compare_versions(latest_version, self.current_version) <= 0:
                        self._status.update({
                            "status": "current",
                            "available": False,
                            "asset_name": "",
                            "asset_size": 0,
                            "sha256": "",
                            "error": "",
                            "error_code": "",
                            "reminder_visible": False,
                        })
                except ValueError:
                    self._status.update({"status": "idle", "available": False, "reminder_visible": False})
        status = "idle"
        latest_version = str(payload.get("latest_version") or "").lstrip("vV")
        if latest_version:
            try:
                if compare_versions(latest_version, self.current_version) <= 0:
                    status = "current"
            except ValueError:
                pass
        self._status.update({"available": False, "status": status, "reminder_visible": False})

    def _save_state(self) -> None:
        _atomic_json(self.state_file, {
            "reminded_version": self._status.get("reminded_version", ""),
            **{key: self._status.get(key) for key in ("available", "latest_version", "asset_name", "asset_size", "sha256", "release_notes", "published_at")},
        })

    def get_status(self) -> dict[str, Any]:
        with self.lock:
            status = dict(self._status)
        worker_file = _worker_state_path(self.state_file)
        try:
            worker = json.loads(worker_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return status
        if isinstance(worker, dict):
            worker_status = worker.get("status")
            status["worker_status"] = worker_status
            if worker_status in ("waiting_exit", "installing"):
                if self._worker_is_stale(worker):
                    worker_file.unlink(missing_ok=True)
                    status.update({"status": "error", "available": True, "error": "更新器已退出，请重试", "error_code": "worker_stopped"})
                    self._set_status(**status)
                    self._save_state()
                else:
                    status["status"] = "installing"
            elif worker_status == "failed":
                status.update({"status": "error", "available": True, "error": worker.get("error") or "更新失败", "error_code": worker.get("error_code") or "install_failed"})
        return status

    def _set_status(self, **values: Any) -> None:
        with self.lock:
            self._status.update(values)

    def check_for_updates(
        self,
        startup: bool = False,
        release_provider: Callable[[], ReleaseInfo] | None = None,
    ) -> dict[str, Any]:
        if not self.operation_lock.acquire(blocking=False):
            return {**self.get_status(), "error": "更新操作正在进行中", "error_code": "busy"}
        self.get_status()
        with self.lock:
            capable = self._status["update_capable"]
            self._busy = True
        if not capable:
            self._busy = False
            self.operation_lock.release()
            return self.get_status()
        try:
            release = (release_provider or self.release_provider)()
            self._release = release
            newer = compare_versions(release.tag_name, self.current_version) > 0
            asset = select_asset(release, self.platform, self.arch) if newer else None
            asset_missing = newer and asset is None
            self._set_status(
                status="asset_missing" if asset_missing else ("available" if newer else "current"),
                available=newer and not asset_missing,
                latest_version=release.tag_name.lstrip("vV"),
                asset_name=asset.name if asset else "",
                asset_size=asset.size if asset else 0,
                release_notes=release.body,
                published_at=release.published_at,
                error="",
                error_code="",
                progress=0,
            )
            with self.lock:
                reminded = self._status.get("reminded_version") == release.tag_name.lstrip("vV")
                reminder = bool(startup and newer and not asset_missing and not reminded)
                self._status["reminder_visible"] = reminder
                if reminder:
                    self._status["reminded_version"] = release.tag_name.lstrip("vV")
            self._save_state()
            return self.get_status()
        except UpdateError as exc:
            self._set_status(status="error", error=str(exc), error_code=exc.code, reminder_visible=False)
            if self._release is None:
                self._set_status(available=False)
            return self.get_status()
        except (OSError, ValueError) as exc:
            self._set_status(status="error", error=str(exc), error_code="check_failed", reminder_visible=False)
            if self._release is None:
                self._set_status(available=False)
            return self.get_status()
        finally:
            self._busy = False
            self.operation_lock.release()

    def _manifest_checksums(self, release: ReleaseInfo) -> dict[str, dict[str, Any]]:
        asset = next((item for item in release.assets if item.name == MANIFEST_NAME), None)
        if asset is None:
            raise UpdateError("更新清单缺失，已取消安装", code="manifest_missing")
        asset.release_tag = release.tag_name
        _validate_official_asset_url(asset, release.tag_name, MANIFEST_NAME)
        raw = self.transport(asset.browser_download_url, timeout=30.0)
        manifest = checksum_manifest(raw)
        try:
            manifest_version = parse_version(str(json.loads(raw).get("version") or "")) if isinstance(raw, (bytes, str)) else None
        except (ValueError, TypeError, AttributeError) as exc:
            raise UpdateError("更新清单版本无效", code="invalid_manifest") from exc
        if manifest_version != parse_version(release.tag_name):
            raise UpdateError("更新清单与目标版本不一致", code="version_mismatch")
        return manifest

    def _default_installer(self, asset: UpdateAsset, destination: Path) -> None:
        if self.platform == "darwin":
            app_path = resolve_desktop_root(Path(sys.executable), "darwin", bool(getattr(sys, "frozen", False)))
            if app_path is None:
                raise UpdateError("无法定位 Astra.app", code="invalid_install_target")
        elif self.platform == "win32":
            install_dir = resolve_desktop_root(Path(sys.executable), "win32", bool(getattr(sys, "frozen", False)))
            if install_dir is None:
                raise UpdateError("无法定位 Windows 安装目录", code="invalid_install_target")
        else:
            raise UpdateError("当前平台不支持更新", code="unsupported_platform")

    def _stage_installer(self, destination: Path) -> None:
        if self.desktop_root is None or not self.frozen:
            self.installer(select_asset(self._release, self.platform, self.arch), destination)
            return
        install_dir = self.desktop_root
        self.worker_stager(
            destination,
            self.state_file,
            install_dir,
            user_home_dir(),
            wait_for_pid=os.getpid(),
            expected_version=self._release.tag_name.lstrip("vV"),
        )

    def install_update(self, task_running: bool = False, task_running_provider: Callable[[], bool] | None = None) -> dict[str, Any]:
        if not self.operation_lock.acquire(blocking=False):
            raise UpdateError("更新操作正在进行中", code="busy")
        with self.lock:
            self._busy = True
        try:
            if not self._status["update_capable"]:
                raise UpdateError("当前运行方式不支持更新", code="unsupported")
            active_check = task_running_provider or self.task_running_provider
            if task_running or active_check():
                raise UpdateError("请先等待所有任务结束再更新", code="task_running")
            if not self._status.get("available") or self._release is None:
                raise UpdateError("当前没有可安装的更新", code="asset_missing" if self._status.get("status") == "asset_missing" else "no_update")
            if self.platform == "win32" and self.desktop_root and (self.desktop_root / "Astra.exe").is_file():
                try:
                    from tools.installer_app import _validate_install_target

                    _validate_install_target(self.desktop_root)
                except (OSError, ValueError) as exc:
                    raise UpdateError("现有 Astra 安装无效，已取消更新", code="invalid_install_target") from exc
            asset = select_asset(self._release, self.platform, self.arch)
            if asset is None:
                raise UpdateError("该版本缺少本平台安装包", code="asset_missing")
            _validate_official_asset_url(asset, self._release.tag_name, asset.name)
            asset.release_tag = self._release.tag_name
            self._set_status(status="downloading", error="", error_code="", progress=0)
            manifest = self._manifest_checksums(self._release)
            checksum = manifest.get(asset.name)
            if not checksum:
                raise UpdateError("更新清单缺少本平台文件校验信息", code="manifest_missing")
            download_root = self.state_file.parent / "update-download"
            download_root.mkdir(parents=True, exist_ok=True)
            destination = download_root / asset.name
            download_asset(
                asset,
                destination,
                transport=self.transport,
                progress_cb=lambda value: self._set_status(progress=value),
                expected_size=checksum["size"],
                expected_sha256=checksum["sha256"],
                stream=self.transport is urlopen_bytes,
            )
            if active_check():
                raise UpdateError("下载期间有新任务开始，请等待任务结束后重试", code="task_running")
            self._set_status(status="installing", progress=100, sha256=checksum["sha256"])
            self._stage_installer(destination)
            self._set_status(status="restart_required", available=False, restart_required=True, error="", error_code="")
            self._save_state()
            if self.restarter:
                self.restarter()
            return self.get_status()
        except UpdateError as exc:
            self._set_status(status="error", error=str(exc), error_code=exc.code, available=True, restart_required=False)
            if "destination" in locals() and destination.exists():
                destination.unlink(missing_ok=True)
            raise
        except Exception as exc:
            self._set_status(status="error", error=f"更新失败：{exc}", error_code="install_failed", available=True, restart_required=False)
            if "destination" in locals() and destination.exists():
                destination.unlink(missing_ok=True)
            raise UpdateError(str(exc), code="install_failed") from exc
        finally:
            self._busy = False
            self.operation_lock.release()

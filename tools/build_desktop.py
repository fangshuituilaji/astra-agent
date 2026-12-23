"""按当前操作系统构建桌面版：Windows 绿色目录或 macOS App Bundle。"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DIST_DIR = ROOT / "dist" / "Astra"
EXE_PATH = DIST_DIR / "Astra.exe"
APP_PATH = ROOT / "dist" / "Astra.app"
ENV_FILES = (".env.example",)
FORBIDDEN_ENV_FILES = (".env",)
SENSITIVE_FILE_NAMES = frozenset({".env", "config.json", "mcp.json"})
SENSITIVE_DIRECTORY_NAMES = frozenset({"sessions", "attachments", "logs"})
PYWEBVIEW_PACKAGE_PREFIXES = frozenset(
    {
        ("contents", "frameworks", "webview"),
        ("contents", "resources", "webview"),
        ("_internal", "webview"),
    }
)
WINDOWS_WEBVIEW_ROOT_FILES = (
    "Microsoft.Web.WebView2.Core.dll",
    "Microsoft.Web.WebView2.WinForms.dll",
    "WebBrowserInterop.x64.dll",
    "WebBrowserInterop.x86.dll",
)
WINDOWS_WEBVIEW_NATIVE_FILES = (
    "webview/lib/runtimes/win-x64/native/WebView2Loader.dll",
    "webview/lib/runtimes/win-x86/native/WebView2Loader.dll",
    "webview/lib/runtimes/win-arm64/native/WebView2Loader.dll",
)


def is_sensitive_artifact_path(relative_path: Path) -> bool:
    parts = tuple(part.lower() for part in relative_path.parts)
    if any(part in SENSITIVE_FILE_NAMES for part in parts):
        return True
    if any(part in SENSITIVE_DIRECTORY_NAMES for part in parts):
        return True
    if "webview" not in parts:
        return False
    return not any(
        parts[: len(prefix)] == prefix for prefix in PYWEBVIEW_PACKAGE_PREFIXES
    )


def find_sensitive_artifact_paths(root: Path) -> list[Path]:
    return [
        item.relative_to(root)
        for item in sorted(root.rglob("*"))
        if is_sensitive_artifact_path(item.relative_to(root))
    ]


def validate_macos_artifact_content(app_path: Path) -> None:
    if not app_path.is_dir():
        raise SystemExit(f"未找到构建产物：{app_path}")
    sensitive_paths = find_sensitive_artifact_paths(app_path)
    if sensitive_paths:
        listed_paths = "\n".join(f"  - {path.as_posix()}" for path in sensitive_paths)
        raise SystemExit(
            f"macOS 产物包含敏感文件或用户数据，拒绝打包：{app_path}\n{listed_paths}"
        )


def validate_windows_artifact_content(dist_dir: Path | None = None) -> None:
    """确认冻结后的 pywebview 能按兜底路径找到 WebView2 运行时程序集。"""
    target_dir = DIST_DIR if dist_dir is None else dist_dir
    internal_dir = target_dir / "_internal"
    required = [
        *(internal_dir / name for name in WINDOWS_WEBVIEW_ROOT_FILES),
        *(internal_dir / relative for relative in WINDOWS_WEBVIEW_NATIVE_FILES),
    ]
    missing = [path for path in required if not path.is_file()]
    if missing:
        listed_paths = "\n".join(f"  - {path}" for path in missing)
        raise SystemExit(
            f"Windows 产物缺少 WebView2 运行时文件，无法启动：{target_dir}\n{listed_paths}"
        )


def ensure_icon() -> Path:
    if sys.platform == "darwin":
        return ensure_macos_icon()
    icon_path = ROOT / "assets" / "icon.ico"
    if not icon_path.is_file():
        subprocess.run(
            [sys.executable, str(ROOT / "tools" / "make_icon.py")],
            check=True,
        )
    return icon_path


def ensure_macos_icon() -> Path:
    icon_path = ROOT / "assets" / "icon.icns"
    if not icon_path.is_file():
        subprocess.run(
            [sys.executable, str(ROOT / "tools" / "make_icon.py"), "--macos"],
            check=True,
        )
    return icon_path


def sync_dist_env_files(root: Path | None = None, dist_dir: Path | None = None) -> None:
    """仅向绿色版目录同步 .env.example 模板，并清除任何残留真实 .env 防止密钥泄露。"""
    source_root = ROOT if root is None else root
    target_dir = DIST_DIR if dist_dir is None else dist_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    for forbidden in target_dir.rglob(".env"):
        if forbidden.is_file() or forbidden.is_symlink():
            forbidden.unlink()
    for name in ENV_FILES:
        source = source_root / name
        if source.is_file():
            shutil.copy2(source, target_dir / name)


def _resolve_build_version(source_root: Path, version: str | None) -> str:
    if version is not None and str(version).strip():
        return str(version).strip().lstrip("vV")
    init_file = source_root / "app" / "__init__.py"
    if init_file.is_file():
        for line in init_file.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("__version__"):
                return stripped.split("=", 1)[1].strip().strip("'\"").lstrip("vV")
    from app import __version__

    return str(__version__).lstrip("vV")


def collect_build_info(
    version: str | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """收集当前构建版本、Git 提交与构建时间，供运行期与更新核验使用。"""
    source_root = ROOT if root is None else Path(root)
    resolved_version = _resolve_build_version(source_root, version)
    commit = ""
    dirty = False
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=source_root,
            capture_output=True,
            text=True,
            check=True,
        )
        if getattr(head, "returncode", 1) == 0:
            candidate = (getattr(head, "stdout", None) or "").strip()
            if candidate:
                commit = candidate
                status = subprocess.run(
                    ["git", "status", "--porcelain"],
                    cwd=source_root,
                    capture_output=True,
                    text=True,
                    check=True,
                )
                if getattr(status, "returncode", 1) == 0:
                    dirty = bool((getattr(status, "stdout", None) or "").strip())
    except (OSError, subprocess.CalledProcessError):
        pass
    built_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "version": resolved_version,
        "commit": commit,
        "short_commit": commit[:7] if commit else "",
        "dirty": dirty,
        "built_at": built_at,
    }


def write_build_info(
    output_path: Path,
    *,
    version: str | None = None,
    root: Path | None = None,
) -> Path:
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = collect_build_info(version=version, root=root)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def build() -> Path:
    ensure_icon()
    spec_path = ROOT / ("Astra-macOS.spec" if sys.platform == "darwin" else "Astra.spec")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            str(spec_path),
        ],
        cwd=ROOT,
        check=True,
    )
    if sys.platform == "darwin":
        if not APP_PATH.is_dir():
            raise SystemExit(f"未找到构建产物：{APP_PATH}")
        sync_dist_env_files(root=ROOT, dist_dir=APP_PATH)
        write_build_info(APP_PATH / "Contents" / "Resources" / "build_info.json", root=ROOT)
        validate_macos_artifact_content(APP_PATH)
        _validate_static_assets(ROOT / "static", APP_PATH / "Contents" / "Resources" / "static")
        return APP_PATH
    if not EXE_PATH.is_file():
        raise SystemExit(f"未找到构建产物：{EXE_PATH}")
    sync_dist_env_files()
    write_build_info(EXE_PATH.parent / "_internal" / "build_info.json", root=ROOT)
    _validate_static_assets(ROOT / "static", EXE_PATH.parent / "_internal" / "static")
    validate_windows_artifact_content(EXE_PATH.parent)
    return EXE_PATH


def _static_files_by_name(root: Path) -> dict[str, bytes]:
    result: dict[str, bytes] = {}
    for source in sorted(root.rglob("*")):
        if source.is_file() and source.name != ".env":
            result[source.relative_to(root).as_posix()] = source.read_bytes()
    return result


def _validate_static_assets(source_dir: Path, packed_dir: Path) -> None:
    import hashlib

    if not source_dir.is_dir() or not packed_dir.is_dir():
        raise SystemExit(f"静态资源目录缺失：源目录 {source_dir}，产物目录 {packed_dir}")
    source_hashes = {
        name: hashlib.sha256(content).hexdigest()
        for name, content in _static_files_by_name(source_dir).items()
    }
    packed_hashes = {
        name: hashlib.sha256(content).hexdigest()
        for name, content in _static_files_by_name(packed_dir).items()
    }
    if source_hashes != packed_hashes:
        raise SystemExit(f"静态资源与源码 SHA256 不一致：{packed_dir}")


def _remove_forbidden_env_files(root: Path) -> None:
    for forbidden in root.rglob(".env"):
        if forbidden.is_file() or forbidden.is_symlink():
            forbidden.unlink()


def _validate_macos_static_assets(app_path: Path) -> None:
    validate_macos_artifact_content(app_path)
    if not app_path.is_dir():
        raise SystemExit(f"未找到构建产物：{app_path}")
    _validate_static_assets(
        ROOT / "static",
        app_path / "Contents" / "Resources" / "static",
    )


if __name__ == "__main__":
    print(f"构建完成：{build()}")

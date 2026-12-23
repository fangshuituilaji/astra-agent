"""按当前操作系统构建安装产物：Windows Setup.exe 或 macOS arm64 DMG。

流程：
1. 先调用 tools/build_desktop.py 生成绿色版 dist/Astra/Astra.exe；
2. 将 dist/Astra/ 压缩为不含 .env（绝不泄露真实密钥）的 payload zip；
3. 调用 PyInstaller 打包 Astra-Setup.spec 生成单文件 dist/Astra-Setup.exe。
"""

from __future__ import annotations

import subprocess
import sys
import shutil
import tempfile
import zipfile
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import build_desktop  # noqa: E402


PAYLOAD_DIR = ROOT / "build" / "installer_payload"
PAYLOAD_ZIP = PAYLOAD_DIR / "Astra-payload.zip"
INSTALLER_EXE = ROOT / "dist" / "Astra-Setup.exe"
APP_PATH = ROOT / "dist" / "Astra.app"
DMG_PATH = ROOT / "dist" / "Astra-macOS-arm64.dmg"
UPDATE_MANIFEST_PATH = ROOT / "dist" / "Astra-update.json"


def write_update_manifest(
    *,
    version: str,
    artifact: Path,
    asset_name: str,
    output_path: Path = UPDATE_MANIFEST_PATH,
    commit: str | None = None,
    built_at: str | None = None,
) -> Path:
    if not artifact.is_file():
        raise FileNotFoundError(f"未找到更新产物：{artifact}")
    normalized_version = str(version).lstrip("vV")
    existing_assets: dict[str, dict[str, object]] = {}
    if output_path.exists():
        try:
            existing = json.loads(output_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"现有更新清单无效，拒绝覆盖：{output_path}") from exc
        existing_version = str(existing.get("version") or "").lstrip("vV")
        if existing_version != normalized_version:
            raise ValueError(
                f"更新清单版本不一致：现有 {existing_version or '未知'}，本次 {normalized_version}；"
                "请为新版本使用空清单"
            )
        raw_assets = existing.get("assets")
        if not isinstance(raw_assets, dict):
            raise ValueError(f"现有更新清单资产无效，拒绝覆盖：{output_path}")
        existing_assets = dict(raw_assets)
    build_info = build_desktop.collect_build_info(version=normalized_version, root=ROOT)
    resolved_commit = str(commit if commit is not None else build_info.get("commit") or "").strip()
    resolved_built_at = str(built_at if built_at is not None else build_info.get("built_at") or "").strip()
    digest = hashlib.sha256()
    with artifact.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    asset_entry: dict[str, object] = {
        "size": artifact.stat().st_size,
        "sha256": digest.hexdigest(),
    }
    if resolved_commit:
        asset_entry["commit"] = resolved_commit
    if resolved_built_at:
        asset_entry["built_at"] = resolved_built_at
    payload: dict[str, object] = {
        "version": normalized_version,
        "assets": {
            **existing_assets,
            asset_name: asset_entry,
        },
    }
    if resolved_commit:
        payload["commit"] = resolved_commit
    if resolved_built_at:
        payload["built_at"] = resolved_built_at
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return output_path


def create_payload_zip(dist_dir: Path = build_desktop.DIST_DIR, output_zip: Path = PAYLOAD_ZIP) -> Path:
    """将 dist/Astra 目录打包为安装包载荷，排除任意层级的敏感文件与用户数据。"""
    if not (dist_dir / "Astra.exe").is_file():
        raise FileNotFoundError(f"未找到桌面版程序：{dist_dir / 'Astra.exe'}")
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for item in sorted(dist_dir.rglob("*")):
            if not item.is_file():
                continue
            rel = item.relative_to(dist_dir)
            if build_desktop.is_sensitive_artifact_path(rel):
                continue
            archive.write(item, rel.as_posix())
    return output_zip


def validate_windows_payload_zip(output_zip: Path = PAYLOAD_ZIP) -> None:
    """确认安装载荷保留了绿色版所需的 WebView2 与 pywebview 运行时文件。"""
    with zipfile.ZipFile(output_zip) as archive:
        names = set(archive.namelist())
    required = {
        *(
            f"_internal/{name}"
            for name in build_desktop.WINDOWS_WEBVIEW_ROOT_FILES
        ),
        *(
            f"_internal/{relative}"
            for relative in build_desktop.WINDOWS_WEBVIEW_NATIVE_FILES
        ),
    }
    missing = sorted(required - names)
    if missing:
        listed_paths = "\n".join(f"  - {name}" for name in missing)
        raise SystemExit(
            f"Windows 安装载荷缺少 WebView2 运行时文件：{output_zip}\n{listed_paths}"
        )


def _build_macos_dmg(rebuild_desktop: bool = True) -> Path:
    if rebuild_desktop:
        build_desktop.build()
    build_desktop.validate_macos_artifact_content(APP_PATH)
    build_desktop._validate_macos_static_assets(APP_PATH)
    DMG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="astra-dmg-") as temp_dir:
        source = _prepare_macos_dmg_source(APP_PATH, Path(temp_dir))
        subprocess.run(
            [
                "hdiutil",
                "create",
                "-volname",
                "Astra",
                "-srcfolder",
                str(source),
                "-ov",
                "-format",
                "UDZO",
                str(DMG_PATH),
            ],
            cwd=ROOT,
            check=True,
        )
    if not DMG_PATH.is_file():
        raise SystemExit(f"未找到安装包产物：{DMG_PATH}")
    from app import __version__

    manifest_output = (
        DMG_PATH.parent / UPDATE_MANIFEST_PATH.name
        if DMG_PATH.parent != UPDATE_MANIFEST_PATH.parent
        else UPDATE_MANIFEST_PATH
    )
    write_update_manifest(
        version=__version__,
        artifact=DMG_PATH,
        asset_name=DMG_PATH.name,
        output_path=manifest_output,
    )
    return DMG_PATH


def _prepare_macos_dmg_source(app_bundle: Path, temp_root: Path) -> Path:
    source = temp_root / "dmg-root"
    source.mkdir()
    shutil.copytree(app_bundle, source / app_bundle.name, symlinks=True)
    (source / "Applications").symlink_to("/Applications", target_is_directory=True)
    return source


def build(rebuild_desktop: bool = True) -> Path:
    if sys.platform == "darwin":
        return _build_macos_dmg(rebuild_desktop=rebuild_desktop)
    if rebuild_desktop or not build_desktop.EXE_PATH.is_file():
        build_desktop.build()
    build_desktop.ensure_icon()
    create_payload_zip()
    validate_windows_payload_zip()
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            str(ROOT / "Astra-Setup.spec"),
        ],
        cwd=ROOT,
        check=True,
    )
    if not INSTALLER_EXE.is_file():
        raise SystemExit(f"未找到安装包产物：{INSTALLER_EXE}")
    from app import __version__

    manifest_output = (
        INSTALLER_EXE.parent / UPDATE_MANIFEST_PATH.name
        if INSTALLER_EXE.parent != UPDATE_MANIFEST_PATH.parent
        else UPDATE_MANIFEST_PATH
    )
    write_update_manifest(
        version=__version__,
        artifact=INSTALLER_EXE,
        asset_name=INSTALLER_EXE.name,
        output_path=manifest_output,
    )
    return INSTALLER_EXE


if __name__ == "__main__":
    skip_desktop = "--skip-desktop" in sys.argv[1:]
    print(f"安装包构建完成：{build(rebuild_desktop=not skip_desktop)}")

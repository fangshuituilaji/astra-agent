"""按当前操作系统构建安装产物：Windows Setup.exe 或 macOS arm64 DMG。

流程：
1. 先调用 tools/build_desktop.py 生成绿色版 dist/MyAgent/MyAgent.exe；
2. 将 dist/MyAgent/ 压缩为不含 .env（绝不泄露真实密钥）的 payload zip；
3. 调用 PyInstaller 打包 MyAgent-Setup.spec 生成单文件 dist/MyAgent-Setup.exe。
"""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import build_desktop  # noqa: E402


PAYLOAD_DIR = ROOT / "build" / "installer_payload"
PAYLOAD_ZIP = PAYLOAD_DIR / "MyAgent-payload.zip"
INSTALLER_EXE = ROOT / "dist" / "MyAgent-Setup.exe"
APP_PATH = ROOT / "dist" / "MyAgent.app"
DMG_PATH = ROOT / "dist" / "MyAgent-macOS-arm64.dmg"
EXCLUDED_FILE_NAMES = {".env"}


def create_payload_zip(dist_dir: Path = build_desktop.DIST_DIR, output_zip: Path = PAYLOAD_ZIP) -> Path:
    """将 dist/MyAgent 目录打包为安装包载荷，排除任意层级的真实密钥文件 .env。"""
    if not (dist_dir / "MyAgent.exe").is_file():
        raise FileNotFoundError(f"未找到桌面版程序：{dist_dir / 'MyAgent.exe'}")
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for item in sorted(dist_dir.rglob("*")):
            if not item.is_file():
                continue
            rel = item.relative_to(dist_dir)
            if any(part.lower() in EXCLUDED_FILE_NAMES for part in rel.parts):
                continue
            archive.write(item, rel.as_posix())
    return output_zip


def _build_macos_dmg(rebuild_desktop: bool = True) -> Path:
    if rebuild_desktop:
        build_desktop.build()
    build_desktop._validate_macos_static_assets(APP_PATH)
    _remove_forbidden_env_files(APP_PATH)
    DMG_PATH.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "hdiutil",
            "create",
            "-volname",
            "MyAgent",
            "-srcfolder",
            str(APP_PATH),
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
    return DMG_PATH


def _remove_forbidden_env_files(root: Path) -> None:
    for forbidden in root.rglob(".env"):
        if forbidden.is_file() or forbidden.is_symlink():
            forbidden.unlink()


def build(rebuild_desktop: bool = True) -> Path:
    if sys.platform == "darwin":
        return _build_macos_dmg(rebuild_desktop=rebuild_desktop)
    if rebuild_desktop or not build_desktop.EXE_PATH.is_file():
        build_desktop.build()
    build_desktop.ensure_icon()
    create_payload_zip()
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            str(ROOT / "MyAgent-Setup.spec"),
        ],
        cwd=ROOT,
        check=True,
    )
    if not INSTALLER_EXE.is_file():
        raise SystemExit(f"未找到安装包产物：{INSTALLER_EXE}")
    return INSTALLER_EXE


if __name__ == "__main__":
    skip_desktop = "--skip-desktop" in sys.argv[1:]
    print(f"安装包构建完成：{build(rebuild_desktop=not skip_desktop)}")

"""构建桌面版 MyAgent.exe。"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DIST_DIR = ROOT / "dist" / "MyAgent"
EXE_PATH = DIST_DIR / "MyAgent.exe"
ENV_FILES = (".env.example",)
FORBIDDEN_ENV_FILES = (".env",)


def ensure_icon() -> Path:
    icon_path = ROOT / "assets" / "icon.ico"
    if not icon_path.is_file():
        subprocess.run(
            [sys.executable, str(ROOT / "tools" / "make_icon.py")],
            check=True,
        )
    return icon_path


def sync_dist_env_files(root: Path = ROOT, dist_dir: Path = DIST_DIR) -> None:
    """仅向绿色版目录同步 .env.example 模板，并清除任何残留真实 .env 防止密钥泄露。"""
    dist_dir.mkdir(parents=True, exist_ok=True)
    for name in FORBIDDEN_ENV_FILES:
        forbidden = dist_dir / name
        if forbidden.is_file():
            forbidden.unlink()
    for name in ENV_FILES:
        source = root / name
        if source.is_file():
            shutil.copy2(source, dist_dir / name)


def build() -> Path:
    ensure_icon()
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            str(ROOT / "MyAgent.spec"),
        ],
        cwd=ROOT,
        check=True,
    )
    if not EXE_PATH.is_file():
        raise SystemExit(f"未找到构建产物：{EXE_PATH}")
    sync_dist_env_files()
    return EXE_PATH


if __name__ == "__main__":
    print(f"构建完成：{build()}")

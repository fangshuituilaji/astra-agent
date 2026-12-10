"""构建桌面版 MyAgent.exe。"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DIST_DIR = ROOT / "dist" / "MyAgent"
EXE_PATH = DIST_DIR / "MyAgent.exe"
ENV_FILES = (".env", ".env.example")


def ensure_icon() -> Path:
    icon_path = ROOT / "assets" / "icon.ico"
    if not icon_path.is_file():
        subprocess.run(
            [sys.executable, str(ROOT / "tools" / "make_icon.py")],
            check=True,
        )
    return icon_path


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
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    for name in ENV_FILES:
        source = ROOT / name
        if source.is_file():
            shutil.copy2(source, DIST_DIR / name)
    return EXE_PATH


if __name__ == "__main__":
    print(f"构建完成：{build()}")

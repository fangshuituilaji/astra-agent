# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：生成 macOS arm64 MyAgent.app。"""

import os
import sys

from PyInstaller.utils.hooks import collect_all


project_root = SPECPATH  # noqa: F821 - PyInstaller 注入
target_arch = "arm64" if sys.platform == "darwin" else None

datas = [(os.path.join(project_root, "static"), "static")]
if os.path.isfile(os.path.join(project_root, ".env.example")):
    datas.append((os.path.join(project_root, ".env.example"), "."))
binaries = []
hiddenimports = ["uvicorn.logging"]
hiddenimports += ["webview.platforms.cocoa"]

for package in ("webview",):
    package_datas, package_binaries, package_hiddenimports = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hiddenimports

from PyInstaller.utils.hooks import copy_metadata

datas += copy_metadata("pywebview")

a = Analysis(
    [os.path.join(project_root, "app", "desktop.py")],
    pathex=[project_root],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["PyQt5", "PyQt6", "PySide2", "PySide6", "gi"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MyAgent",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    target_arch=target_arch,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="MyAgent",
)

app = BUNDLE(
    coll,
    name="MyAgent.app",
    icon=os.path.join(project_root, "assets", "icon.icns"),
    bundle_identifier="com.myagent.desktop",
)

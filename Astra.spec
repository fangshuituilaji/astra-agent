# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：生成 dist/Astra/Astra.exe。"""

import os

from PyInstaller.utils.hooks import collect_all, get_package_paths


project_root = SPECPATH  # noqa: F821 - PyInstaller 注入

datas = [(os.path.join(project_root, "static"), "static")]
binaries = []
hiddenimports = [
    "webview.platforms.edgechromium",
    "webview.platforms.winforms",
    "webview.platforms.win32",
    "clr",
]

for package in ("webview", "pythonnet", "clr_loader"):
    package_datas, package_binaries, package_hiddenimports = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hiddenimports

webview_lib = os.path.join(get_package_paths("webview")[1], "lib")
for dll_name in (
    "Microsoft.Web.WebView2.Core.dll",
    "Microsoft.Web.WebView2.WinForms.dll",
    "WebBrowserInterop.x64.dll",
    "WebBrowserInterop.x86.dll",
):
    binaries.append((os.path.join(webview_lib, dll_name), "."))

a = Analysis(
    [os.path.join(project_root, "app", "desktop.py")],
    pathex=[project_root],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["PyQt5", "PyQt6", "PySide2", "PySide6", "gi", "tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Astra",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    icon=os.path.join(project_root, "assets", "icon.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="Astra",
)

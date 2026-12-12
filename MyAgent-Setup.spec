# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：生成单文件图形化安装包 dist/MyAgent-Setup.exe。"""

import os


project_root = SPECPATH  # noqa: F821 - PyInstaller 注入
payload_zip = os.path.join(project_root, "build", "installer_payload", "MyAgent-payload.zip")
icon_file = os.path.join(project_root, "assets", "icon.ico")

datas = [
    (payload_zip, "."),
    (icon_file, "."),
]

a = Analysis(
    [os.path.join(project_root, "tools", "installer_app.py")],
    pathex=[project_root],
    binaries=[],
    datas=datas,
    hiddenimports=["app"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["fastapi", "uvicorn", "openai", "webview", "pythonnet", "clr", "pydantic", "httpx"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="MyAgent-Setup",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    icon=icon_file,
)

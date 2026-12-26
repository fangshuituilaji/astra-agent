import os


project_root = SPECPATH
payload_zip = os.path.join(project_root, "build", "installer_payload", "Astra-payload.zip")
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
    name="Astra-Setup",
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

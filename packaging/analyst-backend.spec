# PyInstaller spec for the analyst-backend sidecar (BLUEPRINT sections 13.4 and 14.1).
# Build with: python packaging/build_sidecar.py
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent  # noqa: F821 (SPECPATH is set by PyInstaller)

datas = [
    (str(ROOT / "web" / "dist"), "web_dist"),
    *collect_data_files("googleapiclient"),  # discovery documents
    *copy_metadata("keyring"),  # keyring finds its backends through entry points
]
# The cloud history OAuth client, when build_sidecar.py wrote one (BLUEPRINT 24.1).
if (ROOT / "analyst" / "cloud_client.json").is_file():
    datas.append((str(ROOT / "analyst" / "cloud_client.json"), "."))
hiddenimports = [
    *collect_submodules("analyst"),
    *collect_submodules("uvicorn"),  # loops, protocols, lifespan are imported by name
    "keyring.backends.macOS",
    "keyring.backends.Windows",
]

a = Analysis(  # noqa: F821
    [str(ROOT / "analyst" / "__main__.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="analyst-backend",
    console=True,  # stdout carries the protocol lines
    upx=False,
    strip=False,
    debug=False,
)

# mousetrack.spec  --  PyInstaller spec for the standalone Mousetrack.exe
#
# Build with build_exe.bat (run from anywhere). Output: packaging\dist\Mousetrack.exe

import os
import shutil

from PyInstaller.utils.hooks import collect_all

HERE = os.path.abspath(SPECPATH)
PROJECT = os.path.dirname(HERE)

# config.py stays outside the exe (editable); ship a default copy inside it
default_config = os.path.join(HERE, "build_tmp", "config_default.py")
os.makedirs(os.path.dirname(default_config), exist_ok=True)
shutil.copyfile(os.path.join(PROJECT, "config.py"), default_config)

datas = [
    (default_config, "."),
    (os.path.join(HERE, "ICON_Mousetrack.png"), "."),
]
binaries = []
hiddenimports = []

# Camera SDK (Spinnaker DLLs + GenTL producer) and the bundled ffmpeg.exe
for pkg in ("PySpin", "imageio_ffmpeg"):

    d, b, h = collect_all(pkg)

    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    [os.path.join(HERE, "launcher.py")],
    pathex=[PROJECT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=[
        "config",               # shipped as an editable file instead
        "tkinter", "matplotlib", "scipy", "IPython", "pytest",
        "pyqtgraph", "pybpod_api", "pybpodapi", "PyQt5.QtWebEngine",
        "PyQt5.QtWebEngineCore", "PyQt5.QtWebEngineWidgets",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Mousetrack",
    icon=os.path.join(HERE, "ICON_Mousetrack.ico"),
    console=False,
    upx=False,
    runtime_tmpdir=None,
)

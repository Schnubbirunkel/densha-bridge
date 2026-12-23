# PyInstaller: Ordner fuer das AppImage unter Linux, eine einzelne .exe unter Windows.
import sys
from pathlib import Path

root = Path(SPECPATH).parent
win = sys.platform == "win32"
a = Analysis(
    [str(root / "packaging/run.py")],
    pathex=[str(root)],
    binaries=[(str(root / "vendor/ViGEmClient.dll"), ".")] if win else [],
    datas=[(str(root / "VERSION"), "."), (str(root / "LICENSE"), "."),
           (str(root / "densha_bridge/en.json"), "densha_bridge"),
           (str(root / "packaging/densha-bridge.png"), "packaging")],
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)
if win:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="Densha_Bridge", console=False,
              icon=str(root / "packaging/densha-bridge.ico"), upx=False)
else:
    exe = EXE(pyz, a.scripts, exclude_binaries=True, name="densha-bridge", console=True)
    COLLECT(exe, a.binaries, a.datas, name="densha-bridge", upx=False)

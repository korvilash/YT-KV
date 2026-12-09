# -*- mode: python ; coding: utf-8 -*-
# Compilar con:  pyinstaller musicdl.spec --noconfirm
import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH)

from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                 VarFileInfo, VarStruct, VSVersionInfo)

_ver = re.search(r'__version__ = "([\d.]+)"', (ROOT / "musicdl" / "__init__.py").read_text(encoding="utf-8")).group(1)
_vt = tuple((int(x) for x in (_ver.split(".") + ["0", "0", "0"])[:4]))
version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=_vt, prodvers=_vt, mask=0x3F, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0),
    kids=[StringFileInfo([StringTable("040904B0", [
        StringStruct("CompanyName", "Music Downloader"), StringStruct("FileDescription", "Music Downloader"),
        StringStruct("FileVersion", _ver), StringStruct("InternalName", "MusicDownloader"),
        StringStruct("OriginalFilename", "MusicDownloader.exe"), StringStruct("ProductName", "Music Downloader"),
        StringStruct("ProductVersion", _ver)])]), VarFileInfo([VarStruct("Translation", [1033, 1200])])])
VENDOR = ROOT / "vendor"

# yt-dlp / yt-dlp-ejs NO van dentro del PYZ: se cargan desde disco para poder actualizarlos
# (Ajustes > Actualizar yt-dlp) sin recompilar. Se declaran como hiddenimports solo para que
# PyInstaller incluya las dependencias de la biblioteca estándar que usan.
hidden = collect_submodules("yt_dlp") + collect_submodules("yt_dlp_ejs") + collect_submodules("mutagen")
datas = [(str(ROOT / "assets"), "assets"), (str(ROOT / "musicdl" / "locales"), "musicdl/locales")]
datas += collect_data_files("yt_dlp", include_py_files=True)
datas += collect_data_files("yt_dlp_ejs", include_py_files=True)
binaries = [(str(p), "bin") for p in VENDOR.glob("*.exe")] + [(str(p), "bin") for p in VENDOR.glob("*.dll")]

a = Analysis(
    ["run_musicdl.py"], pathex=[str(ROOT)], binaries=binaries, datas=datas, hiddenimports=hidden,
    excludes=["tkinter", "pytest", "yt_dlp_ejs.__pycache__"], noarchive=False,
)
a.pure = [m for m in a.pure if not (m[0] == "yt_dlp" or m[0].startswith("yt_dlp.")
                                    or m[0] == "yt_dlp_ejs" or m[0].startswith("yt_dlp_ejs."))]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MusicDownloader", console=False,
          icon=str(ROOT / "assets" / "icon.ico"), version=version_info, disable_windowed_traceback=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="MusicDownloader")

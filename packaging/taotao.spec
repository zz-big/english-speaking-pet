# What scripts/package.py gives PyInstaller: one folder with two programs, on macOS an app.
import os
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"
LLAMA = Path(os.environ["TAOTAO_LLAMA"])
FFMPEG = os.environ.get("TAOTAO_FFMPEG")
KEPT = ("llama-server", "LICENSE")  # of llama.cpp's programs; its libraries all stay, one for each kind of processor

binaries = [(str(f), "llama") for f in LLAMA.iterdir()
            if f.stem in KEPT or f.suffix in (".dylib", ".dll", ".metal") or ".so" in f.name]
if FFMPEG:
    binaries.append((FFMPEG, "bin"))
    licenses = [f for f in Path(FFMPEG).parent.parent.iterdir() if f.name.startswith(("COPYING", "LICENSE"))]
datas = [(str(ROOT / "pyproject.toml"), "."), (str(ROOT / "data/content.db"), "data"), (str(ROOT / "dictionary/licenses"), "licenses/dictionary"),
         (str(ROOT / "dictionary/LICENSE.md"), "licenses/dictionary"), (str(ROOT / "LICENSE"), "licenses")]
if FFMPEG:
    datas += [(str(f), "licenses/ffmpeg") for f in licenses]
if WINDOWS:
    datas.append((str(ROOT / "scripts/windows/uninstall.ps1"), "scripts/windows"))
else:
    datas.append((str(ROOT / "scripts/uninstall.sh"), "scripts"))
if not sys.platform.startswith("linux"):
    datas += [(str(ROOT / "assets"), "assets"), (str(ROOT / "pet/desktop/web"), "pet/desktop/web")]

a = Analysis([str(ROOT / "packaging/start.py")], pathex=[str(ROOT)], binaries=binaries, datas=datas,
             excludes=["tkinter", "ruff"] + ([] if MAC or WINDOWS else ["webview"]))
pyz = PYZ(a.pure)
icon = str(ROOT / "assets" / ("icon.icns" if MAC else "icon.ico"))
programs = [EXE(pyz, a.scripts, exclude_binaries=True, name="talk", console=True, icon=icon)]
if MAC or WINDOWS:
    programs.insert(0, EXE(pyz, a.scripts, exclude_binaries=True, name="Taotao", console=False, icon=icon))
whole = COLLECT(*programs, a.binaries, a.datas, name="taotao")
if MAC:
    BUNDLE(whole, name="Taotao.app", icon=icon, bundle_identifier="local.taotao",
           version=os.environ["TAOTAO_VERSION"], info_plist={
               "CFBundleDisplayName": "Taotao", "LSUIElement": True, "NSHighResolutionCapable": True,
               "LSApplicationCategoryType": "public.app-category.education",
               "NSMicrophoneUsageDescription": os.environ["TAOTAO_MICROPHONE"]})

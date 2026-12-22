# What packaging/build.py gives PyInstaller: one folder with two programs, on macOS an app.
import os
import sys
import sysconfig
from importlib import metadata
from pathlib import Path

ROOT = Path(SPECPATH).parent
MAC, WINDOWS = sys.platform == "darwin", sys.platform == "win32"
LLAMA = Path(os.environ["TAOTAO_LLAMA"])
FFMPEG = os.environ.get("TAOTAO_FFMPEG")
# Python's own licence: beside its library, on Windows in its folder, or where Debian and Ubuntu put it.
PYTHON = next(f for f in (Path(sysconfig.get_path("stdlib")) / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE.txt",
                          Path("/usr/share/doc/python3.12/copyright")) if f.exists())

# Its libraries all stay, one for each kind of processor.
binaries = [(str(f), "llama") for f in LLAMA.iterdir()
            if f.stem == "llama-server" or f.suffix in (".dylib", ".dll", ".metal") or ".so" in f.name]
if FFMPEG:
    binaries.append((FFMPEG, "bin"))
    licenses = [f for f in Path(FFMPEG).parent.parent.iterdir() if f.name.startswith(("COPYING", "LICENSE"))]
datas = [(str(ROOT / "pyproject.toml"), "."), (str(ROOT / "data/content.db"), "data"),
         (str(ROOT / "dictionary/licenses"), "licenses/dictionary/licenses"),
         (str(ROOT / "dictionary/LICENSE.md"), "licenses/dictionary"),
         (str(ROOT / "LICENSE"), "licenses"), (str(ROOT / "THIRD_PARTY.md"), "licenses"),
         (str(PYTHON), "licenses/python"),
         (str(ROOT / "packaging/llama.cpp-LICENSE"), "licenses/llama.cpp")]  # its Windows archive has none
datas += [(str(f), "licenses/llama.cpp") for f in LLAMA.glob("LICENSE-*")]
for package in metadata.distributions():
    name = package.metadata["Name"]
    datas += [(str(package.locate_file(f)), f"licenses/python/{name}") for f in package.files or ()
              if f.parts[0].endswith(".dist-info") and f.name.upper().startswith(("LICEN", "COPYING", "NOTICE"))]
if FFMPEG:
    datas += [(str(f), "licenses/ffmpeg") for f in licenses]
datas.append((str(ROOT / "packaging" / ("uninstall.ps1" if WINDOWS else "uninstall.sh")), "packaging"))
if not sys.platform.startswith("linux"):
    datas += [(str(ROOT / "assets"), "assets"), (str(ROOT / "pet/desktop/web"), "pet/desktop/web")]

if WINDOWS and (cuda := os.environ.get("TAOTAO_CUDA")):
    datas.extend((str(f), "cuda") for f in Path(cuda).iterdir() if f.name == "llama-server.exe" or f.suffix == ".dll")

a = Analysis([str(ROOT / "packaging/start.py")], pathex=[str(ROOT)], binaries=binaries, datas=datas,
             excludes=["tkinter", "ruff"] + ([] if MAC or WINDOWS else ["webview"]))
pyz = PYZ(a.pure)
icon = str(ROOT / "assets" / ("icon.icns" if MAC else "icon.ico"))
# Windows otherwise reads and writes in its code page, which may have no Chinese; PYTHONUTF8 is not read here.
UTF8 = [("X utf8=1", None, "OPTION")]
programs = [EXE(pyz, a.scripts, UTF8, exclude_binaries=True, name="taotao-cli", console=True, icon=icon)]
if MAC or WINDOWS:
    programs.insert(0, EXE(pyz, a.scripts, UTF8, exclude_binaries=True, name="Taotao", console=False, icon=icon))
whole = COLLECT(*programs, a.binaries, a.datas, name="taotao")
if MAC:
    BUNDLE(whole, name="Taotao.app", icon=icon, bundle_identifier="local.taotao",
           version=os.environ["TAOTAO_VERSION"], info_plist={
               "CFBundleDisplayName": "Taotao", "LSUIElement": True, "NSHighResolutionCapable": True,
               "LSApplicationCategoryType": "public.app-category.education",
               "NSMicrophoneUsageDescription": os.environ["TAOTAO_MICROPHONE"]})

"""Make what a release holds for this system: the app with all it needs, its checksum and the installers.

Run: uv run --group package python scripts/package.py <folder>
"""
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tomllib
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pet.texts import Menu  # noqa: E402

BUILD = ROOT / "build"
LLAMA = "b13368"  # the build llama.cpp 1.2.0 names
LLAMA_AT = "https://github.com/ggml-org/llama.cpp/releases/download"
KINDS = {  # system and processor: llama.cpp's file and its SHA-256
    ("darwin", "arm64"): ("macos-arm64", "macos-arm64.tar.gz",
                          "615d610946ca893197d29d6fe4fced29db4a65aafc06c6883617902cdf8b066c"),
    ("linux", "x86_64"): ("linux-x64", "ubuntu-x64.tar.gz",
                          "20bc773e5520fd593df1cd7f51d9845f4b7e565296fbda940db739727358ba83"),
    ("linux", "aarch64"): ("linux-arm64", "ubuntu-arm64.tar.gz",
                           "d8d87879ea308f4f3e6bfcd2ed2b913e39da20d1da890958607be6aa51494580"),
    ("win32", "AMD64"): ("windows-x64", "win-vulkan-x64.zip",
                         "77549767d85ad0fa04d8c5823394baad7b24ee032e2f444b065c65d51e125a07"),
}


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def llama(name, digest):
    """llama.cpp's own build, downloaded once."""
    name = f"llama-{LLAMA}-bin-{name}"
    packed, folder = BUILD / name, BUILD / "llama"
    if not packed.exists() or sha256(packed) != digest:
        packed.parent.mkdir(exist_ok=True)
        urllib.request.urlretrieve(f"{LLAMA_AT}/{LLAMA}/{name}", packed)
        if sha256(packed) != digest:
            raise SystemExit(f"{name}: sha256 mismatch")
    shutil.rmtree(folder, ignore_errors=True)
    if packed.suffix == ".zip":
        with zipfile.ZipFile(packed) as z:
            z.extractall(folder)
    else:
        with tarfile.open(packed) as t:
            t.extractall(folder, filter="data")
    inside = list(folder.iterdir())
    return inside[0] if len(inside) == 1 else folder


def main(out):
    kind, name, digest = KINDS[sys.platform, platform.machine()]
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    version = project["version"]
    env = {**os.environ, "TAOTAO_LLAMA": str(llama(name, digest)), "TAOTAO_VERSION": version,
           "TAOTAO_MICROPHONE": Menu.microphone}
    if not kind.startswith("linux"):  # typed only there: nothing records
        if not (ffmpeg := shutil.which("ffmpeg")):
            raise SystemExit("ffmpeg is missing")
        env["TAOTAO_FFMPEG"] = str(Path(ffmpeg).resolve())
    subprocess.run([sys.executable, str(ROOT / "scripts/content/build.py")], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN",
                    "--distpath", str(BUILD / "dist"), "--workpath", str(BUILD / "work"),
                    str(ROOT / "packaging/taotao.spec")], check=True, env=env, cwd=ROOT)

    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    made = "Taotao.app" if sys.platform == "darwin" else "taotao"
    base = out / f"taotao-{version}-{kind}"
    packed = Path(shutil.make_archive(str(base), "zip" if sys.platform == "win32" else "gztar", BUILD / "dist", made))
    Path(f"{packed}.sha256").write_text(f"{sha256(packed)}  {packed.name}\n", newline="\n")
    for script in ("install.sh", "windows/install.ps1"):
        text = (ROOT / "scripts" / script).read_text(encoding="utf-8")
        filled = text.replace("__REPO__", project["urls"]["Repository"]).replace("__VERSION__", version)
        (out / Path(script).name).write_text(filled, encoding="utf-8", newline="\n")
    print(packed, f"{packed.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main(*sys.argv[1:])

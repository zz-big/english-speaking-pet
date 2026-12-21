"""Make what a release holds for this system: the app with all it needs, its checksum and the installers.

Run: uv run --group package python packaging/build.py <folder>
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
LLAMA_AT = f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA}/llama-{LLAMA}-bin-"
FFMPEG = ("https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip",
          "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd")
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


def fetch(url, digest):
    """A pinned file, downloaded once and unpacked; returns the folder with what is in it."""
    packed = BUILD / url.rsplit("/", 1)[1]
    folder = BUILD / packed.name.removesuffix(".tar.gz").removesuffix(".zip")
    if not packed.exists() or sha256(packed) != digest:
        packed.parent.mkdir(exist_ok=True)
        urllib.request.urlretrieve(url, packed)
        if sha256(packed) != digest:
            raise SystemExit(f"{packed.name}: sha256 mismatch")
    shutil.rmtree(folder, ignore_errors=True)
    if packed.suffix == ".zip":
        with zipfile.ZipFile(packed) as z:
            z.extractall(folder)
    else:
        with tarfile.open(packed) as t:
            t.extractall(folder, filter="data")
    inside = list(folder.iterdir())
    return inside[0] if len(inside) == 1 else folder


def ffmpeg():
    """This computer's own, which must be a program that can be copied: on Windows package managers put a launcher on
    the path instead, so there a pinned build is fetched."""
    if sys.platform == "win32":
        return fetch(*FFMPEG) / "bin" / "ffmpeg.exe"
    if not (found := shutil.which("ffmpeg")):
        raise SystemExit("ffmpeg is missing")
    return Path(found).resolve()


def check(app):
    """The model server starts from inside the app: a system library missing here would be missing there too."""
    server = next(p for p in app.rglob("llama-server*") if p.stem == "llama-server")
    env = {**os.environ, "LD_LIBRARY_PATH": str(server.parents[1])} if sys.platform == "linux" else None
    done = subprocess.run([str(server), "--version"], env=env, capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"llama-server does not start in the app: {done.stderr.strip()}")


def sign(app):
    """Without an Apple certificate macOS knows an app by its exact contents, and asks for the microphone again after
    every update. This has it known by its name instead."""
    subprocess.run(["codesign", "--force", "--sign", "-", "--requirements",
                    '=designated => identifier "local.taotao"', str(app)], check=True, capture_output=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)


def main(out):
    kind, name, digest = KINDS[sys.platform, platform.machine()]
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    version = project["version"]
    env = {**os.environ, "TAOTAO_LLAMA": str(fetch(LLAMA_AT + name, digest)), "TAOTAO_VERSION": version,
           "TAOTAO_MICROPHONE": Menu.microphone}
    if not kind.startswith("linux"):  # typed only there: nothing records
        env["TAOTAO_FFMPEG"] = str(ffmpeg())
    subprocess.run([sys.executable, str(ROOT / "scripts/content/build.py")], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level", "WARN",
                    "--distpath", str(BUILD / "dist"), "--workpath", str(BUILD / "work"),
                    str(ROOT / "packaging/taotao.spec")], check=True, env=env, cwd=ROOT)

    made = "Taotao.app" if sys.platform == "darwin" else "taotao"
    if sys.platform == "darwin":
        sign(BUILD / "dist" / made)
    check(BUILD / "dist" / made)

    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    base = out / f"taotao-{version}-{kind}"
    packed = Path(shutil.make_archive(str(base), "zip" if sys.platform == "win32" else "gztar", BUILD / "dist", made))
    shutil.rmtree(BUILD / "dist")  # or the computer finds a second Taotao beside the installed one
    Path(f"{packed}.sha256").write_text(f"{sha256(packed)}  {packed.name}\n", newline="\n")
    for script in ("install.sh", "install.ps1"):
        text = (ROOT / "packaging" / script).read_text(encoding="utf-8")
        filled = text.replace("__REPO__", project["urls"]["Repository"]).replace("__VERSION__", version)
        (out / script).write_text(filled, encoding="utf-8", newline="\n")
    print(packed, f"{packed.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main(*sys.argv[1:])

import hashlib
import http.client
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from ..core.ports import DownloadError

# The same files in both; the second for where the first cannot be reached.
SOURCES = {"huggingface": "https://huggingface.co/{repo}/resolve/{revision}/{name}",
           "modelscope": "https://modelscope.cn/models/{repo}/resolve/master/{name}"}
UNREACHABLE = (OSError, http.client.HTTPException)
CHUNK = 1 << 20


@dataclass(frozen=True)
class File:
    path: str  # under models/
    repo: str
    revision: str
    size: int
    sha256: str  # so it does not matter who sent it


ASR = ("ggml-org/Qwen3-ASR-1.7B-GGUF", "3b2c29585c2180452ccb14d3b6b58127f352400d")
LLM = ("unsloth/Qwen3.5-4B-GGUF", "e87f176479d0855a907a41277aca2f8ee7a09523")
LLM_FILE = File("qwen3.5-4b/Qwen3.5-4B-Q4_K_M.gguf", *LLM, 2740937888,
                "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4")
ASR_FILE = File("qwen3-asr-1.7b/Qwen3-ASR-1.7B-Q8_0.gguf", *ASR, 2165035232,
                "cd5f5ce9d7c9c03ff47d54d7f2726e63a39e61e3001640c5d08b6e4d3aed1e6d")
ASR_PROJECTOR = File("qwen3-asr-1.7b/mmproj-Qwen3-ASR-1.7B-Q8_0.gguf", *ASR, 355709376,
                     "24eaf9a96fa94fe36ed0c1de68d44cccdb3f2229ee614e5b1b5bab951bc37883")
FILES = (LLM_FILE, ASR_FILE, ASR_PROJECTOR)


class ModelDownload:
    def __init__(self, folder: Path, wanted, ready=lambda: None):
        """`wanted` are the files the app is to run, of which only the built-in ones can be fetched."""
        self.folder, self.ready = folder, ready
        self.files = [f for f in FILES if folder / f.path in wanted]

    def _absent(self):
        return [f for f in self.files if not (self.folder / f.path).exists()]

    def missing(self):
        return sum(f.size - _size(_part(self.folder / f.path)) for f in self._absent())

    def fetch(self):
        total = sum(f.size for f in self.files)
        have = total - sum(f.size for f in self._absent())
        for f in self._absent():
            for got in self._one(f):
                yield have + got, total
            have += f.size
        self.ready()

    def _one(self, f):
        target = self.folder / f.path
        part = _part(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        problems = []
        for name, url in SOURCES.items():
            try:
                yield from _get(url.format(repo=f.repo, revision=f.revision, name=target.name), part)
            except UNREACHABLE as e:
                problems.append(f"{name}: {e}")
                continue
            if _sha256(part) == f.sha256:
                part.replace(target)
                return
            part.unlink()
            problems.append(f"{name}: sha256 mismatch")
        raise DownloadError("; ".join(problems))


def _part(path):
    return path.with_name(path.name + ".part")


def _size(path):
    return path.stat().st_size if path.exists() else 0


def _get(url, part):
    """Goes on after what `part` has."""
    have = _size(part)
    request = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
    try:
        reply = urllib.request.urlopen(request, timeout=30)
    except urllib.error.HTTPError as e:
        if e.code == 416:  # nothing is missing
            return
        raise
    with reply:
        if reply.status != 206:
            have = 0
        total = have + int(reply.headers.get("Content-Length") or 0)
        with open(part, "ab" if have else "wb") as out:
            while data := reply.read(CHUNK):
                out.write(data)
                have += len(data)
                yield have
    if have < total:
        raise http.client.IncompleteRead(b"", total - have)


def _sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

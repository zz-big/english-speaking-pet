import contextlib
import json
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

from ..core.ports import ModelError
from ..core.process import DETACHED
from ..core.rules import Backend

# As llama-server names devices; its Metal ones were "Metal" before they were "MTL0".
FAMILIES = {"cuda": Backend.CUDA, "vulkan": Backend.VULKAN, "metal": Backend.METAL, "mtl": Backend.METAL}


@dataclass(frozen=True)
class Device:
    backend: Backend
    executable: str
    id: str
    name: str
    memory: int = 0


def devices(executable):
    try:
        result = subprocess.run([executable, "--list-devices"], capture_output=True, encoding="utf-8",
                                errors="replace", timeout=12, **DETACHED)
    except (OSError, subprocess.TimeoutExpired):
        return
    if result.returncode:
        return
    for line in result.stdout.splitlines():
        match = re.match(r"\s*((CUDA|Vulkan|Metal|MTL)\d*): (.+?) \((\d+) MiB", line, re.I)
        if match:
            id, family, name, memory = match.groups()
            yield Device(FAMILIES[family.lower()], executable, id, name, int(memory))


class Hardware:
    def __init__(self, path, cuda, clock):
        self.path, self.cuda, self.clock = path, cuda, clock
        self.lock = threading.Lock()
        self.available = {}
        self.selected = {}
        self.mode = Backend.AUTO
        self.recommended = None
        self.checked = ""
        self.saved = {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self.mode = Backend(data["mode"])
                self.saved = data
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def scan(self, specs, force=False):
        with self.lock:
            if self.available and not force:
                return
            main = shutil.which("llama-server")
            if not main:
                raise ModelError("llama-server not found")
            servers = [main]
            if sys.platform == "win32" and self.cuda.is_file():
                servers.append(str(self.cuda))
            found = {}
            for server in servers:
                for d in devices(server):
                    # Vulkan can report more shared memory on the iGPU than VRAM on the discrete card.
                    if d.backend not in found or self._rank(d) > self._rank(found[d.backend]):
                        found[d.backend] = d
            found[Backend.CPU] = Device(Backend.CPU, main, "none", "CPU")
            self.available = {b: found[b] for b in Backend if b in found}
            self.signature = [[d.id, d.name, d.memory, self._stamp(d.executable)] for d in self.available.values()]
            self.signature += [[str(s.file), self._stamp(s.file)] for s in specs.values() if s.file]
            if Backend.CUDA in found and (smi := shutil.which("nvidia-smi")):
                with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                    driver = subprocess.run([smi, "--query-gpu=driver_version", "--format=csv,noheader"],
                                            capture_output=True, timeout=4, **DETACHED)
                    self.signature.append(driver.stdout.decode("ascii", "replace").strip())
            if not force and self.saved.get("signature") == self.signature:
                self.checked = str(self.saved.get("checked", ""))
                self.recommended = next((b for b in self.available if b == self.saved.get("recommended")), None)
            else:
                self.recommended = None
                self.checked = self.clock.now().astimezone(self.clock.zone()).date().isoformat()
                if not force:
                    with contextlib.suppress(ModelError):
                        self.save()

    @staticmethod
    def _rank(device):
        return ("NVIDIA" in device.name or "Radeon RX" in device.name, device.memory)

    @staticmethod
    def _stamp(path):
        try:
            return Path(path).stat().st_mtime_ns
        except OSError:
            return None

    def save(self):
        data = dict(mode=self.mode, checked=self.checked, signature=self.signature, recommended=self.recommended)
        tmp = self.path.with_suffix(".json.tmp")
        try:
            tmp.write_text(json.dumps(data), encoding="utf-8")
            tmp.replace(self.path)
            self.saved = data
        except OSError as e:
            raise ModelError(str(e)) from e

    def candidates(self):
        preferred = self.mode if self.mode != Backend.AUTO else self.recommended
        if preferred in self.available:
            yield self.available[preferred]
            if preferred == Backend.CPU:
                return
        for backend, device in self.available.items():
            if backend != preferred:
                yield device

import contextlib
import hashlib
import json
import math
import re
import shutil
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..core.ports import ModelError
from ..core.process import DETACHED, machine_info
from ..core.rules import Backend, ModelKind

# As llama-server names devices; its Metal ones were "Metal" before they were "MTL0".
FAMILIES = {"cuda": Backend.CUDA, "vulkan": Backend.VULKAN, "metal": Backend.METAL, "mtl": Backend.METAL}
CACHE_VERSION = 4


class CalibrationBusy(ModelError): ...


@dataclass(frozen=True)
class Device:
    backend: Backend
    executable: str
    id: str
    name: str
    memory: int = 0
    free: int | None = field(default=None, compare=False)

    @property
    def key(self):
        return f"{self.backend}:{self.id}:{self.executable}"


def profile(kinds):
    return "+".join(sorted(kinds))


def device_keys(plan):
    return {kind: device.key if device else None for kind, device in plan.items()}


def devices(executable):
    try:
        result = subprocess.run([executable, "--list-devices"], capture_output=True, encoding="utf-8",
                                errors="replace", timeout=12, **DETACHED)
    except (OSError, subprocess.TimeoutExpired):
        return
    if result.returncode:
        return
    for line in result.stdout.splitlines():
        match = re.match(r"\s*((CUDA|Vulkan|Metal|MTL)\d*): (.+?) \((\d+) MiB(?:, (\d+) MiB free)?", line, re.I)
        if match:
            id, family, name, memory, free = match.groups()
            yield Device(FAMILIES[family.lower()], executable, id, name, int(memory), int(free) if free else None)


def server_version(server):
    try:
        result = subprocess.run([server, "--version"], encoding="utf-8", errors="replace",
                                capture_output=True, timeout=5, **DETACHED)
        return (result.stdout + result.stderr).strip() if not result.returncode else ""
    except (OSError, subprocess.TimeoutExpired):
        return None


def runtime_hashes(server):
    # The installed launcher can be tiny; inference code lives in adjacent native libraries.
    executable = Path(server).absolute()
    binary_dir = executable.parent
    dedicated = binary_dir.name.lower() in {"llama", "cuda"}
    prefixes = ("ggml", "llama", "mtmd", "omp", "gomp", "cudart", "cublas", "cuda", "vulkan", "hip",
                "amdhip", "rocblas", "hipblas", "rocsolver")

    def library(path, all_libraries):
        name = path.name.lower()
        stem = name.removeprefix("lib")
        return (name.endswith((".dll", ".dylib", ".metal", ".so")) or ".so." in name) and \
            (all_libraries or stem.startswith(prefixes)) and path.is_file()

    files = [("server", executable)]
    directories = [("bin", binary_dir)]
    if not dedicated:
        directories += [(name, binary_dir.parent / name) for name in ("lib", "lib64")]
    hashes = {}
    try:
        for label, directory in directories:
            if directory.is_dir():
                files.extend((f"{label}/{p.name}", p) for p in directory.iterdir()
                             if library(p, dedicated and directory == binary_dir))
        result = []
        for label, path in sorted(files):
            resolved = path.resolve()
            if resolved not in hashes:
                with resolved.open("rb") as file:
                    hashes[resolved] = hashlib.file_digest(file, "sha256").hexdigest()
            result.append([label, hashes[resolved]])
        return result
    except (OSError, RuntimeError):
        return None


class Hardware:
    def __init__(self, path, cuda, clock):
        self.path, self.cuda, self.clock = path, cuda, clock
        self.lock = threading.Lock()
        self.available = {}
        self.pool = ()
        self.plans = {}
        self.trials = []
        self.partial = False
        self.retry_after = 0
        self.selected = {}
        self.mode = Backend.AUTO
        self.recommended = None
        self.checked = ""
        self.cacheable = False
        self.upgrade_pending = False
        self.read()

    def read(self):
        self.saved = {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self.mode = Backend(data["mode"])
                self.saved = data
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def scan(self, specs, force=False, refresh=False):
        with self.lock:
            if refresh:
                self.read()
            if self.available and not force:
                if refresh:
                    self._restore(specs)
                return
            main = shutil.which("llama-server")
            if not main:
                raise ModelError("llama-server not found")
            servers = [main]
            if self.cuda and self.cuda.is_file():
                servers.append(str(self.cuda))
            found, pool = {}, []
            for server in servers:
                for d in devices(server):
                    if d not in pool:
                        pool.append(d)
                    # Vulkan can report more shared memory on the iGPU than VRAM on the discrete card.
                    if d.backend not in found or self._rank(d) > self._rank(found[d.backend]):
                        found[d.backend] = d
            found[Backend.CPU] = Device(Backend.CPU, main, "none", "CPU")
            self.available = {b: found[b] for b in Backend if b in found}
            pool.append(found[Backend.CPU])
            self.pool = tuple(sorted(pool, key=lambda d: (list(Backend).index(d.backend),
                                                          not self._rank(d)[0], -d.memory, d.id, d.executable)))
            machine = machine_info()
            models = [[str(k), s.device, s.api, [[str(p), self._stamp(p)] for p in (s.file, s.projector) if p]]
                      for k, s in sorted(specs.items()) if s.file]
            self.signature = [CACHE_VERSION, machine, [[d.key, d.name, d.memory] for d in self.pool], models]
            self.legacy_signature = [3, machine,
                                     [[d.key, d.name, d.memory, self._stamp(d.executable)] for d in self.pool], models]
            self.cacheable = True
            for server in servers:
                version = server_version(server)
                hashes = runtime_hashes(server)
                self.cacheable &= hashes is not None
                self.signature.append([server, version, hashes])
                if version is not None:
                    self.legacy_signature.append([server, version])
            if any("NVIDIA" in d.name.upper() for d in self.pool) and (smi := shutil.which("nvidia-smi")):
                with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                    driver = subprocess.run([smi, "--query-gpu=driver_version", "--format=csv,noheader"],
                                            capture_output=True, timeout=4, **DETACHED)
                    version = driver.stdout.decode("ascii", "replace").strip()
                    self.signature.append(version)
                    self.legacy_signature.append(version)
            self._restore(specs)

    def _restore(self, specs):
        saved_signature = self.saved.get("signature")
        self.upgrade_pending = self.cacheable and saved_signature == self.legacy_signature
        data = self.saved if self.cacheable and (saved_signature == self.signature or self.upgrade_pending) else {}
        today = self.clock.now().astimezone(self.clock.zone()).date().isoformat()
        self.checked = str(data.get("checked", today))
        self.plans = self._restore_plans(data.get("plans"), specs)
        trials = data.get("trials")
        self.trials = [r for r in trials if isinstance(r, dict)] if isinstance(trials, list) else []
        self.partial = data.get("partial") is True
        retry = data.get("retry_after")
        self.retry_after = retry if isinstance(retry, (int, float)) and math.isfinite(retry) else 0
        self.recommended = next((b for b in self.available if b == data.get("recommended")), None)

    def _restore_plans(self, saved, specs):
        by_key = {d.key: d for d in self.pool}
        plans = {}
        if not isinstance(saved, dict):
            return plans
        for name, raw in saved.items():
            if not isinstance(raw, dict) or not raw or profile(raw) != name:
                continue
            try:
                plan = {ModelKind(k): by_key[v] if v is not None else None for k, v in raw.items()}
                if all(specs[k].file and bool(specs[k].device) == (d is None) for k, d in plan.items()):
                    plans[name] = plan
            except (KeyError, TypeError, ValueError):
                continue
        return plans

    def free_memory(self):
        executables = {d.executable for d in self.pool if d.backend != Backend.CPU}
        return {d.key: d.free for executable in executables for d in devices(executable) if d.free is not None}

    def settle(self, baseline, cancel, deadline):
        if not baseline:
            return
        end = min(deadline, time.monotonic() + 8)
        # WDDM and other drivers can reclaim buffers after the process has exited.
        while time.monotonic() < end and not cancel.wait(1.5):
            current = self.free_memory()
            if all(current.get(key, 0) >= free - max(256, free // 20) for key, free in baseline.items()):
                return
        raise CalibrationBusy("GPU memory is still occupied after the previous calibration trial")

    @staticmethod
    def _rank(device):
        return ("NVIDIA" in device.name or "Radeon RX" in device.name, device.memory)

    @staticmethod
    def _stamp(path):
        try:
            stat = Path(path).stat()
            return [stat.st_size, stat.st_mtime_ns]
        except OSError:
            return None

    def save(self, **changes):
        plans = changes.pop("plans", self.plans)
        plans = {name: device_keys(plan) for name, plan in plans.items()}
        data = dict(mode=self.mode, checked=self.checked, signature=self.signature, recommended=self.recommended,
                    plans=plans, trials=self.trials, partial=self.partial, retry_after=self.retry_after)
        data.update(changes)
        tmp = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent, delete=False) as file:
                tmp = Path(file.name)
                json.dump(data, file, ensure_ascii=False, indent=2)
            tmp.replace(self.path)
            self.saved = data
            self.upgrade_pending = False
        except OSError as e:
            raise ModelError(str(e)) from e
        finally:
            if tmp is not None:
                with contextlib.suppress(OSError):
                    tmp.unlink(missing_ok=True)

    def set_mode(self, mode):
        self.save(mode=mode)
        self.mode = mode

    def record(self, winners, trials, partial=True):
        device = winners.get(profile([ModelKind.LLM]), {}).get(ModelKind.LLM)
        recommended = device.backend if device else None
        checked = self.clock.now().astimezone(self.clock.zone()).date().isoformat()
        trials = trials.copy()
        self.save(plans=winners, trials=trials, checked=checked, recommended=recommended,
                  partial=partial, retry_after=0)
        self.plans, self.trials = winners.copy(), trials
        self.recommended, self.checked = recommended, checked
        self.partial, self.retry_after = partial, 0

    def defer_retry(self, seconds):
        retry = self.clock.now().timestamp() + seconds
        self.save(retry_after=retry)
        self.retry_after = retry

    def preferred(self, kind, kinds):
        if self.mode != Backend.AUTO:
            return self.available.get(self.mode)
        return self.plans.get(profile(kinds), {}).get(kind)

    def invalidate(self, kinds):
        name = profile(kinds)
        self.plans.pop(name, None)
        self.trials = [t for t in self.trials if t.get("profile") != name]
        with contextlib.suppress(ModelError):
            self.save()

    def candidates(self, kind=None, kinds=()):
        selected = self.preferred(kind, kinds) if kind else None
        if selected:
            yield selected
        preferred = self.mode if self.mode != Backend.AUTO else self.recommended
        if preferred in self.available:
            if self.available[preferred] != selected:
                yield self.available[preferred]
            if self.mode == Backend.CPU:
                return
        for device in self.pool:
            if device != selected and device != self.available.get(preferred):
                yield device

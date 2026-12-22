"""Audio stays in memory, never on disk."""
import contextlib
import shlex
import subprocess
import threading

import numpy as np

from ..core.ports import SAMPLE_RATE as RATE
from ..core.ports import MicrophoneError
from ..core.process import DETACHED

AVFOUNDATION = ["-f", "avfoundation", "-i", ":default"]  # macOS
CALIBRATION_LINES = ("I take the bus to work every day.", "She is going to meet her friends after work.",
                     "Could you tell me where the nearest station is?", "We had breakfast before leaving home.")


class FfmpegMicrophone:
    def __init__(self, input="", find=lambda: AVFOUNDATION):
        """`input` is ffmpeg's arguments for the microphone; empty: what `find` returns, asked at the first
        recording and again once that one is gone."""
        self.given, self._find, self._found = shlex.split(input), find, None

    def start(self):
        if self.given:
            return Recording(self.given)
        if self._found:
            with contextlib.suppress(MicrophoneError):
                return Recording(self._found)
        self._found = self._find()
        return Recording(self._found)

    @staticmethod
    def quality(samples):
        return quality(samples)


class Recording:
    def __init__(self, source):
        try:
            self._proc = subprocess.Popen(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", *source, "-ac", "1", "-ar", str(RATE),
                 "-f", "s16le", "-flush_packets", "1", "pipe:1"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **DETACHED)
        except OSError as e:  # not installed, or gone since setup
            raise MicrophoneError(f"ffmpeg: {e}") from e
        self._chunks = []
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()
        self._ready.wait(15)
        if not self._chunks:
            self._proc.kill()
            error = self._proc.stderr.read().decode(errors="replace").strip()
            self._end()
            raise MicrophoneError(error)

    def _read(self):
        while chunk := self._proc.stdout.read1(4096):
            self._chunks.append(chunk)
            self._ready.set()
        self._ready.set()

    def stop(self):
        # Not communicate(): it would compete with the reader thread for stdout.
        try:
            self._proc.stdin.write(b"q")
            self._proc.stdin.close()
        except OSError:
            pass  # ffmpeg already ended
        try:
            self._proc.wait(3)
        except subprocess.TimeoutExpired:
            self._proc.kill()
        return self._end()

    def cancel(self):
        self._proc.kill()
        self._end()

    def _end(self):
        """However a recording ends: ffmpeg reaped, the reader done, every pipe closed."""
        self._proc.wait()
        self._thread.join(3)
        for pipe in (self._proc.stdin, self._proc.stdout, self._proc.stderr):
            with contextlib.suppress(OSError):
                pipe.close()
        data = b"".join(self._chunks)
        return np.frombuffer(data[:len(data) // 2 * 2], np.int16)


def quality(samples):
    n = RATE // 50
    if len(samples) < n * 10:
        return 0.0, 0.0
    frames = samples[:len(samples) // n * n].reshape(-1, n).astype(np.float64) / 32768
    db = 10 * np.log10((frames ** 2).mean(axis=1) + 1e-9)
    noise = np.percentile(db, 10)
    # A short answer can occupy less than 5% of a long recording.
    speech = np.partition(db, -5)[-5]
    if speech < -60:
        return 0.0, 0.0
    # Count softer syllables and bridge brief gaps within words, but ignore isolated clicks.
    active = np.flatnonzero(db > max(noise + 4, -65))
    if len(active) < 6:
        return 0.0, 0.0
    gaps = np.diff(active) - 1
    frames_spoken = len(active) + gaps[gaps <= 5].sum()
    return float(frames_spoken * 0.02), float(speech - noise)

"""Audio stays in memory, never on disk."""
import contextlib
import queue
import shlex
import subprocess
import threading

import numpy as np

from ..core.ports import SAMPLE_RATE as RATE
from ..core.ports import MicrophoneError


class FfmpegMicrophone:
    def __init__(self, input="-f avfoundation -i :default"):
        self.input = input

    def start(self):
        return Recording(shlex.split(self.input))

    @staticmethod
    def quality(samples):
        return quality(samples)


class Recording:
    def __init__(self, source):
        try:
            self._proc = subprocess.Popen(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", *source, "-ac", "1", "-ar", str(RATE),
                 "-f", "s16le", "-flush_packets", "1", "pipe:1"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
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
    noise, speech = np.percentile(db, 10), np.percentile(db, 95)
    if speech < -50:
        return 0.0, 0.0
    return float((db > noise + 8).sum() * 0.02), float(speech - noise)


class SayVoice:
    def __init__(self, rate=165, mute=False, voice="Samantha"):
        self.rate, self.mute, self.voice = rate, mute, voice
        self._queue = queue.Queue()
        self._lock = threading.Lock()
        self._proc = None
        self._turn = 0
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        while True:
            turn, text = self._queue.get()
            try:
                with self._lock:
                    if turn != self._turn:
                        continue
                    if self.mute:
                        continue
                    try:
                        self._proc = subprocess.Popen(["say", "-v", self.voice, "-r", str(self.rate), "--", text],
                                                      stdin=subprocess.DEVNULL, start_new_session=True)
                    except OSError:  # this line goes unspoken; the thread lives on for the next one
                        continue
                self._proc.wait()
            finally:
                self._queue.task_done()

    def say(self, text):
        if text.strip():
            self._queue.put((self._turn, text.strip()))

    def stop(self):
        with self._lock:
            self._turn += 1
            if self._proc and self._proc.poll() is None:
                self._proc.kill()

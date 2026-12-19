"""Microphone through ffmpeg and speech through macOS say. Audio stays in memory, never on disk.

Implements ports.Microphone and ports.Voice.
"""
import io
import queue
import shlex
import subprocess
import threading
import wave

import numpy as np

from ..core.ports import MicrophoneError

RATE = 16000


class FfmpegMicrophone:
    """`input` holds ffmpeg's input arguments; tests point it at a wav file instead of the microphone."""

    def __init__(self, input="-f avfoundation -i :default"):
        self.input = input

    def start(self):
        return Recording(shlex.split(self.input))

    @staticmethod
    def quality(samples):
        return quality(samples)


class Recording:
    """Records from construction until stop()."""

    def __init__(self, source):
        self._proc = subprocess.Popen(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", *source, "-ac", "1", "-ar", str(RATE),
             "-f", "s16le", "-flush_packets", "1", "pipe:1"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
        self._chunks = []
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()
        self._ready.wait(15)
        if not self._chunks:
            self._proc.kill()
            error = self._proc.stderr.read().decode(errors="replace").strip()
            raise MicrophoneError(error)

    def _read(self):
        while chunk := self._proc.stdout.read1(4096):
            self._chunks.append(chunk)
            self._ready.set()
        self._ready.set()

    def stop(self):
        """Return the samples as int16."""
        # Not communicate(): it would compete with the reader thread for stdout.
        try:
            self._proc.stdin.write(b"q")
            self._proc.stdin.close()
        except OSError:
            pass  # ffmpeg already ended
        try:
            self._proc.wait(3)
        except subprocess.TimeoutExpired:
            self.cancel()
        self._thread.join(3)
        data = b"".join(self._chunks)
        return np.frombuffer(data[:len(data) // 2 * 2], np.int16)

    def cancel(self):
        self._proc.kill()
        self._proc.wait()


def wav_bytes(samples):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples.tobytes())
    return buf.getvalue()


def quality(samples):
    """Return (seconds of speech, dB between speech and background)."""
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
    """Speaks queued sentences with a macOS voice; stop() interrupts at once."""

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
                    self._proc = subprocess.Popen(["say", "-v", self.voice, "-r", str(self.rate), "--", text],
                                                  stdin=subprocess.DEVNULL, start_new_session=True)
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

    def wait(self):
        self._queue.join()

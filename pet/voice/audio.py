"""Audio stays in memory, never on disk."""
import base64
import contextlib
import math
import queue
import re
import shlex
import struct
import subprocess
import threading
import time

import numpy as np

from .waveout import RATE as SPEECH_RATE, WaveOut
from ..core.ports import SAMPLE_RATE as RATE
from ..core.ports import WORDS_A_MINUTE, MicrophoneError
from ..core.process import DETACHED

DSHOW_BUFFER = "50"  # milliseconds; left to the device, often 500: that much later to start


class FfmpegMicrophone:
    def __init__(self, input):
        """input is ffmpeg's arguments for the microphone; empty: the first DirectShow microphone (Windows has no
        default device to name)."""
        self.source = shlex.split(input) if input else None

    def start(self):
        if self.source is None:
            self.source = ["-f", "dshow", "-audio_buffer_size", DSHOW_BUFFER, "-i", f"audio={first_dshow_microphone()}"]
        return Recording(self.source)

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


def first_dshow_microphone():
    try:
        listed = subprocess.run(["ffmpeg", "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
                                capture_output=True, timeout=15, **DETACHED)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise MicrophoneError(f"ffmpeg: {e}") from e
    if not (names := dshow_microphones(listed.stderr.decode(errors="replace"))):
        raise MicrophoneError("ffmpeg lists no DirectShow microphone")
    return names[0]


DSHOW_AUDIO = re.compile(r'"([^"]+)"\s*\(audio\)')
DSHOW_NAME = re.compile(r'\]\s+"([^"]+)"')


def dshow_microphones(listing):
    """The audio devices in what `ffmpeg -list_devices true -f dshow` writes."""
    if names := DSHOW_AUDIO.findall(listing):
        return names
    # Before ffmpeg 5 each device was not marked; audio devices followed a heading of their own.
    _, _, audio = listing.partition("DirectShow audio devices")
    return [m.group(1) for line in audio.splitlines() if "Alternative name" not in line
            and (m := DSHOW_NAME.search(line))]


class Speaker:
    """Says one line at a time on a worker thread; stop() cuts the line being said and drops the ones waiting."""

    def __init__(self, rate=WORDS_A_MINUTE, mute=False):
        self.rate, self.mute = rate, mute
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
                        self._proc = self._start(text)
                    except OSError:  # this line goes unspoken; the thread lives on for the next one
                        continue
                self._proc.wait()
            finally:
                self._queue.task_done()

    def prepare(self, visible, warm=False):
        if not visible:
            self.stop()

    def close(self):
        self.stop()

    def _start(self, text) -> subprocess.Popen:
        raise NotImplementedError

    def say(self, text):
        if text.strip():
            self._queue.put((self._turn, text.strip()))

    def speaking(self):
        return self._queue.unfinished_tasks > 0

    def stop(self):
        with self._lock:
            self._turn += 1
            if self._proc and self._proc.poll() is None:
                self._proc.kill()


class SayVoice(Speaker):
    def __init__(self, rate=WORDS_A_MINUTE, mute=False, voice="Samantha"):
        self.voice = voice
        super().__init__(rate, mute)

    def _start(self, text):
        return subprocess.Popen(["say", "-v", self.voice, "-r", str(self.rate), "--", text],
                                stdin=subprocess.DEVNULL, **DETACHED)


SAPI = """
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$en = $s.GetInstalledVoices() | ForEach-Object VoiceInfo | Where-Object { $_.Culture.Name -like 'en-*' }
if ($en) { $s.SelectVoice(@($en)[0].Name) }
try { [Console]::InputEncoding = New-Object System.Text.UTF8Encoding $false } catch {}
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(
    SPEECH_RATE, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
    [System.Speech.AudioFormat.AudioChannel]::Mono)
$out = [System.IO.BinaryWriter]::new([Console]::OpenStandardOutput())
while ($null -ne ($line = [Console]::In.ReadLine())) {
    $rate, $text = $line -split "`t", 2
    $buffer = [System.IO.MemoryStream]::new()
    try {
        $s.Rate = [int]$rate
        $s.SetOutputToAudioStream($buffer, $format)
        $s.Speak($text)
        $s.SetOutputToNull()
        $out.Write([int]$buffer.Length)
        $out.Write($buffer.ToArray())
    } catch {
        $out.Write([int]0)
    } finally {
        $buffer.Dispose()
        $out.Flush()
    }
}
$s.Dispose()
""".replace("SPEECH_RATE", str(SPEECH_RATE))


def speech_audio(pcm):
    # SAPI pads individual utterances with silence. Keep a short break at a sentence boundary.
    samples = np.frombuffer(pcm, dtype=np.int16)
    sound = np.flatnonzero((samples > 32) | (samples < -32))
    if not len(sound):
        return b""
    start = max(0, sound[0] - SPEECH_RATE // 40)
    return samples[start:sound[-1] + SPEECH_RATE // 8].tobytes()


SPEECH_IDLE = 30
_WARM = object()
_RELEASE = object()


class SapiVoice:
    def __init__(self, rate=WORDS_A_MINUTE, mute=False):
        self.rate, self.mute = rate, mute
        self._lock = threading.Lock()
        self._turn = self._pending = 0
        self._proc = self._output = None
        self._closed = self._hidden = False
        self._queue = queue.Queue()
        if not mute:
            self._worker = threading.Thread(target=self._work, daemon=True)
            self._worker.start()

    def _engine(self):
        with self._lock:
            if self._closed:
                raise OSError("speaker closed")
            if self._proc is None:
                script = base64.b64encode(SAPI.encode("utf-16-le")).decode()
                self._proc = subprocess.Popen(
                    ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", script],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **DETACHED)
            return self._proc

    def _discard(self):
        with self._lock:
            proc, self._proc = self._proc, None
        if proc:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            proc.stdout.close()
            with contextlib.suppress(OSError):
                proc.stdin.close()

    def _synthesize(self, rate, text):
        proc = self._engine()
        proc.stdin.write(f"{rate}\t{text}\n".encode())
        proc.stdin.flush()
        size, = struct.unpack("<I", proc.stdout.read(4))
        pcm = proc.stdout.read(size)
        if len(pcm) != size or size % 2:
            raise OSError("incomplete speech")
        return speech_audio(pcm)

    def prepare(self, visible, warm=True):
        with self._lock:
            self._hidden = not visible
            if self._closed or self.mute:
                return
            if not visible:
                self._interrupt()
                self._queue.put(_RELEASE)
            elif warm:
                self._queue.put(_WARM)

    def _work(self):
        while True:
            deadline = time.monotonic() + SPEECH_IDLE
            while True:
                timeout = max(0, deadline - time.monotonic()) if self._proc else None
                if self._output:
                    timeout = min(5, timeout) if timeout is not None else 5
                try:
                    line = self._queue.get(timeout=timeout)
                    break
                except queue.Empty:
                    with self._lock:
                        if self._output:
                            if self._output.playing():
                                deadline = time.monotonic() + SPEECH_IDLE
                                continue
                            self._output.close()
                            self._output = None
                    if time.monotonic() >= deadline:
                        self._discard()
            if line is None:
                self._queue.task_done()
                break
            if line is _WARM or line is _RELEASE:
                if line is _WARM:
                    with contextlib.suppress(OSError):
                        self._engine()
                else:
                    with self._lock:
                        if self._output:
                            self._output.close()
                            self._output = None
                    self._discard()
                self._queue.task_done()
                continue
            turn, rate, text = line
            try:
                if turn != self._turn:
                    continue
                try:
                    pcm = self._synthesize(rate, text)
                except (OSError, struct.error):
                    self._discard()
                    continue
                with self._lock:
                    if pcm and turn == self._turn:
                        try:
                            if not self._output:
                                self._output = WaveOut()
                            self._output.write(pcm)
                        except OSError:
                            if self._output:
                                self._output.close()
                                self._output = None
            finally:
                with self._lock:
                    if turn == self._turn:
                        self._pending -= 1
                self._queue.task_done()
        self._discard()

    def say(self, text):
        text = " ".join(text.split())
        with self._lock:
            if text and not self.mute and not self._closed and not self._hidden:
                self._pending += 1
                self._queue.put((self._turn, sapi_rate(self.rate), text))

    def speaking(self):
        with self._lock:
            return bool(self._pending or self._output and self._output.playing())

    def _interrupt(self):
        self._turn += 1
        self._pending = 0
        if self._output:
            self._output.stop()

    def stop(self):
        with self._lock:
            self._interrupt()

    def close(self):
        with self._lock:
            if self.mute or self._closed:
                return
            self._closed = True
            self._turn += 1
            self._pending = 0
            if self._output:
                self._output.close()
                self._output = None
            if self._proc and self._proc.poll() is None:
                self._proc.kill()
            self._queue.put(None)
        self._worker.join(3)


def sapi_rate(words_a_minute):
    """SAPI's rate runs from -10 (a third of normal speed) to 10 (three times), evenly in log scale; 0 is taken to be
    the normal speed."""
    return max(-10, min(10, round(10 * math.log(words_a_minute / WORDS_A_MINUTE, 3))))

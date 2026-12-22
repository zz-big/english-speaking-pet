import base64
import contextlib
import math
import queue
import struct
import subprocess
import threading
import time

import numpy as np

from .waveout import RATE as SPEECH_RATE, WaveOut
from .audio import CALIBRATION_LINES
from ..core.ports import SAMPLE_RATE, WORDS_A_MINUTE
from ..core.process import DETACHED

SPEECH_IDLE = 30  # seconds
_WARM = object()
_RELEASE = object()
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


def calibration_audio(cancelled=lambda: False):
    if cancelled():
        return ()
    script = base64.b64encode(SAPI.encode("utf-16-le")).decode()
    try:
        result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", script],
                                input="".join(f"0\t{line}\n" for line in CALIBRATION_LINES).encode(),
                                capture_output=True, timeout=15, check=True, **DETACHED)
        samples, offset = [], 0
        for _ in CALIBRATION_LINES:
            size, = struct.unpack_from("<I", result.stdout, offset)
            start = offset + 4
            pcm = np.frombuffer(speech_audio(result.stdout[start:start + size]), dtype=np.int16)
            if not len(pcm):
                return ()
            at = np.arange(len(pcm) * SAMPLE_RATE // SPEECH_RATE) * SPEECH_RATE / SAMPLE_RATE
            samples.append(np.interp(at, np.arange(len(pcm)), pcm).astype(np.int16))
            offset = start + size
        return tuple(samples)
    except (OSError, ValueError, struct.error, subprocess.SubprocessError):
        return ()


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

    def prepare(self, visible, warm):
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

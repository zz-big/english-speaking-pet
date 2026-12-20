import time

from ..core.ports import Heard, MicrophoneError, ModelError, Models, Microphone, Problem
from ..core.rules import Language

SHORTEST = 0.3  # seconds
NOISY = 20  # dB, signal to noise


class Ear:
    def __init__(self, models: Models, mic: Microphone):
        self.models, self.mic = models, mic
        self.warned_noise = False

    def listen(self, wait, chinese=False) -> Heard:
        """Records until `wait` returns; if it raises, the recording is dropped."""
        try:
            self.models.ensure()  # before recording, so the answer is not kept waiting for a model to load
        except ModelError:
            return Heard(problem=Problem.NO_MODEL)
        try:
            recording = self.mic.start()
        except MicrophoneError as e:
            return Heard(problem=Problem.NO_MICROPHONE, detail=str(e))
        try:
            wait()
        except BaseException:
            recording.cancel()
            raise
        return self._heard(recording, chinese)

    def _heard(self, recording, chinese) -> Heard:
        released_at = time.perf_counter()
        samples = recording.stop()
        seconds, snr = self.mic.quality(samples)
        if seconds < SHORTEST:
            return Heard(problem=Problem.NOT_HEARD, released_at=released_at)
        noisy = snr < NOISY and not self.warned_noise
        self.warned_noise = self.warned_noise or noisy
        t = time.perf_counter()
        try:
            text = self.models.transcribe(samples, Language.CHINESE if chinese else Language.ENGLISH)
        except ModelError:
            return Heard(problem=Problem.NO_MODEL, noisy=noisy, released_at=released_at)
        asr_ms = round((time.perf_counter() - t) * 1000)
        return Heard(text=text or None, problem=None if text else Problem.NOT_HEARD, noisy=noisy, asr_ms=asr_ms,
                     released_at=released_at)

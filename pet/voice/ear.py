import time
from dataclasses import dataclass

from ..core.ports import MicrophoneError, ModelError, Models, Microphone, Problem
from ..core.rules import Language

SHORTEST = 0.3  # seconds
NOISY = 20  # dB, signal to noise


@dataclass(frozen=True)
class Heard:
    text: str | None = None
    problem: Problem | None = None
    detail: str = ""
    noisy: bool = False


class Ear:
    def __init__(self, models: Models, mic: Microphone):
        self.models, self.mic = models, mic
        self.warned_noise = False
        self.released_at = self.asr_ms = None

    def begin(self):
        try:
            self.models.ensure()  # before recording, so the answer is not kept waiting for a model to load
        except ModelError:
            return Heard(problem=Problem.NO_MODEL)
        try:
            return self.mic.start()
        except MicrophoneError as e:
            return Heard(problem=Problem.NO_MICROPHONE, detail=str(e))

    def end(self, recording, chinese=False) -> Heard:
        self.released_at = time.perf_counter()
        samples = recording.stop()
        seconds, snr = self.mic.quality(samples)
        if seconds < SHORTEST:
            return Heard(problem=Problem.NOT_HEARD)
        noisy = snr < NOISY and not self.warned_noise
        self.warned_noise = self.warned_noise or noisy
        t = time.perf_counter()
        try:
            text = self.models.transcribe(samples, Language.CHINESE if chinese else Language.ENGLISH)
        except ModelError:
            return Heard(problem=Problem.NO_MODEL, noisy=noisy)
        self.asr_ms = round((time.perf_counter() - t) * 1000)
        return Heard(text=text, noisy=noisy) if text else Heard(problem=Problem.NOT_HEARD, noisy=noisy)

"""Listening: one recording turned into text. The interface decides when the learner starts and stops talking."""
import time
from dataclasses import dataclass

from ..core.ports import MicrophoneError, ModelError, Models, Microphone

SHORTEST = 0.3  # seconds: anything shorter was not speech
NOISY = 20  # signal to noise below this, in dB, is worth a word, once


@dataclass(frozen=True)
class Heard:
    """What came of a recording: the text, or the problem that stopped it.
    problem: no_model, no_microphone or not_heard; detail: what the microphone said went wrong."""
    text: str | None = None
    problem: str | None = None
    detail: str = ""
    noisy: bool = False  # the first noisy recording of the sitting


class Ear:
    def __init__(self, models: Models, mic: Microphone):
        self.models, self.mic = models, mic
        self.warned_noise = False
        self.released_at = self.asr_ms = None  # when the learner stopped talking; how long recognition took

    def begin(self):
        """Start recording: a recording to end(), or a Heard with the problem that stopped it."""
        try:
            self.models.ensure()  # before recording, so the answer is not kept waiting for a model to load
        except ModelError:
            return Heard(problem="no_model")
        try:
            return self.mic.start()
        except MicrophoneError as e:
            return Heard(problem="no_microphone", detail=str(e))

    def end(self, recording, chinese=False) -> Heard:
        """Stop recording and recognise it; English unless `chinese`."""
        self.released_at = time.perf_counter()
        samples = recording.stop()
        seconds, snr = self.mic.quality(samples)
        if seconds < SHORTEST:
            return Heard(problem="not_heard")
        noisy = snr < NOISY and not self.warned_noise
        self.warned_noise = self.warned_noise or noisy
        t = time.perf_counter()
        try:
            text = self.models.transcribe(samples, "Chinese") if chinese else self.models.transcribe(samples)
        except ModelError:
            return Heard(problem="no_model", noisy=noisy)
        self.asr_ms = round((time.perf_counter() - t) * 1000)
        return Heard(text=text, noisy=noisy) if text else Heard(problem="not_heard", noisy=noisy)

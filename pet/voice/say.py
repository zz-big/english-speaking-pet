import subprocess
import tempfile
from pathlib import Path

import numpy as np

from .audio import CALIBRATION_LINES
from .speaker import Speaker
from ..core.ports import SAMPLE_RATE, WORDS_A_MINUTE
from ..core.process import DETACHED


class SayVoice(Speaker):
    def __init__(self, rate=WORDS_A_MINUTE, mute=False, voice="Samantha"):
        self.voice = voice
        super().__init__(rate, mute)

    def _start(self, text):
        return subprocess.Popen(["say", "-v", self.voice, "-r", str(self.rate), "--", text],
                                stdin=subprocess.DEVNULL, **DETACHED)


def calibration_audio():
    try:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.aiff"
            samples = []
            for line in CALIBRATION_LINES:
                subprocess.run(["say", "-v", "Samantha", "-o", path, "--", line], check=True, timeout=10, **DETACHED)
                pcm = subprocess.check_output(["ffmpeg", "-loglevel", "error", "-i", path, "-ac", "1", "-ar",
                                               str(SAMPLE_RATE), "-f", "s16le", "pipe:1"], timeout=5, **DETACHED)
                samples.append(np.frombuffer(pcm, dtype=np.int16))
            return tuple(samples)
    except (OSError, ValueError, subprocess.SubprocessError):
        return ()

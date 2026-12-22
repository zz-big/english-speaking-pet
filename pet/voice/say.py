import subprocess

from .speaker import Speaker
from ..core.ports import WORDS_A_MINUTE
from ..core.process import DETACHED


class SayVoice(Speaker):
    def __init__(self, rate=WORDS_A_MINUTE, mute=False, voice="Samantha"):
        self.voice = voice
        super().__init__(rate, mute)

    def _start(self, text):
        return subprocess.Popen(["say", "-v", self.voice, "-r", str(self.rate), "--", text],
                                stdin=subprocess.DEVNULL, **DETACHED)

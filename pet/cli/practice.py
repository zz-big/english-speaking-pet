import time
from dataclasses import dataclass

from . import answer, screens, ui
from .answer import Quit
from ..core.model import Item
from ..core.ports import Voice
from ..core.rules import EntryKind
from ..sessions.rounds import Round
from .ear import Ear
from .view import Screen

HEARD_OUT = 5  # seconds, at most
LISTEN_STEP = 0.05


@dataclass
class Practice:
    ear: Ear | None
    speaker: Voice
    silent: bool
    speaks: bool = True  # False: nothing is said aloud here, so nothing to hear again
    title: str = ""
    progress: tuple[int, int] | None = None
    round: Round | None = None

    def play(self, item: Item, asked=False, phrase=False):
        self.speaker.stop()
        if asked or not self.silent:
            self.speaker.say(item.use_en if phrase and item.kind == EntryKind.WORD else item.en)

    def key(self, labels=None, item=None, phrase=False, back=True):
        replay = (lambda: self.play(item, asked=True, phrase=phrase)) if item and self.speaks else None
        return answer.key(labels, replay, back)

    def screen(self, *body, labels=None):
        return Screen(self.title, body, labels or {}, self.progress)

    def heard_out(self):
        """The last answer's example is heard to its end before the next item shows; any key goes on at once."""
        end = time.monotonic() + HEARD_OUT
        while self.speaker.speaking() and time.monotonic() < end:
            if not ui.TTY:
                time.sleep(LISTEN_STEP)
            elif (k := ui.key(timeout=LISTEN_STEP, echo=False)) == "esc":
                raise Quit
            elif k is not None:
                break

    def rest(self, seconds):
        if ui.key(timeout=seconds, echo=False) == "esc":
            raise Quit

    def after_wrong(self, item: Item):
        ui.show(*screens.correct_answer(item, self.round.confusions(item)))
        self.play(item, phrase=True)

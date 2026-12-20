from dataclasses import dataclass

from . import answer, screens, ui
from .answer import Quit
from ..core.model import Item
from ..core.ports import Voice
from ..core.rules import EntryKind
from ..sessions.rounds import Round
from .ear import Ear
from .view import Screen


@dataclass
class Practice:
    ear: Ear | None
    speaker: Voice
    silent: bool
    title: str = ""
    progress: tuple[int, int] | None = None
    round: Round | None = None

    def play(self, item: Item, asked=False, phrase=False):
        self.speaker.stop()
        if asked or not self.silent:
            self.speaker.say(item.use_en if phrase and item.kind == EntryKind.WORD else item.en)

    def key(self, labels=None, item=None, phrase=False, back=True):
        replay = (lambda: self.play(item, asked=True, phrase=phrase)) if item else None
        return answer.key(labels, replay, back)

    def screen(self, *body, labels=None):
        return Screen(self.title, body, labels or {}, self.progress)

    def rest(self, seconds):
        if ui.key(timeout=seconds, echo=False) == "esc":
            raise Quit

    def after_wrong(self, item: Item):
        ui.show(*screens.correct_answer(item, self.round.confusions(item)))
        self.play(item, phrase=True)

"""What an exercise view works with: the ear, the voice, and the round it is part of.

The drill builds one per sitting and hands it to every view; views need nothing else.
"""
from dataclasses import dataclass

from . import answer, screens, ui
from .answer import Quit
from ..core.model import Item
from ..core.ports import Voice
from ..sessions.rounds import Round
from .ear import Ear
from .view import Screen


@dataclass
class Practice:
    ear: Ear | None
    speaker: Voice
    silent: bool
    title: str = ""  # the round in progress
    progress: tuple[int, int] | None = None
    round: Round | None = None

    def play(self, item: Item, asked=False, phrase=False):
        """Read what is on screen: a word by itself, or with `phrase` the sentence it is practised in.
        In silent mode it is only read aloud when asked for."""
        self.speaker.stop()
        if asked or not self.silent:
            self.speaker.say(item.use_en if phrase and item.kind == "word" else item.en)

    def key(self, labels=None, item=None, letters=False, phrase=False):
        """Read a key (see answer.key); Tab plays the item (see play)."""
        replay = (lambda: self.play(item, asked=True, phrase=phrase)) if item else None
        return answer.key(labels, replay, letters)

    def screen(self, *body, labels=None):
        """A screen of the round in progress."""
        return Screen(self.title, body, labels or {}, self.progress)

    def rest(self, seconds):
        """Leave the result on screen for a moment; any key moves on, Esc leaves."""
        if ui.key(timeout=seconds, echo=False) == "esc":
            raise Quit

    def after_wrong(self, item: Item):
        ui.show(*screens.correct_answer(item, self.round.confusions(item)))
        self.play(item, phrase=True)

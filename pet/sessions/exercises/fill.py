import random
from dataclasses import dataclass

from ...core.model import Score
from ...core.rules import DONE, EntryKind, Grade, Skill, Step
from .base import EXERCISES, Exercise, Typing, gap_of, register


def first_letters(gap):
    return {i for i, c in enumerate(gap) if c.isalnum() and (i == 0 or not gap[i - 1].isalnum())}


class Filling(Typing):
    def __init__(self, text, prompt, gap, given_first):
        self.text, self.prompt, self.gap = text, prompt, gap
        self.before, self.after = text.split(gap, 1)
        # Straight after learning it is spelling practice, with each word's first letter given.
        # In later reviews nothing is given, since that is what tests memory.
        self.given = first_letters(gap) if given_first else set()
        self.spots = [i for i, c in enumerate(gap) if c.isalnum() and i not in self.given]
        if not self.spots:  # a one-letter gap: ask for it after all
            self.spots, self.given = [i for i, c in enumerate(gap) if c.isalnum()], set()
        super().__init__(self.spots, lambda k, i: k == gap[self.spots[i]].lower())


@dataclass(frozen=True)
class FillIn:
    rebuild: Typing | None  # the sentence put in order first
    filling: Filling

    @staticmethod
    def goes_on(rebuilt: Score) -> bool:
        """Not put back together: filling in is skipped and the rebuilding is the grade."""
        return rebuilt.grade != Grade.AGAIN


@register
class Fill(Exercise):
    name = Step.FILL
    reviews = True
    rank = 1
    skill = Skill.RECALL_EN

    @staticmethod
    def rebuild(item):
        """A sentence often forgotten is put in order first; None: straight to filling in."""
        if item.kind == EntryKind.SENTENCE and item.weak and Step.ORDER in EXERCISES:
            return EXERCISES[Step.ORDER].present(item)
        return None

    def present(self, item) -> FillIn:
        return FillIn(self.rebuild(item), self.filling(item))

    def filling(self, item):
        text, prompt, gap = item.use_en, item.use_zh, gap_of(item)
        if item.kind == EntryKind.WORD and item.weak:
            text, prompt, gap = another_sentence(self.library, item) or (text, prompt, gap)
        return Filling(text, prompt, gap, given_first=item.step != DONE)


def another_sentence(library, item):
    others = [c for c in library.sentences(item.id) if c.en != item.use_en and c.zh and c.gap in c.en]
    if others:
        c = random.choice(others)
        return c.en, c.zh, c.gap
    return None

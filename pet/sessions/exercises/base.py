import copy
import re
from dataclasses import dataclass

from ...core.model import Item
from ...core.rules import Objection, grade_of

EXERCISES = {}
SLIPS = 1
LETTERS_PER_SLIP = 5


@dataclass(frozen=True)
class Score:
    mistakes: int
    hints: int = 0
    slips: int = SLIPS
    objection: Objection | None = None  # what made a verdict of wrong right

    @property
    def grade(self):
        return grade_of(self.mistakes, self.hints, self.slips)

    @property
    def clean(self):
        return self.mistakes + self.hints <= self.slips


RIGHT = Score(0)
MISSED = Score(SLIPS + 1)


class Unjudged:
    ...


class Reported:
    ...


class Known:
    ...


UNJUDGED, REPORTED, KNOWN = Unjudged(), Reported(), Known()
Settled = Score | Unjudged | Reported | Known


class Exercise:
    name = ""  # stored as review.exercise and, for learning steps, as progress.step
    reviews = False
    rank = 0
    skill = None
    needs_voice = False
    study = False
    library = progress = models = None

    def present(self, item: Item):
        """What is shown before the learner answers."""
        return None

    def grade(self, item: Item, given, objection=None) -> "Settled":
        """What the answer comes to: `given` is what the learner gave, `objection` what they said of the verdict."""
        return given

    def bind(self, desk, models=None):
        bound = copy.copy(self)
        bound.library, bound.progress, bound.models = desk.library, desk.progress, models
        return bound


def register(cls):
    EXERCISES[cls.name] = cls()
    return cls


def reviews(silent):
    return sorted((e for e in EXERCISES.values() if e.reviews and not e.study and not (silent and e.needs_voice)),
                  key=lambda e: e.rank)


def slips_for(letters):
    return max(SLIPS, letters // LETTERS_PER_SLIP)


def gap_of(item: Item):
    if item.gap and item.gap in item.use_en:
        return item.gap
    return max(re.findall(r"[A-Za-z']+", item.use_en), key=len)


class Typing:
    def __init__(self, units, accept):
        self.units, self.accept = units, accept
        self.done = self.misses = self.mistakes = self.hints = 0

    @property
    def finished(self):
        return self.done >= len(self.units)

    def hint(self):
        self.hints, self.done, self.misses = self.hints + 1, self.done + 1, 0

    def type(self, letter):
        """A wrong letter is a mistake; two in a row give this unit away."""
        if self.accept(letter, self.done):
            self.done, self.misses = self.done + 1, 0
            return
        self.mistakes, self.misses = self.mistakes + 1, self.misses + 1
        if self.misses == 2:
            self.done, self.misses = self.done + 1, 0

    def result(self) -> Score:
        return Score(self.mistakes, self.hints, slips_for(len(self.units)))

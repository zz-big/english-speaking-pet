"""What an exercise type is, what an answer comes to, and the registry the study and test sessions read.

An exercise here is logic only: what to ask, and how an answer grades. Each interface shows it in its own way
(pet/cli/exercises.py). A new type is a module that subclasses Exercise and decorates it with @register; to make
it a learning step add its name to a path in core.rules.PATHS, or set `reviews` to review its skill in tests.
"""
import copy
import re
from dataclasses import dataclass

from ...core.model import Item
from ...core.rules import grade_of

EXERCISES = {}
SLIPS = 1  # mistakes allowed before an item has to come back
LETTERS_PER_SLIP = 5  # longer answers allow one more wrong letter per this many letters


@dataclass(frozen=True)
class Graded:
    """An answer: its mistakes and hints, and how many of them still count as remembered."""
    mistakes: int
    hints: int = 0
    slips: int = SLIPS

    @property
    def grade(self):
        return grade_of(self.mistakes, self.hints, self.slips)

    @property
    def clean(self):
        """Few enough mistakes and hints to count as remembered."""
        return self.mistakes + self.hints <= self.slips


RIGHT = Graded(0)
MISSED = Graded(SLIPS + 1)  # wrong outright: the item comes back


class Unjudged:
    """The answer could not be judged (no model): it is logged, graded nothing, and the item stays where it was."""


class Reported:
    """The learner says the card itself is wrong."""


UNJUDGED, REPORTED = Unjudged(), Reported()
Outcome = Graded | Unjudged | Reported


class Exercise:
    name = ""  # stored as review.exercise and, for learning steps, as progress.step
    reviews = False  # tests review `skill` with it
    rank = 0  # test reviews run in this order: writing, then speaking
    skill = None  # the FSRS skill a first answer of the day grades, if any
    needs_voice = False  # skipped in silent mode
    study = False  # a card to study rather than a test; reviewed when studying, never in a test
    records = models = None  # set by bind()

    def bind(self, records, models=None):
        """This exercise for one round: its methods then reach the learner's records and the models themselves."""
        bound = copy.copy(self)
        bound.records, bound.models = records, models
        return bound


def register(cls):
    EXERCISES[cls.name] = cls()
    return cls


def reviews(silent):
    """Tests that review a skill, in the order a test session runs them."""
    return sorted((e for e in EXERCISES.values() if e.reviews and not e.study and not (silent and e.needs_voice)),
                  key=lambda e: e.rank)


def slips_for(letters):
    """Spelling slips still counted as remembered: 1 up to 9 letters, 2 from 10, and so on."""
    return max(SLIPS, letters // LETTERS_PER_SLIP)


def gap_of(item: Item):
    """The part of use_en to fill in."""
    if item.gap and item.gap in item.use_en:
        return item.gap
    return max(re.findall(r"[A-Za-z']+", item.use_en), key=len)


class Typing:
    """Typing an answer unit by unit (order: words by first letter; fill: letters). Each key is checked at once;
    Enter gives the unit as a hint, and two misses on a spot reveal it."""

    def __init__(self, units, accept):
        """`accept(key, i)` says whether key answers unit i."""
        self.units, self.accept = units, accept
        self.done = self.misses = self.mistakes = self.hints = 0

    @property
    def finished(self):
        return self.done >= len(self.units)

    def press(self, key):
        if key == "enter":
            self.hints, self.done, self.misses = self.hints + 1, self.done + 1, 0
        elif self.accept(key, self.done):
            self.done, self.misses = self.done + 1, 0
        elif len(key) == 1:
            self.mistakes, self.misses = self.mistakes + 1, self.misses + 1
            if self.misses == 2:
                self.done, self.misses = self.done + 1, 0

    def result(self) -> Graded:
        return Graded(self.mistakes, self.hints, slips_for(len(self.units)))

from dataclasses import dataclass

from ...core.model import Example, Item, Score, Sense
from ...core.rules import Rating, Result, Skill, Step
from .base import Exercise, register

RESULTS = {Rating.KNOWN: Result.KNOWN, Rating.REPORTED: Result.REPORTED}
# knew it, unsure, forgot: as mistakes, so that one slip is hard and two are again.
MISTAKES = {Rating.KNEW: 0, Rating.UNSURE: 1, Rating.FORGOT: 2}


@dataclass(frozen=True)
class Card:
    senses: list[Sense]
    sentences: list[Example]


@register
class Flash(Exercise):
    name = Step.FLASH
    reviews = True
    skill = Skill.RECALL_ZH
    study = True

    def present(self, item: Item) -> Card:
        return Card(self.library.senses(item.id), self.library.sentences(item.id))

    def grade(self, item, given: Rating, objection=None):
        return RESULTS.get(given) or Score(MISTAKES[given])

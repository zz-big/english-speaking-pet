from ...core.rules import Skill, Step
from .base import Exercise, Graded, register

# knew it, unsure, forgot: as mistakes, so that one slip is hard and two are again.
RATINGS = {"knew": 0, "unsure": 1, "forgot": 2}


@register
class Flash(Exercise):
    name = Step.FLASH
    reviews = True
    skill = Skill.RECALL_ZH
    study = True

    def back(self, item):
        return self.records.library.senses(item.id), self.records.library.sentences(item.id)

    @staticmethod
    def rate(rating) -> Graded:
        return Graded(RATINGS[rating])

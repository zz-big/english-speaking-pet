"""Study a card: the English first, then the meaning, and the learner says how well they knew it.

No typing and nothing to pass. The rating grades recognition (recall_zh) like any first answer of the day.
"""
from .base import Exercise, Graded, register

# knew it, unsure, forgot: as mistakes, so that one slip is hard and two are again.
RATINGS = {"knew": 0, "unsure": 1, "forgot": 2}


@register
class Flash(Exercise):
    name = "flash"
    reviews = True
    skill = "recall_zh"
    study = True

    def back(self, item):
        """What the back of the card shows besides the item: its senses and sentences."""
        return self.records.library.senses(item.id), self.records.library.sentences(item.id)

    @staticmethod
    def rate(rating) -> Graded:
        return Graded(RATINGS[rating])

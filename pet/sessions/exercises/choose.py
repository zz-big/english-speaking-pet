"""Pick the meaning of an English word or sentence from three."""
import random

from ...core.model import Item
from ...core.ports import Records
from ...core.text import words
from .base import MISSED, RIGHT, Exercise, register


def options(records: Records, item: Item):
    """The right meaning and two wrong ones; things this learner has mixed up before come first."""
    wrong = [c.item for c in records.progress.confusions(item.id) if c.item.zh != item.zh][:1]
    mine = set(words(item.en))
    similar_first = sorted(records.library.neighbours(item), key=lambda o: -len(mine & set(words(o.en))))
    for o in similar_first:
        if len(wrong) == 2:
            break
        if o.zh not in {w.zh for w in wrong}:
            wrong.append(o)
    shown = [item, *wrong]
    random.shuffle(shown)
    return shown


@register
class Choose(Exercise):
    name = "choose"  # recognition is reviewed by studying cards (flash), so choosing is only a first test
    skill = "recall_zh"

    def options(self, item):
        return options(self.records, item)

    def pick(self, item: Item, picked: Item):
        """One wrong choice is already a miss, and the mix-up is remembered."""
        if picked.id == item.id:
            return RIGHT
        self.records.progress.confused(item.id, picked.id)
        return MISSED

import random

from ...core.model import Item
from ...core.ports import Library, Progress
from ...core.rules import Skill, Step
from ...core.text import words
from .base import MISSED, RIGHT, Exercise, register


def options(library: Library, progress: Progress, item: Item):
    wrong = [c.item for c in progress.confusions(item.id) if c.item.zh != item.zh][:1]
    mine = set(words(item.en))
    similar_first = sorted(library.neighbours(item), key=lambda o: -len(mine & set(words(o.en))))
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
    name = Step.CHOOSE  # recognition is reviewed by studying cards (flash), so choosing is only a first test
    skill = Skill.RECALL_ZH

    def options(self, item):
        return options(self.library, self.progress, item)

    def pick(self, item: Item, picked: Item):
        if picked.id == item.id:
            return RIGHT
        self.progress.confused(item.id, picked.id)
        return MISSED

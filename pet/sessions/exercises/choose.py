import random

from ...core.model import Item
from ...core.ports import Answers, Library
from ...core.rules import Skill, Step
from ...core.text import words
from .base import MISSED, RIGHT, Exercise, register

NEIGHBOURS = 40  # words of about the same rank to take the wrong answers from


def options(library: Library, progress: Answers, item: Item):
    wrong = [c.item for c in progress.confusions(item.id) if c.item.zh != item.zh][:1]
    mine = set(words(item.en))
    similar_first = sorted(library.neighbours(item, NEIGHBOURS), key=lambda o: -len(mine & set(words(o.en))))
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

    def present(self, item: Item) -> list[Item]:
        return options(self.library, self.progress, item)

    def grade(self, item: Item, picked: Item, objection=None):
        if picked.id == item.id:
            return RIGHT
        self.progress.confused(item.id, picked.id)
        return MISSED

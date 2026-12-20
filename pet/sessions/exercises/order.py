import random

from ...core.rules import Step
from .base import Exercise, Typing, register


def initial(word):
    return next((c.lower() for c in word if c.isalnum()), "")


class Ordering(Typing):
    def __init__(self, item):
        self.parts = item.en.split()
        self.shuffled = list(range(len(self.parts)))
        random.shuffle(self.shuffled)
        super().__init__(self.parts, lambda k, i: k == initial(self.parts[i]))


@register
class Order(Exercise):
    name = Step.ORDER

    def present(self, item) -> Ordering:
        return Ordering(item)

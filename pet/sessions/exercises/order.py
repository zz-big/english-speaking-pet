"""Put the words of a sentence in order by typing each one's first letter."""
import random

from .base import Exercise, Typing, register


def initial(word):
    """The key that stands for a word: its first letter or digit."""
    return next((c.lower() for c in word if c.isalnum()), "")


class Ordering(Typing):
    def __init__(self, item):
        self.parts = item.en.split()
        self.shuffled = list(range(len(self.parts)))
        random.shuffle(self.shuffled)
        super().__init__(self.parts, lambda k, i: k == initial(self.parts[i]))


@register
class Order(Exercise):
    name = "order"

    @staticmethod
    def task(item):
        return Ordering(item)

"""Studying: due cards, then new ones, then as many more batches of new ones as wanted.

Studying shows cards and the learner rates them; it never tests. Each skill has its own FSRS memory:
recall_zh (English to Chinese) is the one studying grades.
"""
from ..core import agenda
from ..core.ports import Records
from .rounds import Cards

BATCH = 5  # new items per batch after the daily goal is met


class Studying:
    def __init__(self, records: Records):
        self.records = records
        todo = agenda.today(records)
        self.due, self.new = list(todo.recall_zh), list(todo.new)
        if not self.due and not self.new:
            self.new = agenda.more(records, BATCH)  # the goal is met, but the learner came to learn

    def rounds(self):
        """This batch: the due cards, then the new ones."""
        yield Cards(self.records, self.due, "study_review")
        yield Cards(self.records, self.new, "study")

    def more(self):
        """Line up the next batch; return how many it has (0: the deck is done)."""
        self.due, self.new = [], agenda.more(self.records, BATCH)
        return len(self.new)

    def learned_today(self):
        return agenda.learned_today(self.records)

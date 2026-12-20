from ..core import agenda
from ..core.ports import Records
from .rounds import Cards, RoundKind

BATCH = 5


class Studying:
    def __init__(self, records: Records):
        self.records = records
        todo = agenda.today(records)
        self.due, self.new = list(todo.recall_zh), list(todo.new)
        if not self.due and not self.new:
            self.new = agenda.more(records, BATCH)  # the goal is met, but the learner came to learn

    def rounds(self):
        yield Cards(self.records, self.due, RoundKind.STUDY_REVIEW)
        yield Cards(self.records, self.new, RoundKind.STUDY)

    def more(self):
        self.due, self.new = [], agenda.more(self.records, BATCH)
        return len(self.new)

    def learned_today(self):
        return agenda.learned_today(self.records)

from dataclasses import dataclass

from ..core.agenda import Agenda
from .desk import Desk
from .rounds import Cards, RoundKind

BATCH = 5


@dataclass(frozen=True)
class Finished:
    learned: int  # new ones today
    more: int  # new ones to study straight on; 0: the deck has none left

    @property
    def deck_done(self):
        return not self.more


class Studying:
    def __init__(self, desk: Desk, agenda: Agenda):
        self.desk, self.agenda = desk, agenda
        todo = agenda.today()
        self.due, self.new = list(todo.recall_zh), list(todo.new)
        if not self.due and not self.new:
            self.new = agenda.more(BATCH)  # the goal is met, but the learner came to learn

    def rounds(self):
        yield Cards(self.desk, self.agenda, self.due, RoundKind.STUDY_REVIEW)
        yield Cards(self.desk, self.agenda, self.new, RoundKind.STUDY)

    def more(self):
        self.due, self.new = [], self.agenda.more(BATCH)
        return len(self.new)

    def finish(self) -> Finished:
        """Once the rounds are done: what was learned, and the next batch made ready in case the learner wants it."""
        return Finished(self.agenda.learned_today(), self.more())

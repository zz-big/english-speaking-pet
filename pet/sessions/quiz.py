from ..core.agenda import Agenda
from ..core.model import Item
from ..core.rules import DayStep, Greeting, Step
from .desk import Desk
from .exercises import EXERCISES
from .rounds import Round, RoundKind
from .test import Testing

MORNING, EVENING = 12, 18  # local hours


class Quizzing:
    """One question at a time by the folded pet: a word of the day still to test, else one due for review. Each answer
    is logged as the same exercise in a test or review would be."""

    def __init__(self, desk: Desk, agenda: Agenda):
        self.desk, self.agenda = desk, agenda
        self.round = self.item = self.last = None
        self.options: list[Item] = []

    def ask(self, silent) -> tuple[Item, list[Item]] | None:
        choose, last, self.last = EXERCISES[Step.CHOOSE], self.last, None  # not the one just asked, once
        if untested := [i for i in self.agenda.untested() if i.step == Step.CHOOSE and i.id != last]:
            step_after = Testing(self.desk, self.agenda, None, silent).step_after
            self.round = Round(self.desk, choose, untested[:1], RoundKind.LEARN, step_after)
        elif due := [i for i in self.agenda.today().recall_zh if i.id != last]:
            self.round = Round(self.desk, choose, due[:1], RoundKind.REVIEW)
        else:
            self.round = None
            return None
        self.item = self.round.next()
        self.options = self.round.present(self.item)
        return self.item, self.options

    def answer(self, picked: int) -> int:
        """Logs the option picked; returns the right one."""
        item, round_ = self.item, self.round
        round_.record(item, round_.grade(item, self.options[picked]))
        self.round, self.last = None, item.id
        return next(n for n, o in enumerate(self.options) if o.id == item.id)

    @property
    def asking(self):
        return self.round is not None

    def greeting(self, asking: bool, next_step: str | None) -> Greeting | None:
        """None: nothing to ask and nothing left to do, not even new words."""
        if not asking:
            if next_step == DayStep.CHAT:
                return Greeting.CHAT
            if next_step:
                return Greeting.GO_ON
            return Greeting.MORE if self.agenda.more(1) else None
        hour = self.desk.clock.now().astimezone(self.desk.clock.zone()).hour
        return Greeting.MORNING if hour < MORNING else Greeting.EVENING if hour >= EVENING else Greeting.QUICK

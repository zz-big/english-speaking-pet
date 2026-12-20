import time
from dataclasses import dataclass
from enum import StrEnum

from ..core.agenda import Agenda
from ..core.memory import due_today
from ..core.model import Item
from ..core.rules import KNOWN, STUDY, Activity, Grade, Objection, Result, Skill, TurnKind, next_step
from .desk import Desk
from .exercises import EXERCISES, Score, Known, Reported, Unjudged


class RoundKind(StrEnum):
    STUDY = "study"  # new cards
    STUDY_REVIEW = "study_review"  # cards due
    LEARN = "learn"  # a learning step: each answer moves the item on
    REVIEW = "review"
    ONE = "one"  # one item practised on its own


@dataclass(frozen=True)
class RoundView:
    step: str  # the exercise
    kind: RoundKind
    progress: tuple[int, int]  # items done, items in the round


class Round:
    """A run of one exercise. An interface asks it what to show and hands back what the learner gave."""

    def __init__(self, desk: Desk, exercise, items, kind, step_after=None, models=None):
        self.desk, self.kind, self.step_after = desk, kind, step_after
        self.exercise = exercise.bind(desk, models)
        self.queue, self.total = list(items), len(items)
        self.progress = (0, self.total)
        self.turn = None
        self.started = time.perf_counter()

    def next(self) -> Item | None:
        """The item to show now; the time to answer it runs from here."""
        if not self.queue:
            return None
        item = self.queue.pop(0)
        self.progress = (self.total - len({i.id for i in self.queue} | {item.id}), self.total)
        self.started = time.perf_counter()
        return item

    def seconds(self):
        return time.perf_counter() - self.started

    def view(self) -> RoundView:
        return RoundView(self.exercise.name, self.kind, self.progress)

    def present(self, item):
        return self.exercise.present(item)

    def judge(self, item, answer):
        return self.exercise.judge(item, answer)

    def grade(self, item, given, objection=None):
        if objection == Objection.MISHEARD and self.turn is not None:
            self.desk.talk.mark_misheard(self.turn)
        self.turn = None
        return self.exercise.grade(item, given, objection)

    def record(self, item, outcome):
        progress, exercise, seconds = self.desk.progress, self.exercise, self.seconds()
        if isinstance(outcome, Unjudged):  # nothing is known about memory, and asking again would fail again
            progress.log(item.id, exercise.name, seconds=seconds, outcome=Result.UNJUDGED)
            return
        assert isinstance(outcome, Score), outcome
        moves_on = self.kind == RoundKind.LEARN and outcome.grade != Grade.AGAIN
        grade = progress.log(item.id, exercise.name, outcome.mistakes, outcome.hints, seconds, exercise.skill,
                             slips=outcome.slips, step=self.step_after(item) if moves_on else None,
                             objection=outcome.objection)
        if exercise.skill == Skill.RECALL_EN and grade in (Grade.GOOD, Grade.HARD):
            self.credit(item.id, Skill.RECALL_ZH)
        if outcome.grade == Grade.AGAIN:
            self.queue.insert(min(2, len(self.queue)), item)

    def confusions(self, item):
        return self.desk.progress.confusions(item.id)

    def heard(self, text, asr_ms):
        self.turn = self.desk.talk.log_turn(TurnKind.DRILL, text, True, asr_ms)
        return self.turn

    def credit(self, entry_id, skill):
        """Writing it from Chinese shows it is also recognised."""
        if due_today(self.desk.progress.memory(entry_id, skill), self.desk.clock):
            self.desk.progress.log(entry_id, Activity.IMPLIED, skill=skill)


class Cards(Round):
    def __init__(self, desk: Desk, agenda: Agenda, items, kind):
        super().__init__(desk, EXERCISES[STUDY], items, kind)
        self.agenda, self.again = agenda, set()

    def record(self, item, outcome):
        progress, seconds = self.desk.progress, self.seconds()
        if isinstance(outcome, Reported):
            progress.log(item.id, STUDY, seconds=seconds, outcome=Result.REPORTED)
            return
        if isinstance(outcome, Known):
            progress.log(item.id, STUDY, seconds=seconds, outcome=Result.KNOWN, step=KNOWN)
            if self.kind == RoundKind.STUDY:
                self.take_another()
            return
        first = self.kind == RoundKind.STUDY and item.id not in self.again
        progress.log(item.id, STUDY, outcome.mistakes, outcome.hints, seconds, self.exercise.skill,
                     step=next_step(item.kind, STUDY) if first else None)
        if outcome.grade != Grade.GOOD and item.id not in self.again:
            self.again.add(item.id)
            self.queue.insert(min(3, len(self.queue)), item)

    def take_another(self):
        """A word found too easy takes no place in the day's new words: the next unseen one comes instead."""
        waiting = {i.id for i in self.queue}
        if fresh := [i for i in self.agenda.more(len(waiting) + 1) if i.id not in waiting][:1]:
            self.queue += fresh
            self.total += 1



from enum import StrEnum

from ..core import agenda
from ..core.memory import due_today
from ..core.model import Item
from ..core.ports import Records
from ..core.rules import KNOWN, STUDY, Grade, Judged, Objection, Skill, next_step
from .exercises import EXERCISES, Graded, Known, Reported, Unjudged


class RoundKind(StrEnum):
    STUDY = "study"  # new cards
    STUDY_REVIEW = "study_review"  # cards due
    LEARN = "learn"  # a learning step: each answer moves the item on
    REVIEW = "review"
    ONE = "one"  # one item practised on its own


class Round:
    def __init__(self, records: Records, exercise, items, kind, advance=None, models=None):
        self.records, self.kind, self.advance = records, kind, advance
        self.exercise = exercise.bind(records, models)
        self.queue, self.total = list(items), len(items)
        self.progress = (0, self.total)
        self.turn = None

    def next(self) -> Item | None:
        if not self.queue:
            return None
        item = self.queue.pop(0)
        self.progress = (self.total - len({i.id for i in self.queue} | {item.id}), self.total)
        return item

    def record(self, item, outcome, seconds):
        progress, exercise = self.records.progress, self.exercise
        if isinstance(outcome, Unjudged):  # nothing is known about memory, and asking again would fail again
            progress.log(item.id, exercise.name, seconds=seconds, answer=Judged.UNJUDGED)
            return
        assert isinstance(outcome, Graded), outcome
        grade = progress.log(item.id, exercise.name, outcome.mistakes, outcome.hints, seconds, exercise.skill,
                             slips=outcome.slips)
        if exercise.skill == Skill.RECALL_EN and grade in (Grade.GOOD, Grade.HARD):
            self.credit(item.id, Skill.RECALL_ZH)
        if outcome.grade == Grade.AGAIN:
            self.queue.insert(min(2, len(self.queue)), item)
        elif self.kind == RoundKind.LEARN:
            self.advance(item)

    def confusions(self, item):
        return self.records.progress.confusions(item.id)

    def heard(self, text, asr_ms):
        self.turn = self.records.talk.log_turn("drill", text, True, asr_ms)
        return self.turn

    def settle(self, judged, objection=None):
        if objection == Objection.MISHEARD and self.turn is not None:
            self.records.talk.mark_misheard(self.turn)
        self.turn = None
        return self.exercise.outcome(judged, objection)

    def credit(self, entry_id, skill):
        """Writing it from Chinese shows it is also recognised."""
        if due_today(self.records.progress.memory(entry_id, skill), self.records.clock):
            self.records.progress.log(entry_id, "implied", skill=skill)


class Cards(Round):
    def __init__(self, records: Records, items, kind):
        super().__init__(records, EXERCISES[STUDY], items, kind)
        self.again = set()

    def record(self, item, outcome, seconds):
        progress = self.records.progress
        if isinstance(outcome, Reported):
            self.records.library.report(item.id)
            progress.log(item.id, STUDY, seconds=seconds, answer="reported")
            return
        if isinstance(outcome, Known):
            progress.set_step(item.id, KNOWN)
            progress.log(item.id, STUDY, seconds=seconds, answer=KNOWN)
            if self.kind == RoundKind.STUDY:
                self.take_another()
            return
        progress.log(item.id, STUDY, outcome.mistakes, outcome.hints, seconds, self.exercise.skill)
        if self.kind == RoundKind.STUDY and item.id not in self.again:
            progress.set_step(item.id, next_step(item.kind, STUDY))
        if outcome.grade != Grade.GOOD and item.id not in self.again:
            self.again.add(item.id)
            self.queue.insert(min(3, len(self.queue)), item)

    def take_another(self):
        """A word found too easy takes no place in the day's new words: the next unseen one comes instead."""
        waiting = {i.id for i in self.queue}
        if fresh := [i for i in agenda.more(self.records, len(waiting) + 1) if i.id not in waiting][:1]:
            self.queue += fresh
            self.total += 1



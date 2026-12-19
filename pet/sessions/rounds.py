"""A round: a list of items worked through one at a time, each answer logged as it comes.

Shared by studying (cards) and testing (exercises). The interface asks for the next item, shows it with the
round's exercise (bound to this round: its methods reach the records and models), and hands back the outcome;
the round logs it and decides what comes back.
"""
from ..core.memory import due_today
from ..core.model import Item
from ..core.ports import Records
from ..core.rules import MISHEARD, STUDY, next_step
from .exercises import EXERCISES, Graded, Reported, Unjudged


class Round:
    """Ask each item until it is right; wrong ones come back a little later.
    kind: learn (a learning step), review (a due skill), or one (a single item from the statistics)."""

    def __init__(self, records: Records, exercise, items, kind, advance=None, models=None):
        """`advance(item)` moves a learnt item on to its next step (learning rounds)."""
        self.records, self.kind, self.advance = records, kind, advance
        self.exercise = exercise.bind(records, models)
        self.queue, self.total = list(items), len(items)
        self.progress = (0, self.total)
        self.turn = None  # the spoken answer to the item in hand

    def next(self) -> Item | None:
        if not self.queue:
            return None
        item = self.queue.pop(0)
        self.progress = (self.total - len({i.id for i in self.queue} | {item.id}), self.total)
        return item

    def record(self, item, outcome, seconds):
        progress, exercise = self.records.progress, self.exercise
        if isinstance(outcome, Unjudged):  # nothing is known about memory, and asking again would fail again
            progress.log(item.id, exercise.name, seconds=seconds, answer="unjudged")
            return
        assert isinstance(outcome, Graded), outcome
        grade = progress.log(item.id, exercise.name, outcome.mistakes, outcome.hints, seconds, exercise.skill,
                             slips=outcome.slips)
        if exercise.skill == "recall_en" and grade in ("good", "hard"):
            self.credit(item.id, "recall_zh")
        if outcome.grade == "again":
            self.queue.insert(min(2, len(self.queue)), item)
        elif self.kind == "learn":
            self.advance(item)

    def confusions(self, item):
        """What the learner mixed the item up with, to show beside the right answer."""
        return self.records.progress.confusions(item.id)

    def heard(self, text, asr_ms):
        """Log a spoken answer; return its turn."""
        self.turn = self.records.talk.log_turn("drill", text, True, asr_ms)
        return self.turn

    def settle(self, judged, objection=None):
        """The outcome of a judged answer, once the learner has had their say against the judging
        (rules.MISHEARD or rules.FINE, or None). A misheard spoken answer is marked so."""
        if objection == MISHEARD and self.turn is not None:
            self.records.talk.mark_misheard(self.turn)
        self.turn = None
        return self.exercise.outcome(judged, objection)

    def credit(self, entry_id, skill):
        """Writing it from Chinese shows it is also recognised: push the easier review on, if it is due today."""
        if due_today(self.records.progress.memory(entry_id, skill)):
            self.records.progress.log(entry_id, "implied", skill=skill)


class Cards(Round):
    """Each card once; one not known comes back once, a few cards later, to look at again.
    kind: study (new cards) or study_review (due ones)."""

    def __init__(self, records: Records, items, kind):
        super().__init__(records, EXERCISES[STUDY], items, kind)
        self.again = set()

    def record(self, item, outcome, seconds):
        progress = self.records.progress
        if isinstance(outcome, Reported):
            self.records.library.report(item.id)
            progress.log(item.id, STUDY, seconds=seconds, answer="reported")
            return
        progress.log(item.id, STUDY, outcome.mistakes, outcome.hints, seconds, self.exercise.skill)
        if self.kind == "study" and item.id not in self.again:
            progress.set_step(item.id, next_step(item.kind, STUDY))
        if outcome.grade != "good" and item.id not in self.again:
            self.again.add(item.id)
            self.queue.insert(min(3, len(self.queue)), item)



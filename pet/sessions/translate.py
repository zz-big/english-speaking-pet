"""Answers are logged, but no memory is graded: a misjudged answer must not move a review."""
from dataclasses import dataclass

from ..core import coach
from ..core.agenda import Agenda
from ..core.ports import ModelError
from ..core.rules import Judged, Objection, Result
from ..agent.judge import changed_words, judge
from .desk import Desk
from .exercises import MISSED

ROUND = coach.TRANSLATIONS


@dataclass(frozen=True)
class Question:
    entry_id: str
    source: str
    reference: str
    english: str


@dataclass(frozen=True)
class Verdict:
    verdict: Judged
    better: str | None = None
    changed: frozenset = frozenset()


class Translating:
    def __init__(self, models, desk: Desk, agenda: Agenda, to_english):
        self.models, self.desk, self.to_english = models, desk, to_english
        self.questions = [Question(r.entry_id, *((r.zh, r.en) if to_english else (r.en, r.zh)), r.en)
                          for r in agenda.translations(ROUND)]
        self.done = self.right = 0
        self.turn = None

    def judge(self, q: Question, said) -> Verdict:
        if not said:
            return Verdict(Judged.WRONG)
        try:
            verdict, better = judge(self.models, self.to_english, q.source, q.reference, said)
        except ModelError:
            return Verdict(Judged.UNJUDGED)
        if verdict != Judged.RIGHT or not better:
            return Verdict(verdict)
        return Verdict(Judged.RIGHT, better, frozenset(changed_words(said, better)) if self.to_english else frozenset())

    def heard(self, text, asr_ms):
        self.turn = self.desk.talk.log_turn("translate", text, True, asr_ms)
        return self.turn

    def record(self, q: Question, v: Verdict, said, objection, seconds):
        if objection == Objection.MISHEARD and self.turn is not None:
            self.desk.talk.mark_misheard(self.turn)
        self.turn = None
        ok = v.verdict == Judged.RIGHT or bool(said) and objection is not None
        if v.verdict == Judged.UNJUDGED and not ok:  # the model did not answer: not a missed translation to bring back
            self.desk.progress.log(q.entry_id, "translate", seconds=seconds, answer=said, outcome=Result.UNJUDGED)
        else:
            self.desk.progress.log(q.entry_id, "translate", mistakes=0 if ok else MISSED.mistakes, seconds=seconds,
                                   answer=said)
        self.done, self.right = self.done + 1, self.right + ok
        return ok

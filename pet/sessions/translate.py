"""Answers are logged, but no memory is graded: a misjudged answer must not move a review."""
import functools
import time
from dataclasses import dataclass

from ..core import coach
from ..core.agenda import Agenda
from ..core.ports import ModelError
from ..core.rules import Activity, Judged, Objection, Result, TurnKind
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
        self.at, self.started = 0, time.perf_counter()

    def next(self) -> Question | None:
        """The question to show now; the time to answer it runs from here."""
        if self.at == len(self.questions):
            return None
        self.at, self.started = self.at + 1, time.perf_counter()
        return self.questions[self.at - 1]

    @property
    def progress(self):
        """Questions answered, questions in the round."""
        return self.at - 1, len(self.questions)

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

    def english(self, q: Question, v: Verdict):
        """The English to hear after the answer: the sentence shown to learn from."""
        return v.better if self.to_english and v.better else q.english

    def heard(self, text, asr_ms):
        self.turn = self.desk.talk.log_turn(TurnKind.TRANSLATE, text, True, asr_ms)
        return self.turn

    def can_object(self, v: Verdict, said):
        """Only to a verdict on words said: the learner may say they were misheard or are right after all."""
        return bool(said) and v.verdict != Judged.RIGHT

    def record(self, q: Question, v: Verdict, said, objection):
        seconds = time.perf_counter() - self.started
        if objection == Objection.MISHEARD and self.turn is not None:
            self.desk.talk.mark_misheard(self.turn)
        self.turn = None
        overruled = objection if objection is not None and self.can_object(v, said) else None
        ok = v.verdict == Judged.RIGHT or overruled is not None
        log = functools.partial(self.desk.progress.log, q.entry_id, Activity.TRANSLATE, seconds=seconds, answer=said)
        if v.verdict == Judged.UNJUDGED and not ok:  # the model did not answer: not a missed translation to bring back
            log(outcome=Result.UNJUDGED)
        else:
            log(mistakes=0 if ok else MISSED.mistakes, objection=overruled)
        self.done, self.right = self.done + 1, self.right + ok
        return ok

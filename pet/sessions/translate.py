"""Answers are logged, but no memory is graded: a misjudged answer must not move a review."""
import contextlib
import time
from dataclasses import dataclass

from ..core import coach
from ..core.agenda import Agenda
from ..core.model import Answer, Score
from ..core.rules import Activity, Judged, Result, TurnKind
from .desk import Desk
from .exercises import MISSED
from .judging import HeardAnswer, Verdict, verdict_on

ROUND = coach.TRANSLATIONS


@dataclass(frozen=True)
class Question:
    entry_id: str
    source: str
    reference: str
    english: str


class Translating:
    def __init__(self, models, desk: Desk, agenda: Agenda, to_english):
        self.models, self.desk, self.to_english = models, desk, to_english
        self.questions = [Question(r.entry_id, *((r.zh, r.en) if to_english else (r.en, r.zh)), r.en)
                          for r in agenda.translations(ROUND)]
        self.done = self.right = 0
        self.spoken = HeardAnswer(desk.turns, TurnKind.TRANSLATE)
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
        return verdict_on(self.models, self.to_english, q.source, q.reference, said)

    def english(self, q: Question, v: Verdict):
        """The English to hear after the answer: the sentence shown to learn from."""
        return v.better if self.to_english and v.better else q.english

    def heard(self, text, asr_ms):
        return self.spoken.log(text, asr_ms)

    def can_object(self, v: Verdict, said):
        """Only to a verdict on words said: the learner may say they were misheard or are right after all."""
        return bool(said) and v.verdict != Judged.RIGHT

    @contextlib.contextmanager
    def kept(self, q: Question, v: Verdict, said):
        """While the verdict shows: the answer counts even when the learner leaves from there."""
        try:
            yield
        except BaseException:
            self.record(q, v, said, None)
            raise

    def record(self, q: Question, v: Verdict, said, objection):
        seconds = time.perf_counter() - self.started
        self.spoken.settle(objection)
        overruled = objection if objection is not None and self.can_object(v, said) else None
        ok = v.verdict == Judged.RIGHT or overruled is not None
        if v.verdict == Judged.UNJUDGED and not ok:  # the model did not answer: not a missed translation to bring back
            score, result = Score(), Result.UNJUDGED
        else:
            score, result = Score(objection=overruled) if ok else MISSED, Result.ANSWERED
        self.desk.progress.log(q.entry_id, Answer(Activity.TRANSLATE, score, seconds, text=said, result=result))
        self.done, self.right = self.done + 1, self.right + ok
        return ok

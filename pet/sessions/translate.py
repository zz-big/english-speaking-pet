"""Answers are logged, but no memory is graded: a misjudged answer must not move a review."""
from dataclasses import dataclass

from ..core.ports import ModelError, Records
from ..core.rules import CHAT_LEVELS, MISHEARD
from ..services.judge import changed_words, judge

ROUND = 10


@dataclass(frozen=True)
class Question:
    entry_id: str
    source: str
    reference: str
    english: str


@dataclass(frozen=True)
class Verdict:
    verdict: str
    better: str | None = None
    changed: frozenset = frozenset()


class Translating:
    def __init__(self, models, records: Records, to_english):
        self.models, self.records, self.to_english = models, records, to_english
        level = CHAT_LEVELS[records.settings.load().chat_level]
        self.questions = [Question(r.entry_id, *((r.zh, r.en) if to_english else (r.en, r.zh)), r.en)
                          for r in records.library.to_translate(level.translate_rank, ROUND)]
        self.done = self.right = 0
        self.turn = None

    def judge(self, q: Question, said) -> Verdict:
        if not said:
            return Verdict("wrong")
        try:
            verdict, better = judge(self.models, self.to_english, q.source, q.reference, said)
        except ModelError:
            return Verdict("unjudged")
        if verdict != "right" or not better:
            return Verdict(verdict)
        return Verdict("right", better, frozenset(changed_words(said, better)) if self.to_english else frozenset())

    def heard(self, text, asr_ms):
        self.turn = self.records.talk.log_turn("translate", text, True, asr_ms)
        return self.turn

    def record(self, q: Question, v: Verdict, said, objection, seconds):
        if objection == MISHEARD and self.turn is not None:
            self.records.talk.mark_misheard(self.turn)
        self.turn = None
        ok = v.verdict == "right" or bool(said) and objection is not None
        self.records.progress.log(q.entry_id, "translate", mistakes=0 if ok else 2, seconds=seconds, answer=said)
        self.done, self.right = self.done + 1, self.right + ok
        return ok

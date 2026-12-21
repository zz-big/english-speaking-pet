from dataclasses import dataclass

from ..agent.judge import changed_words, judge
from ..core.ports import ModelError, TurnLog
from ..core.rules import Judged, Objection, TurnKind


@dataclass(frozen=True)
class Verdict:
    verdict: Judged
    better: str | None = None  # the learner's own answer, put better
    changed: frozenset[int] = frozenset()  # the words of `better` that differ, by position
    unheard: tuple[str, ...] = ()  # words of a sentence to say that were not heard


def verdict_on(models, to_english: bool, source, reference, answer) -> Verdict:
    try:
        verdict, better = judge(models, to_english, source, reference, answer)
    except ModelError:
        return Verdict(Judged.UNJUDGED)
    if verdict != Judged.RIGHT or not better:
        return Verdict(verdict)
    return Verdict(verdict, better, frozenset(changed_words(answer, better)) if to_english else frozenset())


class HeardAnswer:
    """What the learner said to the question shown, logged at once; they may still say it was misheard."""

    def __init__(self, turns: TurnLog, kind: TurnKind):
        self.turns, self.kind = turns, kind
        self.turn_id = None

    def log(self, text, asr_ms) -> int:
        self.turn_id = self.turns.log_turn(self.kind, text, True, asr_ms)
        return self.turn_id

    def settle(self, objection: Objection | None):
        """Once the question is over."""
        if objection == Objection.MISHEARD and self.turn_id is not None:
            self.turns.mark_misheard(self.turn_id)
        self.turn_id = None

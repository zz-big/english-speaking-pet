import difflib
from collections.abc import Iterator
from concurrent.futures import Future
from dataclasses import dataclass

from ..agent.correct import check, explain
from ..core.model import OwnEntry
from ..core.ports import ModelError, TalkLog
from ..core.rules import ErrorKind, Origin, Timing, Vote
from .background import Background

MAX_CORRECTIONS = 3


@dataclass
class LearnerLine:
    turn_id: int
    text: str
    check: Future | None = None
    used: tuple[str, ...] = ()  # targets first used in this turn
    voice: bool = False
    graded: bool = False


@dataclass(frozen=True)
class Correction:
    heard: str
    better: str
    reason: str | None = None
    zh: str = ""
    kind: ErrorKind | None = None


@dataclass
class Review:
    said: int
    found: int
    corrections: Iterator[Correction]
    more: int


class Checker:
    """What the learner said, checked in the background, given back straight away or explained at the end."""

    def __init__(self, models, talk: TalkLog, background: Background, timing):
        self.models, self.talk, self.background, self.timing = models, talk, background, timing

    def start(self, line: LearnerLine | None):
        """In the background: the model is idle while the learner talks."""
        if self.timing != Timing.OFF and line is not None and line.check is None:
            line.check = self.background.submit(check, self.models, line.text)

    def now(self, line: LearnerLine):
        """A correction to give straight away, if that is the setting."""
        if self.timing != Timing.NOW:
            return None
        self.start(line)
        return self.better(line)

    @staticmethod
    def better(line: LearnerLine):
        try:
            return line.check.result()
        except ModelError:
            return None

    def review(self, lines: list[LearnerLine]) -> Review | None:
        if self.timing == Timing.OFF or not lines:
            return None
        found = [(t.text, better) for t in lines if (better := self.better(t))]
        return Review(len(lines), len(found), self.explained(found[:MAX_CORRECTIONS]),
                      max(0, len(found) - MAX_CORRECTIONS))

    def explained(self, found):
        for heard, better in found:
            try:
                reason, zh, kind = explain(self.models, heard, better)
            except ModelError:
                yield Correction(heard, better)
                continue
            yield Correction(heard, better, reason, zh, kind)

    def vote(self, c: Correction, vote):
        keep = OwnEntry(c.better, c.zh, Origin.CHAT, changed(c.heard, c.better), c.reason or "") \
            if vote == Vote.USEFUL else None
        return self.talk.log_correction(c.heard, c.better, vote, c.kind, keep)


def changed(before, after):
    a, b = before.split(), after.split()
    ops = [o for o in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if o[0] != "equal"]
    if not ops:
        return ""
    start, end = ops[0][3], max(ops[0][4], ops[0][3] + 1)
    if end - start < 2:
        end = min(end + 1, len(b))
    return " ".join(b[start:end]).strip(".,!?")

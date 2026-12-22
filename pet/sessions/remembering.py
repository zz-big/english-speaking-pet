from dataclasses import dataclass
from itertools import groupby

from ..agent import memory
from ..core.clock import Clock
from ..core.model import EarlierLine
from ..core.ports import ModelError, TurnLog
from ..core.profile import Fact, Observation, Proposal
from .about_learner import AboutLearner
from .background import Background


@dataclass(frozen=True)
class Remembered:
    learned: list[Fact]
    asks: list[Proposal]


class Remembering:
    """What the learner said about themselves goes into the log; what it changes waits for their answer."""

    def __init__(self, models, learner: AboutLearner, turns: TurnLog, clock: Clock, background: Background):
        self.models, self.learner, self.turns, self.clock = models, learner, turns, clock
        self.background = background
        self.job = None

    def start(self, said: list[tuple[str, int]]):
        """Once, from the lines and turn ids of the chat."""
        if said and self.job is None:
            self.job = self.background.submit(self._remember, said)

    def catch_up(self, lines: list[EarlierLine]):
        """From chats closed before their end, a day at a time: "on Friday" goes by the day it was said. What it
        changes is asked with the rest, at the end of this one."""
        for _, day in groupby(lines, lambda line: self.clock.day(line.at)):
            day = list(day)
            self.background.submit(self._remember, [(line.text, line.turn_id) for line in day], day[-1].at)

    def _remember(self, said, at=None):
        at = at or self.clock.now()
        found = memory.extract(self.models, self.clock.day(at).isoformat(), self.learner.known(),
                               [text for text, _ in said])
        learned = self.learner.learn([Observation(0, at, slot, value, status, date, said[line][0], said[line][1])
                                      for slot, value, status, date, line in found])
        self.turns.remembered([turn_id for _, turn_id in said])
        return Remembered(learned, self.learner.waiting())

    def result(self) -> Remembered | None:
        try:
            return self.job.result() if self.job else None
        except ModelError:
            return None

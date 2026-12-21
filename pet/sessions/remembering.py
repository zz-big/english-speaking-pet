from dataclasses import dataclass

from ..agent import memory
from ..core.clock import Clock
from ..core.ports import ModelError
from ..core.profile import Fact, Observation, Proposal
from .about_learner import AboutLearner
from .background import Background


@dataclass(frozen=True)
class Remembered:
    learned: list[Fact]
    asks: list[Proposal]


class Remembering:
    """What the learner said about themselves goes into the log; what it changes waits for their answer."""

    def __init__(self, models, learner: AboutLearner, clock: Clock, background: Background):
        self.models, self.learner, self.clock, self.background = models, learner, clock, background
        self.job = None

    def start(self, said: list[tuple[str, int]]):
        """Once, from the lines and turn ids of the chat."""
        if said and self.job is None:
            self.job = self.background.submit(self._remember, said)

    def _remember(self, said):
        found = memory.extract(self.models, self.clock.day().isoformat(), self.learner.known(),
                               [text for text, _ in said])
        at = self.clock.now()
        learned = self.learner.learn([Observation(0, at, slot, value, status, date, said[line][0], said[line][1])
                                      for slot, value, status, date, line in found])
        return Remembered(learned, self.learner.waiting())

    def result(self) -> Remembered | None:
        try:
            return self.job.result() if self.job else None
        except ModelError:
            return None

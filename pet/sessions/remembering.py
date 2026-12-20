from dataclasses import dataclass

from ..agent import memory
from ..core import profile
from ..core.clock import Clock
from ..core.ports import ModelError, Profile
from .background import Background


@dataclass(frozen=True)
class Remembered:
    learned: list
    asks: list


class Remembering:
    """What the learner said about themselves goes into the log; what it changes waits for their answer."""

    def __init__(self, models, learner: Profile, clock: Clock, background: Background):
        self.models, self.learner, self.clock, self.background = models, learner, clock, background
        self.job = None

    def start(self, said: list[tuple[str, int]]):
        """Once, from the lines and turn ids of the chat."""
        if said and self.job is None:
            self.job = self.background.submit(self.remember, said)

    def remember(self, said):
        learner = self.learner
        before = learner.observations()
        facts, _ = profile.merge(before, learner.decisions())
        found = memory.extract(self.models, self.clock.day().isoformat(), [(f.slot, f.value) for f in facts],
                               [text for text, _ in said])
        at = self.clock.now()
        learner.observe([profile.Observation(0, at, slot, value, status, date, said[line][0], said[line][1])
                         for slot, value, status, date, line in found])
        seen = max((o.id for o in before), default=0)
        facts, waiting = profile.merge(learner.observations(), learner.decisions())
        return Remembered([f for f in facts if f.observation_id > seen], waiting)

    def result(self) -> Remembered | None:
        try:
            return self.job.result() if self.job else None
        except ModelError:
            return None

    def confirm(self, proposal: profile.Proposal, yes):
        self.learner.decide(profile.Decision("yes" if yes else "no", proposal.observation.id))

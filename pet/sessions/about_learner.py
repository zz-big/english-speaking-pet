from ..core import profile
from ..core.agenda import Agenda
from ..core.ports import Profile
from ..core.rules import DecisionKind


class AboutLearner:
    """What the app remembers about the learner, worked out from the logs each time it is asked for."""

    def __init__(self, log: Profile, agenda: Agenda):
        self.log, self.agenda = log, agenda

    def _merged(self) -> tuple[list[profile.Fact], list[profile.Proposal]]:
        return profile.merge(self.log.observations(), self.log.decisions())

    def facts(self) -> list[profile.Fact]:
        """The most pressing first."""
        return profile.ordered(self._merged()[0])

    def current(self) -> list[profile.Fact]:
        """The facts worth bringing up today, the most pressing first."""
        return profile.current(self._merged()[0], self.agenda.clock)

    def known(self) -> list[tuple[str, str]]:
        """Slot and value of each fact, the first learned first."""
        return [(f.slot, f.value) for f in self._merged()[0]]

    def waiting(self) -> list[profile.Proposal]:
        """Changes to what is known that need the learner's word."""
        return self._merged()[1]

    def learn(self, observations: list[profile.Observation]) -> list[profile.Fact]:
        """The facts that are new with them."""
        seen = max((o.id for o in self.log.observations()), default=0)
        self.log.observe(observations)
        return [f for f in self._merged()[0] if f.observation_id > seen]

    def confirm(self, proposal: profile.Proposal, yes: bool):
        self.log.decide(profile.answer(proposal, yes))

    def forget(self, fact: profile.Fact):
        """For good: the same thing said again is not taken up."""
        self.log.decide(profile.Decision(DecisionKind.FORGET, None, fact.slot, fact.value))

    def mistakes(self):
        """The kinds of mistake made lately, the most frequent first."""
        return self.agenda.mistakes()

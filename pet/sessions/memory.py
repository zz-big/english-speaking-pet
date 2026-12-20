from ..core import profile
from ..core.agenda import Agenda
from ..core.ports import Profile
from ..core.rules import DecisionKind


class Memories:
    """The settings page of what the app remembers about the learner."""

    def __init__(self, learner: Profile, agenda: Agenda):
        self.learner, self.agenda = learner, agenda

    def facts(self) -> list[profile.Fact]:
        return profile.ordered(profile.merge(self.learner.observations(), self.learner.decisions())[0])

    def waiting(self) -> list[profile.Proposal]:
        return profile.merge(self.learner.observations(), self.learner.decisions())[1]

    def confirm(self, proposal: profile.Proposal, yes):
        self.learner.decide(profile.answer(proposal, yes))

    def forget(self, fact: profile.Fact):
        """For good: the same thing said again is not taken up."""
        self.learner.decide(profile.Decision(DecisionKind.FORGET, None, fact.slot, fact.value))

    def mistakes(self):
        return self.agenda.mistakes()

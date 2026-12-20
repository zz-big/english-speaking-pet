from ..core import profile
from ..core.agenda import Agenda
from ..core.ports import Profile


class Remembering:
    def __init__(self, log: Profile, agenda: Agenda):
        self.log, self.agenda = log, agenda

    def facts(self) -> list[profile.Fact]:
        return profile.ordered(profile.merge(self.log.observations(), self.log.decisions())[0])

    def waiting(self) -> list[profile.Proposal]:
        return profile.merge(self.log.observations(), self.log.decisions())[1]

    def confirm(self, proposal: profile.Proposal, yes):
        self.log.decide(profile.Decision("yes" if yes else "no", proposal.observation.id))

    def forget(self, fact: profile.Fact):
        """For good: the same thing said again is not taken up."""
        self.log.decide(profile.Decision("forget", None, fact.slot, fact.value))

    def mistakes(self):
        return self.agenda.mistakes()

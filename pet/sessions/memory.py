import datetime as dt

from ..core import profile
from ..core.ports import Records
from ..core.rules import learning_day

MISTAKE_DAYS = 30


class Remembering:
    def __init__(self, records: Records):
        self.log = records.profile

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
        since = dt.datetime.combine(learning_day() - dt.timedelta(days=MISTAKE_DAYS), dt.time(),
                                    dt.timezone.utc).isoformat()
        return self.log.error_kinds(since)

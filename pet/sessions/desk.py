from dataclasses import dataclass

from ..core.clock import Clock
from ..core.ports import Answers, Library, Records, TalkLog


@dataclass(frozen=True)
class Desk:
    """The learning records that practice, translating and chatting read and write."""
    library: Library
    progress: Answers
    talk: TalkLog
    clock: Clock

    @classmethod
    def of(cls, records: Records):
        return cls(records.library, records.progress, records.talk, records.clock)

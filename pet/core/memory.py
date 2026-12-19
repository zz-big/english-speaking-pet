"""How answers change memory. Pure rules over the Scheduler port; storage applies them (adapters/store.py)."""
import datetime as dt
from dataclasses import dataclass

from .model import Item, Memory
from .ports import Scheduler
from .rules import HARD_AFTER, day_bounds


@dataclass(frozen=True)
class Review:
    """The new state of a skill after a graded answer."""
    grade: str
    card: str
    due: str
    lapses: int
    elapsed: float | None  # days since the skill was last graded


def review(scheduler: Scheduler, memory: Memory | None, grade: str, at: dt.datetime) -> Review | None:
    """Grade a skill, or None when it was graded already this learning day:
    a retry later the same day says nothing new about memory."""
    last = scheduler.last_review(memory.card) if memory else None
    if last and last.isoformat() >= day_bounds(at.astimezone())[0]:
        return None
    card, due = scheduler.review(memory.card if memory else None, grade, at)
    lapses = (memory.lapses if memory else 0) + (grade == "again" and memory is not None)
    elapsed = (at - last).total_seconds() / 86400 if last else None
    return Review(grade, card, due.isoformat(), lapses, elapsed)


def at_risk_first(scheduler: Scheduler, items: list[Item], at: dt.datetime) -> list[Item]:
    """Due reviews in the order to take them: weak spots, then the least likely to be remembered."""
    return sorted(items, key=lambda i: (i.memory.lapses < HARD_AFTER, scheduler.recall(i.memory.card, at)))


def due_today(memory: Memory | None, at=None) -> bool:
    """Whether a skill has a review due before this learning day ends."""
    return memory is not None and memory.due < day_bounds(at)[1]

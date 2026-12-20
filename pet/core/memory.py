import datetime as dt
from dataclasses import dataclass

from .model import Item, Memory
from .ports import Scheduler
from .rules import HARD_AFTER, Grade, day_bounds


@dataclass(frozen=True)
class Review:
    grade: str
    card: str
    due: str
    lapses: int
    elapsed: float | None  # days


def review(scheduler: Scheduler, memory: Memory | None, grade: str, at: dt.datetime) -> Review | None:
    last = scheduler.last_review(memory.card) if memory else None
    # A retry later the same learning day says nothing new about memory.
    if last and last.isoformat() >= day_bounds(at.astimezone())[0]:
        return None
    card, due = scheduler.review(memory.card if memory else None, grade, at)
    lapses = (memory.lapses if memory else 0) + (grade == Grade.AGAIN and memory is not None)
    elapsed = (at - last).total_seconds() / 86400 if last else None
    return Review(grade, card, due.isoformat(), lapses, elapsed)


def at_risk_first(scheduler: Scheduler, items: list[Item], at: dt.datetime) -> list[Item]:
    return sorted(items, key=lambda i: (i.memory.lapses < HARD_AFTER, scheduler.recall(i.memory.card, at)))


def due_today(memory: Memory | None, at=None) -> bool:
    return memory is not None and memory.due < day_bounds(at)[1]

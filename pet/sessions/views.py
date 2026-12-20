import datetime as dt
from dataclasses import dataclass

from ..core.rules import DayStep


@dataclass(frozen=True)
class MenuView:
    items: tuple[str, ...]
    new: int
    due: int
    tests: int
    to_say: int
    deck: str
    silent: bool
    learned: int = 0
    total: int = 0
    days: int | None = None
    article: str = ""
    next: DayStep | None = None
    translated: int = 0
    chatted: int = 0
    day: dt.date | None = None  # the learning day


@dataclass(frozen=True)
class Ahead:
    step: DayStep | None  # None when the step just left still has something to do, or the day is done
    day_done: bool
    day: MenuView


@dataclass(frozen=True)
class SettingsView:
    deck: str
    deck_note: str
    per_day: int
    chat_level: str
    speed: str
    timing: str
    silent: bool
    remembered: int = 0
    models: tuple[str, str] | None = None  # "": built in
    remind_every: int = 30


@dataclass(frozen=True)
class StatsView:
    due: int
    new: int
    minutes: float
    streak: int
    memory: dict
    recalled: int
    graded: int
    spent: float
    forgotten: tuple = ()  # core.model.Forgotten
    deck: str = ""
    learned: int = 0
    total: int = 0
    days: int | None = None
    per_day: int = 0
    too_easy: int = 0


@dataclass(frozen=True)
class SkillView:
    skill: str
    lapses: int
    due: object  # local datetime
    curve: str
    points: tuple  # (days from now, chance of remembering)
    grades: tuple  # (month-day, grade), the latest last

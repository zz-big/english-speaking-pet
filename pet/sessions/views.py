import datetime as dt
from dataclasses import dataclass, field
from enum import StrEnum

from ..core.coach import CHAT_LINES, TRANSLATIONS
from ..core.model import Forgotten, Item, Sense, Settings
from ..core.rules import DayStep, Grade, ModelKind, Skill, Strength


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
    spoken: int = 0  # sentences said in English today
    day: dt.date | None = None  # the learning day

    def left(self, step: DayStep) -> int:
        """How much of a step of the day is left."""
        return {DayStep.STUDY: self.new + self.due, DayStep.TEST: self.tests + self.to_say,
                DayStep.TRANSLATE: max(0, TRANSLATIONS - self.translated),
                DayStep.CHAT: max(0, CHAT_LINES - self.chatted)}[step]


@dataclass(frozen=True)
class Ahead:
    step: DayStep | None  # None when the step just left still has something to do, or the day is done
    day_done: bool
    day: MenuView


class Studied(StrEnum):
    """What adding a word to study would do."""
    ADDABLE = "addable"  # not studied, or found too easy
    WAITING = "waiting"  # added, comes with the next new words
    STUDYING = "studying"


@dataclass(frozen=True)
class WordView:
    """A word of an article in the dictionary."""
    item: Item
    senses: tuple[Sense, ...]
    studied: Studied


@dataclass(frozen=True)
class SettingsView:
    chosen: Settings
    deck: str
    deck_note: str
    remembered: int = 0
    models: dict[ModelKind, str] = field(default_factory=dict)  # the label of each; "": built in


@dataclass(frozen=True)
class StatsView:
    due: int
    new: int
    minutes: float
    streak: int
    memory: dict[Strength, int]
    recalled: int
    graded: int
    spent: float
    forgotten: tuple[Forgotten, ...] = ()
    deck: str = ""
    learned: int = 0
    total: int = 0
    days: int | None = None
    per_day: int = 0
    too_easy: int = 0


@dataclass(frozen=True)
class SkillView:
    skill: Skill
    lapses: int
    due: dt.datetime  # local
    curve: str
    points: tuple[tuple[int, float], ...]  # (days from now, chance of remembering)
    grades: tuple[tuple[str, Grade], ...]  # (month-day, grade), the latest last

"""What the pages are given: the data, already worked out, that each needs, for any interface to lay out."""
from dataclasses import dataclass


@dataclass(frozen=True)
class MenuView:
    items: tuple[str, ...]  # the menu's item names in order, numbered from 1
    new: int
    due: int
    tests: int
    deck: str
    silent: bool
    learned: int = 0  # the deck's progress, as agenda.deck_progress gives it
    total: int = 0
    days: int | None = None
    article: str = ""  # the title of the article read last


@dataclass(frozen=True)
class SettingsView:
    deck: str
    deck_note: str
    per_day: int
    chat_level: str
    speed: str
    timing: str
    silent: bool
    models: tuple[str, str] | None = None  # labels of the conversation and speech models ("": built in), when
    # they can be switched


@dataclass(frozen=True)
class StatsView:
    due: int
    new: int
    minutes: float  # rough time today's work takes
    streak: int
    memory: dict  # bucket to how many items: strong, learning, fading, weak
    recalled: int  # spaced reviews this week that were remembered
    graded: int  # spaced reviews this week
    spent: float  # minutes practised this week
    forgotten: tuple = ()  # core.model.Forgotten, most missed first
    deck: str = ""  # the deck's title and progress, as agenda.deck_progress gives it
    learned: int = 0
    total: int = 0
    days: int | None = None
    per_day: int = 0


@dataclass(frozen=True)
class SkillView:
    """One skill of an item, on its detail page."""
    skill: str
    lapses: int
    due: object  # local datetime
    curve: str
    points: tuple  # (days from now, chance of remembering)
    grades: tuple  # (month-day, grade), the latest last

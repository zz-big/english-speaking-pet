import datetime as dt
from dataclasses import dataclass
from enum import StrEnum


@dataclass(frozen=True)
class ChatLevel:
    speed: str
    translate_rank: int


CHAT_LEVELS = {
    "beginner": ChatLevel("slow", 2000),
    "intermediate": ChatLevel("normal", 5000),
    "advanced": ChatLevel("fast", 20000),
}


class Skill(StrEnum):
    RECALL_ZH = "recall_zh"
    RECALL_EN = "recall_en"
    SAY = "say"


class Step(StrEnum):
    """Where an entry is on its path; each step between new and done is the exercise of that name."""
    NEW = "new"
    FLASH = "flash"
    CHOOSE = "choose"
    ORDER = "order"
    FILL = "fill"
    SAY = "say"
    DONE = "done"
    KNOWN = "known"  # too easy: never practised again, until brought back


class Grade(StrEnum):
    GOOD = "good"
    HARD = "hard"
    AGAIN = "again"


class Objection(StrEnum):
    MISHEARD = "misheard"
    FINE = "fine"


class Judged(StrEnum):
    RIGHT = "right"
    ALSO_RIGHT = "also_right"  # said another way that is also right
    WRONG = "wrong"
    UNJUDGED = "unjudged"  # the model could not judge it
    NONE = "none"  # nothing was said


class Vote(StrEnum):
    USEFUL = "useful"
    UNNEEDED = "unneeded"
    MISHEARD = "misheard"


DAY_STARTS = 4
NEW, DONE, STUDY, KNOWN = Step.NEW, Step.DONE, Step.FLASH, Step.KNOWN
# A word's only test is writing it: choosing its meaning would only repeat what studying rated.
PATHS = {"word": (Step.FLASH, Step.FILL), "sentence": (Step.FLASH, Step.CHOOSE, Step.ORDER, Step.FILL, Step.SAY)}
# What the app may remember about the learner; anything else they say (health, money, beliefs, other people's
# lives) has no slot and is never kept. A single slot holds one value at a time.
SLOTS = ("job", "city", "family", "hobby", "goal", "event")
SINGLE_SLOTS = ("job", "city")
NOW, ENDED = "now", "ended"
ERROR_KINDS = ("tense", "agreement", "plural", "article", "verb_form", "preposition", "word_choice", "word_order",
               "other")
HARD_AFTER = 3  # lapses
STRONG_DAYS = 21  # FSRS stability


def now():
    return dt.datetime.now(dt.timezone.utc)


def learning_day(at=None) -> dt.date:
    at = (at or dt.datetime.now()).astimezone()
    return (at - dt.timedelta(hours=DAY_STARTS)).date()


def day_bounds(at=None):
    """UTC ISO strings. A day turns at 4 am, so late nights count as one."""
    at = (at or dt.datetime.now()).astimezone()
    start = (at - dt.timedelta(hours=DAY_STARTS)).replace(hour=DAY_STARTS, minute=0, second=0, microsecond=0)
    return [t.astimezone(dt.timezone.utc).isoformat() for t in (start, start + dt.timedelta(days=1))]


def grade_of(mistakes, hints, slips=1):
    return Grade.GOOD if mistakes + hints == 0 else Grade.HARD if mistakes + hints <= slips else Grade.AGAIN


def path(kind):
    return PATHS.get(kind, PATHS["sentence"])


def next_step(kind, step):
    steps = path(kind)
    return steps[steps.index(step) + 1] if steps.index(step) + 1 < len(steps) else DONE


def test_steps():
    return [s for s in steps_in_order() if s != STUDY]


def steps_in_order():
    seen = []
    for steps in PATHS.values():
        for i, step in enumerate(steps):
            if step not in seen:
                later = [s for s in steps[i + 1:] if s in seen]
                seen.insert(seen.index(later[0]) if later else len(seen), step)
    return seen

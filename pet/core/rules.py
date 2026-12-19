import datetime as dt
from dataclasses import dataclass


@dataclass(frozen=True)
class ChatLevel:
    talk: str
    speed: str
    translate_rank: int


CHAT_LEVELS = {
    "beginner": ChatLevel("The learner is a beginner. Use only the most common words. "
                          "Every sentence has at most 7 words.", "slow", 2000),
    "intermediate": ChatLevel("Use everyday words and sentences of at most 15 words.", "normal", 5000),
    "advanced": ChatLevel("Use natural, varied English as with a fluent friend.", "fast", 20000),
}
DAY_STARTS = 4
NEW, DONE, STUDY = "new", "done", "flash"
KNOWN = "known"  # too easy: never practised again, until brought back
# A word's only test is writing it: choosing its meaning would only repeat what studying rated.
PATHS = {"word": (STUDY, "fill"), "sentence": (STUDY, "choose", "order", "fill", "say")}
SKILLS = ("recall_zh", "recall_en", "say")
MISHEARD, FINE = "misheard", "fine"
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
    at = at or dt.datetime.now().astimezone()
    return (at - dt.timedelta(hours=DAY_STARTS)).date()


def day_bounds(at=None):
    """UTC ISO strings. A day turns at 4 am, so late nights count as one."""
    at = at or dt.datetime.now().astimezone()
    start = (at - dt.timedelta(hours=DAY_STARTS)).replace(hour=DAY_STARTS, minute=0, second=0, microsecond=0)
    return [t.astimezone(dt.timezone.utc).isoformat() for t in (start, start + dt.timedelta(days=1))]


def grade_of(mistakes, hints, slips=1):
    return "good" if mistakes + hints == 0 else "hard" if mistakes + hints <= slips else "again"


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

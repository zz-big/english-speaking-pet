"""Learning rules shared by every layer: steps, skills, grades and the learning day."""
import datetime as dt
from dataclasses import dataclass


@dataclass(frozen=True)
class ChatLevel:
    """Everything the chat difficulty setting decides."""
    talk: str  # how the chat model is told to talk
    speed: str  # the speech speed when the speed setting is "auto"
    # Sentences of words not studied yet come to translation only up to this rank (1 the most common).
    translate_rank: int


CHAT_LEVELS = {
    "beginner": ChatLevel("The learner is a beginner. Use only the most common words. "
                          "Every sentence has at most 7 words.", "slow", 2000),
    "intermediate": ChatLevel("Use everyday words and sentences of at most 15 words.", "normal", 5000),
    "advanced": ChatLevel("Use natural, varied English as with a fluent friend.", "fast", 20000),
}
DAY_STARTS = 4
# A new item goes through these exercises once, in order; its step is the name of the next one.
# NEW means not started yet and DONE means only scheduled reviews are left.
# The first step, STUDY, is a card the learner rates themself; the rest are tests, taken only when the learner
# chooses to, so studying never turns into a test that has to be passed. A word's test is writing it: choosing its
# meaning would only repeat what studying rated. A sentence's tests end by saying it. Silent sittings skip voice steps.
NEW, DONE, STUDY = "new", "done", "flash"
PATHS = {"word": (STUDY, "fill"), "sentence": (STUDY, "choose", "order", "fill", "say")}
SKILLS = ("recall_zh", "recall_en", "say")  # English to Chinese, Chinese to English, speaking
# What the learner can say against the judging of an answer: the recogniser misheard them, or their wording is
# fine too. Either way the answer counts as right; a misheard one is marked so for tuning.
MISHEARD, FINE = "misheard", "fine"
HARD_AFTER = 3  # lapses that make an item a weak spot
STRONG_DAYS = 21  # stability at which an item counts as remembered well


def now():
    return dt.datetime.now(dt.timezone.utc)


def day_bounds(at=None):
    """Start and end of the local day as UTC ISO strings. A day turns at 4 am, so late nights count as one."""
    at = at or dt.datetime.now().astimezone()
    start = (at - dt.timedelta(hours=DAY_STARTS)).replace(hour=DAY_STARTS, minute=0, second=0, microsecond=0)
    return [t.astimezone(dt.timezone.utc).isoformat() for t in (start, start + dt.timedelta(days=1))]


def grade_of(mistakes, hints, slips=1):
    """Clean is good, one slip or hint is hard, more is again."""
    return "good" if mistakes + hints == 0 else "hard" if mistakes + hints <= slips else "again"


def path(kind):
    """The learning steps for a kind of item; unknown kinds learn like sentences."""
    return PATHS.get(kind, PATHS["sentence"])


def next_step(kind, step):
    """The step after `step`, or DONE after the last one."""
    steps = path(kind)
    return steps[steps.index(step) + 1] if steps.index(step) + 1 < len(steps) else DONE


def test_steps():
    """The steps after studying, in the order a test works through them."""
    return [s for s in steps_in_order() if s != STUDY]


def steps_in_order():
    """Every learning step once, in the order a session works through them."""
    seen = []
    for steps in PATHS.values():
        for i, step in enumerate(steps):
            if step not in seen:
                later = [s for s in steps[i + 1:] if s in seen]
                seen.insert(seen.index(later[0]) if later else len(seen), step)
    return seen

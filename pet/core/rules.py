from dataclasses import dataclass
from enum import StrEnum


class Level(StrEnum):
    """The chat level a learner chose."""
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class Speed(StrEnum):
    SLOW = "slow"
    NORMAL = "normal"
    FAST = "fast"
    AUTO = "auto"  # as the chat level says


class Timing(StrEnum):
    """When chat corrections are given."""
    END = "end"
    NOW = "now"
    OFF = "off"


class DecisionKind(StrEnum):
    """The learner's word on what the app remembers, as stored in memory_decision.kind."""
    YES = "yes"  # the change asked about stands
    NO = "no"
    FORGET = "forget"  # this value, for good


class Language(StrEnum):
    """What a recording is heard as."""
    ENGLISH = "English"
    CHINESE = "Chinese"


@dataclass(frozen=True)
class ChatLevel:
    speed: Speed
    translate_rank: int


CHAT_LEVELS = {
    Level.BEGINNER: ChatLevel(Speed.SLOW, 2000),
    Level.INTERMEDIATE: ChatLevel(Speed.NORMAL, 5000),
    Level.ADVANCED: ChatLevel(Speed.FAST, 20000),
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


class Rating(StrEnum):
    """What the learner says of a card once its back is shown, or of the word on its front."""
    KNEW = "knew"
    UNSURE = "unsure"
    FORGOT = "forgot"
    KNOWN = "known"  # too easy to keep studying
    REPORTED = "reported"  # the card is wrong


class Objection(StrEnum):
    MISHEARD = "misheard"
    FINE = "fine"


class Judged(StrEnum):
    RIGHT = "right"
    ALSO_RIGHT = "also_right"  # said another way that is also right
    WRONG = "wrong"
    UNJUDGED = "unjudged"  # the model could not judge it
    NONE = "none"  # nothing was said


class Result(StrEnum):
    """What became of an answer, as logged."""
    ANSWERED = "answered"  # graded: its mistakes and hints are what the learner made
    UNJUDGED = "unjudged"  # the model could not judge it
    KNOWN = "known"  # found too easy
    REPORTED = "reported"  # the entry was reported wrong


class Vote(StrEnum):
    USEFUL = "useful"
    UNNEEDED = "unneeded"
    MISHEARD = "misheard"


class Task(StrEnum):
    """What a model call was for, as logged in `model_call.task`."""
    JUDGE_TO_EN = "judge_to_en"
    JUDGE_TO_ZH = "judge_to_zh"
    OPEN = "open"
    REPLY = "reply"
    EASIER = "easier"
    HINT = "hint"
    TRANSLATE_LINE = "translate_line"
    CHECK = "check"
    EXPLAIN = "explain"
    RENDER = "render"
    EXTRACT = "extract"
    SUMMARIZE = "summarize"
    TERMS = "terms"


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

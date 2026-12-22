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


class Coat(StrEnum):
    """The desktop pet's colour."""
    BLACK = "black"
    WHITE = "white"
    AUTO = "auto"  # white while the system is dark


class Theme(StrEnum):
    """The desktop pages' colours."""
    AUTO = "auto"  # as the system
    LIGHT = "light"
    DARK = "dark"


class PetSize(StrEnum):
    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"


class Liveliness(StrEnum):
    """How often the desktop pet plays."""
    CALM = "calm"
    NORMAL = "normal"
    LIVELY = "lively"


class DecisionKind(StrEnum):
    """The learner's word on what the app remembers, as stored in memory_decision.kind."""
    YES = "yes"  # the change asked about stands
    NO = "no"
    FORGET = "forget"  # this value, for good


class Backend(StrEnum):
    AUTO = "auto"
    CUDA = "CUDA"
    METAL = "Metal"
    VULKAN = "Vulkan"
    CPU = "CPU"


class ModelKind(StrEnum):
    """The two models the app runs, as config.toml's sections and the <kind>_model settings name them."""
    LLM = "llm"
    ASR = "asr"


class AsrApi(StrEnum):
    """How a speech server is asked, as config.toml's api names it."""
    CHAT = "chat"  # the audio in a chat message
    TRANSCRIPTIONS = "transcriptions"


class Language(StrEnum):
    """Of a text, an article (article.lang) or what a recording is heard as."""
    ENGLISH = "en"
    CHINESE = "zh"


class ArticleView(StrEnum):
    """What of an article is shown, as stored in article.view; pressing a goes round them in this order."""
    BOTH = "both"
    ENGLISH = "en"
    CHINESE = "zh"


class Greeting(StrEnum):
    """How the pet starts a question by the folded window, or asks the learner back when it has none."""
    MORNING = "morning"
    QUICK = "quick"
    EVENING = "evening"
    GO_ON = "go_on"  # the day is not done
    CHAT = "chat"  # the day's next step is a chat
    MORE = "more"  # the day is done


class DayStep(StrEnum):
    """The day's practice, in the order the menu suggests it."""
    STUDY = "study"
    TEST = "test"
    TRANSLATE = "translate"
    CHAT = "chat"


@dataclass(frozen=True)
class ChatLevel:
    speed: Speed
    translate_rank: int


CHAT_LEVELS = {
    Level.BEGINNER: ChatLevel(Speed.SLOW, 2000),
    Level.INTERMEDIATE: ChatLevel(Speed.NORMAL, 5000),
    Level.ADVANCED: ChatLevel(Speed.FAST, 20000),
}


class EntryKind(StrEnum):
    WORD = "word"
    SENTENCE = "sentence"


class TurnKind(StrEnum):
    """Where a line the learner said was heard, as logged in turn.kind."""
    CHAT = "chat"
    DRILL = "drill"
    TRANSLATE = "translate"


class Activity(StrEnum):
    """What else an answer is logged under in review.exercise, besides the steps."""
    TRANSLATE = "translate"
    CHAT = "chat"  # a target used in chat
    IMPLIED = "implied"  # a skill graded by another answer


class Origin(StrEnum):
    """Where a sentence of the learner's own came from, as stored in my_entry.origin."""
    CHAT = "chat"
    MINE = "mine"  # older entries, still learned


class Slot(StrEnum):
    """What the app may remember about the learner; anything else they say (health, money, beliefs, other people's
    lives) has no slot and is never kept."""
    JOB = "job"
    CITY = "city"
    FAMILY = "family"
    HOBBY = "hobby"
    GOAL = "goal"
    EVENT = "event"


class FactStatus(StrEnum):
    NOW = "now"
    ENDED = "ended"  # no longer true


class ErrorKind(StrEnum):
    TENSE = "tense"
    AGREEMENT = "agreement"
    PLURAL = "plural"
    ARTICLE = "article"
    VERB_FORM = "verb_form"
    PREPOSITION = "preposition"
    WORD_CHOICE = "word_choice"
    WORD_ORDER = "word_order"
    OTHER = "other"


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


class Strength(StrEnum):
    """How well something met is remembered."""
    STRONG = "strong"
    LEARNING = "learning"
    FADING = "fading"  # due for review
    WEAK = "weak"  # forgotten again and again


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
PATHS = {EntryKind.WORD: (Step.FLASH, Step.FILL),
         EntryKind.SENTENCE: (Step.FLASH, Step.CHOOSE, Step.ORDER, Step.FILL, Step.SAY)}
SLOTS = tuple(Slot)
SINGLE_SLOTS = (Slot.JOB, Slot.CITY)  # each holds one value at a time
ERROR_KINDS = tuple(ErrorKind)
HARD_AFTER = 3  # lapses
SLIPS = 1  # mistakes and hints an answer may have and still not be forgotten
STRONG_DAYS = 21  # FSRS stability


def grade_of(mistakes, hints, slips=SLIPS):
    return Grade.GOOD if mistakes + hints == 0 else Grade.HARD if mistakes + hints <= slips else Grade.AGAIN


def often_forgotten(lapses):
    return lapses >= HARD_AFTER


def path(kind):
    return PATHS.get(kind, PATHS[EntryKind.SENTENCE])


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

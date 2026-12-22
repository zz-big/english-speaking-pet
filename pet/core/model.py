import datetime as dt
from dataclasses import dataclass, field
from enum import StrEnum

from .rules import (NEW, SLIPS, ArticleView, Coat, EntryKind, Grade, Language, Level, Liveliness, Objection, Origin,
                    PetSize, Result, Skill, Speed, Theme, Timing, grade_of, often_forgotten)


@dataclass(frozen=True)
class Memory:
    skill: Skill
    card: str  # the scheduler's own record, opaque to the app
    due: dt.datetime
    lapses: int = 0


@dataclass(frozen=True)
class Item:
    id: str  # stable: learning records are keyed by it
    kind: EntryKind
    en: str
    zh: str
    use_en: str
    use_zh: str
    gap: str
    ipa: str = ""
    note: str = ""
    rank: int = 0
    mine: bool = False
    step: str = NEW  # a Step, or the name of an exercise registered later
    memory: Memory | None = None

    @property
    def weak(self):
        return self.memory is not None and often_forgotten(self.memory.lapses)


@dataclass(frozen=True)
class Score:
    """How well an answer went."""
    mistakes: int = 0
    hints: int = 0
    slips: int = SLIPS  # of both together, before the entry counts as forgotten
    objection: Objection | None = None  # what made a verdict of wrong right

    @property
    def grade(self) -> Grade:
        return grade_of(self.mistakes, self.hints, self.slips)

    @property
    def clean(self) -> bool:
        return self.mistakes + self.hints <= self.slips


@dataclass(frozen=True)
class Answer:
    """One answer as logged, with all it changes."""
    exercise: str  # a Step or an Activity, or the name of an exercise registered later
    score: Score = Score()
    seconds: float = 0.0
    skill: Skill | None = None  # the one it grades
    text: str | None = None  # what the learner said or wrote
    result: Result = Result.ANSWERED
    step: str | None = None  # where the entry moves on to


@dataclass(frozen=True)
class Sense:
    pos: str
    zh: str


@dataclass(frozen=True)
class Example:
    en: str
    zh: str
    gap: str


@dataclass(frozen=True)
class Deck:
    id: str
    title: str
    note: str
    shelf: str


@dataclass(frozen=True)
class DeckProgress:
    learned: int
    total: int

    @property
    def left(self):
        return self.total - self.learned


@dataclass(frozen=True)
class Confusion:
    item: Item
    n: int


@dataclass(frozen=True)
class Phrase:
    id: str
    en: str
    forms: tuple[str, ...] = ()


@dataclass(frozen=True)
class OwnEntry:
    """A sentence of the learner's own, kept for learning."""
    en: str
    zh: str
    origin: Origin
    gap: str = ""
    note: str = ""


@dataclass(frozen=True)
class Sentence:
    entry_id: str
    en: str
    zh: str


@dataclass(frozen=True)
class Today:
    new: tuple[Item, ...] = ()
    untested: tuple[Item, ...] = ()
    recall_zh: tuple[Item, ...] = ()
    recall_en: tuple[Item, ...] = ()
    say: tuple[Item, ...] = ()

    def due(self, skill):
        return getattr(self, Skill(skill))

    def tests(self, silent):
        return self.to_write() + (0 if silent else self.to_say())

    def to_write(self):
        return len({i.id for i in (*self.untested, *self.recall_en)})

    def to_say(self):
        return len({i.id for i in self.say} - {i.id for i in (*self.untested, *self.recall_en)})

    def reviews(self):
        return len({i.id for i in (*self.recall_zh, *self.recall_en)})


@dataclass(frozen=True)
class Settings:
    deck: str = ""
    chat_level: Level = Level.INTERMEDIATE
    speed: Speed = Speed.AUTO
    correct: Timing = Timing.END
    new_per_day: int = 30
    silent: bool = True
    llm_model: str = ""
    asr_model: str = ""
    remind_every: int = 30  # minutes between the desktop pet's reminders; 0: never
    pet_name: str = "Taotao"  # the cat's; the app keeps its own
    pet_hidden: bool = False  # the desktop pet put away in the menu bar
    in_dock: bool = False  # the desktop app shown in the Dock too
    coat: Coat = Coat.AUTO
    theme: Theme = Theme.AUTO
    pet_size: PetSize = PetSize.MEDIUM
    liveliness: Liveliness = Liveliness.NORMAL
    pet_at: str = ""  # the desktop pet's bottom right corner on the screen, "x,y"; "": near the screen's


ARTICLE_VIEWS = tuple(ArticleView)


@dataclass(frozen=True)
class Article:
    id: int
    title: str
    lang: Language
    created_at: dt.datetime
    read_at: dt.datetime | None = None
    view: ArticleView = ArticleView.BOTH
    paragraphs: int = 0
    translated: int = 0

    @property
    def done(self):
        return self.translated == self.paragraphs


@dataclass(frozen=True)
class Paragraph:
    n: int
    source: str
    target: str | None = None
    model: str = ""


@dataclass(frozen=True)
class Backup:
    """A copy of the learning records in the backups' folder."""
    name: str
    at: dt.datetime
    learned: int


@dataclass(frozen=True)
class CardState:
    entry_id: str
    step: str
    card: str | None
    due: dt.datetime | None
    lapses: int


@dataclass(frozen=True)
class Forgotten:
    entry_id: str
    en: str
    zh: str
    misses: int
    mixed: str | None


@dataclass(frozen=True)
class ExerciseStat:
    exercise: str
    n: int
    ms: float
    clean: float


@dataclass(frozen=True)
class Graded:
    at: dt.datetime
    grade: Grade


@dataclass(frozen=True)
class Term:
    source: str
    target: str


class CallOutcome(StrEnum):
    OK = "ok"
    MALFORMED = "malformed"  # asked twice, never in the shape asked for
    INVALID = "invalid"  # in shape, but failed the task's own check twice
    FAILED = "failed"
    STOPPED = "stopped"  # a stream left before its end
    TRUNCATED = "truncated"  # stopped at the token limit


@dataclass(frozen=True)
class EarlierLine:
    """What the learner said in a chat before."""
    turn_id: int
    at: dt.datetime
    text: str


@dataclass(frozen=True)
class ModelCall:
    task: str
    model: str
    outcome: CallOutcome
    ms: int
    attempts: int = 1
    first_ms: int | None = None
    sent: int = 0  # characters, a stand-in for tokens that needs no tokenizer
    received: int = 0


@dataclass(frozen=True)
class CallStat:
    task: str
    n: int
    failed: int
    median_ms: int


@dataclass(frozen=True)
class Overruled:
    """Answers a model judged, and how many of them the learner said it judged wrong."""
    exercise: str
    n: int
    overruled: int
    misheard: int  # of those, because it judged words never said


@dataclass(frozen=True)
class Tech:
    turns: dict = field(default_factory=dict)  # (kind, misheard) to count
    first_sound: tuple[int, ...] = ()  # ms, sorted
    votes: dict = field(default_factory=dict)
    overruled: tuple[Overruled, ...] = ()
    calls: tuple[CallStat, ...] = ()


@dataclass(frozen=True)
class About:
    version: str
    repository: str = ""  # its page on GitHub, once it has one

    @property
    def latest(self):
        """The newest release: what changed and the command that updates to it."""
        return f"{self.repository}/releases/latest" if self.repository else ""

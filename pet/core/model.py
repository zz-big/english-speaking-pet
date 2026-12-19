"""The things the app works with: what is learned, how well it is remembered, and the learner's settings.

Plain frozen values. Adapters build them from storage; features and screens only read their fields.
"""
from dataclasses import dataclass, field

from .rules import HARD_AFTER, NEW, SKILLS


@dataclass(frozen=True)
class Memory:
    """The FSRS state of one skill of one item. `card` is the scheduler's own record, opaque to the app."""
    skill: str
    card: str
    due: str  # UTC ISO time
    lapses: int = 0


@dataclass(frozen=True)
class Item:
    """Something to learn: a word, a sentence from the library, or one of the learner's own (`mine`)."""
    id: str  # stable: w:agree, s:<lowercase english>, m:<n>
    kind: str  # word | sentence
    en: str
    zh: str
    use_en: str  # the word in use: a sentence with it, the word alone, or the sentence itself
    use_zh: str
    gap: str  # the part of use_en to write
    ipa: str = ""
    note: str = ""
    rank: int = 0  # how common: 1 the most common; 0 for the learner's own
    mine: bool = False
    step: str = NEW  # the next learning exercise, or DONE
    memory: Memory | None = None  # the skill under review, when the item comes as a due review

    @property
    def weak(self):
        """Forgotten often enough to need extra help."""
        return self.memory is not None and self.memory.lapses >= HARD_AFTER


@dataclass(frozen=True)
class Sense:
    pos: str
    zh: str


@dataclass(frozen=True)
class Example:
    """A sentence that uses an item, and the part of it to fill in."""
    en: str
    zh: str
    gap: str


@dataclass(frozen=True)
class Deck:
    id: str
    title: str
    note: str
    shelf: str  # the group it is listed under


@dataclass(frozen=True)
class DeckProgress:
    """How far the learner is through a deck: its items, and how many of them were started."""
    learned: int
    total: int

    @property
    def left(self):
        return self.total - self.learned


@dataclass(frozen=True)
class Confusion:
    """Another item the learner chose or wrote instead, and how often."""
    item: Item
    n: int


@dataclass(frozen=True)
class Phrase:
    """A recently learned item, as it would be used in a chat: a word in any of its forms, or a whole sentence."""
    id: str
    en: str
    forms: tuple[str, ...] = ()


@dataclass(frozen=True)
class Sentence:
    """A sentence to translate, from the item it belongs to."""
    entry_id: str
    en: str
    zh: str


@dataclass(frozen=True)
class Today:
    """What the day holds: new items, items studied but not tested, and due reviews per skill, most at risk first."""
    new: tuple[Item, ...] = ()
    untested: tuple[Item, ...] = ()
    recall_zh: tuple[Item, ...] = ()
    recall_en: tuple[Item, ...] = ()
    say: tuple[Item, ...] = ()

    def due(self, skill):
        assert skill in SKILLS, skill
        return getattr(self, skill)

    def tests(self, silent):
        """How many items a test would take up."""
        return len({i.id for i in (*self.untested, *self.recall_en, *(() if silent else self.say))})

    def reviews(self):
        """How many items have a review of recognition or writing due."""
        return len({i.id for i in (*self.recall_zh, *self.recall_en)})


@dataclass(frozen=True)
class Settings:
    """The learner's choices, with their defaults."""
    deck: str = ""  # empty until the first run has the learner choose one
    chat_level: str = "intermediate"  # beginner | intermediate | advanced: how plainly chat talks
    speed: str = "auto"  # slow | normal | fast | auto
    correct: str = "end"  # when chat corrections come: end | now | off
    new_per_day: int = 30
    silent: bool = True  # practice without speaking, by default
    llm_model: str = ""
    asr_model: str = ""


# Articles: the learner's own reading, kept apart from what is learned.

ARTICLE_VIEWS = ("both", "en", "zh")  # how an article is read: side by side, English only, Chinese only


@dataclass(frozen=True)
class Article:
    """A pasted article. `lang` is the language pasted (zh | en); the paragraphs are translated into the other."""
    id: int
    title: str
    lang: str
    created_at: str  # UTC ISO time
    read_at: str | None = None
    view: str = "both"  # one of ARTICLE_VIEWS, kept per article
    paragraphs: int = 0
    translated: int = 0

    @property
    def done(self):
        """Every paragraph has its translation."""
        return self.translated == self.paragraphs


@dataclass(frozen=True)
class Paragraph:
    """One paragraph as pasted (`source`) and its machine translation (`target`); None until it is translated or
    while its translation failed. `model`: the model that translated it."""
    n: int
    source: str
    target: str | None = None
    model: str = ""


# What the statistics read.

@dataclass(frozen=True)
class CardState:
    """A started item with one of its recognition or writing cards (none yet: card is None)."""
    entry_id: str
    step: str
    card: str | None
    due: str | None
    lapses: int


@dataclass(frozen=True)
class Forgotten:
    """An item often got wrong on a first try of the day, with what it was most mixed up with."""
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
    clean: float  # share of answers without a mistake or hint


@dataclass(frozen=True)
class Graded:
    """One graded answer in an item's history."""
    at: str
    grade: str


@dataclass(frozen=True)
class Tech:
    """How speech and corrections have worked."""
    turns: dict = field(default_factory=dict)  # (kind, misheard) to count
    first_sound: tuple[int, ...] = ()  # ms until the friend's reply started, sorted
    votes: dict = field(default_factory=dict)  # vote to count

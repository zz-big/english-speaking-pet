"""What the app needs from the outside world. Adapters implement these; the rest of the app only sees them.

Capabilities build on each other: a ChatModel streams text, a StructuredModel also answers in JSON,
and Models adds speech recognition and loading on first use. Code that needs less asks for less.

What is learned and how it went is kept in six parts, handed round together as Records: the Library
(items to learn), Progress (steps and memory), the learner's Settings, the TalkLog (speech and corrections),
Statistics, and the learner's Articles. The Scheduler is the memory model (FSRS) that Progress and the
statistics consult.
"""
import datetime as dt
from dataclasses import dataclass
from typing import Iterator, Protocol, runtime_checkable

from .model import (Article, CardState, Confusion, Deck, DeckProgress, Example, ExerciseStat, Forgotten, Graded,
                    Item, Memory, Paragraph, Phrase, Sense, Sentence, Settings, Tech)


class ModelError(RuntimeError):
    """A local model did not answer, or answered something unusable."""


class MicrophoneError(RuntimeError):
    """Recording could not start; the message holds the recorder's own error, if any."""


@runtime_checkable
class Recognizer(Protocol):
    def transcribe(self, samples, language: str = "English") -> str:
        """16 kHz mono int16 samples to text in `language` (English or Chinese)."""


@runtime_checkable
class ChatModel(Protocol):
    def chat(self, messages, max_tokens: int = 90) -> Iterator[str]:
        """Stream the reply to an OpenAI-style message list."""


@runtime_checkable
class StructuredModel(ChatModel, Protocol):
    def ask(self, system: str, user: str, schema: dict, max_tokens: int = 200) -> dict:
        """One deterministic answer that follows the JSON schema."""


@runtime_checkable
class Models(Recognizer, StructuredModel, Protocol):
    def ensure(self) -> None:
        """Load the models now; they otherwise load on first use."""


@runtime_checkable
class Voice(Protocol):
    rate: int

    def say(self, text: str) -> None:
        """Queue a sentence to speak."""

    def stop(self) -> None:
        """Stop speaking at once and drop what is queued."""

    def wait(self) -> None:
        """Return when everything queued has been spoken."""


class Recording(Protocol):
    def stop(self):
        """Stop and return the samples."""

    def cancel(self) -> None:
        """Stop and drop the audio."""


@runtime_checkable
class Microphone(Protocol):
    def start(self) -> Recording:
        """Start recording; raise MicrophoneError when the microphone cannot be opened."""

    def quality(self, samples) -> tuple[float, float]:
        """Seconds of speech and dB between speech and background."""


# Memory and records

class Scheduler(Protocol):
    """The memory model. A card is its own record of one skill, opaque to the app; None is a skill never graded."""

    def review(self, card: str | None, grade: str, at: dt.datetime) -> tuple[str, dt.datetime]:
        """The card after an answer graded good, hard or again, and when it is due next."""

    def last_review(self, card: str | None) -> dt.datetime | None: ...

    def recall(self, card: str | None, at: dt.datetime) -> float:
        """Chance of remembering at `at`; 0 for no card."""

    def stability(self, card: str) -> float:
        """Days until recall falls to 90 %."""


class Library(Protocol):
    """Everything there is to learn: the word library, and the learner's own sentences on top."""

    def item(self, entry_id: str) -> Item | None: ...

    def unseen(self, deck: str, n: int) -> list[Item]:
        """The next n items never started: the learner's own, then the deck's, the easiest first."""

    def neighbours(self, item: Item, n: int = 40) -> list[Item]:
        """Items like this one, for wrong options: same kind, about as common, at random."""

    def senses(self, entry_id: str) -> list[Sense]: ...

    def sentences(self, entry_id: str) -> list[Example]:
        """Sentences from the library that use it."""

    def decks(self) -> list[Deck]: ...

    def deck_progress(self, deck: str) -> DeckProgress:
        """How many items the deck has, and how many of them were started."""

    def to_translate(self, most: int, n: int) -> list[Sentence]:
        """Sentences to translate: the least translated first, from what was studied before the rest;
        of what was not studied, only sentences of words at most this rank (1 the most common)."""

    def add_item(self, en: str, zh: str, origin: str, gap: str = "", note: str = "") -> bool:
        """One of the learner's own sentences; origin is mine or chat. False when the English is there already."""

    def report(self, entry_id: str) -> None:
        """The learner says the card is wrong: it is not offered again."""


class Progress(Protocol):
    """Where each started item is, and its memory. Every answer is logged; grading a skill and logging the
    answer happen together, so the log can always rebuild the memory."""

    def set_step(self, entry_id: str, step: str) -> None: ...

    def untested(self) -> list[Item]:
        """Studied, with tests still to take; the earliest first."""

    def due(self, skill: str, before: str) -> list[Item]:
        """Items with this skill due before `before`, each with its memory, most at risk first."""

    def never_said(self) -> list[Item]:
        """Items that can be written but were never said: speaking has no card for them yet."""

    def learned_since(self, at: str) -> int: ...

    def memory(self, entry_id: str, skill: str) -> Memory | None: ...

    def memories(self, entry_id: str) -> list[Memory]: ...

    def history(self, entry_id: str, skill: str) -> list[Graded]: ...

    def log(self, entry_id: str, exercise: str, mistakes: int = 0, hints: int = 0, seconds: float = 0.0,
            skill: str | None = None, answer: str | None = None, slips: int = 1) -> str | None:
        """Log an answer; with a skill, also grade it, the first time in a learning day. Return the grade given."""

    def confused(self, entry_id: str, other_id: str) -> None: ...

    def confusions(self, entry_id: str) -> list[Confusion]:
        """What it was mixed up with, most often first."""

    def recent_phrases(self, n: int = 5) -> list[Phrase]: ...


class SettingsStore(Protocol):
    def load(self) -> Settings: ...

    def save(self, **changes) -> None:
        """Change some settings, by field name."""


class TalkLog(Protocol):
    """What was heard and said, to measure speech recognition and corrections."""

    def log_turn(self, kind: str, heard: str, voice: bool, asr_ms: int | None = None, reply: str = "",
                 first_sound_ms: int | None = None) -> int:
        """Return the turn's id, to mark it misheard later."""

    def mark_misheard(self, turn_id: int) -> None: ...

    def log_correction(self, heard: str, corrected: str, vote: str) -> None: ...


class Statistics(Protocol):
    def pace(self, since: str) -> dict[str, float]:
        """Average milliseconds per answer, by exercise."""

    def practice_times(self) -> list[str]: ...

    def spaced_grades(self, since: str) -> list[str]:
        """Grades given at least a day after the skill's previous one."""

    def minutes_spent(self, since: str) -> float: ...

    def card_states(self) -> list[CardState]: ...

    def forgotten(self, n: int) -> list[Forgotten]: ...

    def exercise_stats(self) -> list[ExerciseStat]: ...

    def tech(self) -> Tech: ...


class Articles(Protocol):
    """The learner's articles. The text as pasted is never changed; only translations are replaced."""

    def all(self) -> list[Article]:
        """Most recently read (or added) first."""

    def get(self, article_id: int) -> Article | None: ...

    def add(self, title: str, lang: str, paragraphs: list[str]) -> int:
        """Keep a new article; return its id."""

    def paragraphs(self, article_id: int) -> list[Paragraph]: ...

    def translated(self, article_id: int, n: int, target: str, model: str) -> None: ...

    def untranslate(self, article_id: int) -> None:
        """Drop every translation, to translate the article again."""

    def opened(self, article_id: int) -> None: ...

    def rename(self, article_id: int, title: str) -> None: ...

    def set_view(self, article_id: int, view: str) -> None: ...

    def delete(self, article_id: int) -> None: ...


@dataclass(frozen=True)
class Records:
    """The learner's records, in their parts; built once in app.py."""
    library: Library
    progress: Progress
    settings: SettingsStore
    talk: TalkLog
    stats: Statistics
    articles: Articles
    scheduler: Scheduler

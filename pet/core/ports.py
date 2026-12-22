import datetime as dt
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Iterator, Protocol, runtime_checkable

from .clock import Clock
from .rules import ArticleView, ErrorKind, Grade, Language, Skill, Slot, TurnKind, Vote
from .profile import Decision, Fact, Observation
from .model import (Answer, Article, Backup, CardState, Confusion, Deck, DeckProgress, EarlierLine, Example,
                    ExerciseStat, Forgotten, Graded, Item, Memory, ModelCall, OwnEntry, Paragraph, Term, Phrase,
                    Sense, Sentence, Settings, Tech)


class ModelError(RuntimeError): ...


class MalformedAnswer(ModelError): ...


class Truncated(ModelError):
    """The answer reached its token limit: what came before is only part of it."""


class MicrophoneError(RuntimeError): ...


class BackupError(RuntimeError):
    """A copy could not be made or taken up; the records are as they were."""


class DownloadError(RuntimeError): ...


class ModelFiles(Protocol):
    """The built-in models, fetched when the app is first opened."""

    def missing(self) -> int:
        """Bytes still to fetch."""

    def fetch(self) -> Iterator[tuple[int, int]]:
        """Bytes there and in all, as they come; DownloadError when it stops, to go on from there another time."""


class Problem(StrEnum):
    """Why nothing came of a recording."""
    NO_MODEL = "no_model"
    NO_MICROPHONE = "no_microphone"
    NOT_HEARD = "not_heard"


@dataclass(frozen=True)
class Heard:
    text: str | None = None
    problem: Problem | None = None
    detail: str = ""
    noisy: bool = False
    asr_ms: int | None = None  # how long recognition took
    released_at: float | None = None  # perf_counter when the learner stopped talking


SAMPLE_RATE = 16000  # speech is mono int16 samples at this rate, from the microphone to the recogniser
WORDS_A_MINUTE = 165  # normal speed of speech, and what macOS's `say` uses by default


@runtime_checkable
class Recognizer(Protocol):
    def transcribe(self, samples, language: Language = Language.ENGLISH) -> str: ...


@runtime_checkable
class ChatModel(Protocol):
    def chat(self, messages, max_tokens: int) -> Iterator[str]: ...


@runtime_checkable
class StructuredModel(ChatModel, Protocol):
    def ask(self, system: str, user: str, schema: dict, max_tokens: int, temperature: float) -> dict: ...


@runtime_checkable
class Models(Recognizer, StructuredModel, Protocol):
    def ensure(self) -> None: ...


@runtime_checkable
class Voice(Protocol):
    rate: int

    def say(self, text: str) -> None: ...

    def stop(self) -> None: ...

    def speaking(self) -> bool:
        """Something is being said, or waits to be."""

    def prepare(self, visible: bool, warm: bool) -> None:
        """Whether the window shows, and whether something is likely to be said soon. Out of sight it is silent."""

    def close(self) -> None: ...


class Recording(Protocol):
    def stop(self): ...

    def cancel(self) -> None: ...


@runtime_checkable
class Microphone(Protocol):
    def start(self) -> Recording: ...

    def quality(self, samples) -> tuple[float, float]:
        """Seconds of speech and dB between speech and background."""


class Scheduler(Protocol):
    """A card is the scheduler's own record of one skill, opaque to the app; None is a skill never graded."""

    def review(self, card: str | None, grade: Grade, at: dt.datetime) -> tuple[str, dt.datetime]: ...

    def last_review(self, card: str | None) -> dt.datetime | None: ...

    def recall(self, card: str | None, at: dt.datetime) -> float: ...

    def stability(self, card: str) -> float:
        """Days until recall falls to 90 %."""


class Library(Protocol):
    def item(self, entry_id: str) -> Item | None: ...

    def unseen(self, deck: str, n: int) -> list[Item]: ...

    def neighbours(self, item: Item, n: int) -> list[Item]: ...

    def word(self, text: str) -> Item | None:
        """The dictionary's word with this spelling, or with this among its forms."""

    def senses(self, entry_id: str) -> list[Sense]: ...

    def sentences(self, entry_id: str) -> list[Example]: ...

    def decks(self) -> list[Deck]: ...

    def deck_progress(self, deck: str) -> DeckProgress: ...

    def to_translate(self, most: int, n: int) -> list[Sentence]: ...

    def translations_of(self, entry_ids: list[str]) -> list[Sentence]:
        """One sentence of each entry that has one, in the order asked."""


class Queue(Protocol):
    """What there is to practise; read by the agenda."""

    def untested(self) -> list[Item]: ...

    def due(self, skill: Skill, before: dt.datetime) -> list[Item]: ...

    def never_said(self) -> list[Item]: ...

    def learned_since(self, at: dt.datetime) -> int:
        """Entries first seen since then, less those found too easy."""

    def recent_phrases(self, n: int) -> list[Phrase]: ...

    def phrases(self, entry_ids: list[str]) -> list[Phrase]: ...

    def missed_translations(self, n: int, before: dt.datetime) -> list[str]:
        """Entries whose last translation was wrong and made before `before`, the latest first."""


class Answers(Protocol):
    """What practising writes, and reads while the learner answers. Grading a skill and logging the answer happen
    together, so the log can always rebuild the memory."""

    def log(self, entry_id: str, answer: Answer) -> Grade | None:
        """All it changes in one transaction: the skill's memory if graded, the step if given, a report if reported.
        Returns the grade given, if any: a skill already graded the same day keeps its memory."""

    def set_step(self, entry_id: str, step: str) -> None: ...

    def memory(self, entry_id: str, skill: Skill) -> Memory | None: ...

    def confused(self, entry_id: str, other_id: str) -> None: ...

    def confusions(self, entry_id: str) -> list[Confusion]: ...


class Memories(Protocol):
    """What is known of each entry, for looking at it; and the entries found too easy."""

    def memories(self, entry_id: str) -> list[Memory]: ...

    def history(self, entry_id: str, skill: Skill) -> list[Graded]: ...

    def known(self) -> list[Item]: ...

    def bring_back(self, entry_id: str) -> None:
        """A too easy entry becomes new again."""

    def want(self, entry_id: str) -> None:
        """Studied before other new entries, whatever the deck; one too easy becomes new again."""

    def wanted(self, entry_id: str) -> bool: ...


class Progress(Queue, Answers, Memories, Protocol):
    """The learning records of each entry, as one store keeps them."""


class SettingsStore(Protocol):
    def load(self) -> Settings: ...

    def save(self, **changes) -> None: ...


class TurnLog(Protocol):
    def log_turn(self, kind: TurnKind, heard: str, voice: bool, asr_ms: int | None = None, reply: str = "",
                 first_sound_ms: int | None = None) -> int: ...

    def mark_misheard(self, turn_id: int) -> None: ...

    def unremembered(self, since: dt.datetime, most: int) -> list[EarlierLine]:
        """The newest chat lines since then not yet gone through for what the learner said about themselves, oldest
        first, less what was misheard."""

    def remembered(self, turn_ids: list[int]) -> None: ...

    def done_since(self, since: dt.datetime) -> dict[str, int]:
        """Sentences translated and chat turns since then."""

    def spoken_since(self, since: dt.datetime) -> list[str]:
        """What the learner said aloud since then, less what was misheard."""

    def log_correction(self, heard: str, corrected: str, vote: Vote, kind: ErrorKind | None = None,
                       keep: OwnEntry | None = None
                       ) -> bool:
        """With `keep`, the entry is added in the same write: whether it was new."""


class Statistics(Protocol):
    def pace(self, since: dt.datetime) -> dict[str, float]:
        """Average milliseconds per answer, by exercise."""

    def practice_times(self) -> list[dt.datetime]: ...

    def spaced_grades(self, since: dt.datetime) -> list[Grade]: ...

    def minutes_spent(self, since: dt.datetime) -> float: ...

    def card_states(self) -> list[CardState]: ...

    def forgotten(self, n: int) -> list[Forgotten]: ...

    def exercise_stats(self) -> list[ExerciseStat]: ...

    def tech(self) -> Tech: ...


class Articles(Protocol):
    """The text as pasted is never changed; only translations are replaced."""

    def all(self) -> list[Article]: ...

    def get(self, article_id: int) -> Article | None: ...

    def add(self, title: str, lang: Language, paragraphs: list[str]) -> int: ...

    def paragraphs(self, article_id: int) -> list[Paragraph]: ...

    def translated(self, article_id: int, n: int, target: str, model: str) -> None: ...

    def untranslate(self, article_id: int) -> None:
        """Also forgets the terms, which came from the translations."""

    def terms(self, article_id: int) -> list[Term]: ...

    def add_terms(self, article_id: int, n: int, terms: list[Term]) -> None:
        """A term keeps the translation it was first given."""

    def opened(self, article_id: int) -> None: ...

    def rename(self, article_id: int, title: str) -> None: ...

    def set_view(self, article_id: int, view: ArticleView) -> None: ...

    def delete(self, article_id: int) -> None: ...


class Profile(Protocol):
    """Both logs only grow; what is known is rebuilt from them by core.profile.merge."""

    def observe(self, observations: list[Observation]) -> None: ...

    def observations(self) -> list[Observation]: ...

    def decide(self, decision: Decision) -> None: ...

    def decisions(self) -> list[Decision]: ...

    def opened_with(self, fact: Fact | None, line: EarlierLine | None = None) -> None:
        """Neither: a chat opened on nothing known, so that what was known comes round again."""

    def earlier_lines(self, since: dt.datetime) -> list[EarlierLine]:
        """What the learner said in chats since then, the latest first, less what was misheard and what a fact was
        read from: a fact can be forgotten or replaced, and its line must not bring it back."""

    def lines_opened_with(self) -> list[int | None]:
        """For each chat, the latest first, the turn its opening took up; None where it was something else."""

    def topics(self, n: int) -> list[tuple[Slot, str]]:
        """What the last n chats opened with, the latest first."""

    def general_openings(self) -> int:
        """How many chats opened on nothing known."""

    def error_kinds(self, since: dt.datetime) -> list[tuple[ErrorKind, int]]:
        """Kinds of the corrections since then, the most frequent first; the ones the learner says were misheard
        do not count."""


class Backups(Protocol):
    folder: Path

    def make(self) -> Backup: ...

    def all(self) -> list[Backup]:
        """The whole copies in the folder, the latest first."""

    def restore(self, name: str) -> None:
        """The records become the copy's."""


class CallLog(Protocol):
    def log_call(self, call: ModelCall) -> None: ...


@dataclass(frozen=True)
class Records:
    library: Library
    progress: Progress
    settings: SettingsStore
    turns: TurnLog
    stats: Statistics
    articles: Articles
    calls: CallLog
    profile: Profile
    backups: Backups
    scheduler: Scheduler
    clock: Clock

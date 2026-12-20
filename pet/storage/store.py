import contextlib
import dataclasses
import datetime as dt
import json
import sqlite3
import statistics
import threading
from pathlib import Path

from ..core import memory as rules_of_memory
from ..core.model import (Article, CallStat, CardState, Confusion, Deck, DeckProgress, Example, ExerciseStat, Forgotten,
                          Graded, Item, Memory, CallOutcome, Paragraph, Phrase, Sense, Sentence, Settings, Tech, Term)
from ..core.ports import Records
from ..core.profile import Decision, Observation
from ..core.clock import Clock
from ..core.rules import DONE, KNOWN, NEW, STUDY, Result, grade_of
from ..core.text import printable
from . import sql
from .fsrs import FsrsScheduler


class LibraryMissing(FileNotFoundError): ...


ITEM_FIELDS = ("id", "kind", "en", "zh", "use_en", "use_zh", "gap", "ipa", "note", "rank")


def _phrase(r):
    return Phrase(r["id"], r["en"], tuple(f for f in (r["forms"] or "").split("|") if f))


def stamp(at: dt.datetime) -> str:
    """Stored times are UTC ISO text, so that comparing them as text compares the times."""
    return at.astimezone(dt.timezone.utc).isoformat()


def _time(text):
    return dt.datetime.fromisoformat(text) if text else None


def _timed(row, *fields):
    v = _values(row)
    return v | {f: _time(v[f]) for f in fields}


def _values(row):
    """Text is made safe to print: library, keyboard and model text all end up on the terminal."""
    return {k: printable(v) if isinstance(v, str) else v for k, v in dict(row).items()}


def _item(row, step=None, memory=None):
    v = _values(row)
    return Item(**{f: v[f] for f in ITEM_FIELDS}, mine=bool(v["mine"]),
                step=step or v.get("step") or NEW, memory=memory)


def _memory(row):
    return Memory(row["skill"], row["card"], _time(row["due"]), row["lapses"])


class Database:
    def __init__(self, path, content, clock: Clock | None = None):
        self.clock = clock or Clock()
        if not Path(content).exists():
            raise LibraryMissing(content)
        # Model calls are logged from the chat's background thread; the lock keeps them out of a transaction.
        self.conn = sqlite3.connect(Path(path), isolation_level=None, check_same_thread=False)
        self.lock = threading.RLock()
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(sql.USER_SCHEMA)
        self.conn.execute("ATTACH DATABASE ? AS content", (str(content),))
        self.conn.execute(sql.ITEMS_VIEW)

    def all(self, query, *args, **named):
        with self.lock:
            return self.conn.execute(query, named or args).fetchall()

    def one(self, query, *args, **named):
        with self.lock:
            return self.conn.execute(query, named or args).fetchone()

    def now(self):
        return stamp(self.clock.now())

    def run(self, query, *args, **named):
        with self.lock:
            return self.conn.execute(query, named or args)

    @contextlib.contextmanager
    def transaction(self):
        with self.lock:
            self.conn.execute("BEGIN")
            try:
                yield
                self.conn.execute("COMMIT")
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise

    def records(self, scheduler=None):
        scheduler = scheduler or FsrsScheduler()
        return Records(library=SqlLibrary(self), progress=SqlProgress(self, scheduler), settings=SqlSettings(self),
                       talk=SqlTalkLog(self), stats=SqlStatistics(self), articles=SqlArticles(self),
                       calls=SqlCallLog(self), profile=SqlProfile(self), scheduler=scheduler, clock=self.clock)


def open_records(path, content):
    return Database(path, content).records()


class SqlLibrary:
    def __init__(self, db: Database):
        self.db = db

    def item(self, entry_id):
        row = self.db.one(sql.ITEM, id=entry_id, new=NEW)
        return _item(row) if row else None

    def unseen(self, deck, n):
        return [_item(r) for r in self.db.all(sql.UNSEEN, new=NEW, deck=deck, n=n)]

    def neighbours(self, item, n=40):
        return [_item(r) for r in self.db.all(sql.NEIGHBOURS, kind=item.kind, id=item.id, zh=item.zh, rank=item.rank,
                                              pool=4 * n, n=n)]

    def senses(self, entry_id):
        return [Sense(**r) for r in map(_values, self.db.all(sql.SENSES, entry_id))]

    def sentences(self, entry_id):
        return [Example(**r) for r in map(_values, self.db.all(sql.SENTENCES, entry_id))]

    def decks(self):
        return [Deck(**r) for r in map(_values, self.db.all(sql.DECKS))]

    def deck_progress(self, deck):
        return DeckProgress(**self.db.one(sql.DECK_PROGRESS, deck=deck))

    def to_translate(self, most, n):
        return [Sentence(**r) for r in map(_values, self.db.all(sql.TO_TRANSLATE, most=most, n=n))]

    def translations_of(self, entry_ids):
        found = {r["entry_id"]: Sentence(**r) for r in map(_values, self.db.all(sql.TRANSLATIONS_OF,
                                                                                    json.dumps(entry_ids)))}
        return [found[i] for i in entry_ids if i in found]


class SqlProgress:
    def __init__(self, db: Database, scheduler):
        self.db, self.scheduler = db, scheduler

    def set_step(self, entry_id, step):
        self.db.run(sql.SET_STEP, id=entry_id, step=step, at=self.db.now())

    def untested(self):
        return [_item(r) for r in self.db.all(sql.UNTESTED, done=DONE, study=STUDY, known=KNOWN)]

    def due(self, skill, before):
        rows = self.db.all(sql.DUE, skill=skill, done=DONE, known=KNOWN, before=before)
        items = [_item(r, memory=_memory(r)) for r in rows]
        return rules_of_memory.at_risk_first(self.scheduler, items, self.db.clock.now())

    def never_said(self):
        return [_item(r) for r in self.db.all(sql.NEVER_SAID, done=DONE)]

    def learned_since(self, at):
        return self.db.one(sql.LEARNED_SINCE, at=stamp(at), known=KNOWN)[0]

    def known(self):
        return [_item(r) for r in self.db.all(sql.KNOWN, known=KNOWN)]

    def bring_back(self, entry_id):
        self.db.run(sql.BRING_BACK, id=entry_id, known=KNOWN)

    def memory(self, entry_id, skill):
        row = self.db.one(sql.SKILL, entry_id, skill)
        return _memory(row) if row else None

    def memories(self, entry_id):
        return [_memory(r) for r in self.db.all(sql.SKILLS_OF, entry_id)]

    def history(self, entry_id, skill):
        return [Graded(_time(r["at"]), r["grade"]) for r in self.db.all(sql.HISTORY, entry_id, skill)]

    def log(self, entry_id, exercise, mistakes=0, hints=0, seconds=0.0, skill=None, answer=None, slips=1,
            outcome=Result.ANSWERED, step=None):
        review = None
        with self.db.transaction():
            if outcome == Result.REPORTED:
                self.db.run(sql.REPORT, entry_id, self.db.now())
            if step:
                self.db.run(sql.SET_STEP, id=entry_id, step=step, at=self.db.now())
            if skill and outcome == Result.ANSWERED:
                review = rules_of_memory.review(self.scheduler, self.memory(entry_id, skill),
                                                grade_of(mistakes, hints, slips), self.db.clock)
                if review:
                    self.db.run(sql.SET_SKILL, entry_id, skill, review.card, stamp(review.due), review.lapses)
            self.db.run(sql.ADD_REVIEW, self.db.now(), entry_id, exercise, skill if review else None,
                        review and review.grade, mistakes, hints, round(seconds * 1000), answer,
                        review and review.elapsed, outcome)
        return review.grade if review else None

    def confused(self, entry_id, other_id):
        self.db.run(sql.CONFUSED, entry_id, other_id, self.db.now())

    def confusions(self, entry_id):
        return [Confusion(_item(r), r["n"]) for r in self.db.all(sql.CONFUSIONS, entry_id)]

    def recent_phrases(self, n=5):
        return [_phrase(r) for r in self.db.all(sql.RECENT_PHRASES, n=n, known=KNOWN)]

    def phrases(self, entry_ids):
        found = {r["id"]: _phrase(r) for r in self.db.all(sql.PHRASES_OF, json.dumps(entry_ids))}
        return [found[i] for i in entry_ids if i in found]

    def missed_translations(self, n, before):
        rows = self.db.all(sql.MISSED_TRANSLATIONS, n=n, before=stamp(before), answered=Result.ANSWERED)
        return [r["entry_id"] for r in rows]


class SqlSettings:
    FIELDS = {f.name: f.type for f in dataclasses.fields(Settings)}

    def __init__(self, db: Database):
        self.db = db

    def load(self):
        # A key no longer in Settings (say, the old level) is left alone.
        return Settings(**{r["key"]: self._parse(r["key"], r["value"]) for r in self.db.all(sql.SETTINGS)
                           if r["key"] in self.FIELDS})

    def save(self, **changes):
        for key, value in changes.items():
            if key not in self.FIELDS:
                raise KeyError(key)
            self.db.run(sql.SET_SETTING, key, self._text(key, value))

    def _parse(self, key, text):
        kind = self.FIELDS[key]
        return text == "1" if kind in (bool, "bool") else int(text) if kind in (int, "int") else text

    def _text(self, key, value):
        return ("1" if value else "0") if self.FIELDS[key] in (bool, "bool") else str(value)


class SqlTalkLog:
    def __init__(self, db: Database):
        self.db = db

    def log_turn(self, kind, heard, voice, asr_ms=None, reply="", first_sound_ms=None):
        return self.db.run(sql.ADD_TURN, self.db.now(), kind, heard, int(voice), asr_ms, reply,
                           first_sound_ms).lastrowid

    def mark_misheard(self, turn_id):
        self.db.run(sql.MISHEARD, turn_id)

    def done_since(self, since):
        return {r["kind"]: r["n"] for r in self.db.all(sql.DONE_SINCE, since=stamp(since))}

    def log_correction(self, heard, corrected, vote, kind="", keep=None):
        with self.db.transaction():
            at = self.db.now()
            correction_id = self.db.run(sql.ADD_CORRECTION, at, heard, corrected, vote).lastrowid
            if kind:
                self.db.run(sql.ADD_CORRECTION_TAG, correction_id, kind)
            return bool(keep) and self.db.run(sql.ADD_ITEM, keep.en, keep.zh, keep.gap, keep.note, keep.origin,
                                              at).rowcount == 1


class SqlStatistics:
    def __init__(self, db: Database):
        self.db = db

    def pace(self, since):
        return {r["exercise"]: r["ms"] for r in self.db.all(sql.PACE, stamp(since))}

    def practice_times(self):
        return [_time(r["at"]) for r in self.db.all(sql.PRACTICE_TIMES)]

    def spaced_grades(self, since):
        return [r["grade"] for r in self.db.all(sql.SPACED_GRADES, stamp(since))]

    def minutes_spent(self, since):
        return self.db.one(sql.MS_SPENT, stamp(since))[0] / 60000

    def card_states(self):
        return [CardState(**dict(r) | {"due": _time(r["due"])}) for r in self.db.all(sql.MEMORY, known=KNOWN)]

    def forgotten(self, n):
        return [Forgotten(**r) for r in map(_values, self.db.all(sql.FORGOTTEN, n=n, known=KNOWN))]

    def exercise_stats(self):
        return [ExerciseStat(**r) for r in map(_values, self.db.all(sql.EXERCISE_STATS, answered=Result.ANSWERED))]

    def tech(self):
        return Tech(turns={(r["kind"], r["misheard"]): r["n"] for r in self.db.all(sql.TURNS)},
                    first_sound=tuple(r[0] for r in self.db.all(sql.FIRST_SOUND)),
                    votes={r["vote"]: r["n"] for r in self.db.all(sql.VOTES)},
                    calls=self.calls())

    def calls(self):
        by_task = {}
        for r in self.db.all(sql.MODEL_CALLS):
            by_task.setdefault(r["task"], []).append(r)
        return tuple(CallStat(task, len(rows), sum(r["outcome"] != CallOutcome.OK for r in rows),
                              statistics.median_low([r["ms"] for r in rows])) for task, rows in by_task.items())


class SqlProfile:
    def __init__(self, db: Database):
        self.db = db

    def observe(self, observations):
        with self.db.transaction():
            for o in observations:
                self.db.run(sql.ADD_OBSERVATION, at=stamp(o.at), turn_id=o.turn_id, slot=o.slot, value=o.value,
                            status=o.status, date=o.date, quote=o.quote)

    def observations(self):
        return [Observation(**_timed(r, "at")) for r in self.db.all(sql.OBSERVATIONS)]

    def decide(self, decision):
        self.db.run(sql.ADD_DECISION, self.db.now(), decision.kind, decision.observation_id, decision.slot,
                    decision.value)

    def decisions(self):
        return [Decision(**r) for r in map(dict, self.db.all(sql.DECISIONS))]

    def opened_with(self, fact):
        self.db.run(sql.ADD_TOPIC, self.db.now(), fact.slot if fact else "", fact.value if fact else "")

    def topics(self, n):
        return [(r["slot"], r["value"]) for r in self.db.all(sql.TOPICS, n)]

    def error_kinds(self, since):
        return [(r["kind"], r["n"]) for r in self.db.all(sql.ERROR_KINDS, stamp(since))]


class SqlCallLog:
    def __init__(self, db: Database):
        self.db = db

    def log_call(self, call):
        self.db.run(sql.ADD_MODEL_CALL, at=self.db.now(), **dataclasses.asdict(call))


class SqlArticles:
    def __init__(self, db: Database):
        self.db = db

    def all(self):
        return [Article(**_timed(r, "created_at", "read_at")) for r in self.db.all(sql.ARTICLES)]

    def get(self, article_id):
        row = self.db.one(sql.ARTICLE, article_id)
        return Article(**_timed(row, "created_at", "read_at")) if row else None

    def add(self, title, lang, paragraphs):
        with self.db.transaction():
            article_id = self.db.run(sql.ADD_ARTICLE, title, lang, self.db.now()).lastrowid
            for n, source in enumerate(paragraphs):
                self.db.run(sql.ADD_PARAGRAPH, article_id, n, source)
        return article_id

    def paragraphs(self, article_id):
        return [Paragraph(**r) for r in map(_values, self.db.all(sql.PARAGRAPHS, article_id))]

    def translated(self, article_id, n, target, model):
        self.db.run(sql.SET_TARGET, target, model, article_id, n)

    def untranslate(self, article_id):
        with self.db.transaction():
            self.db.run(sql.CLEAR_TARGETS, article_id)
            self.db.run(sql.DELETE_TERMS, article_id)

    def terms(self, article_id):
        return [Term(r["term"], r["translation"]) for r in map(_values, self.db.all(sql.TERMS, article_id))]

    def add_terms(self, article_id, n, terms):
        with self.db.transaction():
            for t in terms:
                self.db.run(sql.ADD_TERM, article_id, t.source, t.target, n)

    def opened(self, article_id):
        self.db.run(sql.READ_ARTICLE, self.db.now(), article_id)

    def rename(self, article_id, title):
        self.db.run(sql.RENAME_ARTICLE, title, article_id)

    def set_view(self, article_id, view):
        self.db.run(sql.SET_VIEW, view, article_id)

    def delete(self, article_id):
        with self.db.transaction():
            self.db.run(sql.DELETE_PARAGRAPHS, article_id)
            self.db.run(sql.DELETE_TERMS, article_id)
            self.db.run(sql.DELETE_ARTICLE, article_id)

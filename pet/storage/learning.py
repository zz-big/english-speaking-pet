import contextlib
import dataclasses
import json
from enum import StrEnum
from typing import TYPE_CHECKING

from ..core import memory as rules_of_memory
from ..core.model import Confusion, Deck, DeckProgress, Example, Graded, Sense, Sentence, Settings
from ..core.rules import DONE, KNOWN, NEW, STUDY, Grade, Result, grade_of
from . import sql
from .rows import as_item, as_memory, as_phrase, as_time, stamp, values_of

if TYPE_CHECKING:
    from .store import Database


class SqlLibrary:
    def __init__(self, db: "Database"):
        self.db = db

    def item(self, entry_id):
        row = self.db.one(sql.ITEM, id=entry_id, new=NEW)
        return as_item(row) if row else None

    def unseen(self, deck, n):
        return [as_item(r) for r in self.db.all(sql.UNSEEN, new=NEW, deck=deck, n=n)]

    def neighbours(self, item, n=40):
        return [as_item(r) for r in self.db.all(sql.NEIGHBOURS, kind=item.kind, id=item.id, zh=item.zh, rank=item.rank,
                                              pool=4 * n, n=n)]

    def word(self, text):
        row = self.db.one(sql.WORD, text=text.lower(), new=NEW)
        return as_item(row) if row else None

    def senses(self, entry_id):
        return [Sense(**r) for r in map(values_of, self.db.all(sql.SENSES, entry_id))]

    def sentences(self, entry_id):
        return [Example(**r) for r in map(values_of, self.db.all(sql.SENTENCES, entry_id))]

    def decks(self):
        return [Deck(**r) for r in map(values_of, self.db.all(sql.DECKS))]

    def deck_progress(self, deck):
        return DeckProgress(**self.db.one(sql.DECK_PROGRESS, deck=deck))

    def to_translate(self, most, n):
        return [Sentence(**r) for r in map(values_of, self.db.all(sql.TO_TRANSLATE, most=most, n=n))]

    def translations_of(self, entry_ids):
        found = {r["entry_id"]: Sentence(**r) for r in map(values_of, self.db.all(sql.TRANSLATIONS_OF,
                                                                                    json.dumps(entry_ids)))}
        return [found[i] for i in entry_ids if i in found]


class SqlProgress:
    def __init__(self, db: "Database", scheduler):
        self.db, self.scheduler = db, scheduler

    def set_step(self, entry_id, step):
        self.db.run(sql.SET_STEP, id=entry_id, step=step, at=self.db.now())

    def untested(self):
        return [as_item(r) for r in self.db.all(sql.UNTESTED, done=DONE, study=STUDY, known=KNOWN)]

    def due(self, skill, before):
        rows = self.db.all(sql.DUE, skill=skill, done=DONE, known=KNOWN, before=stamp(before))
        items = [as_item(r, memory=as_memory(r)) for r in rows]
        return rules_of_memory.at_risk_first(self.scheduler, items, self.db.clock.now())

    def never_said(self):
        return [as_item(r) for r in self.db.all(sql.NEVER_SAID, done=DONE)]

    def learned_since(self, at):
        return self.db.one(sql.LEARNED_SINCE, at=stamp(at), known=KNOWN)[0]

    def known(self):
        return [as_item(r) for r in self.db.all(sql.KNOWN, known=KNOWN)]

    def bring_back(self, entry_id):
        self.db.run(sql.BRING_BACK, id=entry_id, known=KNOWN)

    def want(self, entry_id):
        with self.db.transaction():
            self.db.run(sql.BRING_BACK, id=entry_id, known=KNOWN)
            self.db.run(sql.WANT, entry_id, self.db.now())

    def wanted(self, entry_id):
        return self.db.one(sql.WANTED, entry_id) is not None

    def memory(self, entry_id, skill):
        row = self.db.one(sql.SKILL, entry_id, skill)
        return as_memory(row) if row else None

    def memories(self, entry_id):
        return [as_memory(r) for r in self.db.all(sql.SKILLS_OF, entry_id)]

    def history(self, entry_id, skill):
        return [Graded(as_time(r["at"]), Grade(r["grade"])) for r in self.db.all(sql.HISTORY, entry_id, skill)]

    def log(self, entry_id, exercise, mistakes=0, hints=0, seconds=0.0, skill=None, answer=None, slips=1,
            outcome=Result.ANSWERED, step=None, objection=None):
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
                        review and review.elapsed, outcome, objection)
        return review.grade if review else None

    def confused(self, entry_id, other_id):
        self.db.run(sql.CONFUSED, entry_id, other_id, self.db.now())

    def confusions(self, entry_id):
        return [Confusion(as_item(r), r["n"]) for r in self.db.all(sql.CONFUSIONS, entry_id)]

    def recent_phrases(self, n=5):
        return [as_phrase(r) for r in self.db.all(sql.RECENT_PHRASES, n=n, known=KNOWN)]

    def phrases(self, entry_ids):
        found = {r["id"]: as_phrase(r) for r in self.db.all(sql.PHRASES_OF, json.dumps(entry_ids))}
        return [found[i] for i in entry_ids if i in found]

    def missed_translations(self, n, before):
        rows = self.db.all(sql.MISSED_TRANSLATIONS, n=n, before=stamp(before), answered=Result.ANSWERED)
        return [r["entry_id"] for r in rows]


class SqlSettings:
    FIELDS = {f.name: f.type for f in dataclasses.fields(Settings)}

    def __init__(self, db: "Database"):
        self.db = db

    def load(self):
        # A key no longer in Settings (say, the old level), or a value no longer allowed, is left alone: the default
        # stands.
        chosen = {}
        for r in self.db.all(sql.SETTINGS):
            if r["key"] in self.FIELDS:
                with contextlib.suppress(ValueError):
                    chosen[r["key"]] = self._parse(r["key"], r["value"])
        return Settings(**chosen)

    def save(self, **changes):
        for key, value in changes.items():
            if key not in self.FIELDS:
                raise KeyError(key)
            self.db.run(sql.SET_SETTING, key, self._text(key, value))

    def _parse(self, key, text):
        kind = self.FIELDS[key]
        if isinstance(kind, type) and issubclass(kind, StrEnum):
            return kind(text)
        return text == "1" if kind in (bool, "bool") else int(text) if kind in (int, "int") else text

    def _text(self, key, value):
        return ("1" if value else "0") if self.FIELDS[key] in (bool, "bool") else str(value)

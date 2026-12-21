"""What several test files share: a small library, records on it, and a learner who answers the drill."""
import datetime as dt
import functools
import json
import os
import re
import sqlite3
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from pet.cli import drill, exercises, ui
from pet.core.agenda import Agenda
from pet.core.clock import FixedClock
from pet.core.model import Answer, Score
from pet.core.ports import Heard
from pet.sessions import factory
from pet.sessions.background import Inline
from pet.sessions.views import Ahead
from pet.storage.sql import CONTENT_SCHEMA
from pet.storage.store import Database
from pet.texts import Done, Exercises
from pet.texts import Drill as DrillText
from pet.voice.audio import SayVoice

ui.TTY = False  # the tests read plain text, also when run from a terminal; a test that needs one patches it
Sessions = functools.partial(factory.Sessions, background=Inline)  # model work in the background runs at once


def answered(exercise, mistakes=0, hints=0, seconds=0.0, slips=1, objection=None, **rest):
    """An answer to log, its score spelled out."""
    return Answer(exercise, Score(mistakes, hints, slips, objection), seconds, **rest)


def folder(case):
    """A folder for the test's databases. Windows keeps an open file, and nothing closes the records while a test runs
    the app, so what cannot be deleted there is left."""
    return Path(case.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=os.name == "nt")))


def without_folder(text, folder):
    """The text of a snapshot, the same whatever folder and system it was made on; paths may be inside JSON."""
    for inside_json in (True, False):
        root, sep = (json.dumps(s, ensure_ascii=False)[1:-1] if inside_json else s for s in (str(folder), os.sep))
        paths = re.compile(re.escape(root) + rf"(?:{re.escape(sep)}[\w.-]+)*")
        text = paths.sub(lambda m, root=root, sep=sep: m[0].replace(root, "<dir>").replace(sep, "/"), text)
    return text


def spoken(text):
    return Heard(text, asr_ms=1, released_at=0.0)


class Book:
    """A small library: 8 sentences, then 6 groups of 6 words, each group less common than the one before."""

    def __init__(self, path):
        self.en_zh, self.prompt_gap = {}, {}
        db = sqlite3.connect(path)
        db.executescript(CONTENT_SCHEMA)
        db.execute("INSERT INTO deck VALUES ('daily', '日常', 0, '', '日常与专项'),"
                   " ('cet4', '四级', 1, '', '国内考试')")
        add = "INSERT INTO entry (id, kind, en, zh, rank) VALUES (?, ?, ?, ?, ?)"
        example = "INSERT INTO example VALUES (?, ?, ?, ?, ?)"
        for i in range(8):
            en, zh = f"This is sentence{i}", f"句子{i}"
            db.execute(add, (f"s:{en.lower()}", "sentence", en, zh, i))
            db.execute(example, (f"s:{en.lower()}", 0, en, zh, f"sentence{i}"))  # a sentence is its own example
            db.execute("INSERT INTO deck_entry VALUES ('daily', ?)", (f"s:{en.lower()}",))
            self.en_zh[en], self.prompt_gap[zh] = zh, f"sentence{i}"
        for n in range(6):
            for i in range(6):
                w = f"{'abcdef'[n]}term{i}"
                db.execute(add, (f"w:{w}", "word", w, f"词{w}", n * 6 + i + 1))
                db.execute("INSERT INTO deck_entry VALUES ('daily', ?)", (f"w:{w}",))
                db.execute(example, (f"w:{w}", 0, f"use {w} well", f"好好用{w}", w))
                db.execute(example, (f"w:{w}", 1, f"{w} again", f"再次{w}", w))
                self.en_zh[w] = f"词{w}"
                self.prompt_gap[f"好好用{w}"] = self.prompt_gap[f"再次{w}"] = w
        db.commit()
        db.close()
        self.zh_en = {zh: en for en, zh in self.en_zh.items()}


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.dir = folder(self)
        self.content = self.dir / "content.db"
        self.clock = FixedClock(dt.datetime(2026, 12, 19, 10, tzinfo=dt.timezone.utc), ZoneInfo("Asia/Shanghai"))
        self.book = Book(self.content)
        self.db = self.open()
        self.records = self.db.records()
        self.records.settings.save(deck="daily", new_per_day=3)
        for patch in (mock.patch.object(exercises, "PAUSE_NOTE", 0),
                      mock.patch("random.shuffle", lambda x: x.reverse())):
            patch.start()
            self.addCleanup(patch.stop)

    def open(self, name="user.db"):
        return Database(self.dir / name, self.content, self.clock)

    def player(self, **kw):
        return Player(self.book, **kw)

    def counts(self):
        today = Agenda.of(self.records).today()
        return {k: len(getattr(today, k)) for k in ("new", "untested", "recall_zh", "recall_en", "say")}

    def practise(self, player, voice=None, item=None, silent=None):
        """Run a drill where `player` answers each screen; it may override any step."""
        ear = types.SimpleNamespace(listen=lambda: Heard(voice(), asr_ms=1))
        models = types.SimpleNamespace(ask=lambda *a, **k: {"problem_zh": "", "verdict": "wrong", "better": ""})
        d = drill.Drill(Sessions(self.records, models), ear, SayVoice(mute=True), silent)
        with mock.patch.object(ui, "key", player.key), mock.patch.object(ui, "frame", player.see), \
             mock.patch("builtins.print"):
            if item:
                return d.practise_one(item)
            d.study(lambda: Ahead(None, False, None))  # no day around the drill: back to the menu
            return d.test()

    def q(self, sql, *args):
        return [tuple(r) for r in self.db.conn.execute(sql, args)]


class Player:
    """Answers the drill correctly by reading the screen, except where told otherwise."""

    def __init__(self, book, wrong_fills=0, quit_at_fill=False, hints_only=False, more=0, forgot=0, wrong_choice=0):
        self.book, self.wrong_fills, self.quit_at_fill, self.hints_only = book, wrong_fills, quit_at_fill, hints_only
        self.more, self.forgot, self.wrong_choice = more, forgot, wrong_choice
        self.screen, self.queued, self.title, self.fills, self.asked = "", [], None, [], None

    def see(self, *parts):
        title = "".join(parts[:2])
        fresh, self.title = title != self.title, title
        self.screen = "\n".join(parts)
        if fresh:
            self.asked = parts[1].strip() if len(parts) > 1 else ""

    def typing(self, keys):
        """The keys to type, read from the row of keys under a new question."""
        prompt, self.asked = self.asked, None
        if Exercises.order_how in keys:
            self.queued = [w[0].lower() for w in self.book.zh_en[prompt].split()]
        else:
            gap = self.book.prompt_gap[prompt]
            # A word learned before gets nothing given; otherwise each word's first letter, unless that is all of it.
            learned = any(title in self.screen for title in (Exercises.fill_review, DrillText.one))
            given = not learned and any(len(w) > 1 for w in re.findall(r"\w+", gap))
            self.fills.append((prompt, given))
            self.queued = ["esc"] if self.quit_at_fill else \
                [c for i, c in enumerate(gap) if c.isalnum() and not (given and (i == 0 or not gap[i - 1].isalnum()))]
            if self.wrong_fills:
                self.wrong_fills -= 1
                self.queued = ["z", "z", *self.queued[1:]]

    def key(self, prompt="", timeout=None, echo=True, margin=True):
        if timeout is not None:
            self.title = None
            return None
        if self.hints_only:
            return "enter"
        if Done.title in self.screen and prompt:  # the end of a round of studying offers more
            self.more -= 1
            if self.more < 0:
                return "esc"
            return "enter"
        if Exercises.type_it in prompt or Exercises.order_how in prompt:
            if self.asked is not None:
                self.typing(prompt)
            return self.queued.pop(0)
        lines = self.screen.split("\n")
        if f"] {Exercises.pick}" in self.screen:
            en = next(row.strip() for row in lines if row.strip() in self.book.en_zh)
            right = next(row.split()[-2] for row in lines if row.endswith(self.book.en_zh[en]))
            if self.wrong_choice:
                self.wrong_choice -= 1
                return "2" if right == "1" else "1"
            return right
        if Exercises.forgot in prompt:  # the back of a card: rate it
            if self.forgot:
                self.forgot -= 1
                return "3"
            return "enter"
        return "enter"


def to_translate(message):
    """The text itself, out of what a translating model is sent."""
    return message.removeprefix("Line: ").split("paragraph into Simplified Chinese:\n\n")[-1].split(
        "paragraph into English:\n\n")[-1]

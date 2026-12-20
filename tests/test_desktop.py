"""The desktop app's page drivers, played by a script and compared with tests/snapshots/desktop-*.txt.

Each snapshot is what the window was sent, one message a line, with the learner's actions between them. When a
change is meant, rewrite them and review the diff:
UPDATE_SNAPSHOTS=1 uv run python -m unittest discover tests -k test_desktop
"""
import datetime as dt
import functools
import itertools
import json
import os
import random
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from pet.core import profile
from pet.core.clock import FixedClock
from pet.core.ports import Heard
from pet.desktop import menu
from pet.desktop.ear import Ear
from pet.desktop.page import Closed, Page
from pet.sessions import factory
from pet.sessions.background import Inline
from pet.storage.store import Database
from pet.voice.audio import SayVoice
from test_screens import NOW, SNAPSHOTS, library

Sessions = functools.partial(factory.Sessions, background=Inline)


def primary(view):
    """The button the page lights: what Enter presses."""
    b = next(b for b in view["buttons"] if b.get("primary"))
    return b["action"], b.get("value")


def by_key(key):
    def press(view):
        b = next(b for b in view["buttons"] if b.get("key") == key)
        return b["action"], b.get("value")
    return press


def nth(n):
    """The n-th row of the list shown, counted from 0."""
    def pick(view):
        return "pick", [o["value"] for g in view["groups"] for o in g["options"] if not o["off"]][n]
    return pick


class Played(Page):
    """A page whose learner is a script: each move is (action, value), or a function of the view shown that gives
    one. Once the moves run out the window closes. Rests end at once."""

    def __init__(self, moves):
        super().__init__(self.sent)
        self.moves, self.lines = iter(moves), []

    def sent(self, message):
        self.lines.append(json.dumps(message, ensure_ascii=False, sort_keys=True))

    def wait(self, *names, timeout=None):
        if timeout is not None and self._inputs.empty():
            return None
        while True:
            if self._inputs.empty():
                move = next(self.moves, None)
                if move is None:
                    raise Closed
                name, value = move(self.shown) if callable(move) else move
                said = "" if value is None else f" {json.dumps(value, ensure_ascii=False)}"
                self.lines.append(f"> {name}{said}")
                self.put(name, value)
            if (action := super().wait(*names, timeout=0)) is not None:
                return action


class Desktop(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        library(self.dir / "content.db")
        random.seed(0)
        ticks = itertools.count()
        patch = mock.patch("time.perf_counter", lambda: float(next(ticks)))
        patch.start()
        self.addCleanup(patch.stop)

    def records(self):
        db = Database(self.dir / "user.db", self.dir / "content.db", FixedClock(NOW, ZoneInfo("Asia/Shanghai")))
        db.conn.create_function("random", 0, lambda: random.randint(-2**62, 2**62))
        return db.records()

    def play(self, name, records, moves, models=None, heard=()):
        page = Played(moves)
        said = iter(heard)
        ear = types.SimpleNamespace(listen=lambda wait, chinese=False: (wait(), Heard(next(said), asr_ms=5))[1])
        with self.assertRaises(Closed):
            menu.Sitting(page, Sessions(records, models), Ear(ear, page), SayVoice(mute=True)).run()
        text = "\n".join(page.lines) + "\n"
        path = SNAPSHOTS / f"desktop-{name}.txt"
        if os.environ.get("UPDATE_SNAPSHOTS") or not path.exists():
            path.write_text(text)
        self.assertEqual(text, path.read_text(), f"{path.name} changed; see the docstring to update it")
        for line in page.lines:  # every message can go to the page as JSON
            if not line.startswith(">"):
                json.loads(line)
        return page

    def test_first_run_and_studying(self):
        records = self.records()
        records.settings.save(deck="gone", new_per_day=2)  # a deck no longer in the library: chosen again
        moves = [("back", None), ("pick", "daily"), ("pick", False),  # Esc does nothing on the first run
                 ("voice", None), ("voice", None),  # off and on again
                 ("go", "study"),
                 by_key("enter"), by_key("3"),  # the first card: forgot
                 by_key("enter"), ("known", None),  # the second: too easy, from its back; another comes instead
                 *[by_key("enter"), by_key("1")] * 2,  # the first again, then the one that came instead
                 by_key("esc")]  # done: back to the menu
        self.play("study", records, moves)

    def test_settings_memory_and_statistics(self):
        records = self.records()
        records.settings.save(deck="daily")
        for entry in ("w:a1word0", "w:a1word1"):  # something to show in the statistics
            records.progress.set_step(entry, "done")
            records.progress.log(entry, "fill", 3, 0, 4.0, skill="recall_en")
            records.progress.confused(entry, "w:a1word2")
        records.progress.set_step("w:a1word5", "known")
        said = dt.datetime(2026, 12, 1, 10, tzinfo=dt.timezone.utc)
        records.profile.observe([profile.Observation(0, said, "job", "sales", "now"),
                                 profile.Observation(0, said, "hobby", "cooking", "now"),
                                 profile.Observation(0, said + dt.timedelta(days=5), "job", "nurse", "now")])
        records.talk.log_correction("I goes home.", "I go home.", "useful", "agreement")
        moves = [("go", "settings"),
                 nth(0), nth(1),  # the second deck
                 nth(1), ("pick", "own"), ("answer", "abc"), ("answer", "25"),  # a daily number of its own
                 nth(2), ("pick", "advanced"), nth(3), ("back", None),  # a harder chat; the speed left as it is
                 nth(5), ("pick", True),  # practise without speaking
                 nth(6), ("pick", "waiting"), ("answer", True),  # memory: a new job, once the learner says so
                 nth(0), ("back", None), nth(0), ("forget", None), ("back", None),  # forgetting, given a second look
                 ("go", "stats"), ("pick", "w:a1word0"), ("back", None),
                 ("pick", "too_easy"), ("pick", "w:a1word5")]  # brought back: nothing is left there
        self.play("settings", records, moves)
        s = records.settings.load()
        self.assertEqual((s.deck, s.new_per_day, s.chat_level, s.silent), ("all", 25, "advanced", True))
        self.assertEqual(records.progress.known(), [])

"""The desktop app's page drivers, played by a script and compared with tests/snapshots/desktop-*.txt.

Each snapshot is what the window was sent, one message a line, with the learner's actions between them. When a
change is meant, rewrite them and review the diff:
UPDATE_SNAPSHOTS=1 uv run python -m unittest discover tests -k test_desktop
"""
import contextlib
import datetime as dt
import functools
import importlib
import itertools
import json
import os
import random
import re
import sys
import threading
import types
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

from pet.core import profile
from pet.core.clock import FixedClock
from pet.core.model import About
from pet.core.ports import BackupError, DownloadError, Heard, ModelError
from pet.core.rules import Backend, ModelKind
from pet.desktop import chat as chat_page
from pet.desktop import drill, login, menu, views, window, windows
from pet.desktop import settings as settings_page
from pet.desktop.ear import Ear
from pet.desktop.page import Closed, Page
from pet.desktop.settings import App
from pet.desktop.shell import Shell
from pet.desktop.windows import WindowsShell
from pet.sessions import factory
from pet.sessions.background import Inline
from pet.sessions.exercises import choose
from pet.storage.store import Database
from pet.texts import App as AppText
from pet.texts import Common, Input, Menu
from pet.texts import Tray as TrayText
from pet.voice.say import SayVoice
from support import answered, folder, to_translate, without_folder
from test_screens import NOW, SNAPSHOTS, chat_models, library

Sessions = functools.partial(factory.Sessions, background=Inline)


def primary(view):
    """The button the page lights: what Enter presses."""
    b = next(b for b in view["buttons"] if b.get("primary"))
    return b["action"], b.get("value")


def by_key(key):
    def press(view):
        b = next((b for b in view["buttons"] if b.get("key") == key), None)
        assert b, f"no button for {key} on {view['title']}: {[b['label'] for b in view['buttons']]}"
        return b["action"], b.get("value")
    return press


def nth(n):
    """The n-th row of the list shown, counted from 0."""
    def pick(view):
        return "pick", [o["value"] for g in view["groups"] for o in g["options"] if not o["off"]][n]
    return pick


class Learner:
    """Answers the practice the script leaves to it: picks and types right after one slip of each kind, and knows
    every card. The answers come from the exercises themselves, not from the view, so they survive its changes."""
    LETTERS = "abcdefghijklmnopqrstuvwxyz0123456789'"

    def __init__(self):
        self.answers, self.slipped = [], set()

    def slip(self, kind):
        if kind in self.slipped:
            return False
        self.slipped.add(kind)
        return True

    def patches(self):
        real_options, real_type_out = choose.options, drill.type_out

        def options(library, progress, item):
            shown = real_options(library, progress, item)
            right = next(n for n, o in enumerate(shown) if o.id == item.id)
            self.answers = [("pick", (right + 1) % len(shown) if self.slip("choose") else right)]
            return shown

        def type_out(p, item, task, *rest, **counts):
            self.answers = [("letter", next(c for c in self.LETTERS if task.accept(c, i)))
                            for i in range(len(task.units))]
            if self.slip("type"):
                self.answers.insert(0, ("letter", "z" if not task.accept("z", 0) else "q"))
            return real_type_out(p, item, task, *rest, **counts)
        return [mock.patch.object(choose, "options", options), mock.patch.object(drill, "type_out", type_out)]

    def move(self, view):
        if self.answers:
            return self.answers.pop(0)
        if view and view["kind"] == "card":
            return ("rate", "knew") if view["turned"] else ("turn", None)
        return None


class Played(Page):
    """A page whose learner is a script: each move is (action, value), or a function of the view shown that gives
    one; a Learner, if given, answers practice first. Once the moves run out the window closes. A wait with a time
    limit takes the script's next move if it is one of those waited for, or going to a page; otherwise the
    time is up at once, unless the script is over."""

    def __init__(self, moves, learner=None):
        super().__init__(self.sent)
        self.moves, self.lines, self.learner = list(moves), [], learner

    def sent(self, message):
        self.lines.append(json.dumps(message, ensure_ascii=False, sort_keys=True))

    def scripted(self):
        """The script's next move, as it would be made on the view shown."""
        if not self.moves:
            return None
        move = self.moves[0]
        return move(self.shown) if callable(move) else move

    def act(self, move):
        name, value = move
        said = "" if value is None else f" {json.dumps(value, ensure_ascii=False)}"
        self.lines.append(f"> {name}{said}")
        self.put(name, value)

    def wait(self, *names, timeout=None):
        if timeout is not None and self._inputs.empty():
            if (move := self.scripted()) is None and not (self.learner and self.learner.answers):
                raise Closed  # the script is over: nothing more would ever happen
            if move is None or move[0] not in (*names, "go", *self.aside):
                return None
            self.moves.pop(0)
            self.act(move)
        while True:
            if self._inputs.empty():
                if not (move := self.learner and self.learner.move(self.shown)):
                    if (move := self.scripted()) is None:
                        raise Closed
                    self.moves.pop(0)
                self.act(move)
            if (action := super().wait(*names, timeout=0)) is not None:
                return action


class Playing(unittest.TestCase):
    def setUp(self):
        self.dir = folder(self)
        library(self.dir / "content.db")
        random.seed(0)
        ticks = itertools.count()
        patch = mock.patch("time.perf_counter", lambda: float(next(ticks)))
        patch.start()
        self.addCleanup(patch.stop)

    def records(self):
        db = Database(self.dir / "user.db", self.dir / "content.db", FixedClock(NOW, ZoneInfo("Asia/Shanghai")))
        db.conn.create_function("random", 0, lambda: random.randint(-2**62, 2**62))
        self.conn = db.conn  # for setting up a scene
        return db.records()

    def play(self, name, records, moves, models=None, heard=(), learner=None, app=None,
             files=None, about=None, acceleration=None):
        page = Played(moves, learner)
        said = iter(heard)

        def listen(wait, chinese=False):
            wait()
            text = next(said, None)
            assert text is not None, "the learner has nothing more to say"
            return Heard(text, asr_ms=5)
        ear = types.SimpleNamespace(listen=listen)
        with self.assertRaises(Closed), contextlib.ExitStack() as patches:
            for patch in learner.patches() if learner else ():
                patches.enter_context(patch)
            try:
                sessions = Sessions(records, models, files=files, about=about, acceleration=acceleration)
                menu.Sitting(page, sessions, Ear(ear, page), SayVoice(mute=True), app).run()
            except AssertionError as e:  # the script and the pages went different ways: show where
                raise AssertionError("\n".join([str(e), *(line[:160] for line in page.lines[-12:])])) from None
        text = without_folder("\n".join(page.lines) + "\n", self.dir)
        if name:
            path = SNAPSHOTS / f"desktop-{name}.txt"
            if os.environ.get("UPDATE_SNAPSHOTS") or not path.exists():
                path.write_text(text)
            self.assertEqual(text, path.read_text(), f"{path.name} changed; see the docstring to update it")
        for line in page.lines:  # every message can go to the page as JSON
            if not line.startswith(">"):
                json.loads(line)
        return page


class Desktop(Playing):
    def test_loading_stands_until_every_wait_is_over(self):
        sent = []
        page = Page(sent.append)
        for on in (True, True, False, False):
            page.loading("loading", on)
        self.assertEqual([m["loading"] for m in sent], ["loading", "loading", "loading", ""])
        self.assertIn({"loading": ""}, page.replay())

    def test_talking_stops_speech_even_while_the_previous_reply_streams(self):
        page = Page(lambda message: None)
        page.speaker = speaker = mock.Mock()
        page.narrate(speaker, "First.")
        page.put("talk")
        speaker.stop.assert_called_once()
        page.narrate(speaker, "Late.")
        page.wait("talk")
        page.narrate(speaker, "Next.")
        self.assertEqual(speaker.say.call_args_list, [mock.call("First."), mock.call("Next.")])

    def test_rating_a_card_stops_the_old_word_before_waiting_for_the_next(self):
        records = self.records()
        records.settings.save(deck="daily", new_per_day=2)
        page = Played([("turn", None), ("rate", "knew")])
        speaker = mock.Mock()
        practice = drill.Practice(page, None, speaker, False)
        practice.round = list(factory.Sessions(records).studying().rounds())[-1]
        item = practice.round.next()
        drill.card(practice, item)
        self.assertEqual(speaker.method_calls, [mock.call.stop(), mock.call.say(item.en), mock.call.stop()])

    def test_first_run_and_studying(self):
        records = self.records()
        records.settings.save(deck="gone", new_per_day=2)  # a deck no longer in the library: chosen again
        moves = [("back", None), ("pick", "daily"), ("pick", False),  # Esc does nothing on the first run
                 ("voice", None), ("voice", None),  # off and on again
                 ("go", "study"),
                 by_key("enter"), by_key("3"),  # the first card: forgot
                 by_key("enter"), ("known", None),  # the second: too easy, from its back; another comes instead
                 *[by_key("enter"), by_key("1")] * 2,  # the first again, then the one that came instead
                 ("back", None)]  # done: home instead of going on to the next step
        self.play("study", records, moves)

    def test_settings_memory_and_statistics(self):
        records = self.records()
        records.settings.save(deck="daily")
        for entry in ("w:a1word0", "w:a1word1"):  # something to show in the statistics
            records.progress.set_step(entry, "done")
            records.progress.log(entry, answered("fill", 3, 0, 4.0, skill="recall_en"))
            records.progress.confused(entry, "w:a1word2")
        records.progress.set_step("w:a1word5", "known")
        said = dt.datetime(2026, 12, 1, 10, tzinfo=dt.timezone.utc)
        records.profile.observe([profile.Observation(0, said, "job", "sales", "now"),
                                 profile.Observation(0, said, "hobby", "cooking", "now"),
                                 profile.Observation(0, said + dt.timedelta(days=5), "job", "nurse", "now")])
        records.turns.log_correction("I goes home.", "I go home.", "useful", "agreement")
        moves = [("go", "settings"),
                 ("pick", "deck"), nth(1),  # the second deck
                 ("change", ["per_day", "own"]), ("answer", "abc"), ("answer", "25"),  # a daily number of its own
                 ("change", ["chat_level", "advanced"]), ("change", ["speed", "slow"]), ("change", ["correct", "now"]),
                 ("pick", "backups"), nth(0), nth(1), ("back", None), nth(1), ("restore", None),  # a copy, gone back to
                 ("change", ["voice", False]),  # practise without speaking
                 ("change", ["login", True]), ("change", ["in_dock", True]),
                 ("change", ["coat", "white"]), ("change", ["theme", "dark"]), ("change", ["pet_size", "large"]),
                 ("pick", "pet_name"), ("answer", "汤圆"), ("answer", " Mimi "),  # a name it can say in English
                 ("change", ["liveliness", "calm"]), ("change", ["shown", False]),
                 ("pick", "memory"), ("pick", "waiting"), ("answer", True),  # a new job, once the learner says so
                 nth(0), ("back", None), nth(0), ("forget", None), ("back", None),  # forgetting, given a second look
                 ("change", ["remind", 10]), ("change", ["remind", "own"]), ("answer", "0"), ("answer", "45"),
                 ("go", "stats"), ("pick", "w:a1word0"), ("back", None),
                 ("pick", "too_easy"), ("pick", "w:a1word5")]  # brought back: nothing is left there
        home, docked, hidden = self.dir / "home", [], []
        entry = login.Login(home / "Applications/Taotao.app", home, windows=False)
        self.play("settings", records, moves, app=App(entry, docked.append, lambda: hidden.append(True)))
        self.assertTrue(entry.on)
        self.assertEqual((docked, hidden), ([True], [True]))
        s = records.settings.load()
        self.assertEqual((s.deck, s.new_per_day, s.chat_level, s.speed, s.correct, s.silent, s.remind_every,
                          s.in_dock), ("all", 25, "advanced", "slow", "now", True, 45, True))
        self.assertEqual(s.pet_name, "Mimi")
        self.assertEqual((s.coat, s.theme, s.pet_size, s.liveliness), ("white", "dark", "large", "calm"))
        self.assertEqual(records.progress.known(), [])

    def test_uninstalling_takes_the_records_too_unless_unticked(self):
        records = self.records()
        records.settings.save(deck="daily")
        removed, quit = [], []
        install = types.SimpleNamespace(remove=removed.append)
        kept = lambda: len(records.backups.all())  # noqa: E731
        moves = [("go", "settings"), ("pick", "uninstall"), ("back", None),
                 ("pick", "uninstall"), ("uninstall", None)]
        self.play("uninstalling", records, moves, app=App(install=install, quit=lambda: quit.append(True)))
        self.assertEqual((removed, len(quit), kept()), ([True], 1, 0))
        moves = [("go", "settings"), ("pick", "uninstall"), ("forget", None), ("uninstall", None)]
        self.play("uninstalling-keep", records, moves, app=App(install=install, quit=lambda: quit.append(True)))
        self.assertEqual((removed, len(quit), kept()), ([True, False], 2, 1))
        records.backups.make = mock.Mock(side_effect=BackupError("full"))
        self.play(None, records, moves, app=App(install=install, quit=lambda: quit.append(True)))
        self.assertEqual((removed, len(quit)), ([True, False], 2))  # no copy: nothing goes

    def test_acceleration(self):
        records = self.records()
        records.settings.save(deck="daily")
        device = types.SimpleNamespace(backend=Backend.VULKAN, name="Test GPU", memory=8192)
        hw = types.SimpleNamespace(mode=Backend.AUTO, selected=dict.fromkeys(ModelKind, device),
                                   available=(Backend.VULKAN, Backend.CPU), checked="2026-12-22", recommended=None,
                                   plans={})

        def configure(mode):
            if mode is None:
                yield from hw.available
                hw.recommended = Backend.VULKAN
            else:
                hw.mode = device.backend = mode
                device.name, device.memory = "CPU", 0

        runtime = types.SimpleNamespace(hardware=hw, busy=False, configure=configure,
                                        specs=dict.fromkeys(ModelKind, types.SimpleNamespace(file=True, device="")))
        control = factory.Acceleration(runtime)
        runtime.busy = True
        loading = views.acceleration(control.view())["buttons"][0]
        self.assertTrue(loading["disabled"])
        runtime.busy = False
        ready = views.acceleration(control.view())["buttons"][0]
        self.assertNotEqual(loading["label"], ready["label"])
        self.assertFalse(ready.get("disabled"))
        self.play("acceleration", records, [("go", "settings"), ("pick", "acceleration"), ("pick", "mode"),
                                            ("pick", "CPU"), ("pick", "scan"), ("back", None)], acceleration=runtime)
        self.assertEqual(hw.mode, Backend.CPU)

    def test_about_opens_the_newest_release_and_the_repository(self):
        records = self.records()
        records.settings.save(deck="daily")
        opened, home = [], "https://github.com/someone/taotao"
        self.play("about", records, [("go", "settings"), ("pick", "about"), ("update", None), ("github", None)],
                  app=App(browse=opened.append), about=About("1.2.3", home))
        self.assertEqual(opened, [f"{home}/releases/latest", home])
        page = self.play(None, records, [("go", "settings"), ("pick", "about")], about=About("1.2.3"))
        self.assertEqual(json.loads(page.lines[-1])["view"]["buttons"], [])  # nowhere to go yet

    def test_the_models_are_fetched_before_anything_else(self):
        records = self.records()
        records.settings.save(deck="daily")
        left = [5_261_000_000]

        def fetch():
            yield 1_000_000_000, 5_261_000_000
            if left[0] == 5_261_000_000:
                left[0] = 4_261_000_000
                raise DownloadError("huggingface: timed out")
            yield 5_261_000_000, 5_261_000_000
            left[0] = 0
        files = types.SimpleNamespace(missing=lambda: left[0], fetch=fetch)
        self.play("fetching", records, [("back", None), ("go", "settings"), ("fetch", None),
                                             ("go", "settings"), ("fetch", None)], files=files)
        self.assertEqual(left, [0])

    def test_testing(self):
        """Picking, ordering and filling in, the learner slipping once at each; then the day's next step. Saying is
        left to test_speaking."""
        records = self.records()
        records.settings.save(deck="daily", silent=True)
        records.progress.set_step("w:a1word0", "fill")  # studied, not tested
        records.progress.set_step("s:i agree with you.", "choose")
        for entry in ("w:a1word3", "w:a1word4", "s:could you say that again?"):  # due reviews
            records.progress.set_step(entry, "done")
            records.progress.log(entry, answered("fill", skill="recall_en"))
        self.conn.execute("UPDATE skill SET due = '2000-01-01T00:00:00+00:00'")
        self.conn.execute("UPDATE skill SET lapses = 3 WHERE entry_id != 'w:a1word4'")  # weak spots
        moves = [("go", "test"), ("back", None)]  # tested: home before the day's next step starts
        self.play("testing", records, moves, learner=Learner())

    def test_pet_questions(self):
        """Asked by the folded pet while the home page waits: a sentence of the day, picked right, then a word due
        for review, picked wrong; that one is not asked again at once, so the pet asks to go on with the day instead,
        and a pick with no question does nothing."""
        records = self.records()
        records.settings.save(deck="daily", silent=True)
        records.progress.set_step("s:i agree with you.", "choose")
        records.progress.set_step("w:a1word3", "done")
        records.progress.log("w:a1word3", answered("flash", skill="recall_zh"))
        self.conn.execute("UPDATE skill SET due = '2000-01-01T00:00:00+00:00'")
        page = self.play("quiz", records, [("quiz", None), ("quiz_pick", 0), ("quiz", None), ("quiz_pick", 2),
                                           ("quiz", None), ("quiz_pick", 0), ("go", "test"), ("back", None)])
        sent = [json.loads(line)["quiz"] for line in page.lines if line.startswith('{"quiz"')]
        self.assertEqual([("word" in q, q.get("picked")) for q in sent],
                         [(True, None), (True, 0), (True, None), (True, 2), (False, None)])

    def test_speaking(self):
        records = self.records()
        records.settings.save(deck="daily", silent=False)
        for entry in ("s:i agree with you.", "s:could you say that again?"):  # studied and written: left to say
            records.progress.set_step(entry, "say")
        moves = [("go", "test"),
                 ("talk", None), ("stop", None),  # said right
                 ("talk", None), ("stop", None), ("again", None), ("object", "misheard"),  # wrong, but heard wrong
                 ("back", None)]  # home before the day's next step starts
        self.play("speaking", records, moves, chat_models(), heard=["I agree with you.", "Could you say it again?"])

    def test_translating(self):
        records = self.records()
        records.settings.save(deck="daily", silent=False)
        moves = [("go", "translate"),  # Chinese to English, as it starts
                 ("talk", None), ("stop", None), ("next", None),  # said with a slip: the meaning is right
                 ("talk", None), ("stop", None), ("object", "fine"),  # said wrong, but the learner says it is fine
                 ("again", None), ("answer", "We need it today."),  # typed, right as typed: straight on
                 ("back", None),  # done: home before the day's next step starts
                 ("go", "translate"), ("switch", None),  # English to Chinese from the start
                 ("again", None), ("talk", None), ("stop", None), ("go", "home"),  # left after one
                 ("go", "translate"), ("go", "home")]  # still English to Chinese
        with mock.patch("pet.sessions.translate.ROUND", 3):
            self.play("translating", records, moves, chat_models(),
                      heard=["We goes there today.", "A cat.", "我们今天需要它。"])

    def test_the_english_is_read_after_translating_into_it(self):
        for silent, expected in ((False, ["We go there today.", "We go there today."]), (True, ["We go there today."])):
            records = self.records()
            records.settings.save(deck="daily", silent=silent)
            moves = [("go", "translate"), ("answer", "We goes there today."), ("again", None), ("next", None),
                     ("go", "home")]
            with self.subTest(silent=silent), mock.patch.object(SayVoice, "say") as say:
                self.play(None, records, moves, chat_models())
                self.assertEqual([c.args[0] for c in say.call_args_list], expected)

    def test_a_typed_translation_stays_in_sight(self):
        records = self.records()
        records.settings.save(deck="daily", silent=True)
        page = self.play(None, records, [("go", "translate"), ("answer", "A cat."), ("next", None), ("go", "home")],
                         chat_models())
        sent = [json.loads(line) for line in page.lines if not line.startswith(">")]
        judging = next(i for i, m in enumerate(sent) if m.get("event", {}).get("kind") == "translation")
        before, after = sent[judging]["event"], sent[judging + 1]["view"]
        self.assertEqual(before["answer"]["text"], "你的翻译：A cat.")
        self.assertEqual(after["feedback"][0], before["answer"])
        self.assertNotIn("misheard", [b.get("value") for b in after["buttons"]])  # it was typed

    def test_chat(self):
        """Talking and typing, a hint, the Chinese, undoing a misheard line, leaving and coming back to the same
        talk, then voting on what was found; with target phrases, one of them used."""
        records = self.records()
        records.settings.save(deck="daily", correct="end", chat_level="beginner", silent=False)
        records.progress.set_step("s:i agree with you.", "done")
        records.progress.set_step("s:could you say that again?", "done")
        moves = [("go", "chat"),
                 ("talk", None), ("stop", None),  # said with a slip
                 ("hint", None), ("translate", None),
                 ("answer", "I agree with you."),  # typed, a target used
                 ("undo", None),  # misheard: taken back
                 ("back", None), ("go", "chat"),  # home and back again: the same talk goes on, with no new opening
                 ("talk", None), ("stop", None), ("again", None),
                 ("talk", None), ("stop", None),  # "goodbye": the chat ends
                 ("vote", "useful"),  # the summary's one correction
                 ("back", None)]
        self.play("chat", records, moves, chat_models(), heard=["I goes home.", "It was fun.", "Bye."])

    def test_a_failed_chat_turn_is_taken_back_from_the_window_too(self):
        """What the model never answered leaves the talk, and so do the targets in it; undoing then takes back the
        turn before it, as often as there are turns."""
        records = self.records()
        records.settings.save(deck="daily", correct="off", silent=True)
        records.progress.set_step("s:i agree with you.", "done")
        calls = itertools.count(1)

        def reply(messages, max_tokens):
            yield "Hi! "
            if next(calls) == 3:  # after the opening and a turn, cut off in the middle
                raise ModelError("down")
            yield "How was your day?"
        models = chat_models()
        models.chat = reply
        page = self.play(None, records, [
            ("go", "chat"), ("answer", "It was fun."), ("answer", "I agree with you."),
            ("answer", "I agree with you."), ("answer", "Fine."), ("undo", None), ("undo", None), ("undo", None)],
            models)
        chats = [v for line in page.lines if not line.startswith(">")
                 and (v := json.loads(line).get("view")) and v["kind"] == "chat"]

        def shown(v):
            return ([x["text"] for x in v["lines"] if x["who"] == "you"], [w["used"] for w in v["targets"]["words"]])
        fun, agree = "It was fun.", "I agree with you."
        self.assertEqual([shown(v) for v in chats[-7:]], [
            ([fun], [False]), ([fun], [False]), ([fun, agree], [True]), ([fun, agree, "Fine."], [True]),
            ([fun, agree], [True]), ([fun], [False]), ([], [False])])
        failed = [x["text"] for x in chats[-6]["lines"]]
        self.assertNotIn("Hi!", failed)
        self.assertIn(agree, failed[-1])  # still there to say again

    def test_articles(self):
        """Pasted with a preview, translated paragraph by paragraph until one fails, read in each view, renamed,
        picked up again from the list and deleted."""
        def translate(messages, max_tokens=90):
            source = to_translate(messages[-1]["content"])
            if "storm" in source:
                raise ModelError("down")
            return iter(["译文：", source[:24]])
        records = self.records()
        records.settings.save(deck="daily")
        models = types.SimpleNamespace(ensure=lambda: None, chat=translate, ask=lambda *a, **k: {"terms": []})
        english = ("Why We Sleep\n\nResearchers have found that people who sleep less perform worse.\n\n"
                   "A storm of studies followed.\n\nThe last paragraph waits.")
        paste = {"text": english, "titleOnly": True}
        moves = [("go", "articles"), ("pick", "paste"),
                 ("preview", {"text": "Why", "titleOnly": False}), ("preview", paste), ("paste", paste),
                 ("view", None), ("view", None), ("view", None),  # English only, Chinese only, back to both
                 ("read", 0), ("word", "a1word0"), ("want", "w:a1word0"), ("word", None),  # one to study
                 ("look_up", None), ("answer", "storm"),  # not in the dictionary
                 ("go_on", None),  # the storm fails again
                 ("rename", None), ("answer", "Sleep"),
                 ("back", None), nth(0), ("back", None),  # from the list, still partly translated: it carries on
                 nth(0), ("delete", None), ("back", None), ("delete", None), ("delete", None),  # asked twice
                 ("pick", "paste"), ("paste", {"text": "  ", "titleOnly": False}),  # nothing pasted
                 ("go", "home")]
        self.play("articles", records, moves, models)
        self.assertEqual(records.articles.all(), [])


    def test_a_chat_that_cannot_open_goes_home_with_nothing_but_the_reason(self):
        def fail(*_, **__):
            raise ModelError("no model")
        for part in ("ensure", "chat"):  # before the opening, or as it comes
            with self.subTest(part=part):
                models = chat_models()
                setattr(models, part, fail)
                records = self.records()
                records.settings.save(deck="daily")
                page = self.play(None, records, [("go", "chat"), ("go", "settings")], models)
                after = page.lines[page.lines.index('> go "chat"'):page.lines.index('> go "settings"')]
                sent = [json.loads(line) for line in after if not line.startswith(">")]
                self.assertEqual([m["note"]["text"] for m in sent if "note" in m], [Common.no_model])
                self.assertEqual([m["view"]["kind"] for m in sent if "view" in m], ["chat", "home"])


class Listening(unittest.TestCase):
    def test_cancelled_recording_never_reaches_recognition(self):
        from pet.voice.ear import Ear as Recorder
        for action in ("folded", "cancel_recording"):
            sent = []
            page = Page(sent.append)
            models, mic = mock.Mock(), mock.Mock()
            page.put(action)
            result = Ear(Recorder(models, mic), page).listen(advance=True)
            mic.start.return_value.cancel.assert_called_once_with()
            mic.start.return_value.stop.assert_not_called()
            models.transcribe.assert_not_called()
            self.assertEqual(result, Heard())
            self.assertEqual(sent, [{"event": {"kind": "listening", "on": on}} for on in (True, False)])

    def test_a_forgotten_microphone_stops_by_itself_and_what_was_said_counts(self):
        sent = []
        page = Page(sent.append)

        def listen(wait, chinese):
            wait()
            self.assertEqual(sent[-1], {"event": {"kind": "recognizing"}})
            return Heard("I like tea.", asr_ms=5)
        with mock.patch("pet.desktop.ear.LONGEST", 0.01):
            heard = Ear(types.SimpleNamespace(listen=listen), page).listen()
        self.assertEqual(heard.text, "I like tea.")
        self.assertEqual([m["event"].get("on") for m in sent if "event" in m], [True, None, False])
        self.assertEqual([m["note"]["text"] for m in sent if "note" in m], [Input.longest.format(n=0.01)])


class Counting(unittest.TestCase):
    def test_the_cat_counts_the_new_words_left_and_nothing_put_off(self):
        table = [  # new, to review, to practise, next step: the number, what it says
            (30, 0, 0, "study", 30, AppText.nudge.format(n=30)), (28, 60, 90, "study", 28, AppText.nudge.format(n=28)),
            (0, 60, 90, "study", 0, AppText.nudge_step.format(step=Menu.study)), (0, 0, 0, None, 0, "")]
        for new, due, tests, step, left, say in table:
            day = types.SimpleNamespace(new=new, due=due, tests=tests, to_say=5, next=step)
            self.assertEqual(views.pet(day), {"left": left, "say": say, "done": step is None})


class Resting(unittest.TestCase):
    def test_an_answer_being_read_stays(self):
        page = Page(lambda message: None)
        practice = drill.Practice(page, None, mock.Mock(), True)
        for actions, left in ((["hold", "next", "pick"], 1), (["next", "pick"], 1)):
            for name in actions:
                page.put(name)
            practice.rest(5, "item")
            self.assertEqual(page._inputs.qsize(), left)
            page.poll()

    def test_a_result_is_heard_again_and_stays_when_folded(self):
        page, speaker = Page(lambda message: None), mock.Mock()
        practice = drill.Practice(page, None, speaker, False)
        item = types.SimpleNamespace(kind="word", en="lend", use_en="Lend me a pen.")
        for name in ("folded", "again", "next", "pick"):
            page.put(name)
        practice.rest(0.01, item)
        self.assertEqual(page._inputs.qsize(), 1)
        self.assertEqual(speaker.method_calls[-2:], [mock.call.say("Lend me a pen."), mock.call.stop()])


class Leaving(Playing):
    """What the learner did before leaving a page stands, and nothing pressed late reaches another page."""

    def rows(self):
        return [tuple(r) for r in self.conn.execute("SELECT entry_id, exercise, grade FROM review")]

    def test_an_answer_counts_though_its_result_was_left(self):
        for leave in ([("go", "home")], [("go", "stats")], []):  # none: the window closes
            with self.subTest(leave=leave):
                self.dir = folder(self)
                library(self.dir / "content.db")
                records = self.records()
                records.settings.save(deck="daily")
                records.progress.set_step("s:i agree with you.", "choose")
                learner = Learner()
                self.play(None, records, [("go", "test"), *leave], learner=learner)
                self.assertEqual(self.rows(), [("s:i agree with you.", "choose", "again")])
                self.assertEqual([c.n for c in records.progress.confusions("s:i agree with you.")], [1])

    def test_a_translation_counts_though_its_verdict_was_left(self):
        records = self.records()
        records.settings.save(deck="daily")
        self.play(None, records, [("go", "translate"), ("show", None), ("back", None)], chat_models())
        self.assertEqual([r[1] for r in self.rows()], ["translate"])

    def test_a_pick_meant_for_the_view_before_is_dropped(self):
        page = Page(lambda message: None)
        page.show({})
        page.put("pick", "big")
        page.show({})
        page.put("pick", "speed")
        self.assertEqual(page.wait("pick").value, "speed")

    def test_only_yes_or_no_answers_a_change_to_what_is_known(self):
        page, answered_with = Page(lambda message: None), []
        ask = types.SimpleNamespace()
        for value in ("see you", False):
            page.put("answer", value)
        with mock.patch.object(views, "confirm_change", return_value={}):
            settings_page.confirm(page, lambda p, yes: answered_with.append(yes), [ask])
        self.assertEqual(answered_with, [False])

    def test_a_number_out_of_range_stays_with_the_rule_told(self):
        page = Played([("answer", "500"), ("back", None)])
        self.assertIsNone(settings_page.own(page, "", "1-99", 10, lambda text: None))
        sent = [json.loads(line) for line in page.lines if not line.startswith(">")]
        self.assertEqual([m["note"]["text"] for m in sent if "note" in m], ["1-99"])
        self.assertEqual([m["view"]["value"] for m in sent if "view" in m], ["10", "500"])

    def test_practice_from_a_word_goes_back_to_the_list_it_was_picked_from(self):
        records = self.records()
        records.settings.save(deck="daily")
        for _ in range(2):
            records.progress.log("w:a1word0", answered("choose", 3, skill="recall_zh"))
        page = self.play(None, records, [("go", "stats"), nth(0), ("practise", None), ("back", None)])
        self.assertEqual(page.shown["place"], "stats")

    def test_a_chat_is_over_before_the_records_become_a_copys(self):
        order = []
        records = self.records()
        records.settings.save(deck="daily")
        moves = [("go", "chat"), ("go", "settings"), ("pick", "backups"), nth(0), nth(1), ("restore", None)]
        close, restore = chat_page.Chat.close, type(records.backups).restore
        with mock.patch.object(chat_page.Chat, "close", lambda c: (order.append("closed"), close(c))), \
                mock.patch.object(type(records.backups), "restore",
                                  lambda b, name: (order.append("restored"), restore(b, name))):
            self.play(None, records, moves, chat_models())
        self.assertEqual(order, ["closed", "restored"])


class Window(unittest.TestCase):
    """The window's own logic, without a window."""

    def setUp(self):
        with mock.patch.object(window.Desktop, "_take_signals"):
            self.desktop = window.Desktop(shell=Shell)

    def shell(self, kind, native=None):
        self.desktop.window = mock.Mock(native=native)
        self.desktop.shell = kind(self.desktop.page, self.desktop._send)
        self.desktop.shell.window = self.desktop.window
        return self.desktop.shell

    def test_reloading_a_page_cancels_its_recording(self):
        self.desktop._demand = mock.Mock()
        self.desktop.act("demand", [1, True, True, True, False])
        self.desktop._loaded()
        self.assertEqual(self.desktop.page.poll().name, "cancel_recording")
        self.desktop._demand.assert_called_with(False, False, False)

    def test_sending_never_waits_for_the_page(self):
        """Sent from the main thread, which the page needs to answer, it would wait for ever."""
        asked, answer = threading.Event(), threading.Event()
        self.addCleanup(answer.set)
        self.desktop.window = types.SimpleNamespace(evaluate_js=lambda js: (asked.set(), answer.wait(5)))
        threading.Thread(target=self.desktop._deliver, daemon=True).start()
        self.desktop._loaded()
        self.desktop._send({"quiet": True})
        self.assertTrue(asked.wait(5))
        self.desktop._send({"open": True})  # the page still has not answered
        self.assertFalse(answer.is_set())

    def test_a_message_the_page_cannot_take_does_not_stop_the_next(self):
        taken, done = [], threading.Event()

        def evaluate(js):
            taken.append(js)
            if len(taken) == 1:
                raise window.JavascriptException({"message": "no"})
            done.set()
        self.desktop.window = types.SimpleNamespace(evaluate_js=evaluate)
        self.desktop._loaded()
        with mock.patch("traceback.print_exc"):
            threading.Thread(target=self.desktop._deliver, daemon=True).start()
            for _ in range(2):
                self.desktop._send({"open": True})
            self.assertTrue(done.wait(5))

    def test_an_error_of_the_pages_is_kept_to_be_told(self):
        self.desktop.window = mock.Mock()
        with mock.patch.object(window, "Sitting", side_effect=KeyError("big")):
            self.desktop._drive(None, None, None)
        self.assertIsInstance(self.desktop._error, KeyError)
        self.desktop.window.destroy.assert_called_once()

    def test_a_late_page_event_cannot_reload_models(self):
        calls = []
        self.desktop._demand = lambda *args: calls.append(args)
        self.desktop.act("demand", [1, True, True, False, False])
        self.desktop.act("demand", [3, False, False, False, False])
        self.desktop.act("demand", [2, True, True, True, False])
        self.desktop._closed()
        self.desktop.act("demand", [4, True, True, True, False])
        self.assertEqual(calls, [(True, True, False, False), (False, False, False, False),
                                 (False, False, False)])

    def test_windows_card_memory_target_follows_the_latest_demand(self):
        core = types.SimpleNamespace()
        form = mock.Mock(webview=types.SimpleNamespace(CoreWebView2=core))
        form.BeginInvoke.side_effect = lambda action: action()
        self.shell(WindowsShell, form)
        levels = types.SimpleNamespace(Low=1, Normal=2)
        modules = {"System": types.SimpleNamespace(Action=lambda f: f, InvalidOperationException=RuntimeError),
                   "Microsoft.Web.WebView2.Core": types.SimpleNamespace(CoreWebView2MemoryUsageTargetLevel=levels)}
        with mock.patch.dict(sys.modules, modules):
            self.desktop.act("demand", [2, False, False, False, False])
            self.assertEqual(core.MemoryUsageTargetLevel, levels.Low)
            self.desktop.act("demand", [4, True, False, False, False])
            self.desktop.act("demand", [3, False, False, False, False])
            self.assertEqual(core.MemoryUsageTargetLevel, levels.Normal)
            form.webview.CoreWebView2 = object()  # older runtime without the property
            self.desktop.act("demand", [5, False, False, False, False])
            form.BeginInvoke.side_effect = RuntimeError
            self.desktop.act("demand", [6, True, False, False, False])

    def test_windows_tray_hides_restores_and_quits(self):
        shell = self.shell(WindowsShell)
        self.assertFalse(shell.can_hide)  # not until the window has its handle
        tray = shell.notification = object.__new__(windows.Notification)
        tray.form = mock.Mock(InvokeRequired=False, Visible=True)
        tray.send = mock.Mock()
        with mock.patch.dict(sys.modules, {"System": mock.Mock()}):
            self.desktop.act("hide")
        tray.form.Hide.assert_called_once()
        tray.send.assert_called_with({"quiet": True, "putAway": True})
        tray.form.Visible = False
        tray._toggle()
        tray.form.Show.assert_called_once()
        tray.form.Activate.assert_called_once()
        tray.send.assert_called_with({"quiet": False, "putAway": False})
        tray._quit()
        tray.form.Close.assert_called_once()
        tray.bar, tray.menu, tray.icon = mock.Mock(), mock.Mock(), mock.Mock()
        tray._dispose()
        self.assertFalse(tray.bar.Visible)
        for resource in (tray.bar, tray.menu, tray.icon):
            resource.Dispose.assert_called_once()

    def test_the_page_and_the_window_leave_the_folded_cat_the_same_room(self):
        script = (window.WEB / "app.js").read_text(encoding="utf-8")
        room = json.loads(re.search(r"const ROOM = (\[.+?\]);", script)[1])
        added = [int(n) for n in re.findall(r"Math\.ceil\([wh]\) \+ (\d+)", script)]
        self.assertEqual(tuple(r + a for r, a in zip(room, added, strict=True)), window.FOLDED)

    def test_the_window_is_as_large_as_the_page_whatever_its_scale(self):
        screens = [types.SimpleNamespace(x=0, y=0, width=1512, height=982)]
        for on_windows, monitor, page, size in ((False, None, 2, (364, 142)), (True, 1, 1, (364, 142)),
                                                (True, 1.25, 1.25, (364, 142)), (True, 1.5, 1.665, (405, 158)),
                                                (True, 2, 2.5, (455, 178))):  # the last two with larger text
            with self.subTest(on_windows=on_windows, monitor=monitor, page=page), \
                    mock.patch.object(window.webview, "screens", screens):
                self.desktop.corner, self.desktop.size = (1000, 800), window.FOLDED
                user32 = self.user32()
                form = types.SimpleNamespace(_scale=monitor, Handle=types.SimpleNamespace(ToInt64=lambda: 1),
                                             Location=types.SimpleNamespace(X=901, Y=701), Width=99, Height=99)
                self.shell(WindowsShell if on_windows else Shell, form)
                self.desktop._fit([364, 142, page])
                if on_windows:
                    w, h = (int(n * monitor) for n in size)
                    *_, x, y, width, height, flags = user32.SetWindowPos.call_args.args
                    self.assertEqual((x, y, width, height), (1000 - w, 800 - h, w, h))  # the corner stays
                    self.assertEqual(flags, windows.KEEP_ORDER | windows.KEEP_FOCUS)  # a game keeps the keys
                    self.desktop.window.resize.assert_not_called()
                else:
                    self.assertEqual(self.desktop.window.resize.call_args.args, size)

    def user32(self, **calls):
        user32 = mock.Mock(**calls)
        self.enterContext(mock.patch.object(windows.ctypes, "windll", types.SimpleNamespace(user32=user32),
                                            create=True))
        return user32

    def test_a_drag_keeps_the_mouse_where_it_took_the_window_until_let_go(self):
        form = types.SimpleNamespace(_scale=1.5, webview=types.SimpleNamespace(Top=-72))
        self.shell(WindowsShell, form)

        def mouse(point):
            point._obj.x, point._obj.y = next(path)
            return True
        for swapped, button in ((0, windows.LEFT), (1, windows.RIGHT)):
            with self.subTest(swapped=swapped):
                path = iter([(915, 630), (915, 630), (930, 630)])
                down = iter([-0x8000, -0x8000, -0x8000, 0])  # a short, its top bit set while it is held
                user32 = self.user32(GetCursorPos=mouse, GetSystemMetrics=lambda _, swapped=swapped: swapped)
                user32.GetAsyncKeyState.side_effect = lambda _, down=down: next(down)
                self.desktop.window.move.reset_mock()
                self.desktop.act("drag", [15, 102])
                self.assertEqual(self.desktop.window.move.call_args_list, [mock.call(600, 400), mock.call(610, 400)])
                user32.GetAsyncKeyState.assert_called_with(button)

    def test_grown_past_the_edge_the_window_moves_in(self):
        screens = [types.SimpleNamespace(x=0, y=0, width=1512, height=982)]
        for on_windows in (False, True):
            with self.subTest(on_windows=on_windows), \
                    mock.patch.object(window.webview, "screens", screens):
                user32 = self.user32()
                form = types.SimpleNamespace(_scale=2, Handle=types.SimpleNamespace(ToInt64=lambda: 1))
                self.shell(WindowsShell if on_windows else Shell, form)
                self.desktop.corner, self.desktop.size = (200, 800), window.FOLDED
                self.desktop._fit([364, 142, 2])
                if on_windows:  # in one step, in the screen's pixels
                    self.assertEqual(user32.SetWindowPos.call_args.args[2:6], (0, 1316, 728, 284))
                    self.desktop.window.resize.assert_not_called()
                    self.desktop.window.move.assert_not_called()
                else:
                    self.desktop.window.resize.assert_called_once()
                    self.desktop.window.move.assert_called_once_with(0, 658)

    def test_the_windows_shell_is_dressed_before_the_window_shows(self):
        class Event(list):
            def __iadd__(self, handler):
                self.append(handler)
                return self
        shell = self.shell(WindowsShell)
        made = mock.Mock(events=types.SimpleNamespace(initialized=Event(), before_show=Event()))
        shell.attach(made)
        self.assertEqual(made.events.initialized, [windows.require_webview])
        dress, = made.events.before_show
        with mock.patch.object(windows, "Notification", side_effect=OSError), \
                mock.patch.object(windows, "make_transparent") as transparent, self.assertRaises(OSError):
            dress()
        transparent.assert_called_once_with(made.native)  # whether or not there is a tray
        self.assertFalse(shell.can_hide)
        with mock.patch.object(windows, "Notification") as tray, mock.patch.object(windows, "make_transparent"):
            dress()
        self.assertTrue(windows.ICON.is_file())
        shell.hide()
        tray.return_value.hide.assert_called_once()

    def test_without_webview2_the_app_says_so(self):
        windows.require_webview("edgechromium")
        with self.assertRaises(SystemExit):
            windows.require_webview("mshtml")

    def test_first_seen_near_the_bottom_right_clear_of_the_dock(self):
        screens = [types.SimpleNamespace(x=0, y=0, width=1512, height=982)]
        with mock.patch.object(window.webview, "screens", screens):
            with mock.patch.object(self.desktop.shell, "room", return_value=(0, 120)):
                self.assertEqual(self.desktop._on_screen(None), (1488, 838))
                self.assertEqual(self.desktop._on_screen((700, 500)), (700, 500))
                self.assertEqual(self.desktop._on_screen((3000, 500)), (1488, 838))  # its screen is gone
            self.shell(WindowsShell)
            self.assertEqual(self.desktop._on_screen(None), (1488, 910))


class MenuBar(unittest.TestCase):
    """The menu bar's cat, without a menu bar."""

    def setUp(self):
        self.macos = mock.Mock()
        self.macos.AppHelper.callAfter = lambda f, *args: f(*args)
        # Imported afresh over it, so that it runs on any system.
        with mock.patch.dict("sys.modules", {"pet.desktop.macos": self.macos}), \
                mock.patch("pet.desktop.macos", self.macos, create=True):
            sys.modules.pop("pet.desktop.tray", None)
            tray = importlib.import_module("pet.desktop.tray")
            sys.modules.pop("pet.desktop.macos_shell", None)
            self.mac = importlib.import_module("pet.desktop.macos_shell").MacShell
        self.sent = []
        self.tray = tray.Tray(Page(self.sent.append), self.sent.append, hidden=False, in_dock=False)
        self.tray.window, self.tray.bar = mock.Mock(), mock.Mock()

    def test_the_shell_reaches_the_menu_bar(self):
        shell = self.mac(Page(self.sent.append), self.sent.append)
        shell.hear({"loading": "x"})  # before it is begun
        shell.begin(types.SimpleNamespace(pet_hidden=False, in_dock=True))
        self.macos.take_first_click.assert_called_once()
        shell.attach(mock.Mock())
        shell.settle(lambda: None)
        self.assertIs(shell.tray.window, shell.window)
        self.macos.before_terminating.assert_called_once()
        shell.hide()
        self.assertTrue(shell.tray.hidden)
        shell.window.hide.assert_called_once()
        shell.dock(False)
        self.macos.show_in_dock.assert_called_with(False)

    def test_paused_the_cat_keeps_quiet_until_the_time_is_up(self):
        self.tray.pause(True)
        self.addCleanup(self.tray._unpause.cancel)
        self.assertEqual(self.sent, [{"quiet": True, "putAway": False}])
        self.tray._unpause.function(*self.tray._unpause.args)
        self.assertEqual((self.sent[-1], self.tray.paused), ({"quiet": False, "putAway": False}, False))

    def test_put_away_the_page_folds_and_stops_listening(self):
        self.tray.hide(True)
        self.assertIn({"quiet": True, "putAway": True}, self.sent)
        self.tray.hide(False)
        self.assertEqual(self.sent[-1], {"quiet": False, "putAway": False})

    def test_the_menu_goes_nowhere_before_a_deck_is_chosen(self):
        def enabled():
            return {row[1]: row[3] for row in self.tray._rows() if row and len(row) == 5}
        self.assertEqual({k: on for k, on in enabled().items() if k.startswith("go:")},
                         dict.fromkeys(("go:today", "go:articles", "go:stats", "go:settings"), False))
        self.tray.page.framed = {"back": "x", "name": "Mimi", "remind": {"minutes": 30}}
        self.assertTrue(all(on for k, on in enabled().items() if k))
        self.tray.hide(True)
        self.tray._pick("go:stats")
        self.assertFalse(self.tray.hidden)
        self.assertEqual(self.tray.page.wait("pet_hidden").value, True)

    def test_the_menu_says_what_is_left_of_the_day(self):
        for pet, line in (({"left": 28, "say": "", "done": False}, TrayText.left.format(n=28)),
                          ({"left": 0, "say": "Next.", "done": False}, "Next."),
                          ({"left": 0, "say": "", "done": True}, TrayText.done)):
            self.tray.page.pet_state = pet
            self.assertEqual(self.tray._rows()[0][0], line)

    def test_put_away_it_can_always_be_called_back(self):
        for seen in (True, False):
            self.tray.bar.seen.return_value = seen
            self.tray.hide(True)
            self.macos.show_in_dock.assert_called_with(not seen)  # the Dock when the menu bar does not show it
            self.tray._come_out_if_lost()
            self.assertEqual(self.tray.hidden, seen)
            self.tray.hide(False)
            self.macos.show_in_dock.assert_called_with(False)

    def test_the_menu_bar_cat_is_glad_once_the_day_is_done(self):
        for state in ({"left": 0, "done": True}, {"left": 2, "done": False}, {"left": 0, "done": False}):
            self.tray._mark(state)
        self.tray.bar.play.assert_not_called()  # done already when the app opened
        for _ in range(2):
            self.tray._mark({"left": 0, "done": True})
        self.tray.bar.play.assert_called_once()

    def test_the_menu_bar_cat_beckons_only_while_the_other_is_away(self):
        self.tray.page.framed = {"remind": {"minutes": 30}}
        self.tray._time_beckoning()
        self.assertIsNone(self.tray._beckon)
        self.tray.hidden = True
        self.tray._time_beckoning()
        self.addCleanup(lambda: self.tray._beckon and self.tray._beckon.cancel())
        self.assertEqual(self.tray._beckon.interval, 1800)
        self.tray.page.pet_state = {"left": 0, "done": True}
        self.tray._wag()
        self.tray.bar.play.assert_not_called()
        self.tray.page.pet_state = {"left": 3, "done": False}
        self.tray._wag()
        self.tray.bar.play.assert_called_once()
        self.tray.page.framed = {"remind": {"minutes": 0}}
        self.tray._time_beckoning()
        self.assertIsNone(self.tray._beckon)

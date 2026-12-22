"""Every screen, drawn with fixed keys and data and compared with tests/snapshots/.

A change to any wording or layout shows up here as a diff. When the change is meant,
rewrite the snapshots and review them: UPDATE_SNAPSHOTS=1 uv run python -m unittest tests.test_screens
"""
import contextlib
import functools
import datetime as dt
import io
import itertools
import os
import random
import sqlite3
import time
import types
import unittest
from zoneinfo import ZoneInfo
from pathlib import Path
from unittest import mock

from pet.cli import drill, menu, screens, stats, ui
from pet.sessions.exercises.base import Typing
from pet.voice.say import SayVoice
from pet.storage.store import Database
from pet.sessions.settings import ModelChoice
from pet.sessions import factory
from pet.sessions.background import Inline
from pet.config import Config
from pet.cli.chat import Chat
from pet.storage.sql import CONTENT_SCHEMA
from pet.core.model import About, ModelCall
from pet.core.ports import Heard, ModelError
from pet.cli import exercises
from pet.core.clock import FixedClock
from pet.core.rules import Objection, Vote
from pet.texts import Menu
from pet.sessions.exercises import choose
from support import answered, folder, to_translate, without_folder

SNAPSHOTS = Path(__file__).resolve().parent / "snapshots"
NOW = dt.datetime(2026, 12, 18, 2, 0, tzinfo=dt.timezone.utc)  # 10:00 in Shanghai

Sessions = functools.partial(factory.Sessions, background=Inline)  # model work in the background runs at once


def library(path):
    """A small library with every field filled: six groups of words, each less common, and a few sentences."""
    db = sqlite3.connect(path)
    db.executescript(CONTENT_SCHEMA)
    db.execute("INSERT INTO deck VALUES ('daily', '日常核心词', 0, '最常用的词', '日常与专项'),"
               " ('all', '全部词汇', 1, '', '日常与专项')")
    add = "INSERT INTO entry (id, kind, en, zh, ipa, note, rank) VALUES (?, ?, ?, ?, ?, ?, ?)"
    sentences = [("I agree with you.", "我同意你的看法。", "agree with", "agree 后面接 with 加人。"),
                 ("Could you say that again?", "你能再说一遍吗？", "say that again", "")]
    for n, (en, zh, gap, note) in enumerate(sentences):
        db.execute(add, (f"s:{en.lower()}", "sentence", en, zh, "", note, n))
        db.execute("INSERT INTO example VALUES (?, 0, ?, ?, ?)", (f"s:{en.lower()}", en, zh, gap))
        db.execute("INSERT INTO deck_entry VALUES ('daily', ?)", (f"s:{en.lower()}",))
    for g, level in enumerate(("A1", "A2", "B1", "B2", "C1", "C2")):  # names only
        for i in range(6):
            w = f"{level.lower()}word{i}"
            db.execute(add, (f"w:{w}", "word", w, f"{level}词{i}", f"/{w}/", "别和 work 混了。" if i == 0 else "",
                             g * 6 + i + 1))
            db.execute("INSERT INTO deck_entry VALUES ('daily', ?)", (f"w:{w}",))
            db.execute("INSERT INTO sense VALUES (?, 0, 'v.', ?)", (f"w:{w}", f"{level}词{i}"))
            db.execute("INSERT INTO sense VALUES (?, 1, 'n.', ?)", (f"w:{w}", f"{level}名{i}"))
            db.execute("INSERT INTO example VALUES (?, 0, ?, ?, ?)",
                       (f"w:{w}", f"We need {w} today.", f"我们今天需要{w}。", w))
    db.commit()
    db.close()


class Keys:
    """Plays a fixed list of keys, then answers practice correctly (one slip of each kind first), then quits.

    The answers come from the exercises themselves, not from reading the screen, so they survive layout changes.
    """
    LETTERS = "abcdefghijklmnopqrstuvwxyz0123456789'"

    def __init__(self, keys, lines=(), limit=400, texts=()):
        self.keys, self.lines, self.limit, self.n = list(keys), list(lines), limit, 0
        self.texts = list(texts)
        self.answers, self.slipped, self.finished = [], set(), False
        real_options, real_type_out, real_finish = choose.options, exercises.type_out, drill.Drill.finish
        real_card, real_test = exercises.card, drill.Drill.test

        def card(practice, item):
            # turn it, then rate it (forgot, the first time)
            self.answers = ["enter", self.slip("card", "3") or "enter"]
            return real_card(practice, item)

        def test(drill_):
            ended = real_test(drill_)
            self.finished = True
            return ended

        def options(library, progress, item):
            shown = real_options(library, progress, item)
            right = next(n for n, o in enumerate(shown, 1) if o.id == item.id)
            self.answers = [self.slip("choose", str(right % len(shown) + 1)) or str(right)]
            return shown

        def type_out(practice, item, task, prompt, answer, render, hint, **counts):
            accept, units = task.accept, task.units
            self.answers = [next(c for c in self.LETTERS if accept(c, i)) for i in range(len(units))]
            if wrong := self.slip("type", "z" if not accept("z", 0) else "q"):
                self.answers.insert(0, wrong)
            return real_type_out(practice, item, task, prompt, answer, render, hint, **counts)

        def finish(drill_, done, ahead):
            self.finished = True
            self.answers = ["esc"]
            return real_finish(drill_, done, ahead)
        self.patches = [mock.patch.object(choose, "options", options),
                        mock.patch.object(exercises, "type_out", type_out),
                        mock.patch.object(drill.Drill, "finish", finish),
                        mock.patch.dict(exercises.VIEWS, {"flash": card}),
                        mock.patch.object(drill.Drill, "test", test)]

    def slip(self, kind, key):
        """A wrong key the first time each kind of question comes up."""
        if kind in self.slipped:
            return None
        self.slipped.add(kind)
        return key

    def key(self, prompt="", timeout=None, echo=True, margin=True):
        if timeout is not None:
            return None
        if prompt:
            print(ui.indent(prompt) + " " if margin else prompt, end="")
        self.n += 1
        if self.n > self.limit:
            raise EOFError
        if self.keys:
            k = self.keys.pop(0)
        elif self.answers:
            k = self.answers.pop(0)
        else:
            k = ("enter" if Menu.quit_ask in prompt else "esc") if self.finished else "enter"
        if k == "space":
            k = "enter"  # as ui.key: space is enter
        print(f"<{k}>")
        return k

    def line(self, prompt="", margin=True):
        print(ui.indent(prompt) if margin else prompt)
        text = self.lines.pop(0) if self.lines else ""
        print(f"<{text}>")
        return text

    def paste(self, preview):
        text = self.texts.pop(0) if self.texts else None
        ui.draw(preview(text or ""))
        print("<enter>" if text else "<esc>")
        return text


def chat_models():
    def ask(system, user, schema, max_tokens=200, temperature=0.0):
        required = schema["required"]
        if "has_error" in required:
            return {"has_error": "goes" in user, "corrected": user.replace("goes", "go")}
        if "reason_zh" in required:
            return {"reason_zh": "主语和动词要一致。", "translation_zh": "我回家。", "kind": "agreement"}
        if "reply_en" in required:
            return {"reply_en": "I went to the park.", "reply_zh": "我去了公园。"}
        if "verdict" in required:  # a translation: a slip, a wrong meaning, or fine as said
            said = user.split("Learner: ")[1]
            for slip, fixed in (("goes", "go"), ("am agree you", "agree with you")):
                if slip in said:
                    return {"problem_zh": "", "verdict": "minor", "better": said.replace(slip, fixed)}
            wrong = any(w in said for w in ("cat", "猫", "it again", "Sorry"))
            return {"problem_zh": "", "verdict": "wrong" if wrong else "right", "better": said}
        if "facts" in required:
            return {"facts": []}
        return {"zh": "你今天过得怎么样？"}
    return types.SimpleNamespace(ensure=lambda: None, ask=ask,
                                 chat=lambda messages, max_tokens=90: iter(["Hi! ", "How was your day?"]))


class Screens(unittest.TestCase):
    def setUp(self):
        self.dir = folder(self)
        library(self.dir / "content.db")
        random.seed(0)
        os.environ["TZ"] = "Asia/Shanghai"  # article dates are shown in the computer's zone
        if hasattr(time, "tzset"):  # not on Windows
            time.tzset()
        ticks = itertools.count()
        for patch in (mock.patch.object(ui, "TTY", False), mock.patch.object(exercises, "PAUSE_NOTE", 0),
                      mock.patch("time.perf_counter", lambda: float(next(ticks)))):
            patch.start()
            self.addCleanup(patch.stop)

    def records(self, name="user.db"):
        """The records of a new learner, and the connection under them for setting up a scene."""
        db = Database(self.dir / name, self.dir / "content.db", FixedClock(NOW, ZoneInfo("Asia/Shanghai")))
        db.conn.create_function("random", 0, lambda: random.randint(-2**62, 2**62))
        return db.records(), db.conn

    def check(self, name, run, keys):
        out = io.StringIO()
        with mock.patch.object(ui, "key", keys.key), mock.patch.object(ui, "line", keys.line), \
                mock.patch.object(ui, "paste", keys.paste), mock.patch.object(ui, "size", lambda: (60, 18)), \
                contextlib.ExitStack() as stack, contextlib.redirect_stdout(out):
            for patch in keys.patches:
                stack.enter_context(patch)
            try:
                run()
            except (EOFError, StopIteration):
                print("[keys ran out]")
        text = without_folder(out.getvalue(), self.dir)
        text = text.replace(str(Path("models/big.gguf")), "models/big.gguf")  # a file named from the home folder
        path = SNAPSHOTS / f"{name}.txt"
        if os.environ.get("UPDATE_SNAPSHOTS") or not path.exists():
            path.write_text(text)
        self.assertEqual(text, path.read_text(), f"{path.name} changed; see the docstring to update it")

    def test_first_run_settings_and_statistics(self):
        records, _ = self.records()
        for entry in ("w:a1word0", "w:a1word1"):  # something to show in the statistics
            records.progress.set_step(entry, "done")
            records.progress.log(entry, answered("fill", 3, 0, 4.0, skill="recall_en"))
            records.progress.confused(entry, "w:a1word2")
        keys = Keys(["1", "1",  # the first deck; can speak while practising
                     "up", "up", "up", "up", "enter",  # settings, the list going round from the top
                     "1", "2",  # every setting: the second deck by its number
                     "down", "enter", "down", "enter",  # the daily number, from 30 down to an own one
                     "5", "1", "4", "esc", "4", "1", "6", "2",
                     "8", "1", "enter", "2", "enter", "2", "right", "enter", "enter",  # a copy, gone back to
                     "3", "2", "esc",
                     "5", "esc",  # articles: none yet
                     "7", "1", "esc", "x", "esc",  # statistics, detail
                     "8", "8", "esc", "enter"],  # voice off and on again, then quit
                    lines=["abc", "25"])
        ear = types.SimpleNamespace(listen=lambda: Heard("I goes home.", asr_ms=5, released_at=0.0))
        self.check("menu", lambda: menu.run(Sessions(records, chat_models()), ear, SayVoice(mute=True)), keys)
        for outcome, ms in (("ok", 400), ("ok", 900), ("failed", 3000)):
            records.calls.log_call(ModelCall("check", "builtin", outcome, ms))
        for kind, misheard in (("chat", True), ("chat", False), ("chat", False), ("chat", False), ("translate", False)):
            turn = records.turns.log_turn(kind, "I goes home.", True)
            if misheard:
                records.turns.mark_misheard(turn)
        records.turns.log_turn("chat", "typed, not heard", False)
        for vote in (Vote.USEFUL, Vote.USEFUL, Vote.UNNEEDED):
            records.turns.log_correction("I goes home.", "I go home.", vote)
        for objection in (None, None, Objection.FINE, Objection.MISHEARD):
            records.progress.log("s:this is sentence0", answered("say", objection=objection))
        records.progress.log("s:this is sentence0", answered("translate", mistakes=2))
        self.check("tech", lambda: stats.tech(Sessions(records)), Keys([]))  # ./taotao --tech

    def test_switching_models(self):
        (self.dir / "config.toml").write_text('''
[llm.big]
label = "Qwen3.5 9B"
file = "models/big.gguf"
[llm.cloud]
url = "https://api.example.com/v1"
model = "chat"
api_key_env = "TEST_KEY"
[asr]
url = "http://localhost:8080/v1"
api = "transcriptions"
''')
        with mock.patch.dict(os.environ, {"PET_CONFIG": str(self.dir / "config.toml"), "TEST_KEY": "k"}):
            config = Config.from_env(self.dir)
        speech = config.choices["asr"][0].model
        for path in (speech.file, speech.projector):  # built in, there
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        records, _ = self.records()
        records.settings.save(deck="daily", llm_model="builtin")  # chosen before; else the first added model is used
        used = []
        chosen = ModelChoice(config, records.settings, types.SimpleNamespace(use=lambda kind, _: used.append(kind)))
        keys = Keys(["6",
                     "9", "2", "enter",  # the 9B file is not there: nothing changes
                     "9", "3", "enter",  # a cloud service: where the text goes is said
                     "down", "enter", "1",  # back to built-in speech recognition
                     "esc", "esc", "enter"])
        self.check("models", lambda: menu.run(Sessions(records, None, chosen), None, SayVoice(mute=True)), keys)
        self.assertEqual(used, ["llm", "asr"])
        s = records.settings.load()
        self.assertEqual((s.llm_model, s.asr_model), ("cloud", "builtin"))

    def test_about(self):
        records, _ = self.records()
        records.settings.save(deck="daily")
        about = About("1.2.3", "https://github.com/someone/taotao")
        self.check("about", lambda: menu.run(Sessions(records, None, about=about), None, SayVoice(mute=True)),
                   Keys(["6", "up", "enter", "esc", "esc", "esc", "enter"]))

    def test_studying(self):
        records, conn = self.records()
        records.settings.save(deck="daily", new_per_day=4)
        for entry in ("w:a1word3", "w:a1word4"):  # due reviews
            records.progress.set_step(entry, "done")
            records.progress.log(entry, answered("flash", skill="recall_zh"))
        conn.execute("UPDATE skill SET due = '2000-01-01'")
        self.check("studying", lambda: menu.run(Sessions(records, None), None, SayVoice(mute=True)),
                   Keys(["1", "right", "enter"]))  # the first review is too easy, from the front of its card

    def test_too_easy(self):
        """Words found too easy, listed under statistics; one brought back is gone from the list."""
        records, _ = self.records()
        records.settings.save(deck="daily")
        for entry in ("w:a1word0", "w:a1word1"):
            records.progress.set_step(entry, "known")
        self.check("too-easy", lambda: menu.run(Sessions(records, None), None, SayVoice(mute=True)),
                   Keys(["7", "enter", "down", "enter", "esc", "esc", "esc", "enter"]))
        self.assertEqual([i.id for i in records.progress.known()], ["w:a1word0"])

    def test_word_without_a_sentence(self):
        """A word with no fitting sentence: the card shows only its meanings, writing it is spelling the word."""
        db = sqlite3.connect(self.dir / "content.db")
        db.execute("INSERT INTO entry (id, kind, en, zh, ipa, rank)"
                   " VALUES ('w:abeyance', 'word', 'abeyance', '中止', '/əˈbeɪəns/', 0)")
        db.execute("INSERT INTO sense VALUES ('w:abeyance', 0, 'n.', '中止；暂搁')")
        db.execute("UPDATE deck SET shelf = '考试'")
        db.execute("INSERT INTO deck VALUES ('gre', 'GRE', 2, '', '出国考试')")
        db.execute("INSERT INTO deck_entry VALUES ('gre', 'w:abeyance')")
        db.commit()
        db.close()
        records, _ = self.records()
        records.settings.save(deck="gre")
        self.check("alone-studying", lambda: menu.run(Sessions(records, None), None, SayVoice(mute=True)), Keys(["1"]))
        records.progress.set_step("w:abeyance", "fill")
        self.check("alone-testing", lambda: menu.run(Sessions(records, None), None, SayVoice(mute=True)), Keys(["2"]))

    def test_the_days_next_step(self):
        """Studying past the goal offers the next step before more words; the last step says the day is done."""
        records, _ = self.records()
        records.settings.save(deck="daily", new_per_day=1)
        self.check("next-study", lambda: menu.run(Sessions(records, None), None, SayVoice(mute=True)),
                   Keys(["1", "enter", "enter"]))
        records, _ = self.records("done.db")
        records.settings.save(deck="daily", new_per_day=0, correct="off")
        for i in range(10):
            records.progress.log(f"w:a1word{i % 5}", answered("translate"))
        ear = types.SimpleNamespace(listen=lambda: Heard("I like tea.", asr_ms=5, released_at=0.0))
        self.check("next-day-done", lambda: menu.run(Sessions(records, chat_models()), ear, SayVoice(mute=True)),
                   Keys(["4", "enter", "esc", "enter", "esc", "enter"]))

    def test_testing(self):
        records, conn = self.records()
        records.settings.save(deck="daily")
        records.progress.set_step("w:a1word0", "fill")  # studied, not tested
        records.progress.set_step("s:i agree with you.", "choose")
        for entry in ("w:a1word3", "w:a1word4", "s:could you say that again?"):  # due reviews
            records.progress.set_step(entry, "done")
            records.progress.log(entry, answered("fill", skill="recall_en"))
        conn.execute("UPDATE skill SET due = '2000-01-01'")
        conn.execute("UPDATE skill SET lapses = 3 WHERE entry_id != 'w:a1word4'")  # weak spots
        self.check("testing", lambda: menu.run(Sessions(records, None), None, SayVoice(mute=True)), Keys(["2"]))

    def test_speaking(self):
        records, _ = self.records()
        records.settings.save(deck="daily", silent=False)
        for entry in ("s:i agree with you.", "s:could you say that again?"):  # studied and written: left to say
            records.progress.set_step(entry, "say")
        said = iter(["I agree with you.", "Could you say it again?", "I am agree you.", "Sorry."] * 5)
        ear = types.SimpleNamespace(listen=lambda: Heard(next(said), asr_ms=5, released_at=0.0))
        self.check("speaking", lambda: menu.run(Sessions(records, chat_models()), ear, SayVoice(mute=True)),
                   Keys(["2"]))

    def test_translating(self):
        records, _ = self.records()
        records.settings.save(deck="daily", silent=False)
        said = iter(["We goes there today.", "A cat.", "我们今天需要它。"])
        ear = types.SimpleNamespace(listen=lambda chinese=False: Heard(next(said), asr_ms=5, released_at=0.0))
        keys = Keys(["3", "1",  # Chinese to English
                     "enter", "enter",  # said with a slip: the meaning is right
                     "enter", "w",  # said wrong, but the learner says it is fine
                     "e", "enter",  # typed, right as typed
                     "enter", "esc",  # on to the day's next step, and straight back out of it
                     "3", "2", "enter", "enter",  # English to Chinese, said in Chinese
                     "esc", "esc",  # left after one: what was done is shown, then back to the menu
                     "esc", "enter"], lines=["We need it today."])
        with mock.patch("pet.sessions.translate.ROUND", 3):
            self.check("translating",
                       lambda: menu.run(Sessions(records, chat_models()), ear, SayVoice(mute=True)), keys)

    def test_chat(self):
        said = iter(["I goes home.", "I have a cat.", "It was fun.", "I goes home.", "Fine."])
        ear = types.SimpleNamespace(listen=lambda: Heard(next(said), asr_ms=5, released_at=0.0))
        for mode, keys in (("end", ["enter", "r", "a", "a", "enter", "e", "q", "q", "esc", "enter", "w", "q"]),
                           ("now", ["enter", "space", "?", "tab", "esc", "enter"])):
            records, _ = self.records(f"{mode}.db")
            records.settings.save(correct=mode, chat_level="beginner")
            self.check(f"chat-{mode}",
                       lambda records=records: Chat(Sessions(records, chat_models()), ear, SayVoice(mute=True)).run(),
                       Keys(keys, lines=["I goes to school."]))

    def test_typed_only(self):
        """Linux: no voice row in the menu or settings, nothing asked about speaking, and a chat is typed."""
        records, _ = self.records()
        records.settings.save(chat_level="beginner")
        keys = Keys(["1",  # the first deck; no question about speaking
                     "6", "esc",  # settings: no voice, no speech model
                     "4", "q", "tab", "enter", "esc", "esc", "esc", "esc", "esc",  # a chat, typed with Enter
                     "1", "enter", "esc", "esc",  # a card, with nothing to hear again
                     "esc", "enter"], lines=["I goes home."])
        self.check("typed", lambda: menu.run(Sessions(records, chat_models(), hears=False), None,
                                             SayVoice(mute=True)), keys)

    def test_chat_with_target_phrases(self):
        records, _ = self.records()
        records.settings.save(chat_level="intermediate")
        records.progress.set_step("s:i agree with you.", "done")
        records.progress.set_step("s:could you say that again?", "done")
        said = iter(["Yes, I agree with you.", "I agree with you."])
        ear = types.SimpleNamespace(listen=lambda: Heard(next(said), asr_ms=5, released_at=0.0))
        self.check("chat-targets", lambda: Chat(Sessions(records, chat_models()), ear, SayVoice(mute=True)).run(),
                   Keys(["enter", "enter", "esc"]))

    def test_memory(self):
        """What the learner says about themselves: learned after a chat, a change asked about, then a mistake
        counted, shown and forgotten in settings."""
        records, _ = self.records()
        records.settings.save(deck="daily", correct="off", chat_level="beginner")
        models = chat_models()
        working = models.ask

        def fact(slot, value, quote, date=""):
            return {"slot": slot, "value": value, "status": "now", "date": date, "quote": quote}

        def ask(system, user, schema, max_tokens=200, temperature=0.0):
            if "facts" not in schema["required"]:
                return working(system, user, schema, max_tokens)
            if "nurse" not in user:
                return {"facts": [fact("job", "sales", "I work in sales"), fact("hobby", "cooking", "I like cooking")]}
            return {"facts": [fact("job", "nurse", "I am a nurse now"),
                              fact("event", "English exam", "exam is next week", "2026-12-26")]}
        models.ask = ask
        said = iter(["I work in sales.", "I like cooking.", "I am a nurse now.", "My exam is next week."])
        ear = types.SimpleNamespace(listen=lambda: Heard(next(said), asr_ms=5, released_at=0.0))
        records.turns.log_correction("I goes home.", "I go home.", "useful", "agreement")
        records.turns.log_correction("She go out.", "She goes out.", "useful", "agreement")  # twice: practised
        keys = Keys(["4", "enter", "enter", "esc", "esc",  # first chat: two facts learned
                     "4", "enter", "enter", "esc", "enter", "esc",  # second: a new job, once the learner says so
                     "6", "7", "3", "right", "enter",  # settings, memory: forget cooking
                     "esc", "esc", "esc", "enter"])
        self.check("memory", lambda: menu.run(Sessions(records, models), ear, SayVoice(mute=True)), keys)

    def test_articles(self):
        """Pasted, translated paragraph by paragraph until one fails, read in each view and page by page, picked up
        again from the list, renamed and deleted; a Chinese one reads English first."""
        def translate(messages, max_tokens=90):
            source = to_translate(messages[-1]["content"])
            if "storm" in source:
                raise ModelError("down")
            return iter(["译文：", source[:24]]) if messages[0]["content"].find("into Simplified") > 0 \
                else iter(["Translated: ", f"{len(source)} characters."])
        records, _ = self.records()
        records.settings.save(deck="daily")
        models = types.SimpleNamespace(ensure=lambda: None, chat=translate, ask=lambda *a: {"terms": []})
        english = ("Why We Sleep\n\n"
                   "Researchers have found that people who sleep less than six hours a night perform worse\n"
                   "on memory tests.\n\n"
                   "The effects build up over weeks, and people rarely notice them.\n\n"
                   "A storm of studies followed.\n\nThe last paragraph waits.")
        chinese = "如何准备雅思口语\n\n先练最常见的话题。\n每天说十分钟。\n\n录下来，再听一遍。"
        keys = Keys(["5", "enter",  # paste the English one; it is translated up to the storm
                     "a", "a", "a",  # English only, Chinese only, back to both
                     "down", "up",  # the next page and back
                     "right", "right", "right", "right", "right", "enter",  # Go on: the storm fails again
                     *["right"] * 6, "enter", "enter", "enter", "enter",  # a word added to study; one not there
                     "esc", "1", "esc",  # from the list, still partly translated; opening it carries on
                     "1", "left", "left", "enter",  # round from Next page to Rename
                     "right", "enter", "enter",  # Delete: Cancel is lit, so Enter keeps it
                     "right", "enter", "a",  # right again to Next page, pressed; a view by its key
                     "left", "enter", "right", "enter",  # Delete, then Delete in the question
                     "enter",  # nothing pasted, the Esc way
                     "enter", "esc",  # the row to paste, the only one left: the Chinese one, English first
                     "esc", "esc", "enter"],
                    lines=["a1word0", "storm", "Sleep"], texts=[english, None, chinese])
        self.check("articles", lambda: menu.run(Sessions(records, models), None, SayVoice(mute=True)), keys)

    def test_review_card(self):
        entry = {"en": "agree", "ipa": "/əˈɡriː/", "pos": ["verb"], "zh": "同意",
                 "senses": [{"pos": "v.", "zh": ["同意", "赞成"]}],
                 "sentences": [{"en": "I agree with you.", "zh": "我同意你的看法。", "gap": "agree"}],
                 "note": "agree 不加 be"}
        self.check("review", lambda: ui.draw(screens.review_card(entry, 12)), Keys([]))

    def test_model_failures(self):
        """Explanations, translations and judging fail; every screen carries on."""
        models = chat_models()
        working = models.ask

        def ask(system, user, schema, max_tokens=200, temperature=0.0):
            if {"reason_zh", "zh", "verdict"} & set(schema["required"]):
                raise ModelError("down")
            return working(system, user, schema, max_tokens)
        models.ask = ask
        said = iter(["I goes home.", "I agree you."])
        ear = types.SimpleNamespace(listen=lambda: Heard(next(said), asr_ms=5, released_at=0.0))
        records, _ = self.records()
        records.settings.save(correct="end")
        self.check("failures-chat", lambda: Chat(Sessions(records, models), ear, SayVoice(mute=True)).run(),
                   Keys(["enter", "a", "esc", "enter"]))


class TypingKeys(unittest.TestCase):
    def type_out(self, presses):
        """presses: (seconds since the question showed, key)."""
        task = Typing("abc", lambda letter, i: letter == "abc"[i])
        at, keys = [0.0], iter(presses)

        def key(*_args, **_kwargs):
            at[0], k = next(keys)
            return k
        p = types.SimpleNamespace(title="", progress=(0, 1), key=key, play=lambda *a, **k: None,
                                  rest=lambda seconds: None, round=types.SimpleNamespace(
                                      grade=lambda item, r: r, kept=lambda *_: contextlib.nullcontext()))
        with mock.patch.object(ui, "draw"), mock.patch.object(exercises.screens, "typed_result"), \
                mock.patch.object(exercises.time, "monotonic", lambda: at[0]):
            return exercises.type_out(p, None, task, "", "", lambda done, missed: "", {})

    def test_enter_right_after_the_question_shows_is_not_a_hint(self):
        self.assertEqual(self.type_out([(0.3, "enter"), (1.5, "a"), (1.6, "b"), (1.7, "c")]).hints, 0)

    def test_enter_after_a_moment_is_a_hint(self):
        self.assertEqual(self.type_out([(0.3, "a"), (1.5, "enter"), (1.6, "c")]).hints, 1)


if __name__ == "__main__":
    unittest.main()

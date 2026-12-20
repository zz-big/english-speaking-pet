"""Logic that needs no model or microphone. Run: uv run python -m unittest discover tests"""
import functools
import contextlib
import re
import datetime as dt
import io
import json
import os
import sqlite3
import tempfile
import threading
import time
import shutil
import socket
import types
import unittest
from zoneinfo import ZoneInfo
from pathlib import Path
from unittest import mock

import numpy as np
from fsrs import Card

from pet.cli import drill, menu, ui, view
from pet.sessions import factory
from pet.sessions.background import Inline
from pet.sessions.conversation import Conversation
from pet.sessions.stats import Stats
from pet.sessions.views import Ahead
from pet.agent import judge as agent_judge
from pet.agent import memory as agent_memory
from pet.agent.runtime import Runner
from pet.cli import exercises
from pet.sessions.exercises import EXERCISES, base, choose, say
from pet.sessions.desk import Desk
from pet.sessions.rounds import Round
from pet.voice import ear as voice_ear
from pet.voice.audio import FfmpegMicrophone, SapiVoice, SayVoice, dshow_microphones, quality, sapi_rate
from pet.cli import console
from pet.llm.llama import LlamaServer, form, pieces_of, post, stream
from pet.llm.models import Endpoint, ServerModels, cleaned, unlike
from pet.config import Config, ConfigError, Model
from pet.storage.store import Database, NewerDatabase, migrate, stamp
from pet.cli.chat import Chat
from pet.agent.chat import sentences
from pet.sessions.checking import Checker, LearnerLine, changed
from pet.sessions.last_line import LastLine
from pet.storage import sql
from pet.storage.sql import CONTENT_SCHEMA
from pet.core.ports import Heard, MicrophoneError, ModelError, Problem, Truncated
from pet.core import rules
from pet.core.agenda import Agenda
from pet.core import memory as core_memory
from pet.core.model import Item, Memory, OwnEntry, Settings
from pet.core.clock import FixedClock
from pet.core.rules import DONE, Language, Objection, Speed, Timing
from pet.core.text import contains, printable, same
from pet.texts import Done, Exercises

Sessions = functools.partial(factory.Sessions, background=Inline)  # model work in the background runs at once


class Text(unittest.TestCase):
    def test_same(self):
        self.assertTrue(same("I can't find a quiet café.", "i cannot find a quiet cafe"))
        self.assertTrue(same("It's 3 o'clock", "it is three o'clock"))
        self.assertFalse(same("I agree with you", "I am agree with you"))

    def test_outside_text_cannot_drive_the_terminal(self):
        self.assertEqual(printable("Hi\x1b]0;owned\x07 \x9b2J\rthere\n你好\t!"), "Hi]0;owned 2Jthere\n你好\t!")

    def test_contains_a_phrase(self):
        self.assertTrue(contains("Yes, I agree with you on that.", "I agree with you."))
        self.assertTrue(contains("It's fine", "it is"))
        self.assertFalse(contains("I agree you", "I agree with you"))
        self.assertFalse(contains("anything", ""))

    def test_sentences_split_while_streaming(self):
        self.assertEqual(list(sentences(["Hi the", "re! How are", " you? I", "'m fine"])),
                         ["Hi there!", "How are you?", "I'm fine"])
        table = [  # a reply: the sentences it is said as
            ("Did Mr. Smith call? Yes.", ["Did Mr. Smith call?", "Yes."]),
            ("Meet at 9 a.m. tomorrow. OK?", ["Meet at 9 a.m. tomorrow.", "OK?"]),
            ("Fruit, e.g. apples, is good. Right!", ["Fruit, e.g. apples, is good.", "Right!"]),
            ("It costs 3.5 dollars. Cheap.", ["It costs 3.5 dollars.", "Cheap."]),
            ("I met the doctor. Dr. Lee was kind.", ["I met the doctor.", "Dr. Lee was kind."]),
        ]
        for reply, said in table:
            self.assertEqual(list(sentences(reply)), said, reply)


class Quality(unittest.TestCase):
    def test_silence_and_speech(self):
        rng = np.random.default_rng(0)
        quiet = rng.normal(0, 30, 32000)
        self.assertEqual(quality(quiet.astype(np.int16))[0], 0)
        loud = quiet.copy()
        loud[10000:26000] += 5000 * np.sin(np.arange(16000) / 5)
        seconds, snr = quality(loud.astype(np.int16))
        self.assertAlmostEqual(seconds, 1.0, delta=0.1)
        self.assertGreater(snr, 30)


class Extracting(unittest.TestCase):
    def test_a_fact_stands_only_on_whole_words_the_learner_said(self):
        def found(quote):
            fact = {"slot": "hobby", "value": "cooking", "status": "now", "date": "", "quote": quote}
            run = Runner(types.SimpleNamespace(ask=lambda *a: {"facts": [fact]}))
            return [f[1] for f in agent_memory.extract(run, "2026-12-19", [], ["I love cooking with my mum."])]
        table = {"I love cooking": ["cooking"], "love cooking with": ["cooking"], "I LOVE cooking!": ["cooking"],
                 "cook": [], "I love cook": [], "I love baking": []}
        for quote, expected in table.items():
            self.assertEqual(found(quote), expected, quote)


class Reading(unittest.TestCase):
    def test_esc_stops_a_paragraph_half_translated(self):
        from pet.cli import articles as cli_articles
        from pet.core.model import Article, Paragraph
        from pet.sessions.articles import Rendered, RenderKind
        closed, pieces = [], iter(["Hal", "f of it", " and the rest"])

        def rendered():
            try:
                for piece in pieces:
                    yield Rendered(RenderKind.PIECE, 0, piece)
                yield Rendered(RenderKind.DONE, 0, "never got to")
            finally:
                closed.append(True)
        page = cli_articles.Page.__new__(cli_articles.Page)
        page.reading, page.speaker = None, SayVoice(mute=True)
        page.article = Article(1, "Title", "en", dt.datetime(2026, 12, 19, tzinfo=dt.timezone.utc))
        page.paragraphs = [Paragraph(0, "A long paragraph.")]
        page.at, page.lit, page.order, page.failed, page.translating = 0, "down", [], set(), False
        keys = iter([None, "esc"])
        with mock.patch.object(ui, "key", lambda *a, **k: next(keys)), mock.patch.object(page, "draw"):
            self.assertFalse(page.translate(rendered()))
        self.assertEqual((closed, next(pieces)), ([True], " and the rest"))  # stopped after the second piece
        self.assertFalse(page.translating)


def spoken(text):
    return Heard(text, asr_ms=1, released_at=0.0)


class Speech(unittest.TestCase):
    """The microphone, the recogniser and the voice each may fail; a failure costs one answer or one line, no more."""

    def ear(self, seconds=1.0, snr=40.0, heard="I agree.", ensure=None, start=None):
        asked = []

        def transcribe(samples, language=Language.ENGLISH):
            asked.append(language)
            if isinstance(heard, Exception):
                raise heard
            return heard

        def fail(error):
            def raising():
                raise error
            return raising
        models = types.SimpleNamespace(ensure=fail(ensure) if ensure else lambda: None, transcribe=transcribe)
        recording = types.SimpleNamespace(stop=lambda: np.zeros(16000, np.int16), cancel=lambda: None)
        mic = types.SimpleNamespace(start=fail(start) if start else lambda: recording,
                                    quality=lambda samples: (seconds, snr))
        return voice_ear.Ear(models, mic), asked

    def test_what_comes_of_a_recording(self):
        table = [  # how it went: (text, problem, detail, noisy, languages asked)
            ({}, ("I agree.", None, "", False, [Language.ENGLISH])),
            ({"seconds": 0.2}, (None, Problem.NOT_HEARD, "", False, [])),  # too short to send
            ({"heard": ""}, (None, Problem.NOT_HEARD, "", False, [Language.ENGLISH])),
            ({"heard": ModelError("down")}, (None, Problem.NO_MODEL, "", False, [Language.ENGLISH])),
            ({"snr": 10}, ("I agree.", None, "", True, [Language.ENGLISH])),
            ({"ensure": ModelError("down")}, (None, Problem.NO_MODEL, "", False, [])),
            ({"start": MicrophoneError("not allowed")}, (None, Problem.NO_MICROPHONE, "not allowed", False, [])),
        ]
        for how, expected in table:
            ear, asked = self.ear(**how)
            heard = ear.listen(lambda: None)
            self.assertEqual((heard.text, heard.problem, heard.detail, heard.noisy, asked), expected, how)

    def test_noise_is_told_once_and_chinese_is_asked_for(self):
        ear, asked = self.ear(snr=10)
        heard = [ear.listen(lambda: None, chinese=True) for _ in range(2)]
        self.assertEqual([h.noisy for h in heard], [True, False])
        self.assertEqual(asked, [Language.CHINESE, Language.CHINESE])
        self.assertIsInstance(heard[0].asr_ms, int)
        self.assertIsInstance(heard[0].released_at, float)

    def test_a_recording_given_up_is_dropped(self):
        ear, asked = self.ear()
        cancelled = []
        ear.mic.start = lambda: types.SimpleNamespace(cancel=lambda: cancelled.append(True))

        def interrupted():
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            ear.listen(interrupted)
        self.assertEqual((cancelled, asked), ([True], []))

    def speaker(self, fail_first=False):
        spoken, started = [], threading.Semaphore(0)

        class Say:
            def __init__(self, args, **kw):
                if fail_first and not spoken:
                    spoken.append(None)
                    raise OSError("say: resource temporarily unavailable")
                self.text, self.done = args[-1], threading.Event()
                spoken.append(self.text)
                started.release()

            def wait(self):
                self.done.wait(5)

            def poll(self):
                return 0 if self.done.is_set() else None

            def kill(self):
                self.done.set()
        patch = mock.patch("pet.voice.audio.subprocess.Popen", Say)
        patch.start()
        self.addCleanup(patch.stop)
        voice = SayVoice()
        self.addCleanup(voice.stop)
        return voice, spoken, started

    def test_a_line_that_cannot_be_said_leaves_the_next_to_be_said(self):
        voice, spoken, started = self.speaker(fail_first=True)
        voice.say("lost")
        voice.say("Hello there.")
        self.assertTrue(started.acquire(timeout=5))
        self.assertEqual(spoken, [None, "Hello there."])

    def test_stop_cuts_the_line_and_drops_the_ones_waiting(self):
        voice, spoken, started = self.speaker()
        voice.say("One.")
        voice.say("Two.")
        self.assertTrue(started.acquire(timeout=5))
        voice.stop()
        voice.say("Three.")
        self.assertTrue(started.acquire(timeout=5))
        self.assertEqual(spoken, ["One.", "Three."])

    def test_speaking_until_the_line_is_said_or_cut(self):
        voice, spoken, started = self.speaker()
        self.assertFalse(voice.speaking())
        voice.say("One.")
        self.assertTrue(voice.speaking())
        self.assertTrue(started.acquire(timeout=5))
        voice.stop()
        for _ in range(100):
            if not voice.speaking():
                break
            time.sleep(0.01)
        self.assertFalse(voice.speaking())

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is installed by ./setup")
    def test_a_recording_is_read_from_ffmpeg_into_memory(self):
        recording = FfmpegMicrophone("-re -f lavfi -i sine=frequency=440:sample_rate=16000").start()
        time.sleep(0.3)
        samples = recording.stop()
        self.assertEqual(samples.dtype, np.int16)
        self.assertGreater(len(samples), 16000 * 0.2)
        self.assertGreater(int(np.abs(samples).max()), 1000)
        with self.assertRaisesRegex(MicrophoneError, "nosuchsource"):
            FfmpegMicrophone("-f lavfi -i nosuchsource").start()


class Windows(unittest.TestCase):
    """What runs only on Windows, tested here on its parts that do not need it."""

    def test_the_microphones_ffmpeg_lists(self):
        now = """[in#0 @ 000001] "Integrated Webcam" (video)
[in#0 @ 000001]   Alternative name "@device_pnp_\\?\\usb#vid"
[in#0 @ 000001] "Microphone Array (Realtek(R) Audio)" (audio)
[in#0 @ 000001]   Alternative name "@device_cm_{33D9A762}\\wave_{6B2A}"
[in#0 @ 000001] "Headset (Jabra)" (audio)"""
        self.assertEqual(dshow_microphones(now), ["Microphone Array (Realtek(R) Audio)", "Headset (Jabra)"])
        before_5 = """[dshow @ 0000] DirectShow video devices (some may be both video and audio devices)
[dshow @ 0000]  "Integrated Webcam"
[dshow @ 0000]     Alternative name "@device_pnp_x"
[dshow @ 0000] DirectShow audio devices
[dshow @ 0000]  "Microphone (USB Audio)"
[dshow @ 0000]     Alternative name "@device_cm_y"
"""
        self.assertEqual(dshow_microphones(before_5), ["Microphone (USB Audio)"])
        self.assertEqual(dshow_microphones("dummy: Immediate exit requested"), [])

    def test_speech_rates_in_sapi_steps(self):
        self.assertEqual([sapi_rate(w) for w in (130, 165, 195, 20, 2000)], [-2, 0, 2, -10, 10])

    def test_console_text_joins_surrogate_pairs(self):
        self.assertEqual(console.utf8("a\ud83d\ude00你"), "a😀你".encode())
        self.assertEqual(console.utf8("\ud83d"), "\ufffd".encode())

    def test_each_line_goes_to_a_powershell_already_started(self):
        started, written = [], []

        class Shell:
            def __init__(self, args, **kw):
                started.append(args[0])
                self.stdin = types.SimpleNamespace(write=written.append, close=lambda: None)

            def wait(self):
                pass

            def poll(self):
                return 0
        patch = mock.patch("pet.voice.audio.subprocess.Popen", Shell)
        patch.start()
        self.addCleanup(patch.stop)
        voice = SapiVoice(rate=195)
        voice.say("Hello\tthere,\n friend.")
        voice._queue.join()
        self.assertEqual(written, ["2\tHello there, friend.\n".encode()])
        self.assertEqual(started, ["powershell", "powershell"])  # the line's, and the next one waiting


class FillIn(unittest.TestCase):
    """A line left empty under the friend's words is filled in later, however much was written since."""

    def run_in_terminal(self, columns, steps):
        out = io.StringIO()
        size = os.terminal_size((columns, 24))
        with mock.patch.object(ui, "TTY", True), mock.patch("shutil.get_terminal_size", lambda: size), \
                contextlib.redirect_stdout(out):
            steps()
        return out.getvalue()

    def test_filled_in_above_what_followed(self):
        def steps():
            ui.transcript("Taotao：How was your weekend?")
            spot = ui.reserve()
            ui._out("[回车说话] ", end="")  # the chat prompt
            ui._out()  # the key's echo
            ui.transcript("你：    I went hiking with my friends in the hills.")  # 48 columns: wraps once at 40
            ui.fill(spot, "        你周末过得怎么样？")
        self.assertTrue(self.run_in_terminal(40, steps).endswith("\0337\033[4A\r        你周末过得怎么样？\0338"))

    def test_written_here_after_a_new_screen(self):
        def steps():
            spot = ui.reserve()
            ui.frame("new screen")
            ui.fill(spot, "你好")
        self.assertTrue(self.run_in_terminal(80, steps).endswith("你好\n"))


class Translating(unittest.TestCase):
    def models(self, verdict, better=""):
        return Runner(types.SimpleNamespace(ask=lambda *a: {"problem_zh": "x", "verdict": verdict, "better": better}))

    def test_two_grades_and_a_better_wording_only_when_it_differs(self):
        judge = agent_judge.judge
        self.assertEqual(judge(None, True, "我同意。", "I agree.", "i agree"), ("right", None))  # no model needed
        self.assertEqual(judge(self.models("minor", "I agree with you."), True, "", "", "I agree you."),
                         ("right", "I agree with you."))
        self.assertEqual(judge(self.models("right", "I agree!"), True, "", "", "I agree"), ("right", None))
        self.assertEqual(judge(self.models("wrong", "x"), True, "", "", "I disagree."), ("wrong", None))
        self.assertEqual(judge(None, False, "I agree.", "我同意。", "我同意"), ("right", None))

    def test_changed_words_are_marked(self):
        self.assertEqual(agent_judge.changed_words("I goes home.", "I go home."), {1})
        self.assertEqual(agent_judge.changed_words("I agree you", "I agree with you."), {2})


class Pieces(unittest.TestCase):
    def test_unheard_words(self):
        self.assertEqual(say.unheard("I tend to feel sleepy.", "I tend to fill sleepy"), ["feel"])
        self.assertEqual(say.unheard("I can't go.", "i cannot go"), [])

    def test_learning_days(self):
        table = {  # (zone, local time): learning day, the local times it runs from and to
            ("Asia/Shanghai", "2026-12-20 10:00"): ("2026-12-20", "2026-12-20 04:00", "2026-12-21 04:00"),
            ("Asia/Shanghai", "2026-12-20 03:59"): ("2026-12-19", "2026-12-19 04:00", "2026-12-20 04:00"),
            ("Asia/Shanghai", "2026-12-20 04:00"): ("2026-12-20", "2026-12-20 04:00", "2026-12-21 04:00"),
            ("Asia/Shanghai", "2026-12-19 23:30"): ("2026-12-19", "2026-12-19 04:00", "2026-12-20 04:00"),
            ("America/New_York", "2026-03-08 12:00"): ("2026-03-08", "2026-03-08 04:00", "2026-03-09 04:00"),  # DST
            ("UTC", "2026-12-20 02:00"): ("2026-12-19", "2026-12-19 04:00", "2026-12-20 04:00"),
        }
        for (name, local), (day, start, end) in table.items():
            zone = ZoneInfo(name)
            at = dt.datetime.fromisoformat(local).replace(tzinfo=zone)
            clock = FixedClock(at, zone)
            self.assertEqual(clock.day().isoformat(), day, (name, local))
            local_bounds = [f"{t.astimezone(zone):%Y-%m-%d %H:%M}" for t in clock.bounds()]
            self.assertEqual(local_bounds, [start, end], (name, local))
            stored = dt.datetime.fromisoformat(stamp(at))  # UTC text in user.db
            self.assertEqual(clock.day(stored).isoformat(), day, (name, local))

    def test_the_last_line_in_chinese_is_shown_once(self):
        asked = []

        def ask(system, text, schema, max_tokens=200, temperature=0.0):
            asked.append(text)
            return {"zh": f"<{text}>"}
        line = LastLine(Runner(types.SimpleNamespace(ask=ask)), Inline())
        line.replied("Hi!", at_once=False)  # made while the learner thinks
        self.assertEqual((line.answered(), line.now("Hi!")), ("<Hi!>", None))
        line.replied("How?", at_once=True)
        self.assertIsNone(line.answered())  # shown with the line itself, when asked for
        self.assertEqual((line.now("How?"), line.now("How?")), ("<How?>", None))
        line.replied("Why?", at_once=False)
        line.taken_back()
        self.assertEqual((line.answered(), asked), (None, ["Hi!", "How?", "Why?"]))

    def test_checks_by_setting(self):
        def ask(system, text, schema, max_tokens=200, temperature=0.0):
            if "has_error" in schema["required"]:
                return {"has_error": True, "corrected": "I go home."}
            return {"reason_zh": "", "translation_zh": "", "kind": ""}
        lines = [LearnerLine(1, "I goes home."), LearnerLine(2, "I goes home.")]
        for timing, now, found in (("now", "I go home.", 2), ("end", None, 2), ("off", None, None)):
            checker = Checker(Runner(types.SimpleNamespace(ask=ask)), None, Inline(), timing)
            fresh = [LearnerLine(t.turn_id, t.text) for t in lines]
            self.assertEqual(checker.now(fresh[0]), now, timing)
            for t in fresh:
                checker.start(t)
            review = checker.review(fresh)
            self.assertEqual(review and review.found, found, timing)

    def test_inline_background_keeps_a_failure_for_its_result(self):
        job = Inline().submit(lambda: (_ for _ in ()).throw(ModelError("busy")))
        self.assertTrue(job.done())
        with self.assertRaises(ModelError):
            job.result()
        self.assertEqual(Inline().submit(lambda a, b: a + b, 1, 2).result(), 3)

    def test_changed_part_becomes_the_gap(self):
        self.assertEqual(changed("Yesterday I go to the park.", "Yesterday I went to the park."), "went to")
        self.assertEqual(changed("I have two brother.", "I have two brothers."), "brothers")


class MemoryRules(unittest.TestCase):
    """The rules of memory need no storage: a scheduler that only counts reviews stands in for FSRS."""

    class Counting:
        def review(self, card, grade, at):
            return f"{int(card or 0) + 1}", at + dt.timedelta(days=1)

        def last_review(self, card):
            return self.at if card else None

        def recall(self, card, at):
            return 1 / int(card)

    def test_one_grade_per_skill_per_learning_day(self):
        s, at = self.Counting(), dt.datetime(2026, 12, 18, 12, tzinfo=dt.timezone.utc)
        clock = FixedClock(at)
        first = core_memory.review(s, None, "again", clock)
        self.assertEqual((first.card, first.lapses, first.elapsed), ("1", 0, None))  # a first miss is no lapse
        s.at = at
        memory = Memory("say", "1", at, 0)
        clock.advance(hours=1)
        self.assertIsNone(core_memory.review(s, memory, "good", clock))
        clock.advance(days=2, hours=-1)
        later = core_memory.review(s, memory, "again", clock)
        self.assertEqual((later.card, later.lapses, later.elapsed), ("2", 1, 2.0))

    def test_weak_spots_then_the_least_remembered_first(self):
        def item(id, card, lapses):
            return Item(id, "word", id, "", id, "", id, memory=Memory("recall_en", card, None, lapses))
        order = core_memory.at_risk_first(self.Counting(), [item("a", "1", 0), item("b", "4", 0), item("c", "9", 3)],
                                          dt.datetime.now(dt.timezone.utc))
        self.assertEqual([i.id for i in order], ["c", "b", "a"])

    def test_settings_have_defaults(self):
        self.assertEqual((Settings().deck, Settings().chat_level), ("", "intermediate"))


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


ui.TTY = False  # the tests read plain text, also when run from a terminal; a test that needs one patches it


def closed_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{s.getsockname()[1]}"


class ModelFailures(unittest.TestCase):
    def test_dead_server_is_a_model_error(self):
        url = closed_port()
        with self.assertRaises(ModelError):
            post(url, {}, timeout=2)
        with self.assertRaises(ModelError):
            list(stream(url, {}, timeout=2))

    def test_an_answer_cut_at_its_token_limit_is_truncated(self):
        def sse(content, finish=None):
            event = {"choices": [{"delta": {"content": content}, "finish_reason": finish}]}
            return f"data: {json.dumps(event)}\n".encode()
        whole = [sse("Hello "), sse("there.", "stop"), b"data: [DONE]\n"]
        self.assertEqual(list(pieces_of(whole)), ["Hello ", "there."])
        got = []
        with self.assertRaises(Truncated):
            for piece in pieces_of([sse("Hello "), sse("the", "length"), b"data: [DONE]\n"]):
                got.append(piece)
        self.assertEqual(got, ["Hello ", "the"])  # the pieces come first, the cut at the end

    def fake_servers(self):
        """A stand-in for LlamaServer that records what started and what stopped."""
        events = []

        class Fake:
            def __init__(self, *args, log_path, **server):
                self.name = log_path.stem
                events.append(("start", self.name))

            def ready(self):
                return "http://127.0.0.1:1"

            def stop(self):
                events.append(("stop", self.name))
        return events, mock.patch("pet.llm.models.LlamaServer", Fake)

    def wait_for(self, events, n):
        deadline = time.time() + 5
        while len(events) < n and time.time() < deadline:
            time.sleep(0.01)

    def test_models_start_with_the_app_and_stop_with_it(self):
        events, fake = self.fake_servers()
        with fake:
            with ServerModels(Model(file=Path("a")), Model(file=Path("l")), Path("logs")) as models:
                models.start()
                self.wait_for(events, 2)
                self.assertEqual(sorted(events), [("start", "asr"), ("start", "llm")])
                models.ensure()  # already running: nothing more starts
                self.assertEqual(len(events), 2)
            self.assertEqual(sorted(events[2:]), [("stop", "asr"), ("stop", "llm")])

    def test_a_model_at_a_url_starts_no_server(self):
        events, fake = self.fake_servers()
        with fake, ServerModels(Model(url="http://x/v1"), Model(file=Path("l")), Path("logs")) as models:
            models.start()
            self.wait_for(events, 1)
            models.ensure()
        self.assertEqual(events, [("start", "llm"), ("stop", "llm")])

    def test_switching_a_model_stops_the_old_server_and_starts_the_new(self):
        events, fake = self.fake_servers()
        with fake, ServerModels(Model(file=Path("a")), Model(file=Path("l")), Path("logs")) as models:
            models.ensure()  # before start: started on first use
            self.assertEqual(events, [("start", "asr"), ("start", "llm")])
            models.use(asr=Model(file=Path("b")))
            self.assertEqual(events[2], ("stop", "asr"))
            self.assertIsNotNone(models._endpoints["llm"])  # switching speech leaves the conversation model running
            self.assertIsNone(models._endpoints["asr"])

    def test_a_model_still_loading_tells_the_learner_once(self):
        told, release = [], threading.Event()

        class Slow:
            def __init__(self, *args, **server):
                pass

            def ready(self):
                release.wait(5)
                return "http://127.0.0.1:1"

            def stop(self):
                release.set()
        with mock.patch("pet.llm.models.LlamaServer", Slow), \
             ServerModels(Model(), Model(file=Path("l")), Path("logs"), on_load=lambda: told.append(1)) as models:
            models.start()
            time.sleep(0.05)
            threading.Timer(0.05, release.set).start()
            models._endpoint("llm")
        self.assertEqual(told, [1])

    def test_server_that_does_not_start_is_a_model_error(self):
        with mock.patch("pet.llm.llama.subprocess.Popen") as popen, self.assertRaises(ModelError):
            popen.return_value.poll.return_value = 1
            LlamaServer(log_path=Path(tempfile.mkdtemp()) / "x.log").ready()

    def test_a_program_not_installed_is_a_model_or_microphone_problem(self):
        with mock.patch.dict(os.environ, {"PATH": tempfile.mkdtemp()}):
            with self.assertRaises(ModelError):
                LlamaServer(log_path=Path(tempfile.mkdtemp()) / "x.log")
            for given in ("-f avfoundation -i :default", ""):  # "": looked up first, on Windows
                with self.assertRaises(MicrophoneError):
                    FfmpegMicrophone(given).start()

    def test_a_structured_answer_cut_at_its_limit_is_truncated(self):
        models = ServerModels(Model(), Model(), Path("logs"))
        models._endpoints["llm"] = Endpoint("http://unused", Model(), started=False)
        reply = {"choices": [{"message": {"content": '{"zh": "好'}, "finish_reason": "length"}]}
        with mock.patch("pet.llm.models.post", return_value=reply), self.assertRaises(Truncated):
            models.ask("", "", {"required": ["zh"]})

    def test_what_a_model_says_is_printable(self):
        models = ServerModels(Model(), Model(), Path("logs"))
        models._endpoints["llm"] = Endpoint("http://unused", Model(), started=False)
        reply = {"choices": [{"message": {"content": '{"zh": "\\u001b[2J好"}'}}]}
        with mock.patch("pet.llm.models.post", return_value=reply):
            self.assertEqual(models.ask("", "", {"required": ["zh"]}), {"zh": "[2J好"})
        with mock.patch("pet.llm.models.stream", return_value=iter(["Hi\x1b[1A", "!"])):
            self.assertEqual(list(models.chat([])), ["Hi[1A", "!"])

    def test_a_reply_of_another_shape_is_a_model_error_but_a_bug_is_not(self):
        models = ServerModels(Model(), Model(), Path("logs"))
        models._endpoints["llm"] = Endpoint("http://unused", Model(), started=False)
        for content in ('["a list"]', '"text"', "not json"):
            reply = {"choices": [{"message": {"content": content}}]}
            with self.subTest(content), mock.patch("pet.llm.models.post", return_value=reply), \
                    self.assertRaises(ModelError):
                models.ask("", "", {})
        with mock.patch("pet.llm.models.post", side_effect=NameError("a bug")), self.assertRaises(NameError):
            models.ask("", "", {})

    def test_answer_missing_a_field_is_a_model_error(self):
        models = ServerModels(Model(), Model(), Path("logs"))
        models._endpoints["llm"] = Endpoint("http://unused", Model(), started=True)
        reply = {"choices": [{"message": {"content": '{"has_error": true}'}}]}
        with mock.patch("pet.llm.models.post", return_value=reply), self.assertRaises(ModelError):
            models.ask("", "", {"required": ["has_error", "corrected"]})
        with mock.patch("pet.llm.models.post", return_value={"error": "busy"}), self.assertRaises(ModelError):
            models.ask("", "", {})


class Pasting(unittest.TestCase):
    def test_the_text_in_what_the_terminal_sent(self):
        table = {  # what the terminal sent: the text
            "\x1b[200~Title\r\rFirst line\rsecond line\x1b[201~": "Title\n\nFirst line\nsecond line",
            "\x1b[200~One\r\nTwo\x1b[201~": "One\nTwo",  # Windows line ends
            "\x1b[200~Pasted\x1b[201~ and typed": "Pasted and typed",
            "typo\x7f\x7fpe": "type",
            "\x1b[Aup\x1b[Bdown": "updown",  # arrow keys are not text
            "\x1b[200~日常对话\x1b[201~": "日常对话",
            "": "",
        }
        for raw, text in table.items():
            self.assertEqual(ui.pasted(raw), text, raw)
        whole = "\x1b[200~Split mark\x1b[201~"
        self.assertEqual(ui.pasted(whole[:3]), "")  # a mark cut between two reads shows nothing yet
        self.assertEqual(ui.pasted(whole), "Split mark")  # and is whole once read again


class KeyRow(unittest.TestCase):
    def test_a_row_narrows_to_fit_on_one_line(self):
        labels = {"enter": "说话", "t": "看中文", "esc": "结束"}
        table = {  # room: the row
            80: "[回车] 说话  [t] 看中文  [Esc] 结束",
            30: "说话  看中文  结束",
            12: "‹ 说话 ›",
        }
        for room, row in table.items():
            self.assertEqual(ui.fitted(labels, "enter", "", room), row, room)
        self.assertEqual(ui.fitted(labels, "t", "", 12), "‹ 看中文 ›")
        asked = ui.fitted({"esc": "取消", "y": "删除"}, "esc", "删除《Why We Sleep》？  ", 20)
        self.assertTrue(asked.startswith("删除《") and asked.endswith("…‹ 取消 ›"), asked)
        self.assertLess(view.width(asked), 20)


class AnswerShape(unittest.TestCase):
    def test_answers_that_break_the_schema(self):
        from pet.agent.memory import EXTRACT_SCHEMA as SCHEMA
        fact = {"slot": "job", "value": "nurse", "status": "now", "date": "", "quote": "I am a nurse"}
        table = [  # answer: what breaks the schema
            ({"facts": [fact]}, None),
            ({"facts": []}, None),
            ({"facts": [{**fact, "slot": "salary"}]}, "answer.facts[0].slot is not one of"),
            ({"facts": [{**fact, "status": "maybe"}]}, "answer.facts[0].status is not one of"),
            ({"facts": [{**fact, "value": None}]}, "answer.facts[0].value is not string"),
            ({"facts": [{k: v for k, v in fact.items() if k != "quote"}]}, "answer.facts[0] lacks ['quote']"),
            ({"facts": "none"}, "answer.facts is not array"),
            ({"facts": [fact] * 9}, "answer.facts has more than 8 items"),
            ({"facts": [{**fact, "why": "said so"}], "note": "x"}, None),  # dropped, see below
            ({}, "answer lacks ['facts']"),
            ([], "answer is not object"),
        ]
        for answer, problem in table:
            found = unlike(answer, SCHEMA)
            self.assertEqual(found and found[:len(problem)], problem, answer)
        self.assertIsNone(unlike({"has_error": True, "corrected": "x"}, {
            "type": "object", "required": ["has_error"], "properties": {"has_error": {"type": "boolean"}}}))
        self.assertEqual(unlike({"has_error": 1}, {"type": "object", "properties": {"has_error": {"type": "boolean"}}}),
                         "answer.has_error is not boolean")

    def test_fields_a_strict_schema_leaves_out_are_dropped(self):
        from pet.agent.judge import JUDGE_SCHEMA  # not strict
        from pet.agent.memory import EXTRACT_SCHEMA
        fact = {"slot": "job", "value": "nurse\x1b[2J", "status": "now", "date": "", "quote": "I am a nurse"}
        self.assertEqual(cleaned({"facts": [{**fact, "why": "said so"}], "note": "x"}, EXTRACT_SCHEMA),
                         {"facts": [{**fact, "value": "nurse[2J"}]})
        judged = {"problem_zh": "", "verdict": "right", "better": "Hi.", "note": "x"}
        self.assertEqual(cleaned(judged, JUDGE_SCHEMA), judged)


class ModelConfig(unittest.TestCase):
    """config.toml chooses the models; without it the built-in files are used."""

    def config(self, text, env=None):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "config.toml"
            path.write_text(text)
            with mock.patch.dict(os.environ, {"PET_CONFIG": str(path), **(env or {})}):
                return Config.from_env(Path("/app"))

    def test_built_in_models_without_a_config(self):
        c = self.config("")
        self.assertEqual(c.llm.file, Path("/app/models/qwen3.5-4b/Qwen3.5-4B-Q4_K_M.gguf"))
        self.assertTrue(c.asr.projector and not c.asr.remote and not c.llm.remote)

    def test_a_file_a_local_server_or_a_cloud_service(self):
        c = self.config('[llm]\nfile = "models/x.gguf"\n'
                        '[asr]\nurl = "http://localhost:8080/v1/"\napi = "transcriptions"')
        self.assertEqual(c.llm.file, Path("/app/models/x.gguf"))
        self.assertEqual((c.asr.url, c.asr.api, c.asr.remote), ("http://localhost:8080/v1", "transcriptions", False))
        c = self.config('[llm]\nurl = "https://api.example.com/v1"\nmodel = "m"\napi_key_env = "K"', {"K": "secret"})
        self.assertEqual((c.llm.name, c.llm.key, c.llm.remote, c.llm.host), ("m", "secret", True, "api.example.com"))

    def test_what_cannot_work_is_refused(self):
        for text, env in (('[llm]\nfile = "a"\nurl = "http://b"', {}), ("[llm]\nmodel = 'm'", {}),
                          ('[asr]\nfile = "a.gguf"', {}), ('[llm]\nurl = "http://b"\napi_key_env = "NOPE"', {}),
                          ('[llm]\nurl = "http://b"\nkey = "x"', {}), ('[asr]\nurl = "http://b"\napi = "x"', {}),
                          ('[llm]\nurl = "http://api.example.com/v1"', {}),  # off this computer: https only
                          ('[llm]\nurl = "file:///etc/passwd"', {}), ('[llm]\nurl = "localhost:8080"', {}),
                          ('[llm]\nurl = "https://h.example.com/v1?key=1"', {}),
                          ("[voice]\n", {}), ("not toml", {})):
            with self.subTest(text), self.assertRaises(ConfigError):
                self.config(text, env)


class ModelRequests(unittest.TestCase):
    def test_a_server_of_our_own_gets_cache_slots_another_gets_its_model_name_and_key(self):
        ours = Endpoint("http://127.0.0.1:1/v1", Model(file=Path("x")), started=True)
        theirs = Endpoint("https://api.example.com/v1", Model(url="https://api.example.com/v1", name="m", key="k"),
                          started=False)
        self.assertEqual(ours.body(0, temperature=0), {"temperature": 0, "id_slot": 0})
        self.assertEqual(ours.headers, {})
        self.assertEqual(theirs.body(0, temperature=0), {"temperature": 0, "model": "m"})
        self.assertEqual(theirs.headers, {"Authorization": "Bearer k"})

    def test_transcriptions_send_a_wav_file_and_the_language(self):
        models = ServerModels(Model(), Model(), Path("logs"))
        whisper = Model(url="http://h/v1", name="whisper-1", api="transcriptions")
        models._endpoints["asr"] = Endpoint("http://h/v1", whisper, False)
        models._endpoints["llm"] = Endpoint("http://h/v1", Model(url="http://h/v1"), False)
        with mock.patch("pet.llm.models.post_form", return_value={"text": " 我同意。 "}) as sent:
            self.assertEqual(models.transcribe(np.zeros(1600, dtype=np.int16), Language.CHINESE), "我同意。")
        url, fields, files = sent.call_args.args
        self.assertEqual((url, fields["language"], fields["model"], files["file"][0]),
                         ("http://h/v1/audio/transcriptions", "zh", "whisper-1", "speech.wav"))
        body, content_type = form({"language": "en"}, {"file": ("a.wav", b"RIFF")})
        boundary = content_type.split("boundary=")[1]
        self.assertIn(b'name="file"; filename="a.wav"', body)
        self.assertTrue(body.endswith(f"--{boundary}--\r\n".encode()))


class Migrations(unittest.TestCase):
    """user.db keeps the learner's records: an older one is moved on step by step, never rebuilt."""
    SCHEMA = "CREATE TABLE IF NOT EXISTS t (a TEXT, b TEXT); CREATE TABLE IF NOT EXISTS u (c TEXT);"
    STEPS = ("ALTER TABLE t ADD COLUMN b TEXT", "UPDATE t SET b = a || '!'")

    def db(self, version, steps_done):
        conn = sqlite3.connect(":memory:", isolation_level=None)
        if version is not None:
            conn.execute("CREATE TABLE t (a TEXT)")
            conn.execute("INSERT INTO t (a) VALUES ('kept')")
            for step in self.STEPS[:steps_done]:
                conn.execute(step)
            conn.execute(f"PRAGMA user_version = {version}")
        return conn

    def state(self, conn):
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
        rows = conn.execute("SELECT * FROM t").fetchall()
        return conn.execute("PRAGMA user_version").fetchone()[0], tables, rows

    def test_versions(self):
        table = [  # (version on disk, steps already in it): (version, tables, rows of t)
            ((None, 0), (2, ["t", "u"], [])),  # new: the schema as it is now, no step run
            ((0, 0), (2, ["t", "u"], [("kept", "kept!")])),
            ((1, 1), (2, ["t", "u"], [("kept", "kept!")])),
            ((2, 2), (2, ["t", "u"], [("kept", "kept!")])),  # nothing to do but new tables
        ]
        for (version, done), expected in table:
            conn = self.db(version, done)
            migrate(conn, self.STEPS, self.SCHEMA)
            self.assertEqual(self.state(conn), expected, (version, done))

    def test_a_failed_step_leaves_the_database_at_the_step_before(self):
        conn = self.db(0, 0)
        with self.assertRaises(sqlite3.OperationalError):
            migrate(conn, (self.STEPS[0], "UPDATE nowhere SET x = 1"), self.SCHEMA)
        self.assertFalse(conn.in_transaction)
        self.assertEqual(self.state(conn), (1, ["t"], [("kept", None)]))  # the first step stands, the second not

    def test_a_new_database_left_half_made_is_made_anew(self):
        conn = self.db(None, 0)
        with self.assertRaises(sqlite3.OperationalError):
            migrate(conn, self.STEPS, self.SCHEMA + " CREATE TABLE broken (")
        self.assertFalse(conn.in_transaction)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0], 0)  # nothing half made
        migrate(conn, self.STEPS, self.SCHEMA)  # so it is new again, not an old one to step
        self.assertEqual(self.state(conn), (2, ["t", "u"], []))

    def test_an_older_database_is_copied_before_its_steps(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "user.db"
            with contextlib.closing(sqlite3.connect(path, isolation_level=None)) as conn:
                conn.execute("CREATE TABLE t (a TEXT)")
                conn.execute("INSERT INTO t (a) VALUES ('kept')")
                migrate(conn, self.STEPS, self.SCHEMA)
                migrate(conn, self.STEPS, self.SCHEMA)  # up to date: nothing more to copy
            with contextlib.closing(sqlite3.connect(Path(d) / "user.db.v0.bak")) as copy:
                self.assertEqual(self.state(copy), (0, ["t"], [("kept",)]))
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ["user.db", "user.db.v0.bak"])
            with contextlib.closing(sqlite3.connect(Path(d) / "new.db", isolation_level=None)) as conn:
                migrate(conn, self.STEPS, self.SCHEMA)  # a new database has nothing to keep
            self.assertFalse((Path(d) / "new.db.v2.bak").exists() or (Path(d) / "new.db.v0.bak").exists())

    def test_a_newer_database_is_not_touched(self):
        conn = self.db(3, 2)
        with self.assertRaises(NewerDatabase):
            migrate(conn, self.STEPS, self.SCHEMA)
        self.assertEqual(self.state(conn), (3, ["t"], [("kept", "kept!")]))


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.content = Path(self.dir.name) / "content.db"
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
        return Database(Path(self.dir.name) / name, self.content, self.clock)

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

    def test_silent_session_from_new_to_writable(self):
        self.practise(self.player())
        self.assertEqual(self.counts(), {"new": 0, "untested": 0, "recall_zh": 0, "recall_en": 0, "say": 3})
        self.assertEqual(self.q("SELECT skill, COUNT(*) FROM skill GROUP BY skill"),
                         [("recall_en", 3), ("recall_zh", 3)])

    def test_sentences_first_and_words_skip_ordering(self):
        self.records.settings.save(new_per_day=10)
        self.practise(self.player())
        self.assertEqual(self.q("SELECT entry_id FROM progress WHERE entry_id LIKE 'w:%'"),
                         [("w:aterm0",), ("w:aterm1",)])
        self.assertEqual(self.q("SELECT COUNT(*) FROM review WHERE exercise = 'order'"), [(8,)])

    def test_a_deck_offers_all_its_words_the_most_common_first(self):
        self.records.settings.save(new_per_day=20)
        words = [r.en for r in Agenda.of(self.records).today().new if r.kind == "word"]
        self.assertEqual(words, ["aterm0", "aterm1", "aterm2", "aterm3", "aterm4", "aterm5", "bterm0", "bterm1",
                                 "bterm2", "bterm3", "bterm4", "bterm5"])

    def test_a_word_card_reads_the_word_and_an_answer_the_phrase(self):
        said = []
        voice = types.SimpleNamespace(say=said.append, stop=lambda: None)
        d = drill.Drill(Sessions(self.records, None), None, voice, silent=False)
        item = self.records.library.item("w:aterm0")
        d.practice.play(item)
        d.practice.play(item, phrase=True)
        self.assertEqual(said, ["aterm0", "use aterm0 well"])

    def test_first_fill_decides_the_grade_and_wrong_items_repeat(self):
        self.practise(self.player(wrong_fills=1))
        grades = self.q("SELECT grade, COUNT(*) FROM review WHERE skill = 'recall_en' GROUP BY grade")
        self.assertEqual(sorted(grades), [("again", 1), ("good", 2)])
        self.assertEqual(self.q("SELECT COUNT(*) FROM review WHERE exercise = 'fill'"), [(4,)])
        due = sorted(r[0][:10] for r in self.q("SELECT due FROM skill WHERE skill = 'recall_en'"))
        self.assertLess(due[0], due[-1])

    def test_first_letters_only_straight_after_learning(self):
        player = self.player()
        self.practise(player)
        self.assertTrue(all(given for _, given in player.fills))
        self.db.conn.execute("UPDATE skill SET due = '2000-01-01'")
        player = self.player()
        self.practise(player)
        self.assertEqual([given for prompt, given in player.fills if prompt.startswith("句子")], [False] * 3)

    def test_longer_answers_allow_more_slips(self):
        self.assertEqual([base.slips_for(n) for n in (3, 9, 10, 11, 15)], [1, 1, 2, 2, 3])
        item = Agenda.of(self.records).more(1)[0].id
        self.assertEqual(self.records.progress.log(item, "fill", 2, 0, skill="recall_en", slips=2), "hard")

    def test_one_grade_per_skill_per_day(self):
        item, log = Agenda.of(self.records).more(1)[0].id, self.records.progress.log
        self.assertEqual(log(item, "fill", 3, 0, skill="recall_en"), "again")
        self.assertIsNone(log(item, "fill", 0, 0, skill="recall_en"))  # resumed later the same day
        self.assertEqual(log(item, "say", skill="say"), "good")

    def test_review_log_rebuilds_the_memory_state(self):
        item, start = "w:aterm0", dt.datetime(2026, 12, 1, 12, tzinfo=dt.timezone.utc)
        for day, mistakes in ((0, 0), (2, 3), (3, 0), (9, 1), (30, 0)):
            self.clock.at = start + dt.timedelta(days=day)
            self.records.progress.log(item, "fill", mistakes, skill="recall_en")
        stored = self.q("SELECT card, lapses FROM skill WHERE entry_id = ?", item)[0]
        rebuilt = None
        for g in self.records.progress.history(item, "recall_en"):  # replay the log alone
            rebuilt, _ = self.records.scheduler.review(rebuilt, g.grade, g.at)
        self.assertAlmostEqual(Card.from_json(rebuilt).stability, Card.from_json(stored[0]).stability)
        self.assertEqual(stored[1], 1)
        self.assertEqual(self.q("SELECT elapsed_days FROM review ORDER BY id")[1], (2.0,))

    def test_learning_goes_on_past_the_daily_goal(self):
        self.practise(self.player(more=1))
        self.assertEqual(Agenda.of(self.records).learned_today(), 8)  # goal of 3, then a batch of 5
        self.assertEqual(Agenda.of(self.records).today().new, ())
        self.practise(self.player())  # nothing due: starts new items straight away
        self.assertEqual(Agenda.of(self.records).learned_today(), 13)

    def test_a_forgotten_card_comes_back_once_and_studying_tests_nothing(self):
        player = self.player(forgot=1)  # the first card forgotten; known when it comes back
        with mock.patch.object(drill.Drill, "test"):
            self.practise(player)
        self.assertEqual(self.q("SELECT entry_id, grade FROM review WHERE exercise = 'flash' ORDER BY id"),
                         [("s:this is sentence0", "again"), ("s:this is sentence1", "good"),
                          ("s:this is sentence2", "good"), ("s:this is sentence0", None)])
        self.assertEqual(self.q("SELECT COUNT(*) FROM review WHERE exercise != 'flash'"), [(0,)])
        self.assertEqual(self.counts()["untested"], 3)
        self.assertEqual(self.counts()["recall_zh"], 0)  # forgotten today, due again tomorrow

    def test_quitting_midway_resumes_at_the_same_step(self):
        self.practise(self.player(quit_at_fill=True))
        self.assertEqual(self.counts()["untested"], 3)
        self.assertEqual({r.step for r in Agenda.of(self.records).today().untested}, {"fill"})

    def test_wrong_choice_is_remembered_and_offered_again(self):
        self.practise(self.player(wrong_choice=1))
        (entry, other, n), = self.q("SELECT entry_id, other_id, n FROM confusion")
        shown = choose.options(self.records.library, self.records.progress, self.records.library.item(entry))
        self.assertIn(other, [o.id for o in shown])

    def test_weak_word_is_practised_in_another_sentence(self):
        self.records.progress.set_step("w:aterm0", DONE)
        self.records.progress.log("w:aterm0", "fill", skill="recall_en")
        self.db.conn.execute("UPDATE skill SET lapses = 3")
        item = self.records.progress.due("recall_en", dt.datetime(9999, 1, 1, tzinfo=dt.timezone.utc))[0]
        self.assertTrue(item.weak)
        player = self.player()
        self.practise(player, item=item)
        self.assertIn(("再次aterm0", False), player.fills)

    def test_speaking_is_graded_separately(self):
        self.practise(self.player())
        self.records.settings.save(silent=False)
        said = iter(["wrong words", "This is sentence1", "This is sentence2", "This is sentence0"])
        with mock.patch.object(drill.Drill, "study"):  # only the tests this time
            self.practise(self.player(), voice=lambda: next(said))
        self.assertEqual(self.counts()["say"], 0)
        self.assertEqual(sorted(self.q("SELECT entry_id, grade FROM review WHERE skill = 'say'")),
                         [("s:this is sentence0", "again"), ("s:this is sentence1", "good"),
                          ("s:this is sentence2", "good")])

    def test_voiced_learning_ends_with_saying(self):
        self.records.settings.save(silent=False)
        asked, real = [], exercises.screens.say_prompt
        prompt = lambda t, p, item: asked.append(item) or real(t, p, item)  # noqa: E731
        with mock.patch.object(exercises.screens, "say_prompt", prompt):
            self.practise(self.player(), voice=lambda: asked[-1].use_en)
        self.assertEqual(self.q("SELECT DISTINCT step FROM progress"), [(DONE,)])
        self.assertEqual(self.q("SELECT grade, COUNT(*) FROM review WHERE exercise = 'say' GROUP BY grade"),
                         [("good", 3)])
        self.assertEqual(self.counts()["say"], 0)

    def test_silent_sitting_leaves_saying_for_later(self):
        self.records.settings.save(silent=False)  # the default speaks, but this sitting is silent
        self.practise(self.player(), silent=True)
        self.assertEqual(self.q("SELECT DISTINCT step FROM progress"), [(DONE,)])
        self.assertEqual(self.q("SELECT COUNT(*) FROM review WHERE exercise = 'say'"), [(0,)])
        self.assertEqual(self.counts()["say"], 3)

    def test_target_phrase_said_in_chat_is_credited(self):
        self.records.progress.set_step("s:this is sentence0", "fill")
        models = types.SimpleNamespace(chat=lambda m, max_tokens=90: iter(["Nice."]), ask=lambda *a, **k: {"zh": "好"},
                                       ensure=lambda: None)
        ear = None
        c = Chat(Sessions(self.records, models), ear, SayVoice(mute=True))
        c.session.talk = Conversation().replied("What is this?")
        self.assertEqual([t.en for t in c.session.targets], ["This is sentence0"])
        with mock.patch("builtins.print"):
            c.turn("Well, this is sentence 0 I think", spoken("Well, this is sentence 0 I think"))
            c.turn("This is sentence0", spoken("This is sentence0"))
        c.session.end()
        c.session.close()
        self.assertEqual(c.session.talk.used, {"s:this is sentence0"})
        self.assertEqual(self.q("SELECT exercise, skill, grade FROM review"), [("chat", "say", "good")])

    def test_a_word_target_is_the_word_in_any_form(self):
        self.records.progress.set_step("w:aterm0", "fill")
        with contextlib.closing(sqlite3.connect(self.content)) as library, library:  # as the build script would
            library.execute("UPDATE entry SET forms = 'aterms|atermed' WHERE id = 'w:aterm0'")
        models = types.SimpleNamespace(chat=lambda m, max_tokens=90: iter(["Nice."]), ask=lambda *a, **k: {"zh": "好"},
                                       ensure=lambda: None)
        ear = None
        c = Chat(Sessions(self.records, models), ear, SayVoice(mute=True))
        c.session.talk = Conversation().replied("What is this?")
        self.assertEqual([(t.en, t.forms) for t in c.session.targets], [("aterm0", ("aterms", "atermed"))])
        with mock.patch("builtins.print"):
            c.turn("Yesterday I atermed it twice", spoken("Yesterday I atermed it twice"))
        c.session.close()
        self.assertEqual(c.session.talk.used, {"w:aterm0"})

    def test_previous_line_in_chinese_after_answering(self):
        self.records.settings.save(chat_level="intermediate")  # beginners get it at once instead
        models = types.SimpleNamespace(chat=lambda m, max_tokens=90: iter(["How was your day?"]),
                                       ask=lambda system, text, schema, max_tokens, temperature: {"zh": f"<{text}>"},
                                       ensure=lambda: None)
        c = Chat(Sessions(self.records, models), None, SayVoice(mute=True))
        notes = []
        with mock.patch.object(ui, "fill", lambda spot, text: notes.append(text)), mock.patch("builtins.print"):
            c.show(c.session.open())
            self.assertEqual(notes, [])  # not while the learner is still working it out
            c.turn("It was fine")
            c.undo()  # the reply to taken-back words is never shown, and the question was shown already
            c.turn("It was great")
        c.session.close()
        self.assertEqual(notes, ["        <How was your day?>"])

    def test_a_new_exercise_plugs_in_without_touching_the_drill(self):
        asked = []

        class Echo(base.Exercise):
            name = "echo"

        def echo(p, item):
            asked.append(item.id)
            return base.RIGHT
        self.records.settings.save(new_per_day=10)
        with mock.patch.dict(EXERCISES, {"echo": Echo()}), mock.patch.dict(exercises.VIEWS, {"echo": echo}), \
             mock.patch.dict(exercises.TITLES, {"echo": ("Echo", "")}), \
             mock.patch.dict(rules.PATHS, {"word": ("flash", "choose", "echo", "fill")}):
            self.practise(self.player())
        self.assertEqual(sorted(asked), ["w:aterm0", "w:aterm1"])
        self.assertEqual(self.q("SELECT DISTINCT step FROM progress"), [("done",)])
        self.assertEqual(self.q("SELECT COUNT(*) FROM review WHERE exercise = 'echo'"), [(2,)])

    def test_learning_steps_follow_the_kind(self):
        self.assertEqual(rules.steps_in_order(), ["flash", "choose", "order", "fill", "say"])
        self.assertEqual(rules.test_steps(), ["choose", "order", "fill", "say"])
        self.assertEqual([rules.next_step("word", s) for s in ("flash", "fill")], ["fill", "done"])
        self.assertEqual(rules.next_step("sentence", "choose"), "order")

    def test_own_sentences_come_first(self):
        keep = self.records.talk.log_correction
        self.assertTrue(keep("Mine.", "Mine", "useful", keep=OwnEntry("Mine", "我的", "chat")))
        self.assertFalse(keep("Mine.", "Mine", "useful", keep=OwnEntry("Mine", "我自己的", "chat")))  # there already
        self.assertFalse(keep("Mine.", "Mine", "unneeded"))
        self.assertEqual(Agenda.of(self.records).today().new[0].en, "Mine")

    def test_memory_and_log_are_written_together(self):
        self.db.conn.execute("DROP TABLE review")
        with self.assertRaises(sqlite3.OperationalError):
            self.records.progress.log("w:aterm0", "fill", skill="recall_en")
        self.assertEqual(self.q("SELECT COUNT(*) FROM skill"), [(0,)])

    def failing_models(self):
        def fail(*a, **k):
            raise ModelError("down")
        return types.SimpleNamespace(ask=fail, chat=fail, ensure=lambda: None)

    def test_failed_reply_leaves_the_talk_as_it_was(self):
        c = Chat(Sessions(self.records, self.failing_models()), None, SayVoice(mute=True))
        c.session.talk = Conversation().replied("How was your day?")
        with mock.patch("builtins.print"):
            self.assertFalse(c.turn("It was good"))
        self.assertEqual(len(c.session.talk.lines), 1)
        self.assertEqual(c.session.said, [])

    def test_failed_check_finds_nothing(self):
        checker = Checker(Runner(self.failing_models()), self.records.talk, Inline(), "now")
        self.assertIsNone(checker.now(LearnerLine(1, "I goes home")))

    def test_unjudged_answer_can_be_accepted_by_the_learner(self):
        ear = types.SimpleNamespace(listen=lambda: Heard("I like it", asr_ms=1))
        d = drill.Drill(Sessions(self.records, self.failing_models()), ear, SayVoice(mute=True))
        presses = iter(["enter", "w"])
        with mock.patch.object(ui, "key", lambda *a, **k: next(presses)), mock.patch.object(ui, "frame"), \
             mock.patch("builtins.print"):
            d.practice.round = Round(Desk.of(self.records), EXERCISES["say"], [], "review",
                                     models=Runner(self.failing_models()))
            self.assertEqual(exercises.speak(d.practice, self.records.library.item("w:aterm0")),
                             base.Score(0, objection=Objection.FINE))

    def test_unjudged_answer_moves_no_review(self):
        ear = types.SimpleNamespace(listen=lambda: Heard("I like it", asr_ms=1))
        d = drill.Drill(Sessions(self.records, self.failing_models()), ear, SayVoice(mute=True))
        presses = iter(["enter", "enter"])
        with mock.patch.object(ui, "key", lambda *a, **k: next(presses)), mock.patch.object(ui, "frame"), \
             mock.patch("builtins.print"):
            d.run(Round(Desk.of(self.records), EXERCISES["say"], [self.records.library.item("w:aterm0")], "review",
                        models=Runner(self.failing_models())))
        logged = self.q("SELECT exercise, skill, grade, outcome FROM review")
        self.assertEqual(logged, [("say", None, None, "unjudged")])
        self.assertEqual(self.q("SELECT COUNT(*) FROM skill"), [(0,)])

    def test_a_database_before_objections_is_stepped_to_them(self):
        path = Path(self.dir.name) / "old.db"
        before = re.sub(r"(outcome TEXT NOT NULL),[^\n]*\n  objection TEXT\);", r"\1);", sql.USER_SCHEMA)
        self.assertNotIn("objection", before)
        with contextlib.closing(sqlite3.connect(path, isolation_level=None)) as conn:  # as it was at version 0
            conn.executescript(before)
            conn.execute("INSERT INTO review (at, entry_id, exercise, mistakes, outcome)"
                         " VALUES ('2026-12-18T10:00:00+00:00', 'w:aterm0', 'say', 2, 'answered')")
        db = self.open("old.db")
        self.addCleanup(db.conn.close)
        db.records().progress.log("w:aterm0", "say", objection=Objection.FINE)
        self.assertEqual([tuple(r) for r in db.conn.execute("SELECT mistakes, objection FROM review ORDER BY id")],
                         [(2, None), (0, "fine")])
        self.assertEqual(db.conn.execute("PRAGMA user_version").fetchone()[0], 1)
        self.assertTrue(Path(f"{path}.v0.bak").exists())

    def test_settings_keep_their_types(self):
        self.records.settings.save(silent=False, new_per_day=12)
        s = self.records.settings.load()
        self.assertEqual((s.silent, s.new_per_day, s.deck), (False, 12, "daily"))
        with self.assertRaises(KeyError):
            self.records.settings.save(colour="red")
        self.records.settings.save(speed="fast", correct="never")  # "never" is no timing (any more)
        s = self.records.settings.load()
        self.assertEqual((s.speed, s.correct), (Speed.FAST, Timing.END))
        self.assertIsInstance(s.speed, Speed)

    def test_the_pet_stays_where_it_was_left(self):
        setting = Sessions(self.records).setting()
        self.assertIsNone(setting.pet_at())
        setting.place_pet(-1200, 640.0)  # a screen to the left of the main one
        self.assertEqual(setting.pet_at(), (-1200, 640))
        self.records.settings.save(pet_at="left")
        self.assertIsNone(setting.pet_at())

    def test_deck_is_picked_by_its_number_among_all(self):
        answers = iter(["0", "x", "2"])  # not a deck number twice; then the exam deck, after the everyday one
        with mock.patch.object(ui, "key", lambda *a, **k: next(answers)), mock.patch.object(ui, "draw"):
            menu.pick_deck(Sessions(self.records).setting())
        self.assertEqual(self.records.settings.load().deck, "cet4")

    def test_deck_progress_counts_the_whole_deck(self):
        self.records.settings.save(new_per_day=5)
        p, days = Agenda.of(self.records).deck_progress()
        self.assertEqual((p.learned, p.total, days), (0, 8 + 6 * 6, 9))  # 8 sentences, 6 words at each level
        self.records.progress.set_step("w:aterm0", "flash")
        p, _ = Agenda.of(self.records).deck_progress()
        self.assertEqual((p.learned, p.total), (1, 44))

    def test_moving_down_picks_the_next_deck_and_esc_keeps_it(self):
        answers = iter(["down", "enter"])
        with mock.patch.object(ui, "key", lambda *a, **k: next(answers)), mock.patch.object(ui, "draw"):
            menu.pick_deck(Sessions(self.records).setting())
        self.assertEqual(self.records.settings.load().deck, "cet4")
        with mock.patch.object(ui, "key", lambda *a, **k: "esc"), mock.patch.object(ui, "draw"):
            menu.pick_deck(Sessions(self.records).setting())
        self.assertEqual(self.records.settings.load().deck, "cet4")

    def test_an_empty_answer_keeps_the_deck(self):
        with mock.patch.object(ui, "key", lambda *a, **k: "esc"), mock.patch.object(ui, "draw"):
            menu.pick_deck(Sessions(self.records).setting())
        self.assertEqual(self.records.settings.load().deck, "daily")

    def test_library_text_is_printable(self):
        db = sqlite3.connect(self.content)
        db.execute("UPDATE entry SET zh = '词\x1b[31m' WHERE id = 'w:aterm0'")
        db.commit()
        db.close()
        self.assertEqual(self.records.library.item("w:aterm0").zh, "词[31m")

    def test_a_missed_translation_comes_back_on_a_later_day(self):
        log, clock = self.records.progress.log, self.clock
        log("w:aterm0", "translate", mistakes=2)
        log("w:aterm1", "translate", mistakes=2)
        log("w:aterm1", "translate", mistakes=0)  # right the second time: done with it
        missed = self.records.progress.missed_translations
        self.assertEqual(missed(5, clock.bounds()[0]), [])  # not again the same day
        self.assertEqual(missed(5, clock.bounds()[1]), ["w:aterm0"])
        clock.advance(days=1)
        log("w:aterm0", "translate", answer="A cat.", outcome=rules.Result.UNJUDGED)
        clock.advance(days=2)
        self.assertEqual(missed(5, clock.bounds()[0]), ["w:aterm0"])  # the model could not judge the try: still missed

    def test_a_word_is_said_in_chat_not_in_practice(self):
        unseen = Agenda.of(self.records).more(50)
        word, sentence = (next(i for i in unseen if i.kind == kind) for kind in ("word", "sentence"))
        for i in (word, sentence):
            self.records.progress.set_step(i.id, DONE)
        self.assertEqual([i.id for i in Agenda.of(self.records).today().say], [sentence.id])
        self.assertEqual({p.id for p in Agenda.of(self.records).chat_targets()}, {word.id, sentence.id})

    def test_a_new_user_db_is_at_the_latest_version(self):
        self.assertEqual(self.q("PRAGMA user_version"), [(len(sql.MIGRATIONS),)])

    def test_the_library_is_read_only(self):
        with self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
            self.db.run("CREATE TABLE content.scratch (x)")
        self.assertEqual(self.q("SELECT COUNT(*) FROM content.deck"), [(2,)])

    def test_a_review_due_later_today_is_due_today(self):
        # Shanghai: the learning day ends at 20:00 UTC, so most of it shares the UTC date of its end; stored times
        # are compared as text, and a datetime sent as it is would be written with a space where they have a T.
        card, _ = self.records.scheduler.review(None, rules.Grade.GOOD, self.clock.now() - dt.timedelta(days=3))
        self.records.progress.set_step("w:aterm0", DONE)
        end = self.clock.bounds()[1]
        for due, expected in ((end - dt.timedelta(hours=1), ["w:aterm0"]), (end + dt.timedelta(hours=1), [])):
            self.db.run(sql.SET_SKILL, "w:aterm0", rules.Skill.RECALL_EN, card, stamp(due), 0)
            self.assertEqual([i.id for i in self.records.progress.due(rules.Skill.RECALL_EN, end)], expected, due)

    def test_a_failed_commit_leaves_no_transaction_open(self):
        class Busy:
            def __init__(self, conn):
                self.conn = conn

            def execute(self, query, *args):
                if query == "COMMIT":
                    raise sqlite3.OperationalError("database is locked")
                return self.conn.execute(query, *args)
        real = self.db.conn
        self.db.conn = Busy(real)
        with self.assertRaises(sqlite3.OperationalError):
            self.records.progress.log("w:aterm0", "translate", mistakes=2)
        self.db.conn = real
        self.assertFalse(real.in_transaction)
        self.records.progress.log("w:aterm0", "translate")  # the next write goes through
        self.assertEqual(self.q("SELECT mistakes FROM review"), [(0,)])

    def test_a_useful_correction_and_the_entry_it_keeps_are_one_write(self):
        real = self.db.conn

        class Busy:
            def execute(self, query, *args):
                if query == "COMMIT":
                    raise sqlite3.OperationalError("database is locked")
                return real.execute(query, *args)
        self.db.conn = Busy()
        with self.assertRaises(sqlite3.OperationalError):
            self.records.talk.log_correction("I goes.", "I go.", "useful", "agreement",
                                             OwnEntry("I go.", "我走。", "chat"))
        self.db.conn = real
        self.assertEqual([self.q(f"SELECT COUNT(*) FROM {t}") for t in ("correction", "correction_tag", "my_entry")],
                         [[(0,)]] * 3)

    def test_an_answer_and_the_step_it_takes_are_one_write(self):
        real = self.db.conn

        class Busy:
            def execute(self, query, *args):
                if query == "COMMIT":
                    raise sqlite3.OperationalError("database is locked")
                return real.execute(query, *args)
        self.db.conn = Busy()
        with self.assertRaises(sqlite3.OperationalError):
            self.records.progress.log("w:aterm0", "flash", outcome=rules.Result.KNOWN, step=rules.KNOWN)
        self.db.conn = real
        self.assertEqual(self.q("SELECT COUNT(*) FROM review"), [(0,)])
        self.assertEqual(self.q("SELECT COUNT(*) FROM progress"), [(0,)])  # not known without the answer that said so

    def test_only_answered_rows_count_towards_the_clean_rate(self):
        log = self.records.progress.log
        log("w:aterm0", "fill", 1, skill="recall_en")
        log("w:aterm1", "fill", skill="recall_en", outcome=rules.Result.UNJUDGED)
        fill = next(e for e in self.records.stats.exercise_stats() if e.exercise == "fill")
        self.assertEqual((fill.n, fill.clean), (2, 0.0))

    def test_reported_entry_disappears(self):
        self.records.progress.log("s:this is sentence0", "flash", 3, skill="recall_zh", outcome=rules.Result.REPORTED)
        self.assertNotIn("This is sentence0", [r.en for r in Agenda.of(self.records).more(5)])
        self.assertEqual(self.q("SELECT outcome, grade FROM review"), [("reported", None)])  # nothing graded
        self.assertEqual(self.q("SELECT COUNT(*) FROM skill"), [(0,)])

    def test_statistics(self):
        self.practise(self.player(wrong_fills=1))
        s = Sessions(self.records).summary()
        self.assertEqual(s.memory, {"strong": 0, "learning": 3, "fading": 0, "weak": 0})
        self.assertEqual([(r.en, r.misses) for r in s.forgotten], [("This is sentence0", 1)])
        self.assertEqual(s.streak, 1)
        line, points = Stats.of(self.records).curve(self.q("SELECT card FROM skill LIMIT 1")[0][0])
        self.assertEqual(len(line), len(points))
        self.assertGreater(points[0][1], points[-1][1])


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
            given = Exercises.type_it_given in keys  # the first letter of each word is already there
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


if __name__ == "__main__":
    unittest.main()

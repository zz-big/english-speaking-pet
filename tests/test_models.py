"""The model servers, what is asked of a model and what is made of its answers, without a model."""
import datetime as dt
import json
import os
import socket
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

import numpy as np

from pet.agent import assist, judge as agent_judge, memory as agent_memory
from pet.agent.runtime import Runner
from pet.config import Config, ConfigError, Model
from pet.core.clock import FixedClock
from pet.core.ports import MicrophoneError, ModelError, Truncated
from pet.core.rules import AsrApi, Language, ModelKind
from pet.llm.download import ModelDownload
from pet.llm.llama import LlamaServer, form, pieces_of, post, stream
from pet.llm.models import Endpoint, ServerModels, cleaned, unlike
from pet.sessions.background import Inline
from pet.sessions.checking import Checker, LearnerLine, changed
from pet.sessions.exercises import say
from pet.sessions.last_line import LastLine
from pet.storage.store import stamp
from pet.texts import in_chinese
from pet.voice import dshow
from pet.voice.audio import AVFOUNDATION, FfmpegMicrophone
from support import to_translate


def closed_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"http://127.0.0.1:{s.getsockname()[1]}"


def both(asr, llm):
    return {ModelKind.LLM: llm, ModelKind.ASR: asr}


class ModelConfig(unittest.TestCase):
    """config.toml chooses the models; without it the built-in files are used."""

    def config(self, text, env=None):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "config.toml"
            path.write_text(text)
            with mock.patch.dict(os.environ, {"PET_CONFIG": str(path), **(env or {})}):
                config = Config.from_env(Path("/app"))
                return types.SimpleNamespace(**{kind: config.default(kind).model for kind in ModelKind})

    def test_built_in_models_without_a_config(self):
        c = self.config("")
        self.assertEqual(c.llm.file, Path("/app/models/qwen3.5-4b/Qwen3.5-4B-Q4_K_M.gguf"))
        self.assertTrue(c.asr.projector and not c.asr.remote and not c.llm.remote)

    def test_the_built_in_models_can_all_be_fetched(self):
        c = self.config("")
        built_in = {c.asr.file, c.asr.projector, c.llm.file}
        fetched = ModelDownload(Path("/app/models"), built_in).files
        self.assertEqual({Path("/app/models", f.path) for f in fetched}, built_in)

    def test_a_file_a_local_server_or_a_cloud_service(self):
        c = self.config('[llm]\nfile = "models/x.gguf"\n'
                        '[asr]\nurl = "http://localhost:8080/v1/"\napi = "transcriptions"')
        self.assertEqual(c.llm.file, Path("/app/models/x.gguf"))
        self.assertEqual((c.asr.url, c.asr.api, c.asr.remote), ("http://localhost:8080/v1", "transcriptions", False))
        c = self.config('[llm]\nurl = "https://api.example.com/v1"\nmodel = "m"\napi_key_env = "K"', {"K": "secret"})
        self.assertEqual((c.llm.name, c.llm.key, c.llm.remote, c.llm.host), ("m", "secret", True, "api.example.com"))

    def test_a_model_file_can_be_kept_to_a_device(self):
        c = self.config('[llm]\nfile = "a.gguf"\n[asr]\nfile = "b.gguf"\nprojector = "p.gguf"\ndevice = "none"')
        self.assertEqual((c.llm.device, c.asr.device), ("", "none"))
        for section in ('url = "http://localhost:8080/v1"\ndevice = "none"', 'file = "a.gguf"\ndevice = 1'):
            with self.subTest(section), self.assertRaises(ConfigError):
                self.config(f"[llm]\n{section}")
        with mock.patch("pet.llm.models.LlamaServer") as server, \
                ServerModels(both(c.asr, c.llm), Path("logs")) as models:
            server.return_value.ready.return_value = "http://127.0.0.1:1"
            models.ensure()
        llm, asr = (call.args for call in server.call_args_list)
        self.assertNotIn("--device", llm)
        self.assertEqual(asr[-4:], ("--device", "none", "--mmproj-device", "none"))
        for args, most in ((llm, 512), (asr, 0)):  # else memory grows by gigabytes with use
            self.assertEqual(args[args.index("--cache-ram") + 1], most)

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
        models = ServerModels(both(Model(), Model()), Path("logs"))
        whisper = Model(url="http://h/v1", name="whisper-1", api=AsrApi.TRANSCRIPTIONS)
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

            def running(self):
                return True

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
            with ServerModels(both(Model(file=Path("a")), Model(file=Path("l"))), Path("logs")) as models:
                models.start()
                self.wait_for(events, 2)
                self.assertEqual(sorted(events), [("start", "asr"), ("start", "llm")])
                models.ensure()  # already running: nothing more starts
                self.assertEqual(len(events), 2)
            self.assertEqual(sorted(events[2:]), [("stop", "asr"), ("stop", "llm")])

    def test_desktop_warms_only_on_demand_and_finishes_active_streams(self):
        events, fake = self.fake_servers()
        specs = both(Model(file=Path("a")), Model(file=Path("l")))
        with fake, mock.patch("pet.llm.models.FOLDED_SECONDS", 0.02), \
                ServerModels(specs, Path("logs"), folded=True) as models:
            models.start()
            self.assertFalse(events)
            models.demand(True, True, True)
            self.wait_for(events, 2)
            with mock.patch("pet.llm.models.stream", return_value=iter(["a", "b"])):
                reply = models.chat([], 2)
                self.assertEqual(next(reply), "a")
                models.demand(False, False, False)
                self.assertNotIn(ModelKind.LLM, models._idle)
                self.assertEqual(list(reply), ["b"])
            self.wait_for(events, 4)
            self.assertEqual(sorted(events[2:]), [("stop", "asr"), ("stop", "llm")])
            models.demand(True, True, True)
            self.wait_for(events, 6)
            self.assertEqual(sorted(events[4:]), [("start", "asr"), ("start", "llm")])

    def test_reopening_cancels_unload_and_chat_does_not_wait_for_speech(self):
        events, fake = self.fake_servers()
        specs = both(Model(file=Path("a")), Model(file=Path("l")))
        with fake, ServerModels(specs, Path("logs"), folded=True) as models:
            models.ensure()
            self.assertEqual(events, [("start", "llm")])
            timer = models._idle[ModelKind.LLM]
            models.demand(True, True, False)
            self.assertTrue(timer.finished.is_set())
            self.assertIn(ModelKind.LLM, models._idle)
            models.ensure()
            self.assertEqual(events, [("start", "llm")])

    def test_typed_pages_and_independent_timeouts(self):
        events, fake = self.fake_servers()
        specs = both(Model(file=Path("a")), Model(file=Path("l")))
        with fake, mock.patch("pet.llm.models.AWAY_SECONDS", 0.04), \
                ServerModels(specs, Path("logs"), folded=True) as models:
            models.start()
            models.demand(True, False, False)
            self.assertFalse(events)
            models.demand(True, True, False)
            models.ensure()
            self.assertEqual(events, [("start", "llm")])
            models.demand(True, True, True)
            self.wait_for(events, 2)
            models.demand(True, True, False)
            self.wait_for(events, 3)
            self.assertEqual(events[1:], [("start", "asr"), ("stop", "asr")])
            models.demand(True, False, False)
            self.wait_for(events, 4)
            self.assertEqual(events[-1], ("stop", "llm"))

    def test_idle_page_releases_and_reloads_on_use(self):
        events, fake = self.fake_servers()
        with fake, mock.patch("pet.llm.models.IDLE_SECONDS", 0.04), \
                ServerModels({ModelKind.LLM: Model(file=Path("l"))}, Path("logs"), folded=True) as models:
            models.start()
            models.demand(True, True, False)
            models.ensure()
            self.wait_for(events, 2)
            time.sleep(0.12)
            self.assertEqual(events, [("start", "llm"), ("stop", "llm")])
            models.ensure()
            self.assertEqual(events, [("start", "llm"), ("stop", "llm"), ("start", "llm")])

    def test_a_server_that_died_is_started_again(self):
        events, fake = self.fake_servers()
        with fake, ServerModels({ModelKind.LLM: Model(file=Path("l"))}, Path("logs")) as models:
            models.ensure()
            models._servers[ModelKind.LLM].running = lambda: False
            models.ensure()
            self.assertEqual(events, [("start", "llm"), ("stop", "llm"), ("start", "llm")])

    def test_a_server_that_never_gets_ready_is_not_left_running(self):
        events, fake = self.fake_servers()
        with fake as server, ServerModels({ModelKind.LLM: Model(file=Path("l"))}, Path("logs")) as models:
            with mock.patch.object(server, "ready", side_effect=ModelError("no room")), self.assertRaises(ModelError):
                models.ensure()
            self.assertEqual(events, [("start", "llm"), ("stop", "llm")])

    def in_turn(self, fails):
        """What started and got ready, speech being asked for while the chat model still loads."""
        events, loaded = [], threading.Event()

        class Slow:
            def __init__(self, *args, log_path, **server):
                self.name = log_path.stem
                events.append(self.name)

            def ready(self):
                if self.name == "llm":
                    loaded.wait(5)
                    events.append("llm ready")
                    if fails:
                        raise ModelError("no room")
                return "http://127.0.0.1:1"

            def running(self):
                return True

            def stop(self):
                pass
        with mock.patch("pet.llm.models.LlamaServer", Slow), \
                ServerModels(both(Model(file=Path("a")), Model(file=Path("l"))), Path("logs"),
                             one_at_a_time=True) as models:
            models.start()
            self.wait_for(events, 1)
            threading.Timer(0.05, loaded.set).start()
            models._endpoint(ModelKind.ASR)
        return events

    def test_where_they_share_video_memory_speech_waits_for_the_chat_model(self):
        for fails in (False, True):
            with self.subTest(fails=fails):
                events = self.in_turn(fails)
                self.assertEqual(events[:2], ["llm", "llm ready"])
                self.assertEqual(events.count("asr"), 1)

    def test_a_model_at_a_url_starts_no_server(self):
        events, fake = self.fake_servers()
        with fake, ServerModels(both(Model(url="http://x/v1"), Model(file=Path("l"))), Path("logs")) as models:
            models.start()
            self.wait_for(events, 1)
            models.ensure()
        self.assertEqual(events, [("start", "llm"), ("stop", "llm")])

    def test_switching_a_model_stops_the_old_server_and_starts_the_new(self):
        events, fake = self.fake_servers()
        with fake, ServerModels(both(Model(file=Path("a")), Model(file=Path("l"))), Path("logs")) as models:
            models.ensure()  # before start: started on first use
            self.assertEqual(events, [("start", "llm"), ("start", "asr")])
            models.use(ModelKind.ASR, Model(file=Path("b")))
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

            def running(self):
                return True

            def stop(self):
                release.set()
        with mock.patch("pet.llm.models.LlamaServer", Slow), \
             ServerModels(both(Model(), Model(file=Path("l"))), Path("logs"), on_load=told.append) as models:
            models.start()
            time.sleep(0.05)
            threading.Timer(0.05, release.set).start()
            models._endpoint("llm")
            self.assertEqual(told, [True, False])
            models._endpoint("llm")
        self.assertEqual(told, [True, False])

    def test_the_wait_ends_when_a_model_fails_to_load(self):
        told = []
        with mock.patch("pet.llm.models.LlamaServer", side_effect=ModelError("down")), \
             ServerModels(both(Model(), Model(file=Path("l"))), Path("logs"), on_load=told.append) as models:
            with self.assertRaises(ModelError):
                models._endpoint("llm")
        self.assertEqual(told, [True, False])

    def test_server_that_does_not_start_is_a_model_error(self):
        with mock.patch("pet.llm.llama.subprocess.Popen") as popen, self.assertRaises(ModelError):
            popen.return_value.poll.return_value = 1
            LlamaServer(log_path=Path(tempfile.mkdtemp()) / "x.log").ready()

    def test_a_program_not_installed_is_a_model_or_microphone_problem(self):
        with mock.patch.dict(os.environ, {"PATH": tempfile.mkdtemp()}):
            with self.assertRaises(ModelError):
                LlamaServer(log_path=Path(tempfile.mkdtemp()) / "x.log")
            for find in (lambda: AVFOUNDATION, dshow.microphone):
                with self.assertRaises(MicrophoneError):
                    FfmpegMicrophone(find=find).start()

    def test_a_structured_answer_cut_at_its_limit_is_truncated(self):
        models = ServerModels(both(Model(), Model()), Path("logs"))
        models._endpoints["llm"] = Endpoint("http://unused", Model(), started=False)
        reply = {"choices": [{"message": {"content": '{"zh": "好'}, "finish_reason": "length"}]}
        with mock.patch("pet.llm.models.post", return_value=reply), self.assertRaises(Truncated):
            models.ask("", "", {"required": ["zh"]}, max_tokens=200, temperature=0.0)

    def test_what_a_model_says_is_printable(self):
        models = ServerModels(both(Model(), Model()), Path("logs"))
        models._endpoints["llm"] = Endpoint("http://unused", Model(), started=False)
        reply = {"choices": [{"message": {"content": '{"zh": "\\u001b[2J好"}'}}]}
        with mock.patch("pet.llm.models.post", return_value=reply):
            self.assertEqual(models.ask("", "", {"required": ["zh"]}, max_tokens=200, temperature=0.0), {"zh": "[2J好"})
        with mock.patch("pet.llm.models.stream", return_value=iter(["Hi\x1b[1A", "!"])):
            self.assertEqual(list(models.chat([], max_tokens=90)), ["Hi[1A", "!"])

    def test_a_reply_of_another_shape_is_a_model_error_but_a_bug_is_not(self):
        models = ServerModels(both(Model(), Model()), Path("logs"))
        models._endpoints["llm"] = Endpoint("http://unused", Model(), started=False)
        for content in ('["a list"]', '"text"', "not json"):
            reply = {"choices": [{"message": {"content": content}}]}
            with self.subTest(content), mock.patch("pet.llm.models.post", return_value=reply), \
                    self.assertRaises(ModelError):
                models.ask("", "", {}, max_tokens=200, temperature=0.0)
        with mock.patch("pet.llm.models.post", side_effect=NameError("a bug")), self.assertRaises(NameError):
            models.ask("", "", {}, max_tokens=200, temperature=0.0)

    def test_answer_missing_a_field_is_a_model_error(self):
        models = ServerModels(both(Model(), Model()), Path("logs"))
        models._endpoints["llm"] = Endpoint("http://unused", Model(), started=True)
        reply = {"choices": [{"message": {"content": '{"has_error": true}'}}]}
        with mock.patch("pet.llm.models.post", return_value=reply), self.assertRaises(ModelError):
            models.ask("", "", {"required": ["has_error", "corrected"]}, max_tokens=200, temperature=0.0)
        with mock.patch("pet.llm.models.post", return_value={"error": "busy"}), self.assertRaises(ModelError):
            models.ask("", "", {}, max_tokens=200, temperature=0.0)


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

    def test_the_cats_name_in_chinese(self):
        for text, name, zh in (("我叫 Taotao！你好。", "Taotao", "我叫淘淘！你好。"),
                               ("隐藏 {name}", "Taotao", "隐藏淘淘"),
                               ("我叫Taotao，", "Taotao", "我叫淘淘，"), ("隐藏 {name}", "Mimi", "隐藏 Mimi"),
                               ("Taotaos 不是名字", "Taotao", "Taotaos 不是名字"), ("你好。", "Taotao", "你好。")):
            self.assertEqual(in_chinese(text, name), zh)

    def test_the_friends_name_is_kept_in_the_chinese(self):
        asked, answers = [], [{"zh": "我是涛涛。"}, {"zh": "我是 Taotao。"}, {"zh": "你好。"}]

        def ask(system, *_):
            asked.append(system)
            return answers.pop(0)
        run = Runner(types.SimpleNamespace(ask=ask))
        self.assertEqual(assist.translate_line(run, "I am Taotao.", "Taotao"), "我是 Taotao。")
        self.assertIn("Taotao", asked[0])
        self.assertEqual(assist.translate_line(run, "Hello.", "Taotao"), "你好。")
        self.assertNotIn("Taotao", asked[2])

    def test_the_last_line_in_chinese_is_shown_once(self):
        asked = []

        def ask(system, text, schema, max_tokens=200, temperature=0.0):
            asked.append(to_translate(text))
            return {"zh": f"<{asked[-1]}>"}
        line = LastLine(Runner(types.SimpleNamespace(ask=ask)), Inline(), lambda: "Taotao")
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
        self.assertEqual(judge(self.models("right", "Hello."), True, "", "", "Hi."), ("right", None))
        self.assertEqual(judge(None, False, "I agree.", "我同意。", "我同意"), ("right", None))

    def test_changed_words_are_marked(self):
        self.assertEqual(agent_judge.changed_words("I goes home.", "I go home."), {1})
        self.assertEqual(agent_judge.changed_words("I agree you", "I agree with you."), {2})


if __name__ == "__main__":
    unittest.main()

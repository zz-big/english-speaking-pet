"""The sessions on their own, with no interface: what each feature's flow does, as any interface would drive it."""
import contextlib
import functools
import datetime as dt
import sqlite3
import types
import unittest
from unittest import mock
from zoneinfo import ZoneInfo

from pet.agent.runtime import RETRY_TEMPERATURE, Runner
from pet.storage.store import Database
from pet.core import coach, context, profile
from pet.core.agenda import Agenda
from pet.core.model import Item, Memory, Term
from pet.core.ports import BackupError, MalformedAnswer, ModelError, Truncated
from pet.core.clock import FixedClock
from pet.core.rules import DONE, HARD_AFTER, DayStep, Greeting, Judged, Objection, Result, Slot, Step

from pet.core.text import language, split_article
from pet.sessions.exercises import EXERCISES, base
from pet.sessions.exercises.fill import FillIn
from pet.agent import chat as friend
from pet.sessions.articles import OpenArticle, Reading
from pet.sessions import factory
from pet.sessions.background import Inline
from pet.sessions.conversation import Conversation
from pet.sessions.stats import Stats
from pet.sessions.desk import Desk
from pet.sessions.rounds import Cards, Round, RoundKind
from pet.sessions.judging import Verdict
from pet.sessions.views import Studied
from support import Book, answered, folder, to_translate

Sessions = functools.partial(factory.Sessions, background=Inline)  # model work in the background runs at once


def models(reply=("Hi! ", "How was your day?"), fail=(), facts=(), sent=None):
    """Models that answer every kind of request; kinds named in `fail` raise ModelError instead. `facts` are what
    extraction finds, as (slot, value, status, quote); `sent` collects the system prompts of replies."""
    def ask(system, user, schema, max_tokens=200, temperature=0.0):
        required = set(schema["required"])
        for kind in fail:
            if kind in required:
                raise ModelError("down")
        if "has_error" in required:
            return {"has_error": "goes" in user, "corrected": user.replace("goes", "go")}
        if "reason_zh" in required:
            return {"reason_zh": "主语和动词要一致。", "translation_zh": "我回家。", "kind": "agreement"}
        if "verdict" in required:
            return {"problem_zh": "", "verdict": "wrong", "better": ""}
        if "facts" in required:
            return {"facts": [{"slot": s, "value": v, "status": st, "date": "", "quote": q} for s, v, st, q in facts]}
        return {"zh": f"<{to_translate(user)}>"}

    def chat(messages, max_tokens=90):
        if sent is not None:
            sent.append(messages[0]["content"])
        if "chat" in fail:
            raise ModelError("down")
        return iter(reply)
    return types.SimpleNamespace(ensure=lambda: None, ask=ask, chat=chat)


class SessionCase(unittest.TestCase):
    def setUp(self):
        tmp = folder(self)
        Book(tmp / "content.db")
        self.clock = FixedClock(dt.datetime(2026, 12, 19, 10, tzinfo=dt.timezone.utc), ZoneInfo("Asia/Shanghai"))
        self.db = Database(tmp / "user.db", tmp / "content.db", self.clock)
        self.records = self.db.records()
        self.records.settings.save(deck="daily")

    def q(self, sql, *args):
        return [tuple(r) for r in self.db.conn.execute(sql, args)]

    def chat(self, **kw):
        s = Sessions(self.records, models(**kw)).chatting()
        self.addCleanup(s.close)
        return s


class Chatting(SessionCase):
    def test_a_reply_cut_at_its_token_limit_stands(self):
        m = models()

        def cut(messages, max_tokens=90):
            yield "Hi! How was "
            raise Truncated("length")
        m.chat = cut
        s = Sessions(self.records, m).chatting()
        self.addCleanup(s.close)
        self.assertEqual([e for e in self.kinds(s.open()) if e[0] == "sentence"], [("sentence", "Hi!"),
                                                                                  ("sentence", "How was")])
        self.assertEqual(s.view().last, "Hi! How was")

    def kinds(self, events):
        return [(type(e).__name__.lower(), next(iter(vars(e).values()), "")) for e in events]

    def test_a_beginner_turn_in_order(self):
        self.records.settings.save(chat_level="beginner", correct="now")
        self.records.progress.set_step("w:aterm0", "done")
        s = self.chat()
        self.assertEqual(self.kinds(s.open()), [("reply", ""), ("sentence", "Hi!"), ("sentence", "How was your day?"),
                                                ("done", ""), ("chinese", "<Hi! How was your day?>")])
        self.assertEqual(self.kinds(s.turn("I goes aterm0 home.", voice=True, asr_ms=5, started=0.0)),
                         [("used", "aterm0"), ("reply", ""), ("sentence", "Hi!"), ("sentence", "How was your day?"),
                          ("done", ""), ("chinese", "<Hi! How was your day?>"), ("better", "I go aterm0 home.")])
        self.assertEqual(self.q("SELECT exercise, skill FROM review"), [])  # it may still be misheard
        list(s.turn("Fine.", voice=True))
        self.assertEqual(self.q("SELECT exercise, skill FROM review"), [("chat", "say")])
        self.assertEqual(self.q("SELECT kind, heard FROM turn"), [("chat", "I goes aterm0 home."), ("chat", "Fine.")])

    def test_a_target_in_a_turn_taken_back_or_unanswered_is_not_graded(self):
        self.records.progress.set_step("w:aterm0", "done")
        s = self.chat()
        list(s.open())
        list(s.turn("I like aterm0.", voice=True))
        s.undo()
        self.assertEqual(s.conversation.used, frozenset())
        s = self.chat(fail=("chat",))
        s.conversation = Conversation().replied("Hi!")
        self.assertEqual(self.kinds(s.turn("I like aterm0.", voice=True))[-1], ("failed", ""))
        self.assertEqual(s.conversation.used, frozenset())
        s.end()
        self.assertEqual(self.q("SELECT COUNT(*) FROM review"), [(0,)])

    def test_the_last_chinese_comes_once_answered(self):
        self.records.settings.save(chat_level="intermediate")
        s = self.chat()
        self.assertNotIn("chinese", [k for k, _ in self.kinds(s.open())])  # made in the background meanwhile
        self.assertEqual(self.kinds(s.turn("Fine.", voice=False))[0], ("chinese", "<Hi! How was your day?>"))

    def test_input_mode_belongs_only_to_the_current_reply(self):
        sent = []
        s = self.chat(sent=sent)
        list(s.open())
        for voice in (False, True, False):
            list(s.turn("Was your name?", voice=voice))
        self.assertEqual([friend.TYPED in p for p in sent], [False, True, False, True])
        self.assertEqual([friend.SPOKEN in p for p in sent], [False, False, True, False])

    def test_rephrase_only_when_asking_about_the_last_line(self):
        sent = []
        s = self.chat(sent=sent)
        list(s.open())
        for text in ("What's your mean?", "What do you mean?", "Sorry, could you repeat that?",
                     "I don't know what you say. Please speak Chinese.", "I don't understand the question.",
                     "Can you say it again slowly?"):
            list(s.turn(text, voice=False))
            self.assertEqual(sent[-1], friend.EASIER, text)
        for text in ("I don't understand math.", "I speak Chinese.", "What do you mean by sad?",
                     "I didn't catch that, what was your name?"):
            list(s.turn(text, voice=False))
            self.assertIn(friend.TYPED, sent[-1], text)

    def test_an_empty_answer_is_replaced(self):
        s = self.chat(reply=())
        self.assertIn(("done", "Could you tell me a little more?"), self.kinds(s.open()))

    def test_a_failed_turn_leaves_the_talk_as_it_was(self):
        s = self.chat(fail=("chat",))
        s.conversation = Conversation().replied("How was your day?")
        self.assertEqual(self.kinds(s.turn("It was good", voice=False)), [("reply", ""), ("failed", "")])
        self.assertEqual(len(s.conversation.lines), 1)
        self.assertEqual((s.said, self.q("SELECT COUNT(*) FROM turn")), ([], [(0,)]))

    def test_review_explains_and_keeps_a_useful_correction(self):
        self.records.settings.save(correct="end")
        s = self.chat()
        s.conversation = Conversation().replied("Hi!")
        for line in ("I goes home.", "It was fine."):
            list(s.turn(line, voice=False))
        r = s.review()
        self.assertEqual((r.said, r.found, r.more), (2, 1, 0))
        c, = list(r.corrections)
        self.assertEqual((c.heard, c.better, c.reason, c.zh),
                         ("I goes home.", "I go home.", "主语和动词要一致。", "我回家。"))
        self.assertTrue(s.vote(c, "useful"))
        self.assertEqual(self.q("SELECT en, zh, gap, origin FROM my_entry"),
                         [("I go home.", "我回家。", "go home", "chat")])
        self.assertEqual(self.q("SELECT vote FROM correction"), [("useful",)])

    def test_old_lines_are_folded_into_notes_in_the_background(self):
        self.records.settings.save(correct="off", chat_level="intermediate")
        sent, noted = [], []

        def ask(system, user, schema, max_tokens=200, temperature=0.0):
            if "notes" in schema["required"]:
                noted.append(user)
                return {"notes": "The learner works in sales." if len(noted) == 1 else ""}
            return {"zh": "中文"}

        def chat(messages, max_tokens=90):
            sent.append(messages)
            return iter(["Tell me more about that. " * 20])
        s = Sessions(self.records, types.SimpleNamespace(ensure=lambda: None, ask=ask, chat=chat)).chatting()
        self.addCleanup(s.close)
        list(s.open())
        long = "I work in sales and I travel a lot for my job, mostly to see clients in other cities. " * 3
        while not s.folding:  # until the talk outgrows the window
            list(s.turn(long, voice=False))
        s.folding.result()
        list(s.turn("Bye for now.", voice=False))
        self.assertIn("Earlier in this chat (your notes): The learner works in sales.", sent[-1][0]["content"])
        self.assertLess(len(sent[-1]) - 1, len(s.conversation.lines))
        self.assertLessEqual(context.tokens_of(sent[-1][1:]), context.CHAT_WINDOW)
        self.assertEqual(sent[-1][-1]["content"], "Bye for now.")
        while not s.folding:
            list(s.turn(long, voice=False))
        with self.assertRaises(ModelError):
            s.folding.result()
        list(s.turn("Bye.", voice=False))  # notes that fail their check keep the old ones
        self.assertIn("The learner works in sales.", sent[-1][0]["content"])
        self.assertEqual(self.q("SELECT outcome FROM model_call WHERE task = 'summarize' ORDER BY id")[:2],
                         [("ok",), ("invalid",)])  # and the failed fold is tried again on the next turn

    def test_taking_back_folded_lines_writes_the_notes_again(self):
        self.records.settings.save(correct="off", chat_level="intermediate")
        sent = []

        def ask(system, user, schema, max_tokens=200, temperature=0.0):
            return {"notes": "The learner works in sales."} if "notes" in schema["required"] else {"zh": "中文"}

        def chat(messages, max_tokens=90):
            sent.append(messages)
            return iter(["Tell me more about that. " * 20])
        s = Sessions(self.records, types.SimpleNamespace(ensure=lambda: None, ask=ask, chat=chat)).chatting()
        self.addCleanup(s.close)
        list(s.open())
        long = "I work in sales and I travel a lot for my job, mostly to see clients in other cities. " * 3
        while not s.folding:
            list(s.turn(long, voice=False))
        s.folding.result()
        while s.undo():
            pass
        list(s.turn("Hello again.", voice=False))
        self.assertEqual(sent[-1][-1]["content"], "Hello again.")
        self.assertNotIn("Earlier in this chat", sent[-1][0]["content"])  # the notes held lines taken back

    def talk(self, lines, **kw):
        s = self.chat(**kw)
        list(s.open())
        for line in lines:
            list(s.turn(line, voice=False))
        return s, s.remembered()

    def test_what_the_learner_says_about_themselves_is_remembered(self):
        _, r = self.talk(["I work in sales.", "I like cooking."], facts=[
            ("job", "sales", "now", "I work in sales"), ("hobby", "cooking", "now", "i LIKE cooking"),
            ("city", "Paris", "now", "I live in Paris")])  # never said: dropped
        self.assertEqual([(f.slot, f.value) for f in r.learned], [("job", "sales"), ("hobby", "cooking")])
        self.assertEqual(r.asks, [])
        self.assertEqual(self.q("SELECT o.slot, t.heard FROM observation o JOIN turn t ON t.id = o.turn_id"),
                         [("job", "I work in sales."), ("hobby", "I like cooking.")])

        s, r = self.talk(["Now I am a product manager."], facts=[("job", "product manager", "now", "product manager")])
        self.assertEqual(r.learned, [])  # a change to what is known waits for the learner
        ask, = r.asks
        self.assertEqual((ask.fact.value, ask.observation.value), ("sales", "product manager"))
        s.confirm(ask, yes=True)

        sent = []
        _, r = self.talk(["Fine."], sent=sent)
        self.assertIn("works as: product manager", sent[0])
        self.assertIn("likes: cooking", sent[0])
        page = Sessions(self.records).about_learner()
        self.assertEqual([f.value for f in page.facts()], ["product manager", "cooking"])
        page.forget(page.facts()[1])
        self.talk(["I like cooking."], facts=[("hobby", "cooking", "now", "I like cooking")])
        self.assertEqual([f.value for f in page.facts()], ["product manager"])  # forgotten for good

    def test_nothing_is_remembered_when_the_model_fails(self):
        _, r = self.talk(["I work in sales."], fail=("facts",))
        self.assertIsNone(r)
        self.assertEqual(self.q("SELECT COUNT(*) FROM observation"), [(0,)])

    def test_only_useful_corrections_count_as_mistakes(self):
        self.records.settings.save(correct="end")
        s, _ = self.talk(["I goes home.", "He goes out.", "She goes away."])
        for c, vote in zip(s.review().corrections, ("useful", "misheard", "unneeded"), strict=True):
            s.vote(c, vote)
        self.assertEqual(Sessions(self.records).about_learner().mistakes(), [("agreement", 1)])

    def test_values_no_longer_known_are_left_out(self):
        at = self.clock.now().isoformat()
        self.db.conn.execute("INSERT INTO observation (at, slot, value, status) VALUES (?, 'pet', 'a cat', 'now'),"
                             " (?, 'job', 'nurse', 'maybe'), (?, 'city', 'Wuhan', 'now')", (at, at, at))
        c = self.db.conn.execute("INSERT INTO correction (at, heard, corrected, vote) VALUES (?, 'a', 'b', 'useful')",
                                 (at,)).lastrowid
        self.db.conn.execute("INSERT INTO correction_tag VALUES (?, 'spelling')", (c,))
        page = Sessions(self.records).about_learner()
        self.assertEqual([(f.slot, f.value) for f in page.facts()], [("city", "Wuhan")])
        self.assertIs(page.facts()[0].slot, Slot.CITY)
        self.assertEqual(page.mistakes(), [])

    def test_review_without_explanations_or_corrections(self):
        self.records.settings.save(correct="end")
        s = self.chat(fail=("reason_zh",))
        s.conversation = Conversation().replied("Hi!")
        list(s.turn("I goes home.", voice=False))
        c, = list(s.review().corrections)
        self.assertIsNone(c.reason)
        self.records.settings.save(correct="off")
        self.assertIsNone(self.chat().review())


class Planning(SessionCase):
    def due(self, *entries, skill):
        for e in entries:
            self.records.progress.set_step(e, "done")
            self.records.progress.log(e, answered("flash", skill=skill))
        self.db.conn.execute("UPDATE skill SET due = '2000-01-01'")

    def test_translation_starts_with_what_went_wrong_then_what_is_slipping(self):
        log = self.records.progress.log
        self.clock.advance(days=-1)
        log("w:aterm1", answered("translate", mistakes=2))  # yesterday
        log("w:aterm2", answered("translate", mistakes=2))
        log("w:aterm2", answered("translate", mistakes=0))  # right the second time
        self.clock.advance(days=1)
        log("w:aterm0", answered("translate", mistakes=2))  # today: not again until tomorrow
        self.due("w:bterm0", skill="recall_en")
        questions = Sessions(self.records, models()).translating(True).questions
        self.assertEqual([q.entry_id for q in questions[:2]], ["w:aterm1", "w:bterm0"])
        self.assertEqual(len(questions), 10)
        self.assertEqual(len({q.entry_id for q in questions}), 10)  # one sentence of each word

    def test_chat_targets_what_is_due_to_be_said_first(self):
        for e in ("w:aterm0", "w:aterm2"):
            self.records.progress.set_step(e, "done")
        self.due("w:aterm1", skill="say")
        s = self.chat()
        self.assertEqual(s.targets[0].en, "aterm1")
        self.assertEqual({t.en for t in s.targets}, {"aterm0", "aterm1", "aterm2"})

    def test_a_frequent_kind_of_mistake_is_practised(self):
        s = self.chat()
        self.assertIsNone(s.practise)
        for _ in range(2):
            self.records.turns.log_correction("I go yesterday.", "I went yesterday.", "useful", "tense")
        s = self.chat()
        self.assertEqual(s.practise, "tense")
        self.assertIn("past tense", s._persona())
        self.assertIn("You are Taotao,", s._persona())
        self.records.settings.save(pet_name="Mimi")  # given another name while the chat is open
        self.assertIn("You are Mimi,", s._persona())
        self.assertEqual(s.view().name, "Mimi")

    def test_chats_open_with_what_the_learner_told_and_take_turns(self):
        at = self.clock.now()
        self.records.profile.observe([profile.Observation(0, at, "job", "nurse", "now"),
                                      profile.Observation(0, at, "event", "English exam", "now", "2099-01-01")])
        opened = []
        for _ in range(5):
            s = self.chat()
            list(s.open())
            opened.append(s.topic.value if s.topic else None)
        self.assertEqual(opened, ["English exam", "nurse", None, None, "English exam"])
        before = self.q("SELECT COUNT(*) FROM chat_topic")
        list(self.chat(fail=("chat",)).open())
        self.assertEqual(self.q("SELECT COUNT(*) FROM chat_topic"), before)  # an opening not heard uses nothing up

    def test_chats_opened_on_nothing_known_take_turns_with_the_subjects(self):
        asked = []

        def chat(messages, max_tokens=90):
            asked.append(messages[-1]["content"])
            return iter(["Hi!"])
        run = Runner(types.SimpleNamespace(chat=chat))
        for _ in friend.SUBJECTS:
            list(friend.open(run, "", turn=self.records.profile.general_openings()))
            self.records.profile.opened_with(None)
        self.assertEqual([s for s, text in zip(friend.SUBJECTS, asked, strict=True) if s not in text], [])

    def test_chats_open_with_what_was_said_before_each_line_once(self):
        at = self.clock.now()

        def said(text, hours, kind="chat"):
            self.clock.at = at + dt.timedelta(hours=hours)
            return self.records.turns.log_turn(kind, text, voice=True)
        said("I play games with my old classmates.", 0)
        said("I do not understand the question.", 10)
        said("I want to visit Yunnan next spring.", 20)
        said("We had coffee in the park.", 20.1)
        self.records.turns.mark_misheard(said("I like two pandas very much.", 30))
        said("I like to translate this sentence.", 30, "translate")
        job = said("I work as a nurse here.", 30)
        self.records.profile.observe([profile.Observation(0, self.clock.now(), "job", "nurse", "now", turn_id=job)])
        self.records.profile.decide(profile.Decision("forget", None, "job", "nurse"))
        said("My nurse friends are very kind.", 40)  # what was forgotten, in a line no fact was read from
        opened = []
        for _ in range(6):
            asked = []
            s = self.chat()
            s.models.models.chat = lambda messages, max_tokens=90, to=asked: to.append(messages[-1]["content"]) or iter(
                ["Hi!"])
            list(s.open())
            opened.append(s.earlier.text if s.earlier else None)
            self.assertIn(opened[-1] or "ask one easy question about", asked[0])
        self.assertEqual(opened, ["We had coffee in the park.", "I play games with my old classmates.", None, None,
                                  "I want to visit Yunnan next spring.", None])
        self.clock.at = at + dt.timedelta(days=60)
        said("I bought a very small red bike.", 60 * 24)
        self.assertEqual(self.chat().earlier.text, "I bought a very small red bike.")
        self.clock.at = at + dt.timedelta(days=120)
        self.assertIsNone(self.chat().earlier)

    def unremembered(self):
        since = self.clock.now() - dt.timedelta(days=100)
        return [x.text for x in self.records.turns.unremembered(since, 100)]

    def test_a_chat_closed_before_its_end_is_remembered_by_the_next(self):
        def values():
            return [o.value for o in self.records.profile.observations()]
        s = self.chat()
        list(s.open())
        for text in ("I am a nurse.", "High."):
            list(s.turn(text, voice=False))
        s.undo()  # misheard: never gone through
        s.close()
        self.assertEqual(self.unremembered(), ["I am a nurse."])
        list(self.chat(fail=("facts",)).open())
        self.assertEqual((self.unremembered(), values()), (["I am a nurse."], []))  # left for another time
        s = self.chat(facts=[("job", "nurse", "now", "I am a nurse")])
        list(s.open())
        self.assertEqual((self.unremembered(), values()), ([], ["nurse"]))  # with nothing asked
        list(s.turn("It was fun.", voice=False))
        self.assertEqual(self.unremembered(), ["It was fun."])
        s.remembered()
        self.assertEqual(self.unremembered(), [])

    def test_what_was_said_days_ago_goes_by_the_day_it_was_said(self):
        self.records.turns.log_turn("chat", "I have an exam on Friday.", False)
        self.clock.advance(days=2)
        self.records.turns.log_turn("chat", "I am a nurse.", False)
        self.clock.advance(days=1)
        with mock.patch("pet.agent.memory.extract", return_value=[]) as extract:
            list(self.chat().open())
        self.assertEqual([c.args[1:] for c in extract.call_args_list], [
            ("2026-12-19", [], ["I have an exam on Friday."]), ("2026-12-21", [], ["I am a nurse."])])

    def test_a_target_said_last_counts_though_the_chat_is_closed_before_its_end(self):
        self.records.progress.set_step("w:aterm0", "done")
        s = self.chat()
        list(s.open())
        en = s.view().targets[0]
        list(s.turn(f"I like {en} a lot.", voice=True))
        rows = "SELECT COUNT(*) FROM review WHERE exercise = 'chat'"
        self.assertEqual(self.q(rows), [(0,)])
        s.close()
        self.assertEqual(self.q(rows), [(1,)])
        s.close()
        self.assertEqual(self.q(rows), [(1,)])

    def test_a_chat_gone_back_to_follows_the_settings_and_what_was_forgotten(self):
        self.records.profile.observe([profile.Observation(0, self.clock.now(), "job", "nurse", "now")])
        s = self.chat()
        list(s.open())
        self.assertIn("nurse", s._persona())
        before = s._persona()
        self.records.profile.decide(profile.Decision("forget", None, "job", "nurse"))
        self.records.settings.save(chat_level="advanced", correct="now")
        s.resume()
        self.assertNotIn("nurse", s._persona())
        self.assertNotEqual(before.replace("nurse", ""), s._persona())
        self.assertEqual(s.checker.timing, "now")

    def test_how_far_back_an_unfinished_chat_is_remembered(self):
        for _ in range(coach.CATCH_UP_LINES + 1):
            self.records.turns.log_turn("chat", "Hi.", False)
        list(self.chat().open())
        self.assertEqual(len(self.unremembered()), 1)
        self.clock.at = self.clock.now() + dt.timedelta(days=coach.CATCH_UP_DAYS, hours=1)
        list(self.chat().open())
        self.assertEqual(len(self.unremembered()), 1)  # too long ago

    def test_a_model_that_cannot_start_is_told_on_opening(self):
        s = self.chat()

        def down():
            raise ModelError("llama-server did not start")
        s.models.models.ensure = down
        with self.assertRaises(ModelError):
            s.open()  # at once, so the interface can say so and close the chat

    def test_the_next_step(self):
        today = Sessions(self.records, models()).today
        self.assertEqual(today(("study",), True).next, "study")
        self.records.settings.save(new_per_day=0)
        self.assertEqual(today(("study",), True).next, "translate")
        for i in range(10):
            self.records.progress.log(f"w:aterm{i % 6}", answered("translate"))
        self.assertEqual(today(("study",), True).next, "chat")
        for _ in range(4):
            self.records.turns.log_turn("chat", "Hi.", False)
        self.records.turns.mark_misheard(self.records.turns.log_turn("chat", "High.", True))  # not a line of theirs
        self.assertEqual(today(("study",), True).left(DayStep.CHAT), 1)
        self.records.turns.log_turn("chat", "Hi.", False)
        self.assertIsNone(today(("study",), True).next)

    def test_what_follows_a_step(self):
        after = Sessions(self.records, models()).after
        table = [  # (step left, new per day): (step to offer, day done)
            (DayStep.TEST, 30, (DayStep.STUDY, False)),
            (DayStep.STUDY, 30, (None, False)),  # left with new words still to learn: back to the menu
            (DayStep.STUDY, 0, (DayStep.TRANSLATE, False)),
            (DayStep.TRANSLATE, 0, (None, False)),
        ]
        for left, per_day, expected in table:
            self.records.settings.save(new_per_day=per_day)
            a = after(left, ("study",), True)
            self.assertEqual((a.step, a.day_done), expected, (left, per_day))
        for i in range(10):
            self.records.progress.log(f"w:aterm{i % 6}", answered("translate"))
        for _ in range(5):
            self.records.turns.log_turn("chat", "Hi.", False)
        a = after(DayStep.CHAT, ("study",), True)
        self.assertEqual((a.step, a.day_done), (None, True))


class TooEasy(SessionCase):
    def test_a_word_found_too_easy(self):
        self.records.settings.save(new_per_day=2)
        cards = list(Sessions(self.records, models()).studying().rounds())[1]
        first = cards.next()
        self.assertEqual(cards.total, 2)
        self.records.progress.log(first.id, answered("flash", skill="recall_zh"))  # a memory that would come due
        cards.record(first, Result.KNOWN)
        self.assertEqual(cards.total, 3)  # another unseen one takes its place
        self.assertEqual(len(cards.queue), 2)
        self.assertNotIn(first.id, {i.id for i in cards.queue})
        progress = self.records.progress
        self.assertEqual(Agenda.of(self.records).learned_today(), 0)  # the day's new words are still all to come
        self.assertEqual([i.id for i in progress.known()], [first.id])
        self.db.conn.execute("UPDATE skill SET due = '2000-01-01'")
        ever = dt.datetime(9999, 1, 1, tzinfo=dt.timezone.utc)
        self.assertEqual((progress.untested(), progress.due("recall_zh", ever)), ([], []))
        self.assertEqual(self.records.library.deck_progress("daily").learned, 1)
        Sessions(self.records, models()).bring_back(first.id)
        self.assertEqual(progress.known(), [])
        self.assertIn(first.id, {i.id for i in Agenda.of(self.records).more(3)})  # new again


class Rebuilding(unittest.TestCase):
    def test_a_sentence_often_forgotten_is_put_in_order_before_filling_in(self):
        fill = EXERCISES["fill"]

        def item(kind, lapses):
            return Item("s:x", kind, "I go home now.", "我现在回家。", "I go home now.", "我现在回家。", "go home",
                        memory=Memory("recall_en", "", "", lapses))
        self.assertIsNotNone(fill.rebuild(item("sentence", HARD_AFTER)))
        self.assertIsNone(fill.rebuild(item("sentence", HARD_AFTER - 1)))
        self.assertIsNone(fill.rebuild(item("word", HARD_AFTER)))  # a word gets another sentence instead
        self.assertTrue(FillIn.goes_on(base.Score(1)))
        self.assertFalse(FillIn.goes_on(base.MISSED))  # not put back together: no filling in


class Days(SessionCase):
    def test_a_deck_gone_from_the_library_is_picked_again(self):
        s = Sessions(self.records)
        self.assertFalse(s.first_run())
        self.records.settings.save(deck="gone")
        self.assertTrue(s.first_run())

    def test_review_dates_are_local_learning_days(self):
        for at in ("2026-12-18T19:00:00+00:00", "2026-12-20T02:00:00+00:00"):  # 3 am and 10 am in Beijing
            self.clock.at = dt.datetime.fromisoformat(at)
            self.records.progress.log("w:aterm0", answered("fill", skill="recall_en"))
        _, _, skills = Sessions(self.records).detail("w:aterm0")
        self.assertEqual([day for day, _ in skills[0].grades], ["12-18", "12-20"])
        self.assertEqual(Stats.of(self.records).streak(), 1)  # nothing on the 19th


class Objections(SessionCase):
    def test_translation_heard_wrong(self):
        t = Sessions(self.records, models()).translating(to_english=True)
        q = t.questions[0]
        t.heard("This is sentence nought", 5)
        v = t.judge(q, "This is sentence nought")
        self.assertTrue(t.record(q, v, "This is sentence nought", Objection.MISHEARD))
        self.assertFalse(t.record(q, v, "A cat.", None))
        self.assertEqual((t.done, t.right), (2, 1))
        self.assertEqual(self.q("SELECT misheard FROM turn"), [(1,)])

    def test_an_unjudged_translation_is_not_missed(self):
        t = Sessions(self.records, models()).translating(to_english=True)
        q = t.questions[0]
        self.assertFalse(t.record(q, Verdict(Judged.UNJUDGED), "A cat.", None))
        self.assertEqual((t.done, t.right), (1, 0))
        self.assertEqual(self.q("SELECT mistakes, answer, outcome FROM review"), [(0, "A cat.", "unjudged")])
        self.assertEqual(self.records.progress.missed_translations(5, self.clock.bounds()[1]), [])

    def test_spoken_answer_settled(self):
        r = Round(Desk.of(self.records), EXERCISES["say"], [], "review", models=Runner(models()))
        r.heard("I like it", 5)
        self.assertEqual(r.grade(None, Verdict(Judged.WRONG), Objection.FINE), base.Score(0, objection=Objection.FINE))
        self.assertEqual(self.q("SELECT misheard FROM turn"), [(0,)])
        r.heard("I like it", 5)
        self.assertIs(r.grade(None, Verdict(Judged.WRONG)), base.MISSED)
        self.assertIs(r.grade(None, Verdict(Judged.UNJUDGED)), Result.UNJUDGED)
        r.heard("I like it", 5)
        self.assertIs(r.grade(None, Verdict(Judged.NONE), Objection.MISHEARD), base.MISSED)  # nothing to dispute
        self.assertEqual(self.q("SELECT misheard FROM turn ORDER BY id"), [(0,), (0,), (1,)])

    def test_a_verdict_overruled_is_logged(self):
        r = Round(Desk.of(self.records), EXERCISES["say"], [], "review", models=Runner(models()))
        item = self.records.library.item("s:this is sentence0")
        for verdict, objection in ((Judged.WRONG, Objection.FINE), (Judged.WRONG, None), (Judged.RIGHT, None)):
            r.record(item, r.grade(item, Verdict(verdict), objection))
        t = Sessions(self.records, models()).translating(to_english=True)
        t.record(t.questions[0], Verdict(Judged.WRONG), "A cat.", Objection.MISHEARD)
        t.record(t.questions[0], Verdict(Judged.WRONG), "", Objection.FINE)  # nothing said: nothing overruled
        self.assertEqual(self.q("SELECT exercise, mistakes, objection FROM review ORDER BY id"),
                         [("say", 0, "fine"), ("say", 2, None), ("say", 0, None),
                          ("translate", 0, "misheard"), ("translate", 2, None)])


    def test_what_a_translation_comes_to(self):
        table = [  # (verdict, said, objection): (right, logged mistakes, logged outcome)
            ((Judged.RIGHT, "A cat.", None), (True, 0, "answered")),
            ((Judged.WRONG, "A cat.", None), (False, 2, "answered")),
            ((Judged.WRONG, "A cat.", Objection.FINE), (True, 0, "answered")),  # the learner has the last word
            ((Judged.WRONG, "A cat.", Objection.MISHEARD), (True, 0, "answered")),  # judged on words never said
            ((Judged.WRONG, "", Objection.FINE), (False, 2, "answered")),  # nothing said, nothing to dispute
            ((Judged.UNJUDGED, "A cat.", None), (False, 0, "unjudged")),
            ((Judged.UNJUDGED, "A cat.", Objection.FINE), (True, 0, "answered")),
        ]
        t = Sessions(self.records, models()).translating(to_english=True)
        for (verdict, said, objection), expected in table:
            right = t.record(t.questions[0], Verdict(verdict), said, objection)
            logged = self.q("SELECT mistakes, outcome FROM review ORDER BY id DESC LIMIT 1")[0]
            self.assertEqual((right, *logged), expected, (verdict, said, objection))

    def test_the_english_heard_after_a_translation_is_the_one_shown(self):
        better = Verdict(Judged.RIGHT, "A better one.")
        for to_english, verdict, expected in ((True, better, "A better one."), (True, Verdict(Judged.WRONG), None),
                                              (False, better, None)):  # None: the sentence itself
            t = Sessions(self.records, models()).translating(to_english)
            q = t.questions[0]
            self.assertEqual(t.english(q, verdict), expected or q.english, (to_english, verdict))


class Practice(SessionCase):
    """Rounds, exercises and the order of a test, driven as an interface would."""

    def items(self, n):
        return [self.records.library.item(f"w:aterm{i}") for i in range(n)]

    def ids(self, r):
        return [i.id for i in r.queue]

    def test_a_missed_answer_comes_back_two_later(self):
        r = Round(Desk.of(self.records), EXERCISES[Step.FILL], self.items(4), RoundKind.REVIEW)
        first = r.next()
        r.record(first, base.MISSED)
        self.assertEqual(self.ids(r), ["w:aterm1", "w:aterm2", "w:aterm0", "w:aterm3"])
        r.record(r.next(), base.RIGHT)
        self.assertEqual(self.ids(r), ["w:aterm2", "w:aterm0", "w:aterm3"])

    def test_an_answer_is_timed_from_when_its_item_is_shown(self):
        r = Round(Desk.of(self.records), EXERCISES[Step.FILL], self.items(1), RoundKind.REVIEW)
        with mock.patch("time.perf_counter", iter([10.0, 12.5]).__next__):
            r.record(r.next(), base.RIGHT)
        self.assertEqual(self.q("SELECT ms FROM review"), [(2500,)])

    def test_a_translation_round_in_order_and_timed(self):
        t = Sessions(self.records, models()).translating(to_english=True)
        with mock.patch("time.perf_counter", iter([3.0, 4.0]).__next__):
            q = t.next()
            self.assertEqual(t.progress, (0, 10))
            t.record(q, Verdict(Judged.RIGHT), "A cat.", None)
        self.assertEqual(self.q("SELECT entry_id, ms FROM review"), [(q.entry_id, 1000)])
        asked = [q] + [t.next() for _ in range(9)]
        self.assertEqual((asked, t.progress, t.next()), (t.questions, (9, 10), None))

    def test_studying_finished(self):
        self.records.settings.save(new_per_day=2)
        studying = Sessions(self.records, models()).studying()
        for r in studying.rounds():
            while (item := r.next()) is not None:
                r.record(item, base.RIGHT)
        done = studying.finish()
        self.assertEqual((done.learned, done.more, done.deck_done), (2, 5, False))
        self.assertEqual(len(next(r for r in studying.rounds() if r.kind == RoundKind.STUDY).queue), 5)

    def test_a_card_not_known_comes_back_three_later_once(self):
        cards = Cards(Desk.of(self.records), Agenda.of(self.records), self.items(5), RoundKind.STUDY)
        first = cards.next()
        cards.record(first, base.Score(1))
        self.assertEqual(self.ids(cards), ["w:aterm1", "w:aterm2", "w:aterm3", "w:aterm0", "w:aterm4"])
        cards.record(first, base.MISSED)  # seen again and still not known: not a third time
        self.assertEqual(self.ids(cards).count("w:aterm0"), 1)

    def test_typing_by_letters_and_hints(self):
        table = [  # what the learner gives (None: a hint): (done, mistakes, hints)
            (("a", "b"), (2, 0, 0)),
            (("x", "a", "b"), (2, 1, 0)),
            (("x", "y", "b"), (2, 2, 0)),  # a second wrong letter in a row gives the first unit away
            ((None, "b"), (2, 0, 1)),
        ]
        for given, expected in table:
            typing = base.Typing("ab", lambda letter, i: letter == "ab"[i])
            for g in given:
                typing.hint() if g is None else typing.type(g)
            self.assertEqual((typing.done, typing.mistakes, typing.hints), expected, given)
            self.assertTrue(typing.finished)

    def test_saying_aloud_is_left_out_while_silent(self):
        self.records.progress.set_step("s:this is sentence0", Step.SAY)

        def steps(silent):
            return [r.view().step for r in Sessions(self.records, models()).testing(silent).rounds() if r.total]
        self.assertIn(Step.SAY, steps(False))
        self.assertNotIn(Step.SAY, steps(True))
        self.assertEqual(self.records.library.item("s:this is sentence0").step, DONE)  # waits among the items to say


class Quizzes(SessionCase):
    """The folded pet's questions: a word of the day to test first, then one due for review, each logged."""

    def test_the_day_first_then_reviews_then_nothing(self):
        self.records.progress.set_step("s:this is sentence0", Step.CHOOSE)
        self.records.progress.set_step("w:aterm1", DONE)
        self.records.progress.log("w:aterm1", answered(Step.FLASH, skill="recall_zh"))
        self.db.conn.execute("UPDATE skill SET due = '2000-01-01T00:00:00+00:00'")
        quiz = Sessions(self.records, models()).quizzing()
        asked = []
        while (q := quiz.ask(silent=True)) is not None:
            item, options = q
            right = next(n for n, o in enumerate(options) if o.id == item.id)
            self.assertEqual(quiz.answer(right), right)
            asked.append(item.id)
        self.assertEqual(asked, ["s:this is sentence0", "w:aterm1"])
        self.assertFalse(quiz.asking)
        self.assertEqual(self.q("SELECT entry_id, exercise FROM review WHERE exercise = 'choose'"),
                         [("s:this is sentence0", "choose"), ("w:aterm1", "choose")])
        untested = self.records.progress.untested()
        self.assertNotIn("s:this is sentence0", [i.id for i in untested if i.step == Step.CHOOSE])

    def test_a_wrong_pick_is_remembered_and_not_asked_again_straight_away(self):
        self.records.progress.set_step("s:this is sentence0", Step.CHOOSE)
        quiz = Sessions(self.records, models()).quizzing()
        item, options = quiz.ask(silent=True)
        wrong = next(n for n, o in enumerate(options) if o.id != item.id)
        quiz.answer(wrong)
        self.assertEqual([c.item.id for c in self.records.progress.confusions(item.id)], [options[wrong].id])
        self.assertIsNone(quiz.ask(silent=True))  # due again, but just asked
        self.assertEqual(quiz.ask(silent=True)[0].id, item.id)

    def test_greetings(self):
        quiz = Sessions(self.records, models()).quizzing()
        self.assertEqual(quiz.greeting(True, None), Greeting.EVENING)  # 18:00 in Shanghai
        self.clock.advance(hours=-10)
        self.assertEqual(quiz.greeting(True, None), Greeting.MORNING)
        self.assertEqual([quiz.greeting(False, s) for s in (DayStep.CHAT, DayStep.TEST, None)],
                         [Greeting.CHAT, Greeting.GO_ON, Greeting.MORE])


class Backups(SessionCase):
    def test_going_back_to_a_copy_and_back_again(self):
        keeping = Sessions(self.records).keeping()
        self.records.settings.save(new_per_day=11, pet_at="1,2")
        self.records.progress.set_step("w:aterm0", "done")
        first = keeping.make()
        self.assertEqual((first.at, first.learned), (self.clock.now(), 1))
        self.records.settings.save(new_per_day=12, pet_at="3,4")
        self.records.progress.set_step("w:aterm1", "done")
        keeping.restore(first.name)
        s = self.records.settings.load()
        self.assertEqual((s.new_per_day, s.pet_at), (11, "3,4"))  # where the pet sits is this computer's
        self.assertEqual(self.q("SELECT COUNT(*) FROM progress"), [(1,)])
        undo = keeping.all()[0]
        self.assertEqual(undo.learned, 2)
        keeping.restore(undo.name)
        self.assertEqual(self.records.settings.load().new_per_day, 12)
        self.assertEqual(self.q("SELECT COUNT(*) FROM progress"), [(2,)])

    def test_a_copy_from_an_older_version_is_brought_up_to_date(self):
        keeping = Sessions(self.records).keeping()
        made = keeping.make()
        with contextlib.closing(sqlite3.connect(keeping.folder / made.name)) as old:
            old.executescript("""
                CREATE TABLE old AS SELECT id, at, entry_id, exercise, skill, grade, mistakes, hints, ms, answer,
                                           elapsed_days, outcome FROM review;
                DROP TABLE review; ALTER TABLE old RENAME TO review; DROP TABLE wanted; PRAGMA user_version = 0""")
        keeping.restore(made.name)
        self.records.progress.log("w:aterm0", answered("say", objection="fine"))
        self.records.progress.want("w:aterm1")

    def test_a_copy_that_cannot_be_brought_up_to_date_changes_nothing(self):
        keeping = Sessions(self.records).keeping()
        self.records.settings.save(new_per_day=11)
        made = keeping.make()
        self.records.settings.save(new_per_day=12)
        with mock.patch.object(self.db, "prepare", side_effect=sqlite3.OperationalError("no")), \
                self.assertRaises(BackupError):
            keeping.restore(made.name)
        self.assertEqual(self.records.settings.load().new_per_day, 12)

    def test_only_whole_copies_are_listed(self):
        keeping = Sessions(self.records).keeping()
        made = keeping.make()
        whole = (keeping.folder / made.name).read_bytes()
        (keeping.folder / "taotao-2026-01-01-000000.db").write_bytes(whole[:5000])
        (keeping.folder / "notes.db").write_text("not a database")
        with contextlib.closing(sqlite3.connect(keeping.folder / "newer.db")) as newer:
            newer.executescript("CREATE TABLE progress (entry_id); PRAGMA user_version = 99;")
        self.assertEqual([b.name for b in keeping.all()], [made.name])
        with self.assertRaises(BackupError):
            keeping.restore("notes.db")
        self.assertEqual(self.records.settings.load().deck, "daily")

    def test_a_folder_that_cannot_be_written(self):
        keeping = Sessions(self.records).keeping()
        keeping.folder.write_text("a file where the folder should be")
        with self.assertRaises(BackupError):
            keeping.make()


class SpokenToday(SessionCase):
    def test_counts_english_said_today(self):
        agenda, turns = Agenda.of(self.records), self.records.turns
        turns.log_turn("chat", "Yesterday.", True)
        self.clock.advance(days=1)
        for kind, heard, voice in (("chat", "Hi there.", True), ("drill", "I agree.", True), ("chat", "typed", False),
                                   ("translate", "我同意。", True)):
            turns.log_turn(kind, heard, voice)
        turns.mark_misheard(turns.log_turn("chat", "Hi their.", True))
        self.assertEqual(agenda.spoken_today(), 2)


class Words(SessionCase):
    def test_a_word_of_an_article_comes_first_among_new_ones(self):
        reading = Sessions(self.records, models()).reading()
        self.addCleanup(reading.close)
        self.assertEqual(self.records.library.unseen("none", 5), [])
        found = reading.look_up("Aterm3\u2019s,")
        self.assertEqual((found.item.id, found.studied), ("w:aterm3", Studied.ADDABLE))
        reading.add_word("w:aterm3")
        self.assertEqual(reading.look_up("aterm3").studied, Studied.WAITING)
        self.assertEqual([i.id for i in self.records.library.unseen("none", 5)], ["w:aterm3"])
        self.assertEqual(self.records.library.unseen("daily", 5)[0].id, "w:aterm3")
        self.records.progress.set_step("w:aterm3", "choose")
        self.assertEqual(reading.look_up("aterm3").studied, Studied.STUDYING)
        self.assertIsNone(reading.look_up("nowhere"))
        self.assertIsNone(reading.look_up(" "))

    def test_adding_a_word_found_too_easy_brings_it_back(self):
        reading = Sessions(self.records, models()).reading()
        self.addCleanup(reading.close)
        self.records.progress.set_step("w:aterm2", "known")
        self.assertEqual(reading.look_up("aterm2").studied, Studied.ADDABLE)
        reading.add_word("w:aterm2")
        self.assertEqual(self.records.library.unseen("daily", 1)[0].id, "w:aterm2")


class Articles(SessionCase):
    def reading(self, fail_on="", log=None, systems=None, terms=()):
        def chat(messages, max_tokens=90):
            source = to_translate(messages[-1]["content"])
            if log is not None:
                log.append([to_translate(m["content"]) for m in messages[1:]])
            if systems is not None:
                systems.append(messages[0]["content"])
            if fail_on and fail_on in source:
                raise ModelError("down")
            return iter(["<", source, ">"])

        def ask(system, user, schema, max_tokens=200, temperature=0.0):
            return {"terms": [{"source": s, "target": t} for s, t in terms]}
        return Reading(self.records.articles, Runner(types.SimpleNamespace(chat=chat, ask=ask)), "builtin",
                       Inline())

    def test_pasted_text_splits_into_a_title_and_paragraphs(self):
        self.assertEqual(split_article("Title\n\nOne line\nand its rest.\r\n\r\n\n Two. "),
                         ("Title", "en", ["One line and its rest.", "Two."]))
        self.assertEqual(split_article("第一段\n接着。\n\n第二段 with IELTS"),
                         ("第一段接着。", "zh", ["第一段接着。", "第二段 with IELTS"]))
        self.assertEqual(split_article("Just one paragraph."), ("Just one paragraph.", "en", ["Just one paragraph."]))
        self.assertIsNone(split_article(" \n\n "))
        line = "A line of an article copied from a web page, its paragraphs broken by single newlines."
        long = split_article("Title\n" + "\n".join([line] * 20))  # longer than LONG_BLOCK: each line a paragraph
        self.assertEqual((long[0], len(long[2])), ("Title", 20))
        self.assertEqual(len(split_article("Title\n\n" + "\n".join([line] * 5))[2]), 1)  # short: wrapped lines
        self.assertEqual((language("我们 need IELTS 口语"), language("an English text with 一个 word")), ("zh", "en"))

    def test_title_choice_matches_the_saved_paragraphs(self):
        r = self.reading()
        text = "At the park\n\nWe had lunch."
        for title_only, count in ((False, 2), (True, 1)):
            title, _, preview = r.preview(text, title_only=title_only)
            self.assertEqual(len(preview), count)
            article_id = r.paste(text, title_only=title_only)
            r.rename(article_id, "Sunday")
            self.assertEqual([p.source for p in r.open(article_id)[1]], preview)
        self.assertEqual(r.preview("Only one.", title_only=True)[2], ["Only one."])
        for length, count in ((60, 1), (61, 2)):  # renaming would lose a paragraph kept only as the title
            title, _, preview = r.preview("a" * length + "\n\nText.", title_only=True)
            self.assertEqual((len(title) <= 61, len(preview)), (True, count))

    def test_renaming_keeps_the_opening_sentence(self):
        r = self.reading()
        for first, last in (("I had coffee at home this morning.", "I went to the park."),
                            ("今天早上喝了咖啡。", "然后去了公园。"), ('"Ready?"', "She nodded.")):
            article_id = r.paste(first + "\n\n" + last)
            r.rename(article_id, "Sunday")
            list(r.translate(article_id))
            article, paragraphs = r.open(article_id)
            self.assertEqual(article.title, "Sunday")
            self.assertEqual([p.source for p in paragraphs], [first, last])
            self.assertTrue(all(p.target for p in paragraphs))

    def test_each_paragraph_is_translated_with_the_one_before(self):
        sent = []
        r = self.reading(log=sent)
        article_id = r.paste("T\n\nOne.\n\nTwo.")
        self.assertEqual([(e.kind, e.n, e.text) for e in r.translate(article_id) if e.kind != "piece"],
                         [("done", 0, "<One.>"), ("done", 1, "<Two.>")])
        self.assertEqual(sent, [["One."], ["One.", "<One.>", "Two."]])
        article, paragraphs = r.open(article_id)
        self.assertTrue(article.done and article.read_at)
        self.assertEqual([(p.source, p.target, p.model) for p in paragraphs],
                         [("One.", "<One.>", "builtin"), ("Two.", "<Two.>", "builtin")])

    def test_a_paragraph_cut_at_the_token_limit_is_not_kept(self):
        def cut(messages, max_tokens=90):
            yield "<half"
            raise Truncated("length")
        r = Reading(self.records.articles, Runner(types.SimpleNamespace(chat=cut), self.records.calls), "builtin",
                    Inline())
        self.addCleanup(r.close)
        article_id = r.paste("T\n\nOne.\n\nTwo.")
        self.assertEqual([(e.kind, e.n) for e in r.translate(article_id) if e.kind != "piece"], [("failed", 0)])
        self.assertEqual([p.target for p in r.open(article_id)[1]], [None, None])
        self.assertEqual(self.q("SELECT task, outcome FROM model_call"), [("render", "truncated")])

    def test_a_stopped_translation_carries_on(self):
        article_id = self.reading(fail_on="Two").paste("T\n\nOne.\n\nTwo.\n\nThree.")
        steps = [(e.kind, e.n) for e in self.reading(fail_on="Two").translate(article_id) if e.kind != "piece"]
        self.assertEqual(steps, [("done", 0), ("failed", 1)])
        self.assertEqual(self.records.articles.get(article_id).translated, 1)
        steps = [(e.kind, e.n) for e in self.reading().translate(article_id) if e.kind != "piece"]
        self.assertEqual(steps, [("done", 1), ("done", 2)])

    def test_translating_again_keeps_the_text_as_pasted(self):
        r = self.reading()
        article_id = r.paste("T\n\nOne.")
        list(r.translate(article_id))
        steps = r.retranslate(article_id)
        self.assertEqual(self.records.articles.get(article_id).translated, 0)
        list(steps)
        self.assertEqual([(p.source, p.target) for p in self.records.articles.paragraphs(article_id)],
                         [("One.", "<One.>")])

    def test_terms_found_in_both_texts_are_kept_and_given_where_they_appear(self):
        systems = []
        r = self.reading(systems=systems, terms=[("Ada", "<Ada"), ("Bob", "Robert"), ("Ada", "A.")])
        article_id = r.paste("T\n\nAda met Bob.\n\nNobody stayed.\n\nThen Ada left.")
        list(r.translate(article_id))
        # Bob's translation is not in the text and Ada keeps the first one: the model may not invent or change a term
        self.assertEqual(self.records.articles.terms(article_id), [Term("Ada", "<Ada")])
        self.assertNotIn("Translate these", systems[1])  # Ada is not in it
        self.assertIn("Ada = <Ada", systems[2])
        list(r.retranslate(article_id))
        self.assertEqual(self.q("SELECT COUNT(*) FROM article_term"), [(1,)])  # found again from the new translation
        r.delete(article_id)
        self.assertEqual(self.q("SELECT COUNT(*) FROM article_term"), [(0,)])

    def test_view_title_and_delete(self):
        r = self.reading()
        article_id = r.paste("T\n\nOne.")
        article = self.records.articles.get(article_id)
        self.assertEqual(r.next_view(article), "en")
        self.assertEqual(r.next_view(self.records.articles.get(article_id)), "zh")
        r.rename(article_id, "  ")  # nothing typed: no change
        r.rename(article_id, "New")
        self.assertEqual([(a.title, a.view) for a in r.all()], [("New", "zh")])
        r.delete(article_id)
        self.assertEqual((r.all(), self.q("SELECT COUNT(*) FROM paragraph")), ([], [(0,)]))

    def test_an_open_article_shows_what_is_kept(self):
        r = self.reading(fail_on="Two")
        o = OpenArticle(r, r.paste("T\n\nOne.\n\nTwo."))

        def kept():
            article_id = o.article.id
            return self.records.articles.get(article_id), self.records.articles.paragraphs(article_id)

        def shown():
            article, paragraphs = kept()
            self.assertEqual((o.article.title, o.article.view, o.article.translated, [p.target for p in o.paragraphs]),
                             (article.title, article.view, article.translated, [p.target for p in paragraphs]))
        changed = list(o.translate())
        self.assertEqual((changed.count(True), changed[0]), (3, True))  # as it starts, one done, one failed
        self.assertEqual((o.failed, o.translating, o.unfinished), ({1}, False, True))
        shown()
        for title, now in (("  New\x1b ", "New"), ("\x1b", "New")):  # cleaned, or nothing left to keep
            o.rename(title)
            self.assertEqual(o.article.title, now)
            shown()
        o.next_view()
        shown()
        steps = o.translate(again=True)
        next(steps)
        self.assertTrue(o.translating)
        shown()  # the old translation is gone from both
        steps.close()  # the learner leaves
        self.assertFalse(o.translating)
        o.delete()
        self.assertEqual(r.all(), [])


class Runtime(SessionCase):
    """Every model call goes through the runner, which logs it and asks again only after a malformed answer."""

    def runner(self, ask=None, chat=None):
        ticks = iter(range(0, 10_000, 100))
        return Runner(types.SimpleNamespace(ask=ask, chat=chat), self.records.calls, lambda: "m",
                      clock=lambda: next(ticks) / 1000)

    def calls(self):
        return self.q("SELECT task, model, outcome, attempts, ms, first_ms FROM model_call ORDER BY id")

    def test_a_malformed_answer_is_asked_once_more(self):
        answers = iter([MalformedAnswer("cut off"), {"zh": "好"}, MalformedAnswer("a"), MalformedAnswer("b")])
        temperatures = []

        def ask(*a):
            temperatures.append(a[4])
            answer = next(answers)
            if isinstance(answer, Exception):
                raise answer
            return answer
        run = self.runner(ask)
        self.assertEqual(run.ask("hint", "s", "u", {}), {"zh": "好"})
        with self.assertRaises(MalformedAnswer):
            run.ask("hint", "s", "u", {})
        self.assertEqual(self.calls(), [("hint", "m", "ok", 2, 100, None), ("hint", "m", "malformed", 2, 100, None)])
        self.assertEqual(temperatures[:2], [0.0, RETRY_TEMPERATURE])  # the same question again gets the same answer
        self.assertGreater(RETRY_TEMPERATURE, 0)

    def test_an_unreachable_model_is_not_asked_again(self):
        asked = []

        def ask(*a):
            asked.append(a)
            raise ModelError("down")
        with self.assertRaises(ModelError):
            self.runner(ask).ask("check", "s", "u", {})
        self.assertEqual((len(asked), self.calls()), (1, [("check", "m", "failed", 1, 100, None)]))

    def test_a_cut_answer_is_not_asked_again(self):
        asked = []

        def ask(*a):
            asked.append(a)
            raise Truncated("length")
        with self.assertRaises(Truncated):
            self.runner(ask).ask("extract", "s", "u", {})
        self.assertEqual((len(asked), self.calls()), (1, [("extract", "m", "truncated", 1, 100, None)]))

    def test_a_stream_is_logged_when_it_ends_fails_or_is_left(self):
        def chat(messages, max_tokens):
            yield "Hi"
            if messages[-1]["content"] == "fail":
                raise ModelError("down")
            yield " there"
        run = self.runner(chat=chat)
        self.assertEqual("".join(run.chat("reply", [{"role": "user", "content": "ok"}])), "Hi there")
        with self.assertRaises(ModelError):
            list(run.chat("reply", [{"role": "user", "content": "fail"}]))
        left = run.chat("render", [{"role": "user", "content": "ok"}])
        next(left)
        left.close()
        self.assertEqual([c[2] for c in self.calls()], ["ok", "failed", "stopped"])
        self.assertEqual(self.calls()[0][4:], (200, 100))

    def test_a_chat_logs_each_task_and_the_checks_from_the_background(self):
        self.records.settings.save(correct="end", chat_level="beginner")
        s = self.chat()
        list(s.open())
        list(s.turn("I goes home.", voice=False))
        list(s.turn("What do you mean?", voice=False))
        list(s.review().corrections)
        self.assertEqual([c[0] for c in self.calls()].count("check"), 2)
        self.assertEqual({c[0] for c in self.calls()}, {"open", "translate_line", "reply", "easier", "check",
                                                         "explain", "extract"})
        stats = {c.task: c for c in self.records.stats.tech().calls}
        self.assertEqual((stats["check"].n, stats["check"].failed), (2, 0))


if __name__ == "__main__":
    unittest.main()

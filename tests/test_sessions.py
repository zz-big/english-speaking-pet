"""The sessions on their own, with no interface: what each feature's flow does, as any interface would drive it."""
import tempfile
import types
import unittest
from pathlib import Path

from pet.adapters.store import Database
from pet.core.ports import ModelError
from pet.core.rules import FINE, MISHEARD
from pet.sessions.exercises import EXERCISES, base
from pet.sessions.exercises.say import Said
from pet.sessions.factory import Sessions
from pet.sessions.rounds import Round
from test_core import Book


def models(reply=("Hi! ", "How was your day?"), fail=()):
    """Models that answer every kind of request; kinds named in `fail` raise ModelError instead."""
    def ask(system, user, schema, max_tokens=200):
        required = set(schema["required"])
        for kind in fail:
            if kind in required:
                raise ModelError("down")
        if "has_error" in required:
            return {"has_error": "goes" in user, "corrected": user.replace("goes", "go")}
        if "reason_zh" in required:
            return {"reason_zh": "主语和动词要一致。", "translation_zh": "我回家。"}
        if "verdict" in required:
            return {"problem_zh": "", "verdict": "wrong", "better": ""}
        return {"zh": f"<{user}>"}

    def chat(messages, max_tokens=90):
        if "chat" in fail:
            raise ModelError("down")
        return iter(reply)
    return types.SimpleNamespace(ensure=lambda: None, ask=ask, chat=chat)


class SessionCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        Book(Path(tmp.name) / "content.db")
        self.db = Database(Path(tmp.name) / "user.db", Path(tmp.name) / "content.db")
        self.records = self.db.records()
        self.records.settings.save(deck="daily")

    def q(self, sql, *args):
        return [tuple(r) for r in self.db.conn.execute(sql, args)]

    def chat(self, **kw):
        s = Sessions(self.records, models(**kw)).chatting()
        self.addCleanup(s.close)
        return s


class Chatting(SessionCase):
    def kinds(self, events):
        return [(e.kind, e.text) for e in events]

    def test_a_beginner_turn_in_order(self):
        self.records.settings.save(chat_level="beginner", correct="now")
        self.records.progress.set_step("w:aterm0", "done")
        s = self.chat()
        self.assertEqual(self.kinds(s.open()), [("reply", ""), ("sentence", "Hi!"), ("sentence", "How was your day?"),
                                                ("done", ""), ("chinese", "<Hi! How was your day?>")])
        self.assertEqual(self.kinds(s.turn("I goes aterm0 home.", voice=True, asr_ms=5, started=0.0)),
                         [("used", "aterm0"), ("reply", ""), ("sentence", "Hi!"), ("sentence", "How was your day?"),
                          ("done", ""), ("chinese", "<Hi! How was your day?>"), ("better", "I go aterm0 home.")])
        self.assertEqual(self.q("SELECT exercise, skill FROM review"), [("chat", "say")])
        self.assertEqual(self.q("SELECT kind, heard FROM turn"), [("chat", "I goes aterm0 home.")])

    def test_the_last_chinese_comes_once_answered(self):
        self.records.settings.save(chat_level="intermediate")
        s = self.chat()
        self.assertNotIn("chinese", [e.kind for e in s.open()])  # made in the background meanwhile
        self.assertEqual(self.kinds(s.turn("Fine.", voice=False))[0], ("chinese", "<Hi! How was your day?>"))

    def test_an_empty_answer_is_replaced(self):
        s = self.chat(reply=())
        self.assertIn(("done", "Sorry, could you say that again?"), self.kinds(s.open()))

    def test_a_failed_turn_leaves_the_talk_as_it_was(self):
        s = self.chat(fail=("chat",))
        s.messages = [{"role": "assistant", "content": "How was your day?"}]
        self.assertEqual(self.kinds(s.turn("It was good", voice=False)), [("reply", ""), ("failed", "")])
        self.assertEqual(len(s.messages), 1)
        self.assertEqual((s.said, self.q("SELECT COUNT(*) FROM turn")), ([], [(0,)]))

    def test_review_explains_and_keeps_a_useful_correction(self):
        self.records.settings.save(correct="end")
        s = self.chat()
        s.messages = [{"role": "assistant", "content": "Hi!"}]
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

    def test_review_without_explanations_or_corrections(self):
        self.records.settings.save(correct="end")
        s = self.chat(fail=("reason_zh",))
        s.messages = [{"role": "assistant", "content": "Hi!"}]
        list(s.turn("I goes home.", voice=False))
        c, = list(s.review().corrections)
        self.assertIsNone(c.reason)
        self.records.settings.save(correct="off")
        self.assertIsNone(self.chat().review())


class Objections(SessionCase):
    def test_translation_heard_wrong(self):
        t = Sessions(self.records, models()).translating(to_english=True)
        q = t.questions[0]
        t.heard("This is sentence nought", 5)
        v = t.judge(q, "This is sentence nought")
        self.assertTrue(t.record(q, v, "This is sentence nought", MISHEARD, 1.0))
        self.assertFalse(t.record(q, v, "A cat.", None, 1.0))
        self.assertEqual((t.done, t.right), (2, 1))
        self.assertEqual(self.q("SELECT misheard FROM turn"), [(1,)])

    def test_spoken_answer_settled(self):
        r = Round(self.records, EXERCISES["say"], [], "review", models=models())
        r.heard("I like it", 5)
        self.assertIs(r.settle(Said("wrong"), FINE), base.RIGHT)
        self.assertEqual(self.q("SELECT misheard FROM turn"), [(0,)])
        r.heard("I like it", 5)
        self.assertIs(r.settle(Said("wrong")), base.MISSED)
        self.assertIs(r.settle(Said("unjudged")), base.UNJUDGED)
        r.heard("I like it", 5)
        self.assertIs(r.settle(Said("none"), MISHEARD), base.MISSED)  # nothing said: nothing to dispute
        self.assertEqual(self.q("SELECT misheard FROM turn ORDER BY id"), [(0,), (0,), (1,)])


if __name__ == "__main__":
    unittest.main()

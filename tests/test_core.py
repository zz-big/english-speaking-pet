"""Text and the rules of memory."""
import datetime as dt
import unittest

from pet.agent.chat import sentences
from pet.core import memory as core_memory
from pet.core.clock import FixedClock
from pet.core.model import Item, Memory, Settings
from pet.core.text import contains, printable, same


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


if __name__ == "__main__":
    unittest.main()

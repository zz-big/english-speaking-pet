"""Studying, testing and chatting through the terminal, on real records."""
import contextlib
import datetime as dt
import sqlite3
import types
import unittest
from unittest import mock

from pet import wording
from pet.agent.runtime import Runner
from pet.cli import drill, exercises, ui
from pet.cli.chat import Chat
from pet.core import rules
from pet.core.agenda import Agenda
from pet.core.ports import Heard, ModelError
from pet.core.rules import DONE, Objection
from pet.sessions.background import Inline
from pet.sessions.checking import Checker, LearnerLine
from pet.sessions.conversation import Conversation
from pet.sessions.desk import Desk
from pet.sessions.exercises import EXERCISES, base, choose
from pet.sessions.rounds import Round
from pet.voice.audio import SayVoice
from support import Sessions, StoreCase, answered, spoken, to_translate


class Practice(StoreCase):
    """The learner answers by reading the screen."""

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
        self.assertEqual(self.records.progress.log(item, answered("fill", 2, 0, skill="recall_en", slips=2)), "hard")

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
        self.records.progress.log("w:aterm0", answered("fill", skill="recall_en"))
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
        c.session.conversation = Conversation().replied("What is this?")
        self.assertEqual([t.en for t in c.session.targets], ["This is sentence0"])
        with mock.patch("builtins.print"):
            c.turn("Well, this is sentence 0 I think", spoken("Well, this is sentence 0 I think"))
            c.turn("This is sentence0", spoken("This is sentence0"))
        c.session.end()
        c.session.close()
        self.assertEqual(c.session.conversation.used, {"s:this is sentence0"})
        self.assertEqual(self.q("SELECT exercise, skill, grade FROM review"), [("chat", "say", "good")])

    def test_a_word_target_is_the_word_in_any_form(self):
        self.records.progress.set_step("w:aterm0", "fill")
        with contextlib.closing(sqlite3.connect(self.content)) as library, library:  # as the build script would
            library.execute("UPDATE entry SET forms = 'aterms|atermed' WHERE id = 'w:aterm0'")
        models = types.SimpleNamespace(chat=lambda m, max_tokens=90: iter(["Nice."]), ask=lambda *a, **k: {"zh": "好"},
                                       ensure=lambda: None)
        ear = None
        c = Chat(Sessions(self.records, models), ear, SayVoice(mute=True))
        c.session.conversation = Conversation().replied("What is this?")
        self.assertEqual([(t.en, t.forms) for t in c.session.targets], [("aterm0", ("aterms", "atermed"))])
        with mock.patch("builtins.print"):
            c.turn("Yesterday I atermed it twice", spoken("Yesterday I atermed it twice"))
        c.session.close()
        self.assertEqual(c.session.conversation.used, {"w:aterm0"})

    def test_previous_line_in_chinese_after_answering(self):
        self.records.settings.save(chat_level="intermediate")  # beginners get it at once instead
        models = types.SimpleNamespace(chat=lambda m, max_tokens=90: iter(["How was your day?"]),
                                       ask=lambda system, text, *_: {"zh": f"<{to_translate(text)}>"},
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
             mock.patch.dict(wording.EXERCISE_TITLES, {"echo": ("Echo", "")}), \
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

    def failing_models(self):
        def fail(*a, **k):
            raise ModelError("down")
        return types.SimpleNamespace(ask=fail, chat=fail, ensure=lambda: None)

    def test_failed_reply_leaves_the_talk_as_it_was(self):
        c = Chat(Sessions(self.records, self.failing_models()), None, SayVoice(mute=True))
        c.session.conversation = Conversation().replied("How was your day?")
        with mock.patch("builtins.print"):
            self.assertFalse(c.turn("It was good"))
        self.assertEqual(len(c.session.conversation.lines), 1)
        self.assertEqual(c.session.said, [])

    def test_failed_check_finds_nothing(self):
        checker = Checker(Runner(self.failing_models()), self.records.turns, Inline(), "now")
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

    def test_a_word_is_said_in_chat_not_in_practice(self):
        unseen = Agenda.of(self.records).more(50)
        word, sentence = (next(i for i in unseen if i.kind == kind) for kind in ("word", "sentence"))
        for i in (word, sentence):
            self.records.progress.set_step(i.id, DONE)
        self.assertEqual([i.id for i in Agenda.of(self.records).today().say], [sentence.id])
        self.assertEqual({p.id for p in Agenda.of(self.records).chat_targets()}, {word.id, sentence.id})


if __name__ == "__main__":
    unittest.main()

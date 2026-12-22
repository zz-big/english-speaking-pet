"""Spec tables for the app's states and enumerations: change a value and its table together."""
import ast
from dataclasses import replace
import re
import datetime as dt
import types
import typing
import unittest
from pathlib import Path

from pet import wording
from pet.storage.fsrs import GRADES
from pet.cli import answer as cli_answer
from pet.cli import chat as cli_chat
from pet.cli import exercises as cli_exercises
from pet.cli import screens
from pet.texts import Articles, Chat, Exercises, Summary, Translate
from pet.core import coach, context, profile, rules
from pet.core.clock import FixedClock
from pet.core.model import CallOutcome
from pet.core.ports import Problem
from pet.core.rules import Grade, Judged, Objection, Rating, Result, Skill, Step, Task, Vote, steps_in_order
from pet.core.model import ARTICLE_VIEWS, Article, Sentence, Settings, Term, Today
from pet.core.text import language
from pet.sessions import settings
from pet.sessions.articles import Reading, RenderKind
from pet.sessions import chat
from pet.sessions.conversation import Conversation
from pet.sessions.exercises import EXERCISES, MISSED, RIGHT
from pet.sessions.exercises.base import slips_for
from pet.sessions.exercises.flash import Flash
from pet.sessions.exercises.say import Say
from pet.sessions.rounds import RoundKind
from pet.sessions.judging import Verdict
from pet.sessions.translate import Translating
from pet.sessions.views import Studied

PET = Path(__file__).resolve().parent.parent / "pet"


def members(path, enum):
    """Members of `enum` named in a file, as `Enum.MEMBER`."""
    return {enum[n.attr] for n in ast.walk(ast.parse((PET / path).read_text()))
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == enum.__name__}


class Learning(unittest.TestCase):
    def test_grades(self):
        table = {  # (mistakes, hints, slips): grade
            (0, 0, 1): "good", (1, 0, 1): "hard", (0, 1, 1): "hard", (1, 1, 1): "again", (2, 0, 1): "again",
            (2, 0, 2): "hard", (3, 0, 2): "again",
        }
        for (mistakes, hints, slips), grade in table.items():
            self.assertEqual(rules.grade_of(mistakes, hints, slips), grade, (mistakes, hints, slips))
        self.assertEqual(tuple(Grade), ("good", "hard", "again"))
        self.assertEqual(set(GRADES), set(Grade))

    def test_learning_paths(self):
        self.assertEqual(rules.PATHS, {"word": ("flash", "fill"),
                                       "sentence": ("flash", "choose", "order", "fill", "say")})
        table = {  # (kind, step): next step
            ("word", "flash"): "fill", ("word", "fill"): "done",
            ("sentence", "flash"): "choose", ("sentence", "choose"): "order", ("sentence", "order"): "fill",
            ("sentence", "fill"): "say", ("sentence", "say"): "done",
        }
        for (kind, step), after in table.items():
            self.assertEqual(rules.next_step(kind, step), after, (kind, step))
        self.assertEqual(rules.path("mine"), rules.PATHS["sentence"])
        self.assertEqual(tuple(Step), ("new", "flash", "choose", "order", "fill", "say", "done", "known"))
        self.assertEqual((rules.NEW, rules.DONE, rules.STUDY, rules.KNOWN), ("new", "done", "flash", "known"))
        self.assertEqual(rules.steps_in_order(), ["flash", "choose", "order", "fill", "say"])

    def test_exercises(self):
        table = {  # name: (reviews, rank, skill, needs_voice, study)
            "flash": (True, 0, "recall_zh", False, True),
            "choose": (False, 0, "recall_zh", False, False),
            "order": (False, 0, None, False, False),
            "fill": (True, 1, "recall_en", False, False),
            "say": (True, 2, "say", True, False),
        }
        self.assertEqual({name: (e.reviews, e.rank, e.skill, e.needs_voice, e.study) for name, e in EXERCISES.items()},
                         table)
        self.assertEqual(tuple(Skill), ("recall_zh", "recall_en", "say"))
        self.assertEqual(set(cli_exercises.VIEWS), set(EXERCISES))
        self.assertEqual(set(wording.EXERCISE_TITLES), set(EXERCISES))
        self.assertLessEqual(set(steps_in_order()), set(EXERCISES))  # every step on a path has its exercise

    def test_slips_allowed(self):
        table = {1: 1, 4: 1, 9: 1, 10: 2, 14: 2, 15: 3}  # letters to write: mistakes still counted as remembered
        self.assertEqual({n: slips_for(n) for n in table}, table)

    def test_round_kinds(self):
        table = {"study", "study_review", "learn", "review", "one"}
        self.assertEqual(set(RoundKind), table)
        self.assertEqual(members("sessions/study.py", RoundKind) | members("sessions/test.py", RoundKind), table)

    def test_memory_buckets(self):
        self.assertEqual([rules.often_forgotten(n) for n in (0, 2, 3)], [False, False, True])
        self.assertEqual(tuple(rules.Strength), ("strong", "learning", "fading", "weak"))

    def test_card_ratings(self):
        table = {"knew": "good", "unsure": "hard", "forgot": "again", "known": "known", "reported": "reported"}
        self.assertEqual(set(Rating), set(table))
        self.assertEqual({r: (lambda g: getattr(g, "grade", g))(Flash().grade(None, Rating(r))) for r in table}, table)
        self.assertEqual(cli_exercises.RATINGS, {"1": "knew", "2": "unsure", "3": "forgot", "report": "reported",
                                                 "known": "known"})


class Judging(unittest.TestCase):
    def test_objections(self):
        self.assertEqual(tuple(Objection), ("misheard", "fine"))
        self.assertEqual(cli_answer.OBJECTIONS, {"q": "misheard", "w": "fine"})

    def test_a_letter_means_one_thing_on_every_page(self):
        meanings = {  # letter: what it does, whatever the page
            "q": {Exercises.misheard, Summary.misheard, Chat.undo},  # it heard wrong
            "w": {Exercises.mine_ok, Summary.fine},  # I was right
            "e": {Translate.type, Chat.type},
            "r": {Chat.hint},
            "a": {Exercises.show_answer, Chat.translate, Articles.view},  # look
        }
        bars = [*screens.KEYS.values(), screens.READING_KEYS, screens.article_actions(True, False),
                *(screens.translate_keys(*a) for a in ((True, False), (False, False), (True, True))),
                screens.translated_keys(True, True)]
        letters = {(k, v) for bar in bars for k, v in bar.items() if len(k) == 1 and k.isalpha()}
        self.assertEqual({k for k, _ in letters}, set(meanings))
        for k, label in letters:
            self.assertIn(label, meanings[k], k)

    def test_spoken_answer_outcomes(self):
        misheard, fine = (replace(RIGHT, objection=o) for o in Objection)  # right, as the learner overruled
        table = {  # (verdict, objection): outcome
            ("right", None): RIGHT, ("also_right", None): RIGHT,
            ("wrong", None): MISSED, ("wrong", "misheard"): misheard, ("wrong", "fine"): fine,
            ("unjudged", None): rules.Result.UNJUDGED, ("unjudged", "misheard"): misheard, ("unjudged", "fine"): fine,
            ("none", None): MISSED, ("none", "misheard"): MISSED, ("none", "fine"): MISSED,
        }
        self.assertEqual(set(Judged), {v for v, _ in table})
        for (verdict, objection), outcome in table.items():
            self.assertEqual(Say().grade(None, Verdict(Judged(verdict)), objection), outcome, (verdict, objection))

    def test_what_the_model_says_of_an_answer(self):
        from pet.agent.judge import Mark
        self.assertEqual(tuple(Mark), ("right", "minor", "wrong"))

    def test_translation_counts_right(self):
        table = {  # (verdict, something said, objection): counts as right
            ("right", True, None): True, ("wrong", True, None): False, ("unjudged", True, None): False,
            ("wrong", True, "misheard"): True, ("wrong", True, "fine"): True, ("unjudged", True, "fine"): True,
            ("wrong", False, "fine"): False,
        }
        desk = types.SimpleNamespace(turns=None, progress=types.SimpleNamespace(log=lambda *a, **k: None))
        t = Translating(None, desk, types.SimpleNamespace(translations=lambda n: []), to_english=True)
        q = types.SimpleNamespace(entry_id="s:x")
        for (verdict, said, objection), ok in table.items():
            self.assertIs(t.record(q, Verdict(Judged(verdict)), "x" if said else None, objection), ok,
                          (verdict, said, objection))


class Settled(unittest.TestCase):
    def test_setting_values(self):
        self.assertEqual(Settings(), Settings(deck="", chat_level=rules.Level.INTERMEDIATE, speed=rules.Speed.AUTO,
                                              correct=rules.Timing.END, new_per_day=30, silent=True, llm_model="",
                                              asr_model="", remind_every=30, pet_name="Taotao", coat=rules.Coat.AUTO,
                                              theme=rules.Theme.AUTO, pet_size=rules.PetSize.MEDIUM,
                                              liveliness=rules.Liveliness.NORMAL, pet_at=""))
        self.assertEqual(tuple(rules.Level), ("beginner", "intermediate", "advanced"))
        self.assertEqual(settings.SPEEDS, ("slow", "normal", "fast", "auto"))
        self.assertEqual(settings.TIMINGS, ("end", "now", "off"))
        self.assertEqual(settings.COATS, ("black", "white", "auto"))
        self.assertEqual(settings.THEMES, ("auto", "light", "dark"))
        self.assertEqual(settings.PET_SIZES, ("small", "medium", "large"))
        self.assertEqual(settings.LIVELINESS, ("calm", "normal", "lively"))
        self.assertEqual(tuple(rules.DecisionKind), ("yes", "no", "forget"))
        self.assertEqual(tuple(rules.Language), ("en", "zh"))
        self.assertEqual(tuple(rules.ArticleView), ("both", "en", "zh"))
        self.assertEqual(tuple(rules.DayStep), ("study", "test", "translate", "chat"))
        self.assertEqual(tuple(rules.Greeting), ("morning", "quick", "evening", "go_on", "chat", "more"))
        self.assertEqual((settings.PER_DAY, settings.MOST_PER_DAY), (("10", "20", "30"), 200))
        self.assertEqual(settings.LONGEST_NAME, 12)
        self.assertEqual(settings.VOICES, (False, True))
        self.assertEqual(settings.REMINDERS, (30, 10, 0))
        self.assertEqual(tuple(rules.Backend), ("auto", "CUDA", "Metal", "Vulkan", "CPU"))
        self.assertEqual(tuple(rules.ModelKind), ("llm", "asr"))
        self.assertEqual(tuple(rules.AsrApi), ("chat", "transcriptions"))
        table = {  # level: (speed when the speed setting is auto, most common rank of unstudied translations)
            "beginner": ("slow", 2000), "intermediate": ("normal", 5000), "advanced": ("fast", 20000),
        }
        self.assertEqual({k: (v.speed, v.translate_rank) for k, v in rules.CHAT_LEVELS.items()}, table)
        self.assertEqual(settings.LEVELS, tuple(table))
        from pet.agent.chat import LEVELS
        self.assertEqual(tuple(LEVELS), tuple(table))

    def test_article_views_cycle(self):
        self.assertEqual(ARTICLE_VIEWS, ("both", "en", "zh"))
        kept = []
        reading = Reading(types.SimpleNamespace(set_view=lambda i, v: kept.append(v)))
        table = {"both": "en", "en": "zh", "zh": "both"}
        for view, after in table.items():
            self.assertEqual(reading.next_view(Article(1, "t", "en", "", view=view)), after)
        self.assertEqual(kept, list(table.values()))

    def test_what_adding_a_word_would_do(self):
        self.assertEqual(tuple(Studied), ("addable", "waiting", "studying"))
        self.assertEqual(tuple(Articles.studied), tuple(Studied))

    def test_article_languages(self):
        table = {"I agree.": "en", "我同意。": "zh", "我们 need IELTS 口语": "zh",
                 "an English text with 一个 word": "en", "": "en", "123": "en"}
        for text, lang in table.items():
            self.assertEqual(language(text), lang, text)


class Events(unittest.TestCase):
    def test_chat_events_are_all_shown(self):
        table = ("Chinese", "Used", "Reply", "Sentence", "Done", "Failed", "Better")  # in the order shown
        self.assertEqual(tuple(e.__name__ for e in typing.get_args(chat.Event)), table)
        for ui in ("cli", "desktop"):
            tree = ast.parse((PET / ui / "chat.py").read_text())
            shown = {n.cls.id for n in ast.walk(tree) if isinstance(n, ast.MatchClass)}
            self.assertEqual(shown, set(table), ui)

    def test_listening_problems_are_all_shown(self):
        table = {"no_model", "no_microphone", "not_heard"}
        self.assertEqual(set(Problem), table)
        self.assertEqual(members("voice/ear.py", Problem), table)
        self.assertEqual(members("cli/ear.py", Problem), table)
        self.assertEqual(members("desktop/ear.py", Problem), table)

    def test_article_translation_steps(self):
        table = {"piece", "done", "failed"}
        self.assertEqual(set(RenderKind), table)
        self.assertEqual(members("sessions/articles.py", RenderKind), table)


class Talking(unittest.TestCase):
    """The talk as the model sees it, a value: each step gives a new one."""

    def talk(self, *turns, notes=False):
        t = Conversation().replied("Hi!")
        for said in turns:
            t = t.said(said, [said[:1]]).replied("Nice.")
        return t.noted("notes", 3, t.lines[:3]) if notes else t

    def test_taking_a_turn_back(self):
        table = [  # (turns before, turns after it, notes written over the first 3 lines): (lines, folded, used)
            ((), ("a",), False, (1, 0, set())),
            (("a",), ("b",), False, (3, 0, {"a"})),
            (("a",), ("b",), True, (3, 3, {"a"})),  # the notes hold none of the lines taken back: kept
            ((), ("a",), True, (1, 0, set())),  # they hold a line taken back: written again later
        ]
        for before, after, notes, (lines, folded, used) in table:
            start = self.talk(*before)
            now = self.talk(*before, *after, notes=notes)
            back = now.taken_back(start)
            self.assertEqual((len(back.lines), back.folded, set(back.used)), (lines, folded, used),
                             (before, after, notes))
            self.assertEqual(back.notes, "notes" if folded else "")

    def test_notes_land_only_on_the_lines_they_were_written_for(self):
        t = self.talk("a", "b")
        basis = t.lines[:3]
        self.assertEqual(t.noted("n", 3, basis).folded, 3)
        changed = self.talk("x", "b")
        self.assertEqual(changed.noted("n", 3, basis), changed)  # taken back and said again meanwhile

    def test_lines_are_never_changed(self):
        t = self.talk("a")
        later = t.said("b")
        self.assertEqual(len(t.lines), 3)
        self.assertIs(later.lines[1], t.lines[1])


class Context(unittest.TestCase):
    """What goes along with each model call: budgets in estimated tokens."""

    def test_tokens(self):
        for text, n in {"": 0, "Hi": 1, "Hello there": 3, "我很好": 3, "我很好。OK": 5}.items():
            self.assertEqual(context.tokens(text), n, text)

    def test_folding_the_talk(self):
        line = {"role": "user", "content": "x" * 384}  # 100 tokens with the template's
        table = {  # lines: (folded into the notes, sent while the notes are being written)
            4: (0, 4), 12: (0, 12), 13: (7, 12), 20: (14, 12),
        }
        for n, (folded, sent) in table.items():
            talk = [line] * n
            self.assertEqual((context.to_fold(talk), len(context.fit(talk))), (folded, sent), n)
        self.assertEqual(context.to_fold([{"role": "user", "content": "x" * 4000}] * 7), 1)  # newest 6 always stay
        self.assertEqual(len(context.fit([{"role": "user", "content": "x" * 9000}])), 1)  # the newest line always goes

    def test_glossary_for_a_paragraph(self):
        terms = [Term("AI", "人工智能"), Term("OpenAI", "OpenAI"), Term("李华", "Li Hua"), Term("agent", "智能体")]
        table = {
            "OpenAI said AI agents are coming.": ["AI", "OpenAI"],  # word by word: agent is not agents
            "He said it again.": [],  # "said" holds the letters of AI, not the word
            "李华在北京。": ["李华"],
        }
        for source, chosen in table.items():
            self.assertEqual([t.source for t in context.glossary_for(source, terms)], chosen, source)
        self.assertEqual(context.glossary_for("AI and OpenAI", terms, budget=10), [Term("AI", "人工智能")])


class Planning(unittest.TestCase):
    """What to do next and what to practise, worked out again each time from the learning records."""

    def test_next_step(self):
        item = types.SimpleNamespace(id="w:a")
        table = [  # (today, silent, translated, chatted): next
            ((Today(new=(item,)), False, 0, 0), "study"),
            ((Today(recall_zh=(item,)), False, 10, 3), "study"),
            ((Today(recall_en=(item,)), False, 0, 0), "test"),
            ((Today(say=(item,)), True, 0, 0), "translate"),  # saying aloud waits while silent
            ((Today(), False, 9, 0), "translate"),
            ((Today(), False, 10, 0), "chat"),
            ((Today(), False, 10, 4), "chat"),
            ((Today(), False, 10, 5), None),
        ]
        for args, expected in table:
            self.assertEqual(coach.next_step(*args), expected, args)

    def test_tests_split_into_writing_and_saying(self):
        a, b, c = (types.SimpleNamespace(id=f"w:{x}") for x in "abc")
        table = [  # today: (to write, to say, tests aloud, tests silent)
            (Today(untested=(a,), recall_en=(b,)), (2, 0, 2, 2)),
            (Today(untested=(a,), say=(a, b, c)), (1, 2, 3, 1)),  # one waiting for both counts once, as writing
            (Today(say=(b, c)), (0, 2, 2, 0)),
        ]
        for today, counts in table:
            self.assertEqual((today.to_write(), today.to_say(), today.tests(False), today.tests(True)), counts, today)

    def test_new_entries_left_today(self):
        table = {(10, 0): 10, (10, 4): 6, (10, 10): 0, (10, 13): 0}  # (per day, learned today): still to learn
        self.assertEqual({k: coach.new_today(*k) for k in table}, table)

    def test_what_practice_asks_to_say(self):
        word, sentence, mine, other = (types.SimpleNamespace(id=k, kind=k) for k in ("word", "sentence", "mine", "x"))
        table = [  # (due to say, never said): said in practice
            (([sentence], [mine]), ["sentence", "mine"]),  # due first
            (([], [word, sentence]), ["sentence"]),  # a word is said only in chat
            (([other], []), ["x"]),  # an unknown kind takes a sentence's path
        ]
        for (due, never), said in table:
            self.assertEqual([i.id for i in coach.to_say(due, never)], said, (due, never))

    def test_translations_missed_first_each_sentence_once(self):
        s = [Sentence(f"w:{n}", f"Sentence {n}.", "") for n in range(12)]
        self.assertEqual([x.entry_id for x in coach.translations([s[3]], [s[3], s[5]], s, 10)],
                         ["w:3", "w:5", "w:0", "w:1", "w:2", "w:4", "w:6", "w:7", "w:8", "w:9"])
        missed = s[6:11]  # five missed: three come back, the rest of the round is new
        self.assertEqual([x.entry_id for x in coach.translations(missed, [], s, 10)],
                         ["w:6", "w:7", "w:8", "w:0", "w:1", "w:2", "w:3", "w:4", "w:5", "w:9"])

    def test_chat_targets(self):
        table = [  # (to say, at risk, recent): targets
            ((["a", "b"], ["b", "c"], ["d", "e", "f"]), ["a", "b", "c", "d", "e"]),
            (([], [], ["d"]), ["d"]),
            ((list("abcdefg"), ["x"], []), list("abcde")),
        ]
        for groups, expected in table:
            self.assertEqual(coach.chat_targets(*groups), expected, groups)

    def test_topic(self):
        def f(slot, value):
            return profile.Fact(slot, value, "", "", 1)
        exam, job, hobby = f("event", "English exam"), f("job", "nurse"), f("hobby", "cooking")
        table = [  # (facts in use, opened with lately, latest first): topic
            (([exam, job, hobby], []), exam),
            (([exam, job, hobby], [("event", "exam")]), job),
            (([exam, job, hobby], [("job", "nurse"), ("event", "English exam")]), hobby),
            (([exam, job], [("hobby", "cooking"), ("job", "nurse"), ("event", "English exam")]), None),
            (([exam, job], [("hobby", "x"), ("hobby", "y"), ("hobby", "z"), ("event", "English exam")]), exam),
            (([], []), None),
        ]
        for (facts, recent), expected in table:
            self.assertEqual(coach.topic(facts, recent), expected, recent)

    def test_lines_that_can_open_a_later_chat(self):
        table = {"I go to the park with my sister.": True, "Very busy, my boss change the plan again.": True,
                 "Fine.": False, "I like it.": False, "What is your name, my friend?": False,
                 "The weather is very good today.": False, "I do not know what to say.": False,
                 "I want to say 你好 to my friend.": False, "I was sick and stayed at home.": False,
                 "My salary is not very high.": False, "I think " + "very " * 40: False}
        for text, expected in table.items():
            self.assertEqual(coach.tells(text), expected, text)

    def test_focus(self):
        table = [  # error kinds, most frequent first: focus
            ([("word_choice", 6), ("tense", 3), ("article", 2)], "tense"),
            ([("tense", 1)], None),
            ([("other", 4), ("word_order", 3)], None),
            ([], None),
        ]
        for kinds, expected in table:
            self.assertEqual(coach.focus_kind(kinds), expected, kinds)
        self.assertTrue(set(coach.FOCUSABLE) <= set(rules.ERROR_KINDS))
        from pet.agent.chat import FOCUS_ON
        self.assertEqual(tuple(FOCUS_ON), coach.FOCUSABLE)


class Remembering(unittest.TestCase):
    """What the app knows about the learner, rebuilt from what they said and what they answered."""

    def test_merge(self):
        def o(i, slot, value, status="now"):
            return profile.Observation(i, dt.datetime(2026, 12, i, 10, tzinfo=dt.timezone.utc), slot, value, status)
        yes, no = (lambda i: profile.Decision("yes", i)), (lambda i: profile.Decision("no", i))

        def gone(slot, value):
            return profile.Decision("forget", None, slot, value)
        table = [  # (observations, decisions): (facts as slot=value×times, waiting as slot: old -> new)
            (([o(1, "job", "sales"), o(2, "hobby", "cooking")], []), (["job=sales×1", "hobby=cooking×1"], [])),
            (([o(1, "hobby", "cooking"), o(2, "hobby", "cook")], []), (["hobby=cooking×2"], [])),
            (([o(1, "hobby", "cooking"), o(2, "hobby", "running")], []), (["hobby=cooking×1", "hobby=running×1"], [])),
            (([o(1, "job", "sales"), o(2, "job", "product manager")], []),
             (["job=sales×1"], ["job: sales -> product manager"])),
            (([o(1, "job", "sales"), o(2, "job", "product manager")], [yes(2)]), (["job=product manager×1"], [])),
            (([o(1, "job", "sales"), o(2, "job", "product manager")], [no(2)]), (["job=sales×1"], [])),
            (([o(1, "city", "Shanghai"), o(2, "city", "Hangzhou"), o(3, "city", "Hangzhou")], []),
             (["city=Shanghai×1"], ["city: Shanghai -> Hangzhou"])),
            (([o(1, "hobby", "cooking"), o(2, "hobby", "cook", "ended")], []),
             (["hobby=cooking×1"], ["hobby: cooking -> (ended)"])),
            (([o(1, "hobby", "cooking"), o(2, "hobby", "cook", "ended")], [yes(2)]), ([], [])),
            (([o(1, "hobby", "cooking"), o(2, "hobby", "cooking", "ended"), o(3, "hobby", "cooking")], []),
             (["hobby=cooking×2"], ["hobby: cooking -> (ended)"])),
            (([o(1, "event", "job interview"), o(2, "event", "interview", "ended")], [yes(2)]), ([], [])),
            (([o(1, "hobby", "golf", "ended")], []), ([], [])),
            (([o(1, "hobby", "cooking"), o(2, "hobby", "cooking")],
              [gone("hobby", "cook")]), ([], [])),
            (([o(1, "city", "Shanghai"), o(2, "city", "Beijing"), o(3, "city", "Beijing")], [no(3)]),
             (["city=Shanghai×1"], [])),  # said twice in one chat, answered once
            (([o(1, "city", "Shanghai"), o(2, "city", "Beijing"), o(3, "city", "Beijing")], [yes(3)]),
             (["city=Beijing×1"], [])),
            (([o(1, "job", "teacher"), o(2, "job", "sales")], [yes(2), gone("job", "sales")]),
             ([], [])),  # what was replaced does not come back
            (([o(1, "job", "sales"), o(2, "job", "nurse")], [gone("job", "sales")]),
             (["job=nurse×1"], [])),  # nothing left to replace
            (([o(1, "job", "sales"), o(2, "job", "nurse"), o(3, "job", "sales")], [yes(2), gone("job", "sales")]),
             (["job=nurse×1"], [])),  # a forgotten value is not asked about again
            (([o(1, "job", "IT"), o(2, "job", "IT")], []), (["job=IT×2"], [])),
            (([o(1, "hobby", "Go"), o(2, "hobby", "go")], []), (["hobby=Go×2"], [])),
        ]
        for (observations, decisions), (facts, waiting) in table:
            got, pending = profile.merge(observations, decisions)
            changes = [f"{p.fact.slot}: {p.fact.value} -> "
                       + (p.observation.value if p.observation.status == "now" else "(ended)") for p in pending]
            self.assertEqual(([f"{f.slot}={f.value}×{f.times}" for f in got], changes), (facts, waiting),
                             observations)

    def test_what_is_brought_up(self):
        clock = FixedClock(dt.datetime(2026, 12, 19, 10, tzinfo=dt.timezone.utc))

        def f(slot, value, last="2026-12-18", date=""):
            at = dt.datetime.fromisoformat(last + "T10:00:00+00:00")
            return profile.Fact(slot, value, at, at, 1, date)
        facts = [f("hobby", "cooking"), f("job", "sales", "2026-09-01"), f("job", "nurse", "2026-08-01"),
                 f("event", "exam", date="2026-12-18"), f("event", "trip", date="2026-12-17"),
                 f("event", "wedding", "2026-11-18"), f("event", "move", "2026-11-20"), f("city", "Wuhan")]
        self.assertEqual([x.value for x in profile.current(facts, clock)],
                         ["exam", "move", "Wuhan", "cooking"])  # sales: not mentioned for 109 days

    def test_a_weekday_is_the_next_one(self):
        from pet.agent.memory import on_weekday
        saturday = dt.date(2026, 12, 19)
        table = {
            "I have a job interview next Friday.": "2026-12-25",
            "My exam is on Monday.": "2026-12-21",
            "We fly on Saturday.": "2026-12-26",  # today is Saturday: the coming one
            "I have an exam tomorrow.": None,
            "Friday or Sunday, I don't know.": None,
        }
        for line, date in table.items():
            self.assertEqual(on_weekday(saturday, line), date, line)

    def test_every_slot_and_kind_has_words(self):
        from pet.agent.chat import KNOWN_AS
        from pet.texts import Memory
        self.assertEqual(tuple(Memory.slots), rules.SLOTS)
        self.assertEqual(tuple(KNOWN_AS), rules.SLOTS)
        self.assertEqual(sorted(profile.BROUGHT_UP), sorted(rules.SLOTS))
        self.assertEqual(tuple(Memory.kinds), rules.ERROR_KINDS)

    def test_slots_and_error_kinds(self):
        self.assertEqual(rules.SLOTS, ("job", "city", "family", "hobby", "goal", "event"))
        self.assertEqual(rules.SINGLE_SLOTS, ("job", "city"))
        self.assertEqual(tuple(rules.FactStatus), ("now", "ended"))
        self.assertEqual(tuple(rules.EntryKind), ("word", "sentence"))
        self.assertEqual(rules.ERROR_KINDS, ("tense", "agreement", "plural", "article", "verb_form", "preposition",
                                             "word_choice", "word_order", "other"))


class Stored(unittest.TestCase):
    """Values written to enum columns of user.db."""

    def used(self, enum, *layers):
        return set().union(*(members(p.relative_to(PET), enum) for layer in layers
                             for p in (PET / layer).rglob("*.py")))

    def logged_exercises(self):
        return set(EXERCISES) | self.used(rules.Activity, "sessions")

    def test_values_spelled_out_in_queries(self):
        """A value written into a query's text must still be one the app stores: a value renamed elsewhere would
        leave the query quietly finding nothing."""
        stored = {*Skill, *Grade, *Vote, *Objection, *self.logged_exercises(), *rules.TurnKind, *ARTICLE_VIEWS,
                  *rules.EntryKind}
        sqlite = {"table", "main"}
        spelled = set().union(*(re.findall(r"'([a-z_]+)'", n.value) for n in ast.walk(ast.parse(
            (PET / "storage/sql.py").read_text())) if isinstance(n, ast.Constant) and isinstance(n.value, str)))
        self.assertTrue(spelled)
        self.assertEqual(spelled - stored - sqlite, set())

    def test_review_exercise(self):
        self.assertEqual(tuple(rules.Activity), ("translate", "chat", "implied"))
        self.assertEqual(self.logged_exercises(), {"flash", "choose", "order", "fill", "say", "translate", "implied",
                                                   "chat"})

    def test_review_outcome(self):
        table = ("answered", "unjudged", "known", "reported")
        self.assertEqual(tuple(Result), table)
        written = set().union(*(members(p.relative_to(PET), Result) for p in (PET / "sessions").rglob("*.py")))
        self.assertEqual(written | {"answered"}, set(table))  # answered is what a log is unless it says otherwise

    def test_turn_kind(self):
        self.assertEqual(tuple(rules.TurnKind), ("chat", "drill", "translate"))
        self.assertEqual(self.used(rules.TurnKind, "sessions"), set(rules.TurnKind))

    def test_correction_vote(self):
        self.assertEqual(set(Vote), {"useful", "misheard", "unneeded"})
        self.assertEqual(set(cli_chat.VOTES.values()), set(Vote))

    def test_model_call_task(self):
        table = ("judge_to_en", "judge_to_zh", "open", "reply", "easier", "hint", "translate_line", "check", "explain",
                 "render", "extract", "summarize", "terms")
        self.assertEqual(tuple(Task), table)
        used = set().union(*(members(p.relative_to(PET), Task) for p in (PET / "agent").glob("*.py")))
        self.assertEqual(used, set(table))
        for p in (PET / "sessions").rglob("*.py"):  # a session asks for a task by its function, never by its name
            self.assertEqual(members(p.relative_to(PET), Task), set(), p)

    def test_model_call_outcome(self):
        table = {"ok", "malformed", "invalid", "failed", "stopped", "truncated"}
        self.assertEqual(set(CallOutcome), table)
        self.assertEqual(members("agent/runtime.py", CallOutcome), table)

    def test_own_entry_origin(self):
        self.assertEqual(tuple(rules.Origin), ("chat", "mine"))
        self.assertEqual(self.used(rules.Origin, "sessions"), {rules.Origin.CHAT})  # mine: older entries only


if __name__ == "__main__":
    unittest.main()

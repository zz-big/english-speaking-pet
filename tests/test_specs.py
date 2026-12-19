"""Spec tables for the app's states and enumerations: change a value and its table together."""
import ast
import types
import unittest
from pathlib import Path

from pet.storage.fsrs import GRADES
from pet.cli import answer as cli_answer
from pet.cli import chat as cli_chat
from pet.cli import exercises as cli_exercises
from pet.core import context, rules
from pet.core.model import ARTICLE_VIEWS, Article, Settings, Term
from pet.core.text import language
from pet.sessions import settings
from pet.sessions.articles import Reading
from pet.sessions.exercises import EXERCISES, MISSED, RIGHT, UNJUDGED
from pet.sessions.exercises.base import slips_for
from pet.sessions.exercises.flash import Flash
from pet.sessions.exercises.say import Said, Say
from pet.sessions.translate import Translating, Verdict

PET = Path(__file__).resolve().parent.parent / "pet"


def literals(path, test):
    """String constants in a file where `test(node)` returns the constant node to read."""
    found = set()
    for node in ast.walk(ast.parse((PET / path).read_text())):
        if (c := test(node)) is not None and isinstance(c, ast.Constant) and isinstance(c.value, str):
            found.add(c.value)
    return found


def call_arg(name, index):
    """The `index`th positional argument of calls to a function or method called `name`."""
    def test(node):
        if isinstance(node, ast.Call) and len(node.args) > index:
            f = node.func
            if (f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)) == name:
                return node.args[index]
        return None
    return test


def compared_with(attr):
    """The constant in comparisons like `x.attr == "..."`."""
    def test(node):
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Attribute) and node.left.attr == attr:
            return node.comparators[0]
        return None
    return test


class Learning(unittest.TestCase):
    def test_grades(self):
        table = {  # (mistakes, hints, slips): grade
            (0, 0, 1): "good", (1, 0, 1): "hard", (0, 1, 1): "hard", (1, 1, 1): "again", (2, 0, 1): "again",
            (2, 0, 2): "hard", (3, 0, 2): "again",
        }
        for (mistakes, hints, slips), grade in table.items():
            self.assertEqual(rules.grade_of(mistakes, hints, slips), grade, (mistakes, hints, slips))
        self.assertEqual(set(GRADES), {"good", "hard", "again"})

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
        self.assertEqual((rules.NEW, rules.DONE, rules.STUDY), ("new", "done", "flash"))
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
        self.assertEqual(rules.SKILLS, ("recall_zh", "recall_en", "say"))
        self.assertEqual(set(cli_exercises.VIEWS), set(EXERCISES))

    def test_slips_allowed(self):
        table = {1: 1, 4: 1, 9: 1, 10: 2, 14: 2, 15: 3}  # letters to write: mistakes still counted as remembered
        self.assertEqual({n: slips_for(n) for n in table}, table)

    def test_round_kinds(self):
        table = {"study", "study_review", "learn", "review", "one"}
        self.assertEqual(literals("sessions/study.py", call_arg("Cards", 2))
                         | literals("sessions/test.py", call_arg("Round", 3)), table)

    def test_memory_buckets(self):
        buckets = ast.parse((PET / "sessions/stats.py").read_text())
        found = next(n for n in ast.walk(buckets) if isinstance(n, ast.Dict) and n.keys
                     and getattr(n.keys[0], "value", None) == "strong")
        self.assertEqual([k.value for k in found.keys], ["strong", "learning", "fading", "weak"])

    def test_card_ratings(self):
        table = {"knew": "good", "unsure": "hard", "forgot": "again"}
        self.assertEqual({r: Flash.rate(r).grade for r in table}, table)
        self.assertEqual(cli_exercises.RATINGS, {"enter": "knew", "1": "knew", "2": "unsure", "3": "forgot"})


class Judging(unittest.TestCase):
    def test_objections(self):
        self.assertEqual((rules.MISHEARD, rules.FINE), ("misheard", "fine"))
        self.assertEqual(cli_answer.OBJECTIONS, {"k": "misheard", "o": "fine"})

    def test_spoken_answer_outcomes(self):
        table = {  # (verdict, objection): outcome
            ("right", None): RIGHT, ("also_right", None): RIGHT,
            ("wrong", None): MISSED, ("wrong", "misheard"): RIGHT, ("wrong", "fine"): RIGHT,
            ("unjudged", None): UNJUDGED, ("unjudged", "misheard"): RIGHT, ("unjudged", "fine"): RIGHT,
            ("none", None): MISSED, ("none", "misheard"): MISSED, ("none", "fine"): MISSED,
        }
        for (verdict, objection), outcome in table.items():
            self.assertIs(Say.outcome(Said(verdict), objection), outcome, (verdict, objection))

    def test_translation_counts_right(self):
        table = {  # (verdict, something said, objection): counts as right
            ("right", True, None): True, ("wrong", True, None): False, ("unjudged", True, None): False,
            ("wrong", True, "misheard"): True, ("wrong", True, "fine"): True, ("unjudged", True, "fine"): True,
            ("wrong", False, "fine"): False,
        }
        records = types.SimpleNamespace(settings=types.SimpleNamespace(load=Settings),
                                        library=types.SimpleNamespace(to_translate=lambda most, n: []),
                                        progress=types.SimpleNamespace(log=lambda *a, **k: None))
        t = Translating(None, records, to_english=True)
        q = types.SimpleNamespace(entry_id="s:x")
        for (verdict, said, objection), ok in table.items():
            self.assertIs(t.record(q, Verdict(verdict), "x" if said else None, objection, 1.0), ok,
                          (verdict, said, objection))


class Settled(unittest.TestCase):
    def test_setting_values(self):
        self.assertEqual(Settings(), Settings(deck="", chat_level="intermediate", speed="auto", correct="end",
                                              new_per_day=30, silent=True, llm_model="", asr_model=""))
        self.assertEqual(settings.SPEEDS, ("slow", "normal", "fast", "auto"))
        self.assertEqual(settings.TIMINGS, ("end", "now", "off"))
        self.assertEqual((settings.PER_DAY, settings.MOST_PER_DAY), (("10", "20", "30"), 200))
        self.assertEqual(settings.VOICES, (False, True))
        self.assertEqual(settings.KINDS, ("llm", "asr"))
        table = {  # level: (speed when the speed setting is auto, most common rank of unstudied translations)
            "beginner": ("slow", 2000), "intermediate": ("normal", 5000), "advanced": ("fast", 20000),
        }
        self.assertEqual({k: (v.speed, v.translate_rank) for k, v in rules.CHAT_LEVELS.items()}, table)
        self.assertEqual(settings.LEVELS, tuple(table))

    def test_article_views_cycle(self):
        self.assertEqual(ARTICLE_VIEWS, ("both", "en", "zh"))
        kept = []
        records = types.SimpleNamespace(articles=types.SimpleNamespace(set_view=lambda i, v: kept.append(v)))
        reading = Reading(records)
        table = {"both": "en", "en": "zh", "zh": "both"}
        for view, after in table.items():
            self.assertEqual(reading.next_view(Article(1, "t", "en", "", view=view)), after)
        self.assertEqual(kept, list(table.values()))

    def test_article_languages(self):
        table = {"I agree.": "en", "我同意。": "zh", "我们 need IELTS 口语": "zh",
                 "an English text with 一个 word": "en", "": "en", "123": "en"}
        for text, lang in table.items():
            self.assertEqual(language(text), lang, text)


class Events(unittest.TestCase):
    def test_chat_events_are_all_shown(self):
        table = {"chinese", "used", "reply", "sentence", "done", "failed", "better"}
        self.assertEqual(literals("sessions/chat.py", call_arg("Event", 0)), table)
        self.assertEqual(literals("cli/chat.py", compared_with("kind")), table)

    def test_listening_problems_are_all_shown(self):
        table = {"no_model", "no_microphone", "not_heard"}
        problems = literals("voice/ear.py", lambda n: next((k.value for k in n.keywords if k.arg == "problem"), None)
                            if isinstance(n, ast.Call) else None)
        self.assertEqual(problems, table)
        self.assertEqual(literals("cli/ear.py", compared_with("problem")), table)

    def test_article_translation_steps(self):
        table = {"piece", "done", "failed"}
        self.assertEqual(literals("sessions/articles.py", call_arg("Rendered", 0)), table)
        self.assertLessEqual(literals("cli/articles.py", compared_with("kind")), table)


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


class Stored(unittest.TestCase):
    """Values written to enum columns of user.db."""

    def test_review_exercise(self):
        logged = set().union(*(literals(p.relative_to(PET), call_arg("log", 1))
                               for p in (PET / "sessions").rglob("*.py")))
        self.assertEqual(logged | set(EXERCISES), {"flash", "choose", "order", "fill", "say", "translate", "implied",
                                                   "chat"})

    def test_turn_kind(self):
        kinds = set().union(*(literals(p.relative_to(PET), call_arg("log_turn", 0))
                              for p in (PET / "sessions").rglob("*.py")))
        self.assertEqual(kinds, {"chat", "drill", "translate"})

    def test_correction_vote(self):
        self.assertEqual(set(cli_chat.VOTES.values()), {"useful", "misheard", "unneeded"})

    def test_model_call_task(self):
        def tasks(node):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                args = [*node.args[:1]] if node.func.attr in ("ask", "chat") else []
                args += [k.value for k in node.keywords if k.arg == "task"]
                args += node.args[2:3] if node.func.attr == "reply" else []
                for a in args:
                    yield from (a.body, a.orelse) if isinstance(a, ast.IfExp) else (a,)

        found = set()
        for p in [*(PET / "agent").glob("*.py"), *(PET / "sessions").rglob("*.py")]:
            for node in ast.walk(ast.parse(p.read_text())):
                found |= {c.value for c in tasks(node) if isinstance(c, ast.Constant) and isinstance(c.value, str)}
        self.assertEqual(found, {"judge_to_en", "judge_to_zh", "check", "explain", "translate_line", "hint", "open",
                                 "reply", "easier", "summarize", "render", "terms"})

    def test_model_call_outcome(self):
        assigned = literals("agent/runtime.py", lambda n: n.value if isinstance(n, ast.Assign)
                            and getattr(n.targets[0], "id", "") == "outcome" else None)
        self.assertEqual(assigned | literals("agent/runtime.py", call_arg("_log", 1)),
                         {"ok", "malformed", "invalid", "failed", "stopped"})

    def test_own_entry_origin(self):
        origins = set().union(*(literals(p.relative_to(PET), call_arg("add_item", 2))
                                for p in (PET / "sessions").rglob("*.py")))
        self.assertEqual(origins, {"chat"})  # "mine": older entries, still learned


if __name__ == "__main__":
    unittest.main()

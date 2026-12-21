"""The records and the library in SQLite."""
import contextlib
import datetime as dt
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fsrs import Card

from pet.core import rules
from pet.core.agenda import Agenda
from pet.core.model import OwnEntry
from pet.core.rules import DONE, Objection, Speed, Timing
from pet.sessions.stats import Stats
from pet.storage import sql
from pet.storage.store import NewerDatabase, migrate, stamp
from support import Sessions, StoreCase, answered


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


class Storage(StoreCase):
    """What is written and read back."""

    def test_a_deck_offers_all_its_words_the_most_common_first(self):
        self.records.settings.save(new_per_day=20)
        words = [r.en for r in Agenda.of(self.records).today().new if r.kind == "word"]
        self.assertEqual(words, ["aterm0", "aterm1", "aterm2", "aterm3", "aterm4", "aterm5", "bterm0", "bterm1",
                                 "bterm2", "bterm3", "bterm4", "bterm5"])

    def test_one_grade_per_skill_per_day(self):
        item, log = Agenda.of(self.records).more(1)[0].id, self.records.progress.log
        self.assertEqual(log(item, answered("fill", 3, 0, skill="recall_en")), "again")
        self.assertIsNone(log(item, answered("fill", 0, 0, skill="recall_en")))  # resumed later the same day
        self.assertEqual(log(item, answered("say", skill="say")), "good")

    def test_review_log_rebuilds_the_memory_state(self):
        item, start = "w:aterm0", dt.datetime(2026, 12, 1, 12, tzinfo=dt.timezone.utc)
        for day, mistakes in ((0, 0), (2, 3), (3, 0), (9, 1), (30, 0)):
            self.clock.at = start + dt.timedelta(days=day)
            self.records.progress.log(item, answered("fill", mistakes, skill="recall_en"))
        stored = self.q("SELECT card, lapses FROM skill WHERE entry_id = ?", item)[0]
        rebuilt = None
        for g in self.records.progress.history(item, "recall_en"):  # replay the log alone
            rebuilt, _ = self.records.scheduler.review(rebuilt, g.grade, g.at)
        self.assertAlmostEqual(Card.from_json(rebuilt).stability, Card.from_json(stored[0]).stability)
        self.assertEqual(stored[1], 1)
        self.assertEqual(self.q("SELECT elapsed_days FROM review ORDER BY id")[1], (2.0,))

    def test_own_sentences_come_first(self):
        keep = self.records.turns.log_correction
        self.assertTrue(keep("Mine.", "Mine", "useful", keep=OwnEntry("Mine", "我的", "chat")))
        self.assertFalse(keep("Mine.", "Mine", "useful", keep=OwnEntry("Mine", "我自己的", "chat")))  # there already
        self.assertFalse(keep("Mine.", "Mine", "unneeded"))
        self.assertEqual(Agenda.of(self.records).today().new[0].en, "Mine")

    def test_memory_and_log_are_written_together(self):
        self.db.conn.execute("DROP TABLE review")
        with self.assertRaises(sqlite3.OperationalError):
            self.records.progress.log("w:aterm0", answered("fill", skill="recall_en"))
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
        db.records().progress.log("w:aterm0", answered("say", objection=Objection.FINE))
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

    def test_deck_progress_counts_the_whole_deck(self):
        self.records.settings.save(new_per_day=5)
        p, days = Agenda.of(self.records).deck_progress()
        self.assertEqual((p.learned, p.total, days), (0, 8 + 6 * 6, 9))  # 8 sentences, 6 words at each level
        self.records.progress.set_step("w:aterm0", "flash")
        p, _ = Agenda.of(self.records).deck_progress()
        self.assertEqual((p.learned, p.total), (1, 44))

    def test_library_text_is_printable(self):
        db = sqlite3.connect(self.content)
        db.execute("UPDATE entry SET zh = '词\x1b[31m' WHERE id = 'w:aterm0'")
        db.commit()
        db.close()
        self.assertEqual(self.records.library.item("w:aterm0").zh, "词[31m")

    def test_a_missed_translation_comes_back_on_a_later_day(self):
        log, clock = self.records.progress.log, self.clock
        log("w:aterm0", answered("translate", mistakes=2))
        log("w:aterm1", answered("translate", mistakes=2))
        log("w:aterm1", answered("translate", mistakes=0))  # right the second time: done with it
        missed = self.records.progress.missed_translations
        self.assertEqual(missed(5, clock.bounds()[0]), [])  # not again the same day
        self.assertEqual(missed(5, clock.bounds()[1]), ["w:aterm0"])
        clock.advance(days=1)
        log("w:aterm0", answered("translate", text="A cat.", result=rules.Result.UNJUDGED))
        clock.advance(days=2)
        self.assertEqual(missed(5, clock.bounds()[0]), ["w:aterm0"])  # the model could not judge the try: still missed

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
            self.records.progress.log("w:aterm0", answered("translate", mistakes=2))
        self.db.conn = real
        self.assertFalse(real.in_transaction)
        self.records.progress.log("w:aterm0", answered("translate"))  # the next write goes through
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
            self.records.turns.log_correction("I goes.", "I go.", "useful", "agreement",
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
            self.records.progress.log("w:aterm0", answered("flash", result=rules.Result.KNOWN, step=rules.KNOWN))
        self.db.conn = real
        self.assertEqual(self.q("SELECT COUNT(*) FROM review"), [(0,)])
        self.assertEqual(self.q("SELECT COUNT(*) FROM progress"), [(0,)])  # not known without the answer that said so

    def test_only_answered_rows_count_towards_the_clean_rate(self):
        log = self.records.progress.log
        log("w:aterm0", answered("fill", 1, skill="recall_en"))
        log("w:aterm1", answered("fill", skill="recall_en", result=rules.Result.UNJUDGED))
        fill = next(e for e in self.records.stats.exercise_stats() if e.exercise == "fill")
        self.assertEqual((fill.n, fill.clean), (2, 0.0))

    def test_reported_entry_disappears(self):
        self.records.progress.log("s:this is sentence0",
                                  answered("flash", 3, skill="recall_zh", result=rules.Result.REPORTED))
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


if __name__ == "__main__":
    unittest.main()

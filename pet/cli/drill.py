"""Studying and testing in the terminal: the sessions (pet/sessions/study.py, test.py) decide what comes and log
each answer; this shows each item with its exercise's view (exercises.py)."""
import time

from . import screens, ui
from .answer import Quit
from .exercises import TITLES, VIEWS
from .practice import Practice
from ..sessions.factory import Sessions
from ..texts import Drill as T
from .view import Screen


class Drill:
    def __init__(self, sessions: Sessions, ear, speaker, silent=None):
        """`silent` is this sitting's mode; None takes the learner's default."""
        self.sessions = sessions
        silent = sessions.silent() if silent is None else silent
        self.practice = Practice(ear, speaker, silent)

    @property
    def silent(self):
        return self.practice.silent

    def study(self):
        """Due cards, then new ones, then as many more batches of new ones as wanted."""
        studying = self.sessions.studying()
        try:
            while True:
                for r in studying.rounds():
                    self.run(r)
                more = studying.more()
                if self.finish(studying, more) != "enter" or not more:
                    return
        except Quit:  # progress is saved after every answer
            pass
        finally:
            self.practice.speaker.stop()

    def test(self):
        """Return True when it ended with a screen to read (the menu then waits for a key)."""
        testing = self.sessions.testing(self.silent)
        if not testing.anything():
            ui.draw(Screen(T.test, (T.nothing_to_test,)))
            return True
        try:
            for r in testing.rounds():
                self.run(r)
        except Quit:
            return False
        finally:
            self.practice.speaker.stop()
        ui.draw(Screen(T.test, (T.tested,)))
        return True

    def practise_one(self, item):
        """From the statistics page: work on one weak item now."""
        try:
            self.run(self.sessions.testing(self.silent).one(item))
        except Quit:
            pass
        finally:
            self.practice.speaker.stop()

    def finish(self, studying, more):
        """Offer the next batch; the daily number is a goal, not a limit."""
        ui.draw(screens.finish(studying.learned_today(), deck_done=not more))
        options = screens.finish_keys(more)
        while (k := self.practice.key(options)) not in options:
            pass
        return k

    def run(self, r):
        learn, review = TITLES[r.exercise.name]
        self.practice.title = {"learn": learn, "study": learn, "one": T.one}.get(r.kind, review)
        view, self.practice.round = VIEWS[r.exercise.name], r
        while (item := r.next()) is not None:
            self.practice.progress = r.progress
            started = time.perf_counter()
            outcome = view(self.practice, item)
            r.record(item, outcome, time.perf_counter() - started)

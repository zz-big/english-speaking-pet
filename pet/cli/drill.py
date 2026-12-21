from . import screens, ui
from .answer import Quit
from .exercises import VIEWS
from .practice import Practice
from ..sessions.factory import Sessions
from ..sessions.rounds import RoundKind
from ..texts import Drill as T
from ..wording import EXERCISE_TITLES
from .view import Screen


class Drill:
    def __init__(self, sessions: Sessions, ear, speaker, silent=None):
        self.sessions = sessions
        silent = sessions.silent() if silent is None else silent
        self.practice = Practice(ear, speaker, silent, speaks=sessions.hears)

    @property
    def silent(self):
        return self.practice.silent

    def study(self, ahead):
        """ahead tells what follows the study; returns the day's next step when the learner goes on to it."""
        studying = self.sessions.studying()
        try:
            while True:
                for r in studying.rounds():
                    self.run(r)
                done, then = studying.finish(), ahead()
                k = self.finish(done, then)
                if then.step and k == "enter":
                    return then.step
                if k not in ("enter", "more") or not done.more:
                    return None
        except Quit:  # progress is saved after every answer
            return None
        finally:
            self.practice.speaker.stop()

    def test(self):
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
        try:
            self.run(self.sessions.testing(self.silent).one(item))
        except Quit:
            pass
        finally:
            self.practice.speaker.stop()

    def finish(self, done, ahead):
        ui.draw(screens.finish(done.learned, done.deck_done))
        options = screens.finish_keys(done.more, ahead)
        while (k := self.practice.key(options, back=False)) not in options:
            pass
        return k

    def run(self, r):
        v = r.view()
        learn, review = EXERCISE_TITLES[v.step]
        self.practice.title = {RoundKind.LEARN: learn, RoundKind.STUDY: learn, RoundKind.ONE: T.one}.get(v.kind, review)
        view, self.practice.round = VIEWS[v.step], r
        while True:
            self.practice.heard_out()
            if (item := r.next()) is None:
                break
            self.practice.progress = r.view().progress
            r.record(item, view(self.practice, item))

from dataclasses import dataclass

from . import views
from .ear import Ear
from .page import Page
from ..core.model import Item
from ..core.ports import Voice
from ..core.rules import EntryKind, Rating, Step
from ..sessions.factory import Sessions
from ..sessions.rounds import Round, RoundKind
from ..texts import Drill as T
from ..texts import Exercises

TITLES = {Step.FLASH: (Exercises.study, Exercises.study_review)}


@dataclass
class Practice:
    page: Page
    ear: Ear | None
    speaker: Voice
    silent: bool
    title: str = ""
    progress: tuple[int, int] | None = None
    round: Round | None = None

    def play(self, item: Item, asked=False, phrase=False):
        self.speaker.stop()
        if asked or not self.silent:
            self.speaker.say(item.use_en if phrase and item.kind == EntryKind.WORD else item.en)

    def wait(self, *names, item=None, phrase=False):
        """The next of these actions; "again" plays the item again on the way."""
        while (a := self.page.wait(*names, "again")).name == "again":
            if item:
                self.play(item, asked=True, phrase=phrase)
        return a


def card(p: Practice, item):
    p.page.show(views.card(p.title, p.progress, item, None))
    p.play(item)
    a = p.wait("turn", "known", item=item)
    if a.name == "turn":
        p.page.show(views.card(p.title, p.progress, item, p.round.present(item)))
        a = p.wait("rate", "known", "report", item=item, phrase=True)
    rating = Rating(a.value) if a.name == "rate" else Rating.KNOWN if a.name == "known" else Rating.REPORTED
    if rating == Rating.KNOWN:
        p.page.note(Exercises.too_easy_note, "good")
    return p.round.grade(item, rating)


VIEWS = {Step.FLASH: card}


class Drill:
    def __init__(self, page: Page, sessions: Sessions, ear, speaker, silent):
        self.page, self.sessions = page, sessions
        self.practice = Practice(page, ear, speaker, silent)

    def study(self, ahead):
        """ahead tells what follows the study; returns the day's next step when the learner goes on to it."""
        studying = self.sessions.studying()
        try:
            while True:
                for r in studying.rounds():
                    self.run(r)
                done, then = studying.finish(), ahead()
                self.page.show(views.finished(done, then))
                a = self.page.wait("next", "more", "back")
                if a.name == "next":
                    return then.step
                if a.name == "back" or not done.more:
                    return None
        finally:
            self.practice.speaker.stop()

    def run(self, r: Round):
        v = r.view()
        learn, review = TITLES[v.step]
        self.practice.title = {RoundKind.LEARN: learn, RoundKind.STUDY: learn, RoundKind.ONE: T.one}.get(v.kind, review)
        self.practice.round = r
        while (item := r.next()) is not None:
            self.practice.progress = r.view().progress
            r.record(item, VIEWS[v.step](self.practice, item))

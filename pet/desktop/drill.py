import time
from dataclasses import dataclass

from . import views
from .ear import Ear
from .onward import onward
from .page import Page
from ..core.model import Item
from ..core.ports import Voice
from ..core.rules import EntryKind, Judged, Objection, Rating, Step
from ..sessions.factory import Sessions
from ..sessions.rounds import Round, RoundKind
from ..texts import Done
from ..texts import Drill as T
from ..texts import Exercises

PAUSE = 0.35
PAUSE_NOTE = 3
HEARD_OUT = 5  # seconds, at most
LISTEN_STEP = 0.05
HINT_GRACE = 1.0
TITLES = {Step.FLASH: (Exercises.study, Exercises.study_review), Step.CHOOSE: (Exercises.choose, ""),
          Step.ORDER: (Exercises.order, ""), Step.FILL: (Exercises.fill, Exercises.fill_review),
          Step.SAY: (Exercises.say_learn, Exercises.say)}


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

    def heard_out(self):
        """The last answer's example is heard to its end before the next item shows; any key goes on at once."""
        end = time.monotonic() + HEARD_OUT
        while self.speaker.speaking() and time.monotonic() < end:
            if self.page.wait(timeout=LISTEN_STEP) is not None:
                break

    def rest(self, seconds):
        """A moment to see the result; Enter goes on at once, and scrolling through a long one keeps it until then."""
        if (a := self.page.wait("next", "hold", timeout=seconds)) and a.name == "hold":
            self.page.wait("next")


def card(p: Practice, item):
    back = p.round.present(item)
    p.page.show(views.card(p.title, p.progress, item, back))
    p.play(item)
    a = p.wait("turn", "known", item=item)
    if a.name == "turn":
        p.page.show(views.card(p.title, p.progress, item, back, turned=True))
        a = p.wait("rate", "known", "report", item=item, phrase=True)
    rating = Rating(a.value) if a.name == "rate" else Rating.KNOWN if a.name == "known" else Rating.REPORTED
    if rating == Rating.KNOWN:
        p.page.note(Exercises.too_easy_note, "good")
    return p.round.grade(item, rating)


def pick_meaning(p: Practice, item):
    shown = p.round.present(item)
    p.page.show(views.choice(p.title, p.progress, item, shown))
    p.play(item)
    picked = shown[p.wait("pick", item=item).value]
    outcome = p.round.grade(item, picked)
    if not outcome.clean:
        p.page.show(views.choice(p.title, p.progress, item, shown, picked, p.round.confusions(item)))
        p.play(item, phrase=True)
        p.rest(PAUSE_NOTE)
    return outcome


def type_out(p: Practice, item, task, answer, draw):
    """Letters typed one by one; Enter gives one away, though not straight after the question shows, when it is
    most likely meant to go on from the last one."""
    shown = time.monotonic()
    while not task.finished:
        p.page.show(draw())
        a = p.wait("letter", "hint", item=item, phrase=True)
        if a.name == "hint":
            if time.monotonic() - shown >= HINT_GRACE:
                task.hint()
        elif len(a.value or "") == 1:
            task.type(a.value.lower())
    result = task.result()
    p.page.show(views.typed_result(draw(), item, answer, result.clean))
    p.play(item, phrase=True)
    p.rest(PAUSE if result.clean else PAUSE_NOTE)
    return p.round.grade(item, result)


def order(p: Practice, item, task=None):
    task = task or p.round.present(item)
    return type_out(p, item, task, item.en, lambda: views.ordering(p.title, p.progress, item.zh, task))


def fill(p: Practice, item):
    fill_in = p.round.present(item)
    if fill_in.rebuild is not None:
        rebuilt = order(p, item, fill_in.rebuild)
        if not fill_in.goes_on(rebuilt):
            return rebuilt
    task = fill_in.filling
    return type_out(p, item, task, task.text, lambda: views.filling(p.title, p.progress, task))


def heard(p: Practice, log, chinese=False):
    """What the learner said, logged; None when nothing was heard."""
    p.speaker.stop()
    h = p.ear.listen(chinese)
    if h.text:
        log(h.text, h.asr_ms)
    return h.text


def speak(p: Practice, item):
    p.page.show(views.say_prompt(p.title, p.progress, item))
    answer = None
    while not answer:
        if p.page.wait("talk", "show").name == "show":
            break
        answer = heard(p, p.round.heard)
    p.page.busy()
    said = p.round.judge(item, answer)
    if said.verdict == Judged.RIGHT:
        p.page.note(Exercises.right, "good")
        p.rest(PAUSE)
        return p.round.grade(item, said)
    p.page.show(views.spoken(p.title, p.progress, item, answer, said, p.round.confusions(item)))
    if said.verdict != Judged.ALSO_RIGHT:
        p.play(item, phrase=True)
    a = p.wait("next", "object", item=item, phrase=True)
    return p.round.grade(item, said, Objection(a.value) if a.name == "object" else None)


VIEWS = {Step.FLASH: card, Step.CHOOSE: pick_meaning, Step.ORDER: order, Step.FILL: fill, Step.SAY: speak}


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
                done = studying.finish()
                lines = [Done.learned.format(n=done.learned), *([Done.deck_done] if done.deck_done else [])]
                to = onward(self.page, Done.title, lines, ahead(), Done.more.format(n=done.more) if done.more else None)
                if to != "more":
                    return to
        finally:
            self.practice.speaker.stop()

    def test(self, ahead):
        """Returns the day's next step when the learner goes on to it."""
        testing = self.sessions.testing(self.practice.silent)
        if not testing.anything():
            self.page.note(T.nothing_to_test)
            return None
        try:
            for r in testing.rounds():
                self.run(r)
        finally:
            self.practice.speaker.stop()
        return onward(self.page, T.test, [T.tested], ahead())

    def practise_one(self, item):
        try:
            self.run(self.sessions.testing(self.practice.silent).one(item))
        finally:
            self.practice.speaker.stop()

    def run(self, r: Round):
        v = r.view()
        learn, review = TITLES[v.step]
        self.practice.title = {RoundKind.LEARN: learn, RoundKind.STUDY: learn, RoundKind.ONE: T.one}.get(v.kind, review)
        self.practice.round = r
        while True:
            self.practice.heard_out()
            if (item := r.next()) is None:
                break
            self.practice.progress = r.view().progress
            r.record(item, VIEWS[v.step](self.practice, item))

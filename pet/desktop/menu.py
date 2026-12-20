from . import views
from .drill import Drill
from .page import Leave, Page
from ..core.ports import ModelError
from ..core.rules import DayStep
from ..sessions.factory import Sessions
from ..sessions.settings import Setting
from ..texts import Common, Errors, Menu, Settings

PAGES = ("home", DayStep.STUDY)


def leaving(w):
    return Errors.leaves_computer.format(what=Errors.sent_voice if w.kind == "asr" else Errors.sent_text, host=w.host)


def pick_deck(page: Page, setting: Setting, first=False):
    groups = [(shelf, [(d.id, d.title, d.note) for d in group]) for shelf, group in setting.decks()]
    page.show(views.pick(Menu.welcome if first else Settings.deck, groups, setting.load().deck,
                         Menu.first_run if first else "", cancel=not first))
    while (a := page.wait("pick", "back")).name != "pick":
        if not first:
            return
    setting.pick_deck(a.value)


def pick_voice(page: Page, setting: Setting, first=False):
    page.show(views.voice_choices(first))
    while (a := page.wait("pick", "back")).name != "pick":
        if not first:
            return
    setting.save(silent=bool(a.value))


class Sitting:
    """The whole time the window is open: the pages the learner goes between, as the menu is in the terminal."""

    def __init__(self, page: Page, sessions: Sessions, ear, speaker):
        self.page, self.sessions, self.ear, self.speaker = page, sessions, ear, speaker
        self.silent = sessions.silent()

    def run(self):
        try:
            self.start()
            to = "home"
            while True:
                try:
                    to = self.go(to) or "home"
                except Leave as e:
                    to = e.to
        finally:
            self.speaker.stop()

    def start(self):
        self.page.frame(views.frame(()))
        setting = self.sessions.setting()
        for w in setting.leaving():  # before anything is sent
            self.page.note(leaving(w))
        if self.sessions.first_run():
            pick_deck(self.page, setting, first=True)
            pick_voice(self.page, setting, first=True)
            self.silent = self.sessions.silent()
        self.speaker.rate = setting.speech_rate()
        self.page.frame(views.frame(PAGES))

    # Each page returns the day's step to go to straight after it, or None for the home page.

    def go(self, name):
        if name not in PAGES:  # a page asked for by name from the window
            name = "home"
        self.page.at(name)
        try:
            return getattr(self, name)()
        except ModelError:
            self.speaker.stop()
            self.page.note(Common.no_model, "bad")
            return None

    def after(self, step):
        return self.sessions.after(step, PAGES, self.silent)

    def home(self):
        while True:
            self.page.show(views.home(self.sessions.today(PAGES, self.silent), self.sessions.summary()))
            self.page.wait("voice")
            self.silent = not self.silent

    def drill(self):
        return Drill(self.page, self.sessions, self.ear, self.speaker, self.silent)

    def study(self):
        return self.drill().study(lambda: self.after(DayStep.STUDY))

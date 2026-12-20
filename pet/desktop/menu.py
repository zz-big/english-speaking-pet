from . import articles, stats, views
from .chat import Chat
from .drill import Drill
from .page import Leave, Page
from .settings import pick_deck, pick_voice, settings
from .translate import Translation
from ..core.ports import ModelError
from ..core.rules import DayStep
from ..sessions.factory import Sessions
from ..texts import Common

PAGES = ("home", *DayStep, "articles", "stats", "settings")
REFRESH = 600  # seconds


class Sitting:
    """The whole time the window is open: the pages the learner goes between, as the menu is in the terminal."""

    def __init__(self, page: Page, sessions: Sessions, ear, speaker, can_hide=False):
        self.page, self.sessions, self.ear, self.speaker = page, sessions, ear, speaker
        self.can_hide = can_hide  # into the menu bar
        self.silent = sessions.silent()
        self.to_english = True  # the way the last translation went, while the window is open
        self.quizzing = sessions.quizzing(self.silent)
        self.talking = None  # a chat left without ending it, to go on with
        page.aside.update(quiz=self.quiz, quiz_pick=self.quiz_pick, remind=self.remind,
                          pet_hidden=lambda v: sessions.setting().save(pet_hidden=bool(v)),
                          in_dock=lambda v: sessions.setting().save(in_dock=bool(v)))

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
            if self.talking and not self.talking.over:
                self.talking.close()

    def start(self):
        self.page.frame(views.frame(back=False, hide=self.can_hide))
        if self.sessions.first_run():
            self.page.open()
        setting = self.sessions.setting()
        for w in setting.leaving():  # before anything is sent
            self.page.note(views.leaving(w))
        if self.sessions.first_run():
            pick_deck(self.page, setting, first=True)
            pick_voice(self.page, setting, first=True)
            self.silent = self.sessions.silent()
        self.speaker.rate = setting.speech_rate()
        self.frame()

    def frame(self):
        self.page.frame(views.frame(remind_every=self.sessions.setting().load().remind_every, hide=self.can_hide))

    def remind(self, minutes):
        self.sessions.setting().save(remind_every=int(minutes))
        self.frame()

    # The folded pet's questions, asked for by the window now and then, whatever page is open.

    def quiz(self, _=None):
        self.quizzing.testing.silent = self.silent
        asked = self.quizzing.ask()
        step = self.sessions.today(PAGES, self.silent).next
        if greeting := self.quizzing.greeting(asked is not None, step):
            self.page.quiz(views.quiz(greeting, asked, step))

    def quiz_pick(self, picked):
        q = self.quizzing
        if not q.asking or not 0 <= int(picked) < len(q.options):
            return
        asked = (q.item, q.options)
        right = q.answer(int(picked))
        self.page.quiz(views.quiz(q.greeting(True, None), asked, picked=int(picked), right=right))
        self.page.pet(views.pet(self.sessions.today(PAGES, self.silent)))

    # Each page returns the day's step to go to straight after it, or None for the home page.

    def go(self, name):
        if name == "today":  # the day's next step, asked for from the menu bar
            name = self.sessions.today(PAGES, self.silent).next or "home"
        if name not in PAGES:  # a page asked for by name from the window
            name = "home"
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
            today = self.sessions.today(PAGES, self.silent)
            self.page.pet(views.pet(today))
            self.page.show(views.home(today, self.sessions.summary(), PAGES[1:]))
            # Looked at again now and then, so the pet's count stays true while the window sits open for hours.
            if self.page.wait("voice", timeout=REFRESH):
                self.silent = not self.silent

    def drill(self):
        return Drill(self.page, self.sessions, self.ear, self.speaker, self.silent)

    def study(self):
        return self.drill().study(lambda: self.after(DayStep.STUDY))

    def settings(self):
        try:
            settings(self.page, self.sessions.setting(), self.speaker, self.sessions.memories())
        finally:
            self.silent = self.sessions.silent()
            self.frame()

    def test(self):
        return self.drill().test(lambda: self.after(DayStep.TEST))

    def translate(self):
        translation = Translation(self.page, self.sessions, self.drill().practice, self.to_english)
        try:
            return translation.run(lambda: self.after(DayStep.TRANSLATE))
        finally:
            self.to_english = translation.to_english

    def chat(self):
        if self.talking is None or self.talking.over:
            self.talking = Chat(self.page, self.sessions, self.ear, self.speaker, self.silent)
        self.talking.silent = self.silent
        return self.talking.run(lambda: self.after(DayStep.CHAT))

    def articles(self):
        articles.run(self.page, self.sessions, self.speaker)

    def stats(self):
        stats.show(self.page, self.sessions, lambda item: self.drill().practise_one(item))

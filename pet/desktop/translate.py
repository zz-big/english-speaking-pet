from . import views
from .drill import heard
from .page import Page
from ..core.rules import Language, Objection
from ..sessions.factory import Sessions
from ..sessions.translate import Translating
from ..texts import Translate as T


class Translation:
    def __init__(self, page: Page, sessions: Sessions, practice):
        self.page, self.sessions, self.practice = page, sessions, practice

    def direction(self):
        self.page.show(views.choices(T.direction, [(d, T.directions[d]) for d in Language], None))
        a = self.page.wait("pick", "back")
        return None if a.name == "back" else a.value == Language.ENGLISH

    def run(self, to_english, ahead):
        """Returns the day's next step when the learner goes on to it."""
        session = self.sessions.translating(to_english)
        try:
            while (q := session.next()) is not None:
                self.one(session, q)
        finally:
            self.practice.speaker.stop()
        then = ahead() if session.done else None
        self.page.show(views.translate_end(session.done, session.right, then))
        a = self.page.wait("next", "back")
        return then.step if then and a.name == "next" else None

    def read(self, english):
        self.practice.speaker.stop()
        self.practice.speaker.say(english)

    def one(self, session: Translating, q):
        to_english, silent = session.to_english, self.practice.silent
        self.page.show(views.translate_prompt(q.source, session.progress, to_english, silent))
        if not to_english and not silent:
            self.read(q.english)
        said = spoken = None
        while not said:
            a = self.page.wait("talk", "answer", "show", "again")
            if a.name == "show":
                break
            if a.name == "again":
                if not to_english:  # into English, the English is the answer
                    self.read(q.english)
            elif a.name == "answer":
                said = (a.value or "").strip()
            else:
                said = spoken = heard(self.practice, session.heard, chinese=not to_english)
        self.page.busy()
        v = session.judge(q, said)
        self.page.show(views.translated(q.source, session.progress, to_english, spoken, v, q.reference,
                                        session.can_object(v, said)))
        while (a := self.page.wait("next", "object", "again")).name == "again":
            self.read(q.english)
        session.record(q, v, said, Objection(a.value) if a.name == "object" else None)

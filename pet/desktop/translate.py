from . import views
from .drill import heard
from .onward import onward
from .page import Page
from ..core.rules import Judged, Objection
from ..sessions.pacing import PAUSE
from ..sessions.factory import Sessions
from ..sessions.translate import Translating
from ..texts import Translate as T


class Translation:
    def __init__(self, page: Page, sessions: Sessions, practice, to_english):
        self.page, self.sessions, self.practice, self.to_english = page, sessions, practice, to_english

    def run(self, ahead):
        """Returns the day's next step when the learner goes on to it. Switching the direction starts a new round."""
        while True:
            session = self.sessions.translating(self.to_english)
            try:
                while (q := session.next()) is not None and self.one(session, q):
                    pass
            finally:
                self.practice.speaker.stop()
            if q is None:
                break
            self.to_english = not self.to_english
        if not session.done:
            self.page.note(T.nothing)
            return None
        return onward(self.page, T.title, [T.result.format(done=session.done, right=session.right)], ahead())

    def read(self, english):
        self.practice.speaker.stop()
        self.practice.speaker.say(english)

    def one(self, session: Translating, q):
        """False when the learner switched the direction instead of answering."""
        to_english, silent = session.to_english, self.practice.silent
        self.page.show(views.translate_prompt(q.source, session.progress, to_english, silent))
        if not to_english and not silent:
            self.read(q.english)
        said = None
        while not said:
            a = self.page.wait("talk", "answer", "show", "again", "switch")
            if a.name == "switch":
                return False
            if a.name == "show":
                break
            if a.name == "again":
                if not to_english:  # into English, the English is the answer
                    self.read(q.english)
            elif a.name == "answer":
                said = (a.value or "").strip()
            else:
                said = heard(self.practice, session.heard, chinese=not to_english)
        spoken = a.name == "talk"  # the last time, after what was not heard
        if said:
            self.page.show(views.translating(q.source, session.progress, to_english, said, spoken))
            self.page.busy()
        v = session.judge(q, said)
        if v.verdict == Judged.RIGHT and not v.better:  # nothing to read or object to: straight on
            self.page.busy(False)
            self.page.note(T.right, "good")
            with session.kept(q, v, said):
                self.practice.rest(PAUSE)
            session.record(q, v, said, None)
            return True
        self.page.show(views.translated(q.source, session.progress, to_english, said, spoken, v, q.reference,
                                        session.can_object(v, said)))
        if to_english and not silent:  # the other way, it was heard with the question
            self.read(session.english(q, v))
        with session.kept(q, v, said):
            while (a := self.page.wait("next", "object", "again")).name == "again":
                self.read(session.english(q, v))
        self.practice.speaker.stop()
        session.record(q, v, said, Objection(a.value) if a.name == "object" else None)
        return True

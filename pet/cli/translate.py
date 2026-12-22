from . import answer, screens, ui
from .answer import Quit
from ..core.rules import Judged
from ..sessions.factory import Sessions
from ..texts import Translate as T


class Translation:
    def __init__(self, sessions: Sessions, ear, speaker, silent):
        self.sessions, self.ear, self.speaker, self.silent = sessions, ear, speaker, silent

    def reader(self, english):
        if not self.sessions.hears:
            return None

        def read():
            self.speaker.stop()
            self.speaker.say(english)
        return read

    def run(self, to_english):
        session = self.sessions.translating(to_english)
        if not session.questions:
            ui.draw(screens.translate_end(0, 0))
            return True
        try:
            while (q := session.next()) is not None:
                self.one(session, q, session.progress)
        except Quit:
            if not session.done:
                return False
        finally:
            self.speaker.stop()
        ui.draw(screens.translate_end(session.done, session.right))
        return True

    def one(self, session, q, progress):
        to_english = session.to_english
        before = None if to_english else self.reader(q.english)
        ui.draw(screens.translate_prompt(q.source, progress))
        if not to_english and not self.silent:
            self.speaker.say(q.english)
        turn = None
        while True:
            k = answer.key(screens.translate_keys(to_english, self.silent), before)
            if k == "a":
                said = None
                break
            if k == "e" or (k == "enter" and self.silent):
                if said := ui.line(T.typing):
                    break
            elif k == "enter":
                self.speaker.stop()
                said, turn = answer.heard(self.ear, session.heard, chinese=not to_english)
                if said:
                    break
        v = session.judge(q, said)
        if v.verdict == Judged.UNJUDGED:
            ui.bad(T.unjudged)
        if v.verdict == Judged.RIGHT:
            ui.good(T.right if not v.better else T.meaning_right)
            if v.better:
                ui.show(screens.better_line(v.better, v.changed))
        else:
            if v.verdict == Judged.WRONG:
                ui.bad(T.wrong)
            ui.show(screens.reference_line(q.reference))
        labels = screens.translated_keys(can_overrule=session.can_object(v, said), heard=turn is not None)
        read = self.reader(session.english(q, v))
        if read and to_english and not self.silent and (v.better or v.verdict != Judged.RIGHT):
            read()  # the other way, it was heard with the question
        with session.kept(q, v, said):
            k = answer.key(labels, read)
        self.speaker.stop()
        session.record(q, v, said, answer.OBJECTIONS.get(k))

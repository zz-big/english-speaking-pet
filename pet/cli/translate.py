"""Translation in the terminal; the session (pet/sessions/translate.py) picks, judges and logs."""
import time

from . import answer, screens, ui
from .answer import Quit
from ..sessions.factory import Sessions
from ..texts import Translate as T


class Translation:
    def __init__(self, sessions: Sessions, ear, speaker, silent):
        self.sessions, self.ear, self.speaker, self.silent = sessions, ear, speaker, silent

    def reader(self, english):
        """What Tab does: read the English sentence aloud."""
        def read():
            self.speaker.stop()
            self.speaker.say(english)
        return read

    def run(self, to_english):
        """One round. Return True when it ended with a screen to read."""
        session = self.sessions.translating(to_english)
        if not session.questions:
            ui.draw(screens.translate_end(0, 0))
            return True
        try:
            for n, q in enumerate(session.questions):
                self.one(session, q, (n, len(session.questions)))
        except Quit:
            if not session.done:
                return False
        finally:
            self.speaker.stop()
        ui.draw(screens.translate_end(session.done, session.right))
        return True

    def one(self, session, q, progress):
        to_english = session.to_english
        before = None if to_english else self.reader(q.english)  # Tab before the answer: the English, if shown
        ui.draw(screens.translate_prompt(q.source, progress, to_english, self.silent))
        if not to_english and not self.silent:
            self.speaker.say(q.english)
        started, turn = time.perf_counter(), None
        while True:
            k = answer.key(replay=before)
            if k == "s":
                said = None
                break
            if k == "i" or (k == "enter" and self.silent):
                if said := ui.line(T.typing):
                    break
            elif k == "enter":
                self.speaker.stop()
                said, turn = answer.heard(self.ear, session.heard, chinese=not to_english)
                if said:
                    break
        v = session.judge(q, said)
        if v.verdict == "unjudged":
            ui.bad(T.unjudged)
        if v.verdict == "right":
            ui.good(T.right if not v.better else T.meaning_right)
            if v.better:
                ui.show(screens.better_line(v.better, v.changed))
        else:
            if v.verdict == "wrong":
                ui.bad(T.wrong)
            ui.show(screens.reference_line(q.reference))
        labels = screens.translated_keys(can_overrule=bool(said) and v.verdict != "right", heard=turn is not None)
        k = answer.key(labels, self.reader(q.english))
        if turn and k == "k":
            session.misheard(turn)
        session.record(q, v, said, k in ("o", "k"), time.perf_counter() - started)

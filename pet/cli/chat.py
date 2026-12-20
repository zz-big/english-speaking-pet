from . import screens, ui
from ..core.ports import ModelError
from ..core.rules import Vote
from ..sessions.chat import EventKind
from ..sessions.factory import Sessions
from ..texts import Chat as T
from ..texts import Common, Memory, Summary


class Chat:
    def __init__(self, sessions: Sessions, ear, speaker):
        self.ear, self.speaker = ear, speaker
        self.session = sessions.chatting()
        # a line left by ui.reserve() under the friend's last line, for its Chinese
        self.slot = None

    def run(self):
        s = self.session
        v = s.view()
        ui.draw(screens.chat_start(list(v.targets), v.practise, v.topic))
        try:
            opening = s.open()
        except ModelError:
            ui.bad(Common.no_model)
            s.close()
            return
        ui.show("")
        if not self.show(opening):
            s.close()
            return
        try:
            while True:
                k = ui.press(screens.KEYS["chat"], margin=False, erase=True)  # the talk runs at column 0
                if k not in ("r", "a"):
                    self.speaker.stop()
                if k == "esc":
                    break
                try:
                    if self.handle(k):
                        break
                except ModelError:
                    ui.bad(Common.no_model)
        finally:
            self.speaker.stop()
        self.summary()
        if (v := s.view()).targets and v.said:
            ui.show(*screens.targets_result(v.used, len(v.targets)))
        s.close()

    def handle(self, k):
        s = self.session
        if k == "enter":
            s.start_check()
            if text := self.ear.listen():
                ui.transcript(screens.you(text))
                if s.is_stop(text) and ui.press(screens.KEYS["stop"], T.stop + "  ") == "enter":
                    return True
                self.turn(text, voice=True)
        elif k == "e":
            s.start_check()
            if text := ui.line(T.typing, margin=False):
                self.turn(text, voice=False)
        elif k == "tab":
            self.speaker.say(s.view().last)
        elif k == "r":
            ui.show(*screens.hint(*s.hint()))
        elif k == "a":
            self.translate()
        elif k == "q":
            self.undo()
        return False

    def translate(self):
        if (zh := self.session.chinese_of_last()) is not None:
            self.put_chinese(zh)

    def put_chinese(self, zh):
        ui.fill(self.slot, screens.pet_chinese(zh))
        self.slot = None

    def turn(self, text, voice):
        started = self.ear.released_at if voice else None
        return self.show(self.session.turn(text, voice, self.ear.asr_ms if voice else None, started))

    def show(self, events):
        for e in events:
            if e.kind == EventKind.CHINESE:
                self.put_chinese(e.text)
            elif e.kind == EventKind.USED:
                ui.show(screens.target_used(e.text))
            elif e.kind == EventKind.REPLY:
                self.speaker.stop()
                ui.transcript(screens.pet(), end="")
            elif e.kind == EventKind.SENTENCE:
                ui.transcript(e.text, end=" ")
                self.speaker.say(e.text)
            elif e.kind == EventKind.DONE:
                ui.transcript()
                if e.text:
                    ui.show(e.text)
                    self.speaker.say(e.text)
                self.slot = ui.reserve()
            elif e.kind == EventKind.FAILED:
                ui.transcript()
                self.speaker.stop()
                ui.bad(Common.no_model)
                return False
            elif e.kind == EventKind.BETTER:
                ui.show(screens.better_now(e.text))
        return True

    def undo(self):
        if not (taken := self.session.undo()):
            ui.show(T.nothing_to_undo)
            return
        self.slot = None
        text, last = taken
        ui.show(T.undone.format(text=text), last)

    def summary(self):
        self.corrections()
        self.remembered()

    def remembered(self):
        if not (r := self.session.remembered()):
            return
        if r.learned:
            ui.show("", screens.learned(r.learned))
        confirm(self.session.confirm, r.asks)

    def corrections(self):
        s = self.session
        if not (r := s.review()):
            return
        ui.transcript("\n".join(screens.summary_heading(r.said)))
        if not r.found:
            ui.show(Summary.no_errors)
            return
        for c in r.corrections:
            if c.reason is None:
                ui.show(*screens.correction(c.heard, c.better))
                continue
            ui.show(*screens.correction(c.heard, c.better, c.reason, c.zh))
            vote = VOTES[ask_vote()]
            added = s.vote(c, vote)
            if vote == Vote.USEFUL:
                ui.show(Summary.added if added else Summary.exists)
        if r.more:
            ui.show(*screens.more_corrections(r.more))


VOTES = {"enter": Vote.USEFUL, "w": Vote.UNNEEDED, "q": Vote.MISHEARD}


def confirm(answer, asks):
    """Yes or no for each change; Esc leaves the rest for later."""
    for p in asks:
        while (k := ui.press({"yes": Memory.yes, "no": Memory.no, "esc": Memory.skip}, screens.memory_ask(p) + "  ")) \
                not in ("yes", "no", "esc"):
            pass
        if k == "esc":
            return
        answer(p, k == "yes")


def ask_vote():
    while (k := ui.press(screens.KEYS["vote"])) not in VOTES:
        pass
    return k

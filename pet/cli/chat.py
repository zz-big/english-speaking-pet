from . import screens, ui
from .. import wording
from ..core.ports import Heard, ModelError
from ..core.rules import Vote
from ..sessions.chat import Better, Chinese, Done, Failed, Reply, Sentence, Used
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
                keys = screens.KEYS["chat" if self.ear else "chat_typed"]
                k = ui.press(keys, margin=False, erase=True)  # the talk runs at column 0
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
        if not self.ear:  # typed: Enter types, and nothing was heard to undo or to hear again
            if k in ("q", "tab"):
                return False
            k = "e" if k == "enter" else k
        if k == "enter":
            s.start_check()
            if text := (heard := self.ear.listen()).text:
                ui.transcript(screens.you(text))
                if s.is_stop(text) and ui.press(screens.KEYS["stop"], T.stop + "  ") == "enter":
                    return True
                self.turn(text, heard)
        elif k == "e":
            s.start_check()
            if text := ui.line(T.typing, margin=False):
                self.turn(text)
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
        ui.fill(self.slot, screens.pet_chinese(zh, self.session.name()))
        self.slot = None

    def turn(self, text, heard: Heard | None = None):
        """`heard` when it was said, not typed."""
        if heard is None:
            return self.show(self.session.turn(text, voice=False))
        return self.show(self.session.turn(text, True, heard.asr_ms, heard.released_at))

    def show(self, events):
        for e in events:
            match e:
                case Chinese(zh):
                    self.put_chinese(zh)
                case Used(target):
                    ui.show(screens.target_used(target))
                case Reply():
                    self.speaker.stop()
                    ui.transcript(screens.pet(self.session.name()), end="")
                case Sentence(text):
                    ui.transcript(text, end=" ")
                    self.speaker.say(text)
                case Done(instead):
                    ui.transcript()
                    if instead:
                        ui.show(instead)
                        self.speaker.say(instead)
                    self.slot = ui.reserve()
                case Failed():
                    ui.transcript()
                    self.speaker.stop()
                    ui.bad(Common.no_model)
                    return False
                case Better(text):
                    ui.show(screens.better_now(text))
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
            ui.show("", wording.learned(r.learned))
        confirm(self.session.confirm, r.asks)

    def corrections(self):
        s = self.session
        if not (r := s.review()):
            return
        ui.transcript("\n".join(screens.summary_heading(r.said)))
        written = not self.ear
        if not r.found:
            ui.show(Summary.no_errors)
            return
        for c in r.corrections:
            if c.reason is None:
                ui.show(*screens.correction(c.heard, c.better, typed=written))
                continue
            ui.show(*screens.correction(c.heard, c.better, c.reason, c.zh, written))
            vote = VOTES[ask_vote(written)]
            added = s.vote(c, vote)
            if vote == Vote.USEFUL:
                ui.show(Summary.added if added else Summary.exists)
        if r.more:
            ui.show(*screens.more_corrections(r.more))


VOTES = {"enter": Vote.USEFUL, "w": Vote.UNNEEDED, "q": Vote.MISHEARD}


def confirm(answer, asks):
    """Yes or no for each change; Esc leaves the rest for later."""
    for p in asks:
        while (k := ui.press({"yes": Memory.yes, "no": Memory.no, "esc": Memory.skip}, wording.memory_ask(p) + "  ")) \
                not in ("yes", "no", "esc"):
            pass
        if k == "esc":
            return
        answer(p, k == "yes")


def ask_vote(written=False):
    keys = screens.KEYS["vote_typed" if written else "vote"]
    while (k := ui.press(keys)) not in keys:
        pass
    return k

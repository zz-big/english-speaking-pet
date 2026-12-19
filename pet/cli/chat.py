"""The conversation in the terminal: the session (pet/sessions/chat.py) keeps the talk and gives each turn as
events; this shows and speaks them."""
from . import screens, ui
from ..core.ports import ModelError
from ..sessions.factory import Sessions
from ..texts import Chat as T
from ..texts import Common, Summary


class Chat:
    def __init__(self, sessions: Sessions, ear, speaker):
        self.ear, self.speaker = ear, speaker
        self.session = sessions.chatting()
        # The Chinese of the friend's last line goes on the line left under it.
        self.slot = None

    def run(self):
        s = self.session
        ui.draw(screens.chat_start([t.en for t in s.targets]))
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
                k = ui.key(screens.chat_prompt(), margin=False)  # the talk itself runs at column 0
                if k not in ("h", "t"):
                    self.speaker.stop()
                if k in ("esc", "q"):
                    break
                try:
                    if self.handle(k):
                        break
                except ModelError:
                    ui.bad(Common.no_model)
        finally:
            self.speaker.stop()
        self.summary()
        if s.targets and s.said:
            ui.show(*screens.targets_result(len(s.used), len(s.targets)))
        s.close()

    def handle(self, k):
        """Act on one key of the chat; return True to end the chat."""
        s = self.session
        if k == "enter":
            s.start_check()
            if text := self.ear.listen():
                ui.transcript(screens.you(text))
                if s.is_stop(text) and ui.key(screens.stop_ask()) == "enter":
                    return True
                self.turn(text, voice=True)
        elif k == "i":
            s.start_check()
            if text := ui.line(T.typing, margin=False):
                self.turn(text, voice=False)
        elif k in ("tab", "r"):
            self.speaker.say(s.last)
        elif k == "h":
            ui.show(*screens.hint(*s.hint()))
        elif k == "t":
            self.translate()
        elif k == "k":
            self.undo()
        else:
            ui.show(*screens.chat_help())
        return False

    def translate(self):
        """The friend's last line in Chinese, now. Once it is under the line, asking again does nothing."""
        if (zh := self.session.chinese_of_last()) is not None:
            self.put_chinese(zh)

    def put_chinese(self, zh):
        """Under the friend's line, or here once that line is used up."""
        ui.fill(self.slot, screens.pet_chinese(zh))
        self.slot = None

    def turn(self, text, voice):
        """Return False when the model failed and the words are not part of the talk."""
        started = self.ear.released_at if voice else None
        return self.show(self.session.turn(text, voice, self.ear.asr_ms if voice else None, started))

    def show(self, events):
        """Show and say a turn's events as they come; return False when the model failed."""
        for e in events:
            if e.kind == "chinese":
                self.put_chinese(e.text)
            elif e.kind == "used":
                ui.show(screens.target_used(e.text))
            elif e.kind == "reply":
                self.speaker.stop()
                ui.transcript(screens.pet(), end="")
            elif e.kind == "sentence":
                ui.transcript(e.text, end=" ")
                self.speaker.say(e.text)
            elif e.kind == "done":
                ui.transcript()
                if e.text:
                    ui.show(e.text)
                    self.speaker.say(e.text)
                self.slot = ui.reserve()
            elif e.kind == "failed":
                ui.transcript()
                self.speaker.stop()
                ui.bad(Common.no_model)
                return False
            elif e.kind == "better":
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
            if vote == "useful":
                ui.show(Summary.added if added else Summary.exists)
        if r.more:
            ui.show(*screens.more_corrections(r.more))


VOTES = {"enter": "useful", "k": "misheard", "n": "unneeded"}


def ask_vote():
    while (k := ui.key(ui.keys(**screens.KEYS["vote"]))) not in ("enter", "k", "n"):
        pass
    return k

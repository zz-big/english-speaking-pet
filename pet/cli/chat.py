"""The conversation in the terminal: the session (pet/sessions/chat.py) keeps the talk; this shows and speaks it."""
import time

from . import screens, ui
from ..core.ports import ModelError
from ..sessions.chat import MAX_CORRECTIONS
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
            opening = s.opening()
            ui.show("")
            self.reply(opening)
        except ModelError:
            ui.bad(Common.no_model)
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
        s.end()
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
        s = self.session
        started = self.ear.released_at if voice else time.perf_counter()
        if zh := s.answered_chinese():
            self.put_chinese(zh)
        for t in s.notice(text, voice):
            ui.show(screens.target_used(t.en))
        messages, at_once = s.answer(text)
        try:
            first = self.reply(messages, translate=at_once)
        except ModelError:
            s.unanswered()
            raise
        better = s.log(text, voice, self.ear.asr_ms if voice else None,
                       round((first - started) * 1000) if first else None)
        if better:
            ui.show(screens.better_now(better))

    def reply(self, messages, translate=False):
        """Print and speak the answer; return when the first sentence went to the voice."""
        self.speaker.stop()
        first = None
        ui.transcript(screens.pet(), end="")
        try:
            for sentence in self.session.stream(messages):
                ui.transcript(sentence, end=" ")
                self.speaker.say(sentence)
                first = first or time.perf_counter()
        except ModelError:
            ui.transcript()
            self.speaker.stop()
            raise
        ui.transcript()
        fallback, at_once = self.session.replied(translate)
        if fallback:
            ui.show(fallback)
            self.speaker.say(fallback)
        self.slot = ui.reserve()
        if at_once:
            try:
                self.translate()
            except ModelError:
                pass  # the reply itself came through; the translation is only a help
        return first

    def undo(self):
        if not (taken := self.session.undo()):
            ui.show(T.nothing_to_undo)
            return
        self.slot = None
        text, last = taken
        ui.show(T.undone.format(text=text), last)

    def summary(self):
        s = self.session
        if s.timing == "off" or not s.said:
            return
        ui.transcript("\n".join(screens.summary_heading(len(s.said))))
        found = s.corrections()
        if not found:
            ui.show(Summary.no_errors)
            return
        for heard, better in found[:MAX_CORRECTIONS]:
            try:
                reason, zh = s.explain(heard, better)
            except ModelError:
                ui.show(*screens.correction(heard, better))
                continue
            ui.show(*screens.correction(heard, better, reason, zh))
            vote = {"enter": "useful", "k": "misheard", "n": "unneeded"}[ask_vote()]
            added = s.vote(heard, better, vote, zh, reason)
            if vote == "useful":
                ui.show(Summary.added if added else Summary.exists)
        if len(found) > MAX_CORRECTIONS:
            ui.show(*screens.more_corrections(len(found) - MAX_CORRECTIONS))


def ask_vote():
    while (k := ui.key(ui.keys(**screens.KEYS["vote"]))) not in ("enter", "k", "n"):
        pass
    return k

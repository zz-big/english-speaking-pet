from . import views
from .ear import Ear
from .onward import onward
from .page import Leave, Page
from .settings import confirm
from .. import wording
from ..core.ports import ModelError
from ..core.rules import Vote
from ..sessions.chat import Better, Chinese, Done, Failed, Reply, Sentence, Used
from ..sessions.factory import Sessions
from ..texts import Chat as T
from ..texts import Common, Summary, in_chinese


class Chat:
    """The talk is kept here and drawn whole after each turn, so a page loaded again shows all of it; the friend's
    reply streams in between, a sentence at a time. Leaving the page keeps it, to go on with when the learner comes
    back; only ending it sums it up, and the next chat is a new one."""

    def __init__(self, page: Page, sessions: Sessions, ear: Ear, speaker, silent):
        self.page, self.ear, self.speaker, self.silent = page, ear, speaker, silent
        self.session = sessions.chatting()
        self.lines, self.used = [], []  # used: the targets said
        self.before = []  # how many lines and which targets there were before each turn, for taking one back
        self.opened = self.ended = self.over = False

    def draw(self):
        self.page.show(views.chat(self.session.view(), self.lines, self.used, self.silent))

    def note(self, text, tone=""):
        self.lines.append(views.line(tone, text))

    def run(self, ahead):
        """Returns the day's next step when the learner goes on to it."""
        s = self.session
        try:
            if self.opened:
                s.resume()
            self.draw()
            if not self.opened:
                try:
                    self.opened = self.show(s.open())
                except ModelError:
                    self.page.note(Common.no_model, "bad")
                if self.opened:
                    self.draw()
            if not self.opened:  # no talk to sum up or to go on from
                self.close()
                return None
            self.talk()
            self.ended = True
            self.speaker.stop()
            self.summary()
        except Leave:
            self.speaker.stop()
            if self.ended:
                self.close()
            raise
        except BaseException:
            self.close()
            raise
        self.close()
        v = s.view()
        lines = [Summary.targets.format(used=v.used, total=len(v.targets))] if v.targets and v.said else []
        return onward(self.page, T.title, lines, ahead())

    def close(self):
        self.speaker.stop()
        self.session.close()
        self.over = True

    def talk(self):
        while (a := self.page.wait("talk", "answer", "hint", "translate", "again", "undo", "end")).name != "end":
            if a.name not in ("hint", "translate"):
                self.speaker.stop()
            try:
                if self.act(a):
                    return
            except ModelError:
                self.page.note(Common.no_model, "bad")
            self.draw()

    def act(self, a):
        """True when the learner said they want to stop."""
        s = self.session
        if a.name == "talk":
            s.start_check()
            if text := (heard := self.ear.listen()).text:
                self.said(text)
                if s.is_stop(text):  # a whole line like "stop": no reply is wanted
                    return True
                self.turn(text, heard)
        elif a.name == "answer" and (text := (a.value or "").strip()):
            self.said(text)
            s.start_check()
            self.turn(text)
        elif a.name == "again":
            self.speaker.say(s.view().last)
        elif a.name == "hint":
            self.lines += views.hint(*s.hint())
        elif a.name == "translate":
            if (zh := s.chinese_of_last()) is not None:
                self.put_chinese(zh)
        elif a.name == "undo":
            self.undo()
        return False

    def said(self, text):
        self.before.append((len(self.lines), list(self.used)))
        self.lines.append(views.line("you", text))
        self.page.add({"kind": "said", "text": text})

    def turn(self, text, heard=None):
        """`heard` when it was said, not typed."""
        if heard is None:
            return self.show(self.session.turn(text, voice=False))
        return self.show(self.session.turn(text, True, heard.asr_ms, heard.released_at))

    def put_chinese(self, zh):
        """The Chinese of the friend's last line."""
        for line in reversed(self.lines):
            if line["who"] == "pet":
                line["zh"] = in_chinese(zh, self.session.name())
                return

    def show(self, events):
        """The friend's reply as it comes; False when the model failed."""
        for e in events:
            match e:
                case Chinese(zh):
                    self.put_chinese(zh)
                case Used(target):
                    self.used.append(target)
                    self.note(T.target_used.format(en=target), "good")
                case Reply():
                    self.speaker.stop()
                    self.lines.append(views.line("pet", ""))
                    self.page.add({"kind": "reply"})
                case Sentence(text):
                    self.lines[-1]["text"] = f"{self.lines[-1]['text']} {text}".strip()
                    self.page.add({"kind": "sentence", "text": text})
                    self.page.narrate(self.speaker, text)
                case Done(instead):
                    if instead:
                        self.note(instead)
                        self.page.narrate(self.speaker, instead)
                case Failed():
                    self.speaker.stop()
                    if self.before:  # not the opening: the session took the turn back
                        self.take_back(self.lines[self.before[-1][0]]["text"], self.session.view().last)
                    self.page.note(Common.no_model, "bad")
                    return False
                case Better(text):
                    self.note(T.better.format(text=text), "good")
        return True

    def undo(self):
        if not (taken := self.session.undo()):
            self.page.note(T.nothing_to_undo)
            return
        self.take_back(*taken)

    def take_back(self, text, last):
        """The last turn goes, with the friend's answer to it and the notes on it."""
        n, self.used = self.before.pop()
        del self.lines[n:]
        self.note(T.undone.format(text=text) + last)

    def summary(self):
        s = self.session
        if s.view().said:
            self.page.show(views.message(Summary.title, [Summary.working], []))
        self.page.busy()
        if r := s.review():
            if not r.found:
                self.page.note(Summary.no_errors, "good")
            corrections = list(r.corrections)
            for n, c in enumerate(corrections):
                self.page.show(views.correction(c, n, len(corrections)))
                if (a := self.page.wait("vote", "next")).name == "vote":
                    added = s.vote(c, Vote(a.value))
                    if a.value == Vote.USEFUL:
                        self.page.note(Summary.added if added else Summary.exists, "good")
                self.page.busy()
            if r.more:
                self.page.note(Summary.more.format(n=r.more))
        if r := s.remembered():
            if r.learned:
                self.page.note(wording.learned(r.learned), "good")
            confirm(self.page, s.confirm, r.asks)

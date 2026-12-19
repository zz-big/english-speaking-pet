import difflib
import re
import time
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass

from ..core.ports import ModelError, Records
from ..core.rules import CHAT_LEVELS
from ..core.text import contains, words
from ..services.correct import check, explain

SYSTEM = """You are a warm, curious friend chatting by voice with an adult Chinese learner of English.
React in one short sentence, then ask at most one simple question. Prefer what, why, how, who or where over yes/no questions.
{level}
Never correct or comment on the learner's English; react to what they mean.
The text comes from speech recognition and may contain wrong words. If it makes no sense, say you did not catch it and ask again.
Plain spoken English only: no emoji, no lists, no Chinese."""
PHRASES = """
The learner is practising the words and sentences below. When the talk allows, ask about a situation in their own life
where they would use one, so that they get to say it. Never say these sentences yourself.
- {}"""
HINT = """You help an adult Chinese learner who does not know what to say next.
You get what their friend just said. Invent a simple, believable reply from the learner's side.
reply_en: that reply, one short sentence starting with "I", "We", "My", "Yes" or "No". Never repeat the friend's words as the reply.
reply_zh: the same reply in natural Simplified Chinese."""
HINT_INPUT = "Friend: {friend}"
HINT_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["reply_en", "reply_zh"],
               "properties": {"reply_en": {"type": "string"}, "reply_zh": {"type": "string"}}}
TRANSLATE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["zh"],
                    "properties": {"zh": {"type": "string"}}}
STOP = {"quit", "please quit", "stop", "please stop", "exit", "bye", "goodbye", "bye bye"}
LOST = re.compile(r"(don't|do not|didn't|can't|cannot) (really )?(understand|get it|know what you)|speak chinese|in chinese"
                  r"|what do you mean|say (that|it) again|repeat that|^(pardon|sorry|what)\W*$", re.I)
EASIER = """Rewrite this for a beginner who did not understand it: {}
Keep the same meaning and the same question. Use at most 6 very common words per sentence. Output only the new text."""
MAX_CORRECTIONS = 3
HISTORY = 20


@dataclass(frozen=True)
class Event:
    kind: str
    text: str = ""


@dataclass(frozen=True)
class Correction:
    heard: str
    better: str
    reason: str | None = None
    zh: str = ""


@dataclass
class Review:
    said: int
    found: int
    corrections: Iterator[Correction]
    more: int


@dataclass
class Said:
    turn_id: int
    text: str
    check: Future | None = None


def sentences(pieces):
    """So speech can start early."""
    buf = ""
    for piece in pieces:
        buf += piece
        while m := re.search(r"[.!?][\"')]*\s+", buf):
            yield buf[:m.end()].strip()
            buf = buf[m.end():]
    if buf.strip():
        yield buf.strip()


SORRY = "Sorry, could you say that again?"
OPENING = "(Start: greet me briefly and ask one easy question.)"


class Chatting:
    def __init__(self, models, records: Records):
        self.models, self.records = models, records
        settings = records.settings.load()
        self.timing, self.level = settings.correct, settings.chat_level
        self.targets = records.progress.recent_phrases()
        self.used = set()
        self.system = SYSTEM.format(level=CHAT_LEVELS[self.level].talk)
        if self.targets:
            self.system += PHRASES.format("\n- ".join(t.en for t in self.targets))
        self.messages = []
        self.said: list[Said] = []
        self.pool = ThreadPoolExecutor(1)
        # The Chinese of the friend's last line. From intermediate level on, it is made while the learner thinks and
        # shown once they have answered: first try to understand, then see whether you did.
        self.pending = None
        self.shown = False
        self.parts = []

    @property
    def last(self):
        return self.messages[-1]["content"]

    def open(self):
        self.models.ensure()
        return self.reply([{"role": "user", "content": OPENING}])

    def turn(self, text, voice, asr_ms=None, started=None):
        started = time.perf_counter() if started is None else started
        self.start_check()  # already under way if the interface said when the learner began to answer
        if zh := self.answered_chinese():
            yield Event("chinese", zh)
        for t in self.notice(text, voice):
            yield Event("used", t.en)
        messages, at_once = self.answer(text)
        first = None
        for e in self.reply(messages, at_once):
            if e.kind == "failed":
                self.unanswered()
            yield e
            if e.kind == "sentence" and first is None:
                first = time.perf_counter()
            if e.kind == "failed":
                return
        if better := self.log(text, voice, asr_ms, round((first - started) * 1000) if first else None):
            yield Event("better", better)

    def reply(self, messages, translate=False):
        yield Event("reply")
        self.parts = []
        try:
            for s in sentences(self.models.chat([{"role": "system", "content": self.system}, *messages])):
                self.parts.append(s)
                yield Event("sentence", s)
        except ModelError:
            yield Event("failed")
            return
        fallback, at_once = self.replied(translate)
        yield Event("done", fallback or "")
        if at_once:
            try:
                if (zh := self.chinese_of_last()) is not None:
                    yield Event("chinese", zh)
            except ModelError:
                pass  # the answer itself came through; the translation is only a help

    def replied(self, translate=False):
        fallback = None if self.parts else SORRY
        self.messages.append({"role": "assistant", "content": " ".join(self.parts or [SORRY])})
        self.shown = False
        at_once = translate or self.level == "beginner"
        if not at_once:
            self.pending = self.pool.submit(self.chinese, self.last)
        return fallback, at_once

    def chinese(self, text):
        return self.models.ask("Translate into natural Simplified Chinese.", text, TRANSLATE_SCHEMA)["zh"]

    def chinese_of_last(self):
        if self.shown:
            return None
        pending, self.pending = self.pending, None
        try:
            zh = pending.result() if pending else None
        except ModelError:
            zh = None
        zh = zh or self.chinese(self.last)
        self.shown = True
        return zh

    def answered_chinese(self):
        pending, self.pending = self.pending, None
        try:
            if pending and (zh := pending.result()):
                self.shown = True
                return zh
        except ModelError:
            pass  # only a help
        return None

    def is_stop(self, text):
        return " ".join(words(text)) in STOP

    def notice(self, text, voice):
        """Saying a target unprompted is the strongest sign it can be said: a spoken one also grades say."""
        used = []
        for t in self.targets:
            if t.id in self.used or not any(contains(text, form) for form in (t.en, *t.forms)):
                continue
            self.used.add(t.id)
            used.append(t)
            if voice:
                self.records.progress.log(t.id, "chat", skill="say", answer=text)
        return used

    def answer(self, text):
        lost = bool(LOST.search(text))
        last = self.last
        self.messages.append({"role": "user", "content": text})
        if lost:
            return [{"role": "user", "content": EASIER.format(last)}], True
        return self.messages[-HISTORY:], False

    def unanswered(self):
        self.messages.pop()

    def log(self, text, voice, asr_ms, first_ms):
        turn_id = self.records.talk.log_turn("chat", text, voice, asr_ms, self.last, first_ms)
        self.said.append(Said(turn_id, text))
        if self.timing == "now":
            self.start_check()
            return self.better(self.said[-1])
        return None

    def hint(self):
        a = self.models.ask(HINT, HINT_INPUT.format(friend=self.last), HINT_SCHEMA)
        return a["reply_zh"], a["reply_en"]

    def undo(self):
        if not self.said:
            return None
        turn = self.said.pop()
        self.pending, self.shown = None, False  # it was the reply to the words taken back
        self.records.talk.mark_misheard(turn.turn_id)
        del self.messages[-2:]
        return turn.text, self.last

    @staticmethod
    def better(said):
        try:
            return said.check.result()
        except ModelError:
            return None

    def start_check(self):
        """In the background: the model is idle while the learner talks."""
        if self.timing != "off" and self.said and self.said[-1].check is None:
            self.said[-1].check = self.pool.submit(check, self.models, self.said[-1].text)

    def end(self):
        if self.pending:
            self.pending.cancel()  # the talk is over: the checks for the summary go first
        self.start_check()

    def corrections(self):
        if self.timing == "off":
            return []
        return [(t.text, better) for t in self.said if (better := self.better(t))]

    def review(self) -> Review | None:
        self.end()
        if self.timing == "off" or not self.said:
            return None
        found = self.corrections()
        return Review(len(self.said), len(found), self.explained(found[:MAX_CORRECTIONS]),
                      max(0, len(found) - MAX_CORRECTIONS))

    def explained(self, found):
        for heard, better in found:
            try:
                reason, zh = explain(self.models, heard, better)
            except ModelError:
                yield Correction(heard, better)
                continue
            yield Correction(heard, better, reason, zh)

    def vote(self, c: Correction, vote):
        self.records.talk.log_correction(c.heard, c.better, vote)
        if vote == "useful":
            return self.records.library.add_item(c.better, c.zh, "chat", changed(c.heard, c.better), c.reason or "")
        return None

    def close(self):
        self.pool.shutdown()


def changed(before, after):
    a, b = before.split(), after.split()
    ops = [o for o in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if o[0] != "equal"]
    if not ops:
        return ""
    start, end = ops[0][3], max(ops[0][4], ops[0][3] + 1)
    if end - start < 2:
        end = min(end + 1, len(b))
    return " ".join(b[start:end]).strip(".,!?")

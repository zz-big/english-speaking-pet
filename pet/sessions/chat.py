"""A conversation: what the friend is told, the reply streamed sentence by sentence, the target words to use,
the Chinese of each line made in the background, and grammar checks for the summary afterwards.

The interface shows and speaks it; this keeps the talk and logs it. A turn comes to the interface as events, in the
order to show them, so every interface runs the same turn: open() for the friend's first line, turn() for each line
of the learner's, review() for the corrections at the end."""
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
    """One thing that happened in a turn, for the interface to show as it comes.

    chinese: the friend's line in Chinese (`text`), to go under it.
    used: a target phrase the learner just used (`text`: its English).
    reply: the friend starts to answer.
    sentence: one sentence of the answer (`text`): show it and say it.
    done: the answer is complete; `text` is a line to show and say instead when the model said nothing.
    failed: the model failed; the learner's line is not part of the talk.
    better: with corrections now, the corrected form of the learner's line (`text`).
    """
    kind: str
    text: str = ""


@dataclass(frozen=True)
class Correction:
    """A sentence the learner said and its correction; `reason` is None when the model could not explain it."""
    heard: str
    better: str
    reason: str | None = None
    zh: str = ""


@dataclass
class Review:
    """The corrections at the end of a talk: how many lines were checked, how many were corrected, the first few
    corrections (each explained when it is reached), and how many more there were."""
    said: int
    found: int
    corrections: Iterator[Correction]
    more: int


@dataclass
class Said:
    """One learner turn still in the conversation, and the grammar check of it once started."""
    turn_id: int
    text: str
    check: Future | None = None


def sentences(pieces):
    """Group streamed text into sentences so speech can start early."""
    buf = ""
    for piece in pieces:
        buf += piece
        while m := re.search(r"[.!?][\"')]*\s+", buf):
            yield buf[:m.end()].strip()
            buf = buf[m.end():]
    if buf.strip():
        yield buf.strip()


SORRY = "Sorry, could you say that again?"  # when the model said nothing
OPENING = "(Start: greet me briefly and ask one easy question.)"


class Chatting:
    def __init__(self, models, records: Records):
        self.models, self.records = models, records
        settings = records.settings.load()
        self.timing, self.level = settings.correct, settings.chat_level
        self.targets = records.progress.recent_phrases()  # shown to the learner, ticked off once used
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
        self.shown = False  # the friend's last line is already in Chinese on screen
        self.parts = []

    @property
    def last(self):
        """The friend's last line."""
        return self.messages[-1]["content"]

    def open(self):
        """The friend starts the talk: the events of its first line. ModelError when no model can be loaded."""
        self.models.ensure()
        return self.reply([{"role": "user", "content": OPENING}])

    def turn(self, text, voice, asr_ms=None, started=None):
        """The learner said (`voice`) or typed `text`: the events of the turn, as they come.
        `started`: when the learner stopped talking (time.perf_counter()), to measure how soon the answer began."""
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
                first = time.perf_counter()  # the interface has shown and started saying it
            if e.kind == "failed":
                return
        if better := self.log(text, voice, asr_ms, round((first - started) * 1000) if first else None):
            yield Event("better", better)

    def reply(self, messages, translate=False):
        """The friend's answer to `messages`, as events: sentence by sentence, so speech can start early."""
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
        """The reply is complete. Return the line to say instead when the model said nothing, and whether the
        Chinese of the reply is to be shown at once (otherwise it is made in the background)."""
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
        """The friend's last line in Chinese, now: the one already on its way if there is one.
        None once it is shown, so asking again does nothing."""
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
        """After the learner answered: the Chinese of what the friend had said, if it is ready; None otherwise."""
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
        """The target phrases the learner just used, now ticked off. Saying one unprompted in a talk is the
        strongest sign it can be said, so a spoken one also grades the say skill (once a day, as always)."""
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
        """Take the learner's line into the talk. Return the messages to reply to, and whether the reply is to
        come with its Chinese at once (the learner seems lost: the friend says it again, more simply)."""
        lost = bool(LOST.search(text))
        last = self.last
        self.messages.append({"role": "user", "content": text})
        if lost:
            return [{"role": "user", "content": EASIER.format(last)}], True
        return self.messages[-HISTORY:], False

    def unanswered(self):
        """No reply came: the learner's words are not part of the talk yet."""
        self.messages.pop()

    def log(self, text, voice, asr_ms, first_ms):
        """Log the finished turn; with corrections now, return the correction of it, if any."""
        turn_id = self.records.talk.log_turn("chat", text, voice, asr_ms, self.last, first_ms)
        self.said.append(Said(turn_id, text))
        if self.timing == "now":
            self.start_check()
            return self.better(self.said[-1])
        return None

    def hint(self):
        """A reply the learner could give: (Chinese, English)."""
        a = self.models.ask(HINT, HINT_INPUT.format(friend=self.last), HINT_SCHEMA)
        return a["reply_zh"], a["reply_en"]

    def undo(self):
        """Take back the learner's last words and the reply to them. Return what was taken back and the friend's
        line before it, or None when there is nothing to take back."""
        if not self.said:
            return None
        turn = self.said.pop()
        self.pending, self.shown = None, False  # it was the reply to the words taken back
        self.records.talk.mark_misheard(turn.turn_id)
        del self.messages[-2:]
        return turn.text, self.last

    @staticmethod
    def better(said):
        """The checked sentence's correction, or None; a failed check finds nothing."""
        try:
            return said.check.result()
        except ModelError:
            return None

    def start_check(self):
        """Check the learner's last sentence in the background; the model is idle while they talk."""
        if self.timing != "off" and self.said and self.said[-1].check is None:
            self.said[-1].check = self.pool.submit(check, self.models, self.said[-1].text)

    def end(self):
        if self.pending:
            self.pending.cancel()  # the talk is over: the checks for the summary go first
        self.start_check()

    def corrections(self):
        """(heard, better) for each sentence the checks corrected; empty when corrections are off."""
        if self.timing == "off":
            return []
        return [(t.text, better) for t in self.said if (better := self.better(t))]

    def review(self) -> Review | None:
        """End the talk; then the corrections to go through, or None when there is nothing to review
        (corrections are off, or the learner said nothing)."""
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
                yield Correction(heard, better)  # shown without a reason, and not offered for review
                continue
            yield Correction(heard, better, reason, zh)

    def vote(self, c: Correction, vote):
        """The learner's verdict on a correction: useful, misheard or unneeded. A useful one is kept as a phrase to
        learn; return whether it was new."""
        self.records.talk.log_correction(c.heard, c.better, vote)
        if vote == "useful":
            return self.records.library.add_item(c.better, c.zh, "chat", changed(c.heard, c.better), c.reason or "")
        return None

    def close(self):
        self.pool.shutdown()


def changed(before, after):
    """The part of the corrected sentence that differs, with one word of context: the gap to practise."""
    a, b = before.split(), after.split()
    ops = [o for o in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if o[0] != "equal"]
    if not ops:
        return ""
    start, end = ops[0][3], max(ops[0][4], ops[0][3] + 1)
    if end - start < 2:
        end = min(end + 1, len(b))
    return " ".join(b[start:end]).strip(".,!?")

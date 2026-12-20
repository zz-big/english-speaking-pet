import difflib
import re
import time
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from enum import StrEnum

from ..core import coach, context, profile
from ..core.agenda import Agenda
from ..core.ports import ModelError, Profile, SettingsStore
from ..core.rules import Skill, Vote
from ..core.text import contains, words
from ..agent import chat as talk
from ..agent import memory
from ..agent.correct import check, explain
from .desk import Desk

STOP = {"quit", "please quit", "stop", "please stop", "exit", "bye", "goodbye", "bye bye"}
LOST = re.compile(r"(don't|do not|didn't|can't|cannot) (really )?(understand|get it|know what you)"
                  r"|speak chinese|in chinese|what do you mean|say (that|it) again|repeat that"
                  r"|^(pardon|sorry|what)\W*$", re.I)
MAX_CORRECTIONS = 3


class EventKind(StrEnum):
    """In the order an interface shows them within a turn."""
    CHINESE = "chinese"  # the Chinese of the friend's line before
    USED = "used"  # a target the learner just said
    REPLY = "reply"  # the friend starts to answer
    SENTENCE = "sentence"
    DONE = "done"  # text: what to say instead when nothing came
    FAILED = "failed"  # the model did not answer; the turn is taken back
    BETTER = "better"  # a correction given straight away


@dataclass(frozen=True)
class Event:
    kind: EventKind
    text: str = ""


@dataclass(frozen=True)
class Correction:
    heard: str
    better: str
    reason: str | None = None
    zh: str = ""
    kind: str = ""


@dataclass(frozen=True)
class Remembered:
    learned: list
    asks: list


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
    used: tuple[str, ...] = ()  # targets first used in this turn
    voice: bool = False
    graded: bool = False


class Chatting:
    def __init__(self, models, desk: Desk, agenda: Agenda, settings: SettingsStore, log: Profile):
        self.models, self.desk, self.profile = models, desk, log
        chosen = settings.load()
        self.timing, self.level = chosen.correct, chosen.chat_level
        self.targets = agenda.chat_targets()
        self.practise = agenda.chat_focus()
        self.used = set()
        facts, _ = profile.merge(log.observations(), log.decisions())
        in_use = profile.current(facts, desk.clock)
        known = context.card(in_use)
        self.topic = coach.topic(in_use, log.topics(coach.TOPIC_GAP))
        self.system = talk.persona(self.level, [t.en for t in self.targets], known, self.practise)
        self.remembering = None
        self.messages = []
        # The oldest lines go into notes the model keeps, written in the background; messages[:folded] are in them.
        self.notes, self.folded, self.folding = "", 0, None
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
        failed = False
        for e in self.reply(talk.opening(self.topic, self.desk.clock.day().isoformat()), task="open"):
            failed = failed or e.kind == EventKind.FAILED
            yield e
        if not failed:  # a topic is used up only by an opening that was heard
            self.profile.opened_with(self.topic)

    def turn(self, text, voice, asr_ms=None, started=None):
        started = time.perf_counter() if started is None else started
        self.start_check()  # already under way if the interface said when the learner began to answer
        self.settle()
        if zh := self.answered_chinese():
            yield Event(EventKind.CHINESE, zh)
        used = self.notice(text)
        for t in used:
            yield Event(EventKind.USED, t.en)
        messages, at_once = self.answer(text)
        first = None
        for e in self.reply(messages, at_once, "easier" if at_once else "reply"):
            if e.kind == EventKind.FAILED:
                self.unanswered()
                self.used -= {t.id for t in used}
            yield e
            if e.kind == EventKind.SENTENCE and first is None:
                first = time.perf_counter()
            if e.kind == EventKind.FAILED:
                return
        if better := self.log(text, voice, asr_ms, round((first - started) * 1000) if first else None,
                              tuple(t.id for t in used)):
            yield Event(EventKind.BETTER, better)

    def reply(self, messages, translate=False, task="reply"):
        yield Event(EventKind.REPLY)
        self.parts = []
        try:
            for s in talk.reply(self.models, task, talk.with_notes(self.system, self.notes), messages):
                self.parts.append(s)
                yield Event(EventKind.SENTENCE, s)
        except ModelError:
            yield Event(EventKind.FAILED)
            return
        fallback, at_once = self.replied(translate)
        yield Event(EventKind.DONE, fallback or "")
        if at_once:
            try:
                if (zh := self.chinese_of_last()) is not None:
                    yield Event(EventKind.CHINESE, zh)
            except ModelError:
                pass  # the answer itself came through; the translation is only a help

    def replied(self, translate=False):
        fallback = None if self.parts else talk.SORRY
        self.messages.append({"role": "assistant", "content": " ".join(self.parts or [talk.SORRY])})
        self.shown = False
        at_once = translate or self.level == "beginner"
        if not at_once:
            self.pending = self.pool.submit(self.chinese, self.last)
        return fallback, at_once

    def chinese(self, text):
        return talk.chinese(self.models, text)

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

    def notice(self, text):
        used = []
        for t in self.targets:
            if t.id in self.used or not any(contains(text, form) for form in (t.en, *t.forms)):
                continue
            self.used.add(t.id)
            used.append(t)
        return used

    def settle(self):
        """Saying a target unprompted is the strongest sign it can be said, so a spoken one grades say; but only
        once the turn stands: until the next turn or the end, the learner can still say it was misheard."""
        if not self.said or self.said[-1].graded:
            return
        last = self.said[-1]
        last.graded = True
        for entry_id in last.used if last.voice else ():
            self.desk.progress.log(entry_id, "chat", skill=Skill.SAY, answer=last.text)

    def answer(self, text):
        lost = bool(LOST.search(text))
        last = self.last
        self.messages.append({"role": "user", "content": text})
        if lost:
            return talk.easier(last), True
        self.fold()
        return context.fit(self.messages[self.folded:]), False

    def fold(self):
        if self.folding and self.folding.done():
            try:
                self.notes, self.folded = self.folding.result()
            except ModelError:
                pass  # the newest lines that fit still go along; folding is tried again
            self.folding = None
        if self.folding is None and (n := context.to_fold(self.messages[self.folded:])):
            notes, lines, end = self.notes, self.messages[self.folded:self.folded + n], self.folded + n
            self.folding = self.pool.submit(lambda: (talk.notes(self.models, notes, lines), end))

    def unanswered(self):
        self.messages.pop()

    def log(self, text, voice, asr_ms, first_ms, used=()):
        turn_id = self.desk.talk.log_turn("chat", text, voice, asr_ms, self.last, first_ms)
        self.said.append(Said(turn_id, text, used=used, voice=voice))
        if self.timing == "now":
            self.start_check()
            return self.better(self.said[-1])
        return None

    def hint(self):
        return talk.hint(self.models, self.last)

    def undo(self):
        if not self.said:
            return None
        turn = self.said.pop()
        self.used -= set(turn.used)
        self.pending, self.shown = None, False  # it was the reply to the words taken back
        self.desk.talk.mark_misheard(turn.turn_id)
        del self.messages[-2:]
        # Notes under way or written may hold the lines taken back: they are written again from what is left.
        self.folding = None
        if self.folded > len(self.messages):
            self.notes, self.folded = "", 0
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
        self.settle()
        if self.said and self.remembering is None:
            self.remembering = self.pool.submit(self.remember, [(t.text, t.turn_id) for t in self.said])

    def remember(self, said):
        """What the learner said about themselves goes into the log; what it changes waits for their answer."""
        log = self.profile
        before = log.observations()
        facts, _ = profile.merge(before, log.decisions())
        found = memory.extract(self.models, self.desk.clock.day().isoformat(), [(f.slot, f.value) for f in facts],
                               [text for text, _ in said])
        at = self.desk.clock.now()
        log.observe([profile.Observation(0, at, slot, value, status, date, said[line][0], said[line][1])
                     for slot, value, status, date, line in found])
        seen = max((o.id for o in before), default=0)
        facts, waiting = profile.merge(log.observations(), log.decisions())
        return Remembered([f for f in facts if f.observation_id > seen], waiting)

    def remembered(self) -> "Remembered | None":
        self.end()
        try:
            return self.remembering.result() if self.remembering else None
        except ModelError:
            return None

    def confirm(self, proposal: profile.Proposal, yes):
        self.profile.decide(profile.Decision("yes" if yes else "no", proposal.observation.id))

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
                reason, zh, kind = explain(self.models, heard, better)
            except ModelError:
                yield Correction(heard, better)
                continue
            yield Correction(heard, better, reason, zh, kind)

    def vote(self, c: Correction, vote):
        self.desk.talk.log_correction(c.heard, c.better, vote, c.kind)
        if vote == Vote.USEFUL:
            return self.desk.library.add_item(c.better, c.zh, "chat", changed(c.heard, c.better), c.reason or "")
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

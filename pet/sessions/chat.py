import datetime as dt
import re
import time
from dataclasses import dataclass

from ..core import coach, context, profile
from ..core.agenda import Agenda
from ..core.model import Answer, Phrase
from ..core.ports import ModelError, Profile, SettingsStore
from ..core.rules import Activity, DecisionKind, Level, Skill, TurnKind
from ..core.text import contains, words
from ..agent import assist
from ..agent import chat as friend
from .about_learner import AboutLearner
from .background import Background
from .checking import Checker, Correction, LearnerLine, Review
from .conversation import Conversation
from .desk import Desk
from .last_line import LastLine
from .remembering import Remembered, Remembering

STOP = {"quit", "please quit", "stop", "please stop", "exit", "bye", "goodbye", "bye bye"}
LOST = re.compile(
    r"(?:sorry )?(?:(?:can|could|would) you )?(?:please )?"
    r"(?:pardon(?: me)?|sorry|what|what do you mean(?: by that)?|what is your mean|"
    r"(?:say (?:that|it) again|repeat (?:that|it|(?:the|your) question))(?: (?:more )?slowly| slower)?|"
    r"(?:say (?:that|it) )?in chinese|speak chinese|"
    r"i (?:do|did|can) not (?:really )?"
    r"(?:understand(?: (?:that|you|it|(?:the|your) question|what you (?:said|mean)))?"
    r"|get it|catch that|know what you (?:say|said|mean)))"
    r"(?: please)?(?: speak chinese)?")


# What a turn gives the interface, in the order it shows them.
@dataclass(frozen=True)
class Chinese:
    zh: str  # of the friend's line before


@dataclass(frozen=True)
class Used:
    target: str  # a target the learner just said


@dataclass(frozen=True)
class Reply:
    """The friend starts to answer."""


@dataclass(frozen=True)
class Sentence:
    text: str


@dataclass(frozen=True)
class Done:
    instead: str = ""  # what to say when nothing came


@dataclass(frozen=True)
class Failed:
    """The model did not answer; the turn is taken back."""


@dataclass(frozen=True)
class Better:
    text: str  # a correction given straight away


Event = Chinese | Used | Reply | Sentence | Done | Failed | Better


@dataclass(frozen=True)
class ChatView:
    """What an interface shows of a chat."""
    targets: tuple[str, ...]
    practise: str | None  # a kind of mistake the friend steers towards
    topic: profile.Fact | None
    used: int  # targets said so far
    said: int  # turns the learner has taken
    last: str  # the friend's last line
    name: str  # the friend's


class Chatting:
    def __init__(self, models, desk: Desk, agenda: Agenda, settings: SettingsStore, learner: Profile,
                 background: Background):
        self.models, self.desk, self.background = models, desk, background
        self.openings, self.learner = learner, AboutLearner(learner, agenda)
        self.settings = settings
        chosen = settings.load()
        self.level = chosen.chat_level
        self.targets: list[Phrase] = agenda.chat_targets()
        self.practise = agenda.chat_focus()
        in_use = self.learner.current()
        self.topic = coach.topic(in_use, learner.topics(coach.TOPIC_GAP))
        self.earlier = None if self.topic else self._earlier_line()
        self.card = context.card(in_use)
        self.conversation = Conversation()
        self.before: list[Conversation] = []  # the talk before each of the learner's turns, for taking one back
        self.folding = None  # notes being written in the background
        self.said: list[LearnerLine] = []
        self.chinese = LastLine(models, background, self.name)
        self.checker = Checker(models, desk.turns, background, chosen.correct)
        self.remembering = Remembering(models, self.learner, desk.turns, desk.clock, background)

    @property
    def _last(self):
        return self.conversation.last

    def view(self) -> ChatView:
        return ChatView(tuple(t.en for t in self.targets), self.practise, self.topic, len(self.conversation.used),
                        len(self.said), self.conversation.last if self.conversation.lines else "", self.name())

    def name(self):
        return self.settings.load().pet_name  # it may be given another while a chat is left open

    def open(self):
        self.models.ensure()  # here, not in the events: a model that cannot start is told before the chat shows
        return self._opening()

    def _unremembered(self):
        since = self.desk.clock.now() - dt.timedelta(days=coach.CATCH_UP_DAYS)
        return self.desk.turns.unremembered(since, coach.CATCH_UP_LINES)

    def _earlier_line(self):
        since = self.desk.clock.now() - dt.timedelta(days=coach.EARLIER_DAYS)
        lines = [x for x in self.openings.earlier_lines(since) if not LOST.fullmatch(" ".join(words(x.text)))]
        forgotten = [d.value for d in self.openings.decisions() if d.kind == DecisionKind.FORGET]
        return coach.earlier_line(lines, self.openings.lines_opened_with(), forgotten)

    def _opening(self):
        failed = False
        today, turn = self.desk.clock.day().isoformat(), self.openings.general_openings()
        for e in self._reply(friend.open(self.models, self._persona(), self.topic, today, turn,
                                          self.earlier.text if self.earlier else "")):
            failed = failed or isinstance(e, Failed)
            yield e
        if not failed:  # a topic is used up only by an opening that was heard
            self.openings.opened_with(self.topic, self.earlier)
            self.remembering.catch_up(self._unremembered())

    def turn(self, text, voice, asr_ms=None, started=None):
        started = time.perf_counter() if started is None else started
        self.start_check()  # already under way if the interface said when the learner began to answer
        self._settle()
        if zh := self.chinese.answered():
            yield Chinese(zh)
        used = self._notice(text)
        for t in used:
            yield Used(t.en)
        before = self.conversation
        spoken, at_once = self._answer(text, used, voice)
        first = None
        for e in self._reply(spoken, at_once):
            if isinstance(e, Failed):
                self.conversation = self.conversation.taken_back(before)
                yield e
                return
            yield e
            if isinstance(e, Sentence) and first is None:
                first = time.perf_counter()
        self.before.append(before)
        turn_id = self.desk.turns.log_turn(TurnKind.CHAT, text, voice, asr_ms, self._last,
                                          round((first - started) * 1000) if first else None)
        self.said.append(LearnerLine(turn_id, text, used=tuple(t.id for t in used), voice=voice))
        if better := self.checker.now(self.said[-1]):
            yield Better(better)

    def _persona(self):
        system = friend.persona(self.name(), self.level, [t.en for t in self.targets], self.card, self.practise)
        return friend.with_notes(system, self.conversation.notes)

    def _reply(self, spoken, translate=False):
        yield Reply()
        parts = []
        try:
            for s in spoken:
                parts.append(s)
                yield Sentence(s)
        except ModelError:
            yield Failed()
            return
        self.conversation = self.conversation.replied(" ".join(parts or [friend.FALLBACK]))
        at_once = translate or self.level == Level.BEGINNER
        self.chinese.replied(self._last, at_once)
        yield Done("" if parts else friend.FALLBACK)
        if at_once:
            try:
                if (zh := self.chinese_of_last()) is not None:
                    yield Chinese(zh)
            except ModelError:
                pass  # the answer itself came through; the translation is only a help

    def chinese_of_last(self):
        return self.chinese.now(self._last)

    def is_stop(self, text):
        return " ".join(words(text)) in STOP

    def _notice(self, text):
        return [t for t in self.targets
                if t.id not in self.conversation.used and any(contains(text, form) for form in (t.en, *t.forms))]

    def _settle(self):
        """Saying a target unprompted is the strongest sign it can be said, so a spoken one grades say; but only
        once the turn stands: until the next turn or the end, the learner can still say it was misheard."""
        if not self.said or self.said[-1].graded:
            return
        last = self.said[-1]
        last.graded = True
        for entry_id in last.used if last.voice else ():
            self.desk.progress.log(entry_id, Answer(Activity.CHAT, skill=Skill.SAY, text=last.text))

    def _answer(self, text, used, voice):
        last = self._last
        self.conversation = self.conversation.said(text, (t.id for t in used))
        if last and LOST.fullmatch(" ".join(words(text))):
            return friend.easier(self.models, last), True
        self._fold()
        return friend.reply(self.models, self._persona(), self.conversation.window(), voice=voice), False

    def _fold(self):
        if self.folding and self.folding.done():
            try:
                self.conversation = self.conversation.noted(*self.folding.result())
            except ModelError:
                pass  # the newest lines that fit still go along; folding is tried again
            self.folding = None
        if self.folding is None and (oldest := self.conversation.to_fold()):
            lines, end = oldest
            notes, basis = self.conversation.notes, self.conversation.lines[:end]
            self.folding = self.background.submit(
                lambda: (assist.summarize(self.models, notes, list(lines)), end, basis))

    def hint(self):
        return assist.hint(self.models, self._last)

    def undo(self):
        if not self.said:
            return None
        turn = self.said.pop()
        self.chinese.taken_back()
        self.desk.turns.mark_misheard(turn.turn_id)
        self.conversation = self.conversation.taken_back(self.before.pop())
        return turn.text, self._last

    def start_check(self):
        self.checker.start(self.said[-1] if self.said else None)

    def end(self):
        self.chinese.drop()
        self.start_check()
        self._settle()
        self.remembering.start([(t.text, t.turn_id) for t in self.said])

    def review(self) -> Review | None:
        self.end()
        return self.checker.review(self.said)

    def vote(self, c: Correction, vote):
        return self.checker.vote(c, vote)

    def remembered(self) -> Remembered | None:
        self.end()
        return self.remembering.result()

    def confirm(self, proposal: profile.Proposal, yes):
        self.learner.confirm(proposal, yes)

    def resume(self):
        """Gone back to after a while: what was chosen or forgotten in the settings meanwhile holds from here."""
        chosen = self.settings.load()
        self.level, self.checker.timing = chosen.chat_level, chosen.correct
        self.card = context.card(self.learner.current())

    def close(self):
        try:
            self._settle()
        finally:
            self.background.close()

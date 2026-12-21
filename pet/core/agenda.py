import datetime as dt

from . import coach
from .clock import Clock
from .model import Settings, Today
from .ports import Library, Profile, Queue, Records, SettingsStore, TurnLog
from .rules import CHAT_LEVELS, Activity, Language, Skill, TurnKind
from .text import language

MISTAKE_DAYS = 30


class Agenda:
    """What there is to do, read from the learning records when asked."""

    def __init__(self, library: Library, progress: Queue, settings: SettingsStore, turns: TurnLog,
                 profile: Profile, clock: Clock):
        self.library, self.progress, self.settings = library, progress, settings
        self.turns, self.profile, self.clock = turns, profile, clock

    @classmethod
    def of(cls, records: Records):
        return cls(records.library, records.progress, records.settings, records.turns, records.profile, records.clock)

    def more(self, n: int, settings: Settings | None = None):
        s = settings or self.settings.load()
        return self.library.unseen(s.deck, n)

    def deck_progress(self, settings: Settings | None = None):
        s = settings or self.settings.load()
        p = self.library.deck_progress(s.deck)
        return p, (-(-p.left // max(1, s.new_per_day)) if p.left else None)

    def untested(self):
        """Read again each time: answering moves entries on."""
        return self.progress.untested()

    def learned_today(self) -> int:
        return self.progress.learned_since(self.clock.bounds()[0])

    def today(self) -> Today:
        s = self.settings.load()
        end = self.clock.bounds()[1]
        progress = self.progress
        return Today(new=tuple(self.more(coach.new_today(s.new_per_day, self.learned_today()), s)),
                     untested=tuple(progress.untested()),
                     recall_zh=tuple(progress.due(Skill.RECALL_ZH, end)),
                     recall_en=tuple(progress.due(Skill.RECALL_EN, end)),
                     say=coach.to_say(progress.due(Skill.SAY, end), progress.never_said()))

    def done_today(self):
        done = self.turns.done_since(self.clock.bounds()[0])
        return done.get(Activity.TRANSLATE, 0), done.get(TurnKind.CHAT, 0)

    def spoken_today(self) -> int:
        """Sentences said in English; those said in Chinese, when translating into it, are not speaking practice."""
        return sum(language(said) == Language.ENGLISH
                   for said in self.turns.spoken_since(self.clock.bounds()[0]))

    def translations(self, n):
        level = CHAT_LEVELS[self.settings.load().chat_level]
        start, end = self.clock.bounds()
        weak = [i.id for skill in (Skill.RECALL_EN, Skill.RECALL_ZH) for i in self.progress.due(skill, end)]
        missed = self.progress.missed_translations(coach.MISSED_MOST, start)  # not again the same learning day
        weak = weak[:n * 2]
        filler = self.library.to_translate(level.translate_rank, n + len(missed) + len(weak))  # some may be taken
        return coach.translations(self.library.translations_of(missed), self.library.translations_of(weak), filler, n)

    def chat_targets(self):
        progress, end = self.progress, self.clock.bounds()[1]
        to_say = [i.id for i in (*progress.due(Skill.SAY, end), *progress.never_said())]
        at_risk = [i.id for i in progress.due(Skill.RECALL_EN, end)]
        recent = [p.id for p in progress.recent_phrases(coach.CHAT_TARGETS)]
        return progress.phrases(coach.chat_targets(to_say, at_risk, recent))

    def mistakes(self):
        return self.profile.error_kinds(self.clock.start(self.clock.day() - dt.timedelta(days=MISTAKE_DAYS)))

    def chat_focus(self):
        return coach.focus_kind(self.mistakes())

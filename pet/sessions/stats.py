import datetime as dt
import statistics

from ..core.agenda import Agenda
from ..core.ports import Memories, Records, Scheduler, SettingsStore, Statistics
from ..core.rules import DONE, STRONG_DAYS, Grade, Step, Strength, often_forgotten
from .desk import Desk
from .views import SkillView, StatsView

SPARK = "▁▂▃▄▅▆▇█"
TARGET = 0.9  # FSRS schedules a review when recall falls to this
MIN_REVIEWS = 20  # fewer than this and a percentage means little
FORGOTTEN = 9
WEEK, MONTH = 7, 30  # days looked back on: for what was done, and for how fast
FLASH_MS, FILL_MS = 4000, 10000  # an answer's time until there are some to go by


class Stats:
    def __init__(self, stats: Statistics, memories: Memories, desk: Desk, agenda: Agenda, settings: SettingsStore,
                 scheduler: Scheduler):
        self.stats, self.memories, self.desk, self.agenda = stats, memories, desk, agenda
        self.settings, self.scheduler, self.clock = settings, scheduler, desk.clock

    @classmethod
    def of(cls, records: Records):
        return cls(records.stats, records.progress, Desk.of(records), Agenda.of(records), records.settings,
                   records.scheduler)

    def _days_ago(self, n):
        return self.clock.now() - dt.timedelta(days=n)

    def _minutes_left(self, due, new):
        pace = self.stats.pace(self._days_ago(MONTH))
        per_new = sum(pace.get(e, default) for e, default in ((Step.FLASH, FLASH_MS), (Step.FILL, FILL_MS)))
        return (due * pace.get(Step.FILL, FILL_MS) + new * per_new) / 60000

    def streak(self):
        """A day not yet started does not break it."""
        days = sorted({self.clock.day(at) for at in self.stats.practice_times()}, reverse=True)
        count, day = 0, self.clock.day()
        if days and days[0] < day:
            day -= dt.timedelta(days=1)
        for d in days:
            if d != day - dt.timedelta(days=count):
                break
            count += 1
        return count

    def summary(self) -> StatsView:
        todo = self.agenda.today()
        due, new = todo.reviews(), len(todo.new) + len(todo.untested)
        graded = self.stats.spaced_grades(self._days_ago(WEEK))
        s = self.settings.load()
        progress, days = self.agenda.deck_progress(s)
        deck = next(d.title for d in self.desk.library.decks() if d.id == s.deck)
        return StatsView(deck=deck, learned=progress.learned, total=progress.total, days=days, per_day=s.new_per_day,
                         due=due, new=new, minutes=self._minutes_left(due, new), streak=self.streak(),
                         memory={k: len(v) for k, v in self._by_strength().items()},
                         recalled=sum(g != Grade.AGAIN for g in graded), graded=len(graded),
                         spent=self.stats.minutes_spent(self._days_ago(WEEK)),
                         forgotten=tuple(self.stats.forgotten(FORGOTTEN)),
                         too_easy=len(self.memories.known()))

    def _by_strength(self):
        buckets = {kind: [] for kind in Strength}
        items = {}
        for c in self.stats.card_states():
            items.setdefault(c.entry_id, []).append(c)
        t = self.clock.now()
        for entry, states in items.items():
            cards = [s for s in states if s.card]
            if often_forgotten(max((s.lapses or 0) for s in states)):
                buckets[Strength.WEAK].append(entry)
            elif states[0].step != DONE or not cards:
                buckets[Strength.LEARNING].append(entry)
            elif any(s.due < t for s in cards):
                buckets[Strength.FADING].append(entry)
            elif min(self.scheduler.stability(s.card) for s in cards) >= STRONG_DAYS:
                buckets[Strength.STRONG].append(entry)
            else:
                buckets[Strength.LEARNING].append(entry)
        return buckets

    def curve(self, card, days=(0, 1, 2, 4, 7, 14, 30)):
        t = self.clock.now()
        values = [self.scheduler.recall(card, t + dt.timedelta(days=d)) for d in days]
        line = "".join(SPARK[min(7, int(v * 8))] for v in values)
        return line, list(zip(days, values, strict=True))

    def detail(self, entry_id):
        skills = []
        for m in self.memories.memories(entry_id):
            line, points = self.curve(m.card)
            history = self.memories.history(entry_id, m.skill)[-8:]
            skills.append(SkillView(skill=m.skill, lapses=m.lapses, curve=line, points=tuple(points),
                                    due=m.due.astimezone(self.clock.zone()),
                                    grades=tuple((self.clock.day(h.at).strftime("%m-%d"), h.grade)
                                                 for h in history)))
        return self.desk.library.item(entry_id), self.desk.progress.confusions(entry_id), skills

    def tech(self):
        t = self.stats.tech()
        return t, self.stats.exercise_stats(), statistics.median(t.first_sound) if t.first_sound else 0

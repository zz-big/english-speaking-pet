import datetime as dt
import statistics

from ..core import agenda
from ..core.ports import Records
from ..core.rules import DONE, HARD_AFTER, STRONG_DAYS, Grade, Step
from .views import SkillView, StatsView

SPARK = "▁▂▃▄▅▆▇█"
TARGET = 0.9  # FSRS schedules a review when recall falls to this
MIN_REVIEWS = 20  # fewer than this and a percentage means little
FORGOTTEN = 9


def days_ago(records: Records, n):
    return records.clock.now() - dt.timedelta(days=n)


def minutes_left(records: Records, due, new):
    pace = records.stats.pace(days_ago(records, 30))
    per_new = sum(pace.get(e, default) for e, default in ((Step.FLASH, 4000), (Step.FILL, 10000)))
    return (due * pace.get(Step.FILL, 10000) + new * per_new) / 60000


def streak(records: Records):
    """A day not yet started does not break it."""
    clock = records.clock
    days = sorted({clock.day(at) for at in records.stats.practice_times()}, reverse=True)
    count, day = 0, clock.day()
    if days and days[0] < day:
        day -= dt.timedelta(days=1)
    for d in days:
        if d != day - dt.timedelta(days=count):
            break
        count += 1
    return count


def summary(records: Records) -> StatsView:
    todo = agenda.today(records)
    due, new = todo.reviews(), len(todo.new) + len(todo.untested)
    graded = records.stats.spaced_grades(days_ago(records, 7))
    s = records.settings.load()
    progress, days = agenda.deck_progress(records, s)
    deck = next(d.title for d in records.library.decks() if d.id == s.deck)
    return StatsView(deck=deck, learned=progress.learned, total=progress.total, days=days, per_day=s.new_per_day,
                     due=due, new=new, minutes=minutes_left(records, due, new), streak=streak(records),
                     memory={k: len(v) for k, v in memory(records).items()},
                     recalled=sum(g != Grade.AGAIN for g in graded), graded=len(graded),
                     spent=records.stats.minutes_spent(days_ago(records, 7)),
                     forgotten=tuple(records.stats.forgotten(FORGOTTEN)), too_easy=len(records.progress.known()))


def memory(records: Records):
    buckets = {"strong": [], "learning": [], "fading": [], "weak": []}
    items = {}
    for c in records.stats.card_states():
        items.setdefault(c.entry_id, []).append(c)
    t = records.clock.now()
    for entry, states in items.items():
        cards = [s for s in states if s.card]
        if max((s.lapses or 0) for s in states) >= HARD_AFTER:
            buckets["weak"].append(entry)
        elif states[0].step != DONE or not cards:
            buckets["learning"].append(entry)
        elif any(s.due < t for s in cards):
            buckets["fading"].append(entry)
        elif min(records.scheduler.stability(s.card) for s in cards) >= STRONG_DAYS:
            buckets["strong"].append(entry)
        else:
            buckets["learning"].append(entry)
    return buckets


def curve(records: Records, card, days=(0, 1, 2, 4, 7, 14, 30)):
    t = records.clock.now()
    values = [records.scheduler.recall(card, t + dt.timedelta(days=d)) for d in days]
    line = "".join(SPARK[min(7, int(v * 8))] for v in values)
    return line, list(zip(days, values, strict=True))


def detail(records: Records, entry_id):
    skills = []
    for m in records.progress.memories(entry_id):
        line, points = curve(records, m.card)
        history = records.progress.history(entry_id, m.skill)[-8:]
        skills.append(SkillView(skill=m.skill, lapses=m.lapses, curve=line, points=tuple(points),
                                due=m.due.astimezone(records.clock.zone()),
                                grades=tuple((records.clock.day(h.at).strftime("%m-%d"), h.grade) for h in history)))
    return records.library.item(entry_id), records.progress.confusions(entry_id), skills


def tech(records: Records):
    t = records.stats.tech()
    return t, records.stats.exercise_stats(), statistics.median(t.first_sound) if t.first_sound else 0

"""Statistics: what today holds, how much is remembered, and what keeps being forgotten."""
import datetime as dt
import statistics

from ..core import agenda
from ..core.ports import Records
from ..core.rules import DONE, HARD_AFTER, STRONG_DAYS, day_bounds, now
from .views import SkillView, StatsView

SPARK = "▁▂▃▄▅▆▇█"
TARGET = 0.9  # FSRS schedules a review when recall falls to this
MIN_REVIEWS = 20  # fewer than this and a percentage means little
FORGOTTEN = 9  # the most forgotten items listed


def local_day(iso):
    """The learning day an answer belongs to; days turn at 4 am."""
    return day_bounds(dt.datetime.fromisoformat(iso).astimezone())[0][:10] if iso else None


def days_ago(n):
    return (now() - dt.timedelta(days=n)).isoformat()


def minutes_left(records: Records, due, new):
    """Rough time for today's work, from this learner's own pace over the last month."""
    pace = records.stats.pace(days_ago(30))
    per_new = sum(pace.get(e, default) for e, default in (("flash", 4000), ("fill", 10000)))
    return (due * pace.get("fill", 10000) + new * per_new) / 60000


def streak(records: Records):
    """Learning days in a row up to today; a day not yet started does not break it."""
    days = sorted({local_day(at) for at in records.stats.practice_times()}, reverse=True)
    count, day = 0, dt.date.fromisoformat(day_bounds()[0][:10])
    if days and dt.date.fromisoformat(days[0]) < day:
        day -= dt.timedelta(days=1)
    for d in days:
        if dt.date.fromisoformat(d) != day - dt.timedelta(days=count):
            break
        count += 1
    return count


def summary(records: Records) -> StatsView:
    todo = agenda.today(records)
    due, new = todo.reviews(), len(todo.new) + len(todo.untested)
    graded = records.stats.spaced_grades(days_ago(7))
    s = records.settings.load()
    progress, days = agenda.deck_progress(records, s)
    deck = next(d.title for d in records.library.decks() if d.id == s.deck)
    return StatsView(deck=deck, learned=progress.learned, total=progress.total, days=days, per_day=s.new_per_day,
                     due=due, new=new, minutes=minutes_left(records, due, new), streak=streak(records),
                     memory={k: len(v) for k, v in memory(records).items()},
                     recalled=sum(g != "again" for g in graded), graded=len(graded),
                     spent=records.stats.minutes_spent(days_ago(7)),
                     forgotten=tuple(records.stats.forgotten(FORGOTTEN)))


def memory(records: Records):
    """Each started item in one bucket: strong, learning, fading or weak."""
    buckets = {"strong": [], "learning": [], "fading": [], "weak": []}
    items = {}
    for c in records.stats.card_states():
        items.setdefault(c.entry_id, []).append(c)
    t = now().isoformat()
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
    """Chance of remembering, today and after some days without review."""
    t = now()
    values = [records.scheduler.recall(card, t + dt.timedelta(days=d)) for d in days]
    line = "".join(SPARK[min(7, int(v * 8))] for v in values)
    return line, list(zip(days, values, strict=True))


def detail(records: Records, entry_id):
    """One item's page: the item, what it is mixed up with, and each skill's forgetting curve and recent grades."""
    skills = []
    for m in records.progress.memories(entry_id):
        line, points = curve(records, m.card)
        history = records.progress.history(entry_id, m.skill)[-8:]
        skills.append(SkillView(skill=m.skill, lapses=m.lapses, curve=line, points=tuple(points),
                                due=dt.datetime.fromisoformat(m.due).astimezone(),
                                grades=tuple((local_day(h.at)[5:], h.grade) for h in history)))
    return records.library.item(entry_id), records.progress.confusions(entry_id), skills


def tech(records: Records):
    """For whoever tunes the app: recognition, latency, correction votes, time per exercise, and the median
    time to the first sound of a reply."""
    t = records.stats.tech()
    return t, records.stats.exercise_stats(), statistics.median(t.first_sound) if t.first_sound else 0

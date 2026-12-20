import datetime as dt

from . import coach
from .model import Settings, Today
from .ports import Records
from .rules import CHAT_LEVELS, Skill, Step, day_bounds, learning_day, path

MISTAKE_DAYS = 30


def more(records: Records, n: int, settings: Settings | None = None):
    s = settings or records.settings.load()
    return records.library.unseen(s.deck, n)


def deck_progress(records: Records, settings: Settings | None = None):
    s = settings or records.settings.load()
    p = records.library.deck_progress(s.deck)
    return p, (-(-p.left // max(1, s.new_per_day)) if p.left else None)


def learned_today(records: Records) -> int:
    return records.progress.learned_since(day_bounds()[0])


def today(records: Records) -> Today:
    s = records.settings.load()
    end = day_bounds()[1]
    progress = records.progress
    return Today(new=tuple(more(records, max(0, s.new_per_day - learned_today(records)), s)),
                 untested=tuple(progress.untested()),
                 recall_zh=tuple(progress.due(Skill.RECALL_ZH, end)),
                 recall_en=tuple(progress.due(Skill.RECALL_EN, end)),
                 say=tuple(i for i in (*progress.due(Skill.SAY, end), *progress.never_said())
                           if Step.SAY in path(i.kind)))


def done_today(records: Records):
    done = records.talk.done_since(day_bounds()[0])
    return done.get("translate", 0), done.get("chat", 0)


def translations(records: Records, n):
    level = CHAT_LEVELS[records.settings.load().chat_level]
    start, end = day_bounds()
    library = records.library
    weak = [i.id for skill in (Skill.RECALL_EN, Skill.RECALL_ZH) for i in records.progress.due(skill, end)]
    missed = records.progress.missed_translations(coach.MISSED_MOST, start)  # not again the same learning day
    weak = weak[:n * 2]
    filler = library.to_translate(level.translate_rank, n + len(missed) + len(weak))  # some may be taken already
    return coach.translations(library.translations_of(missed), library.translations_of(weak), filler, n)


def chat_targets(records: Records):
    progress, end = records.progress, day_bounds()[1]
    to_say = [i.id for i in (*progress.due(Skill.SAY, end), *progress.never_said())]
    at_risk = [i.id for i in progress.due(Skill.RECALL_EN, end)]
    recent = [p.id for p in progress.recent_phrases(coach.CHAT_TARGETS)]
    return progress.phrases(coach.chat_targets(to_say, at_risk, recent))


def mistakes(records: Records):
    since = dt.datetime.combine(learning_day() - dt.timedelta(days=MISTAKE_DAYS), dt.time(), dt.timezone.utc)
    return records.profile.error_kinds(since.isoformat())


def chat_focus(records: Records):
    return coach.focus_kind(mistakes(records))

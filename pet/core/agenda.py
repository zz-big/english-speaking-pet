from .model import Settings, Today
from .ports import Records
from .rules import day_bounds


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
                 recall_zh=tuple(progress.due("recall_zh", end)),
                 recall_en=tuple(progress.due("recall_en", end)),
                 say=(*progress.due("say", end), *progress.never_said()))

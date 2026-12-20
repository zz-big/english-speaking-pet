from ..core import agenda, coach
from ..core.ports import Records
from .views import MenuView


def today(records: Records, items, silent) -> MenuView:
    todo, s = agenda.today(records), records.settings.load()
    progress, days = agenda.deck_progress(records, s)
    deck = next(d for d in records.library.decks() if d.id == s.deck)
    last = next(iter(records.articles.all()), None)
    translated, chatted = agenda.done_today(records)
    return MenuView(items, new=len(todo.new), due=len(todo.recall_zh), tests=todo.to_write(),
                    to_say=0 if silent else todo.to_say(), deck=deck.title,
                    silent=silent, learned=progress.learned, total=progress.total, days=days,
                    article=last.title if last else "", next=coach.next_step(todo, silent, translated, chatted),
                    translated=translated, chatted=chatted)


def silent(records: Records):
    return records.settings.load().silent


def first_run(records: Records):
    """Also when the deck chosen is no longer in the library, rebuilt without it."""
    deck = records.settings.load().deck
    return not any(d.id == deck for d in records.library.decks())

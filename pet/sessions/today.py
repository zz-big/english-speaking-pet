"""The front page: what today holds and how far the deck is."""
from ..core import agenda
from ..core.ports import Records
from .views import MenuView


def today(records: Records, items, silent) -> MenuView:
    """`items`: the menu's item names in order."""
    todo, s = agenda.today(records), records.settings.load()
    progress, days = agenda.deck_progress(records, s)
    deck = next(d for d in records.library.decks() if d.id == s.deck)
    last = next(iter(records.articles.all()), None)
    return MenuView(items, new=len(todo.new), due=len(todo.recall_zh), tests=todo.tests(silent), deck=deck.title,
                    silent=silent, learned=progress.learned, total=progress.total, days=days,
                    article=last.title if last else "")


def silent(records: Records):
    """Whether the learner practises without speaking by default."""
    return records.settings.load().silent


def first_run(records: Records):
    """No deck chosen yet."""
    return not records.settings.load().deck

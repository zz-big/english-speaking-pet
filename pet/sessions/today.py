from ..core import coach
from ..core.agenda import Agenda
from ..core.ports import Articles, Library, SettingsStore
from ..core.rules import DayStep
from .views import Ahead, MenuView


def today(agenda: Agenda, library: Library, articles: Articles, items, silent) -> MenuView:
    todo, s = agenda.today(), agenda.settings.load()
    progress, days = agenda.deck_progress(s)
    deck = next(d for d in library.decks() if d.id == s.deck)
    last = next(iter(articles.all()), None)
    translated, chatted = agenda.done_today()
    return MenuView(items, new=len(todo.new), due=len(todo.recall_zh), tests=todo.to_write(),
                    to_say=0 if silent else todo.to_say(), deck=deck.title,
                    silent=silent, learned=progress.learned, total=progress.total, days=days,
                    article=last.title if last else "", next=coach.next_step(todo, silent, translated, chatted),
                    translated=translated, chatted=chatted, spoken=agenda.spoken_today(), day=agenda.clock.day())


def after(day: MenuView, left: DayStep) -> Ahead:
    return Ahead(day.next if day.next != left else None, day.next is None, day)


def first_run(settings: SettingsStore, library: Library):
    """Also when the deck chosen is no longer in the library, rebuilt without it."""
    deck = settings.load().deck
    return not any(d.id == deck for d in library.decks())

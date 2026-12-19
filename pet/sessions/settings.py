"""Settings: the choices each setting offers, saving them, and what they set off (the voice's speed, models)."""
from dataclasses import dataclass

from ..core.ports import Records
from ..core.rules import CHAT_LEVELS
from .views import SettingsView

SPEEDS = ("slow", "normal", "fast", "auto")
TIMINGS = ("end", "now", "off")
PER_DAY = ("10", "20", "30")
MOST_PER_DAY = 200
RATES = {"slow": 130, "normal": 165, "fast": 195}  # words a minute
LEVELS = tuple(CHAT_LEVELS)
VOICES = (False, True)  # silent: speaking aloud is fine, or not
KINDS = ("llm", "asr")


@dataclass(frozen=True)
class Leaving:
    """What is sent off the computer: the learner's voice (asr) or the text of talks and answers (llm)."""
    kind: str
    host: str


@dataclass(frozen=True)
class Switched:
    """What switching a model came to: model files missing (nothing changed), or where data now goes."""
    missing: tuple = ()
    leaving: Leaving | None = None


class ModelChoice:
    """The models settings can switch between: the built-in ones and those config.toml adds (`config`, its
    `<kind>_choices`). The choice is saved per kind; one that no longer exists in config.toml falls back to the
    default. A label of "" is the built-in model, which each interface names itself."""

    def __init__(self, config, settings, models):
        """`settings` is where the choice is kept (core.ports.SettingsStore); `models` gets the one to `use`."""
        self.config, self.settings, self.models = config, settings, models

    def choices(self, kind):
        return getattr(self.config, f"{kind}_choices")

    def options(self, kind):
        """(id, label) of each model of a kind."""
        return [(c.id, c.label) for c in self.choices(kind)]

    def label(self, kind):
        return self.current(kind).label

    def current(self, kind):
        saved = getattr(self.settings.load(), f"{kind}_model")
        default = getattr(self.config, kind)
        return next((c for c in self.choices(kind) if c.id == saved),
                    next(c for c in self.choices(kind) if c.model == default))

    def missing(self, model):
        """Model files missing for this model, as shown; the app cannot start or switch to it without them."""
        return tuple(str(p.relative_to(self.config.root) if p.is_relative_to(self.config.root) else p)
                     for p in (model.file, model.projector) if p and not p.exists())

    def leaving(self, kind, model=None):
        """Where this kind's data goes when it leaves the computer, or None."""
        model = model or self.current(kind).model
        return Leaving(kind, model.host) if model.remote else None

    def switch(self, kind, id) -> Switched:
        """Use another model from now on."""
        choice = next(c for c in self.choices(kind) if c.id == id)
        if missing := self.missing(choice.model):
            return Switched(missing)
        self.settings.save(**{f"{kind}_model": id})
        self.models.use(**{kind: choice.model})
        return Switched(leaving=self.leaving(kind, choice.model))


class Setting:
    def __init__(self, records: Records, chosen=None):
        """Without `chosen` the models cannot be switched."""
        self.records, self.chosen = records, chosen

    def load(self):
        return self.records.settings.load()

    def save(self, **changes):
        self.records.settings.save(**changes)

    def view(self) -> SettingsView:
        s = self.load()
        deck = self.deck(s.deck)
        models = (self.chosen.label("llm"), self.chosen.label("asr")) if self.chosen else None
        return SettingsView(deck.title, deck.note, s.new_per_day, s.chat_level, s.speed, s.correct, s.silent, models)

    def deck(self, deck_id):
        return next(d for d in self.records.library.decks() if d.id == deck_id)

    def decks(self):
        """Every deck, in order, under the goal it is listed by: [(goal, [deck, ...])]."""
        groups = {}
        for d in self.records.library.decks():
            groups.setdefault(d.shelf, []).append(d)
        return list(groups.items())

    def pick_deck(self, answer):
        """The deck whose number (counted through all goals from 1) the learner typed; False when it is not one."""
        decks = [d for _, group in self.decks() for d in group]
        if answer.isdigit() and 1 <= int(answer) <= len(decks):
            self.save(deck=decks[int(answer) - 1].id)
            return True
        return False

    def per_day(self, answer):
        """A daily number the learner typed, or None when it is not one."""
        if answer.isdigit() and 1 <= int(answer) <= MOST_PER_DAY:
            return int(answer)
        return None

    def speech_rate(self):
        """Words a minute for the voice: the setting, or the chat difficulty's speed when it is automatic."""
        s = self.load()
        return RATES[CHAT_LEVELS[s.chat_level].speed if s.speed == "auto" else s.speed]

    def models(self, kind):
        """(id, label) of each model of a kind, and the current one's id."""
        return self.chosen.options(kind), self.chosen.current(kind).id

    def switch_model(self, kind, id) -> Switched:
        return self.chosen.switch(kind, id)

    def leaving(self):
        """Where the models in use send data off the computer: told once, before anything is sent."""
        if not self.chosen:
            return []
        return [w for kind in KINDS if (w := self.chosen.leaving(kind))]

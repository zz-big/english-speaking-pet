import re
from dataclasses import dataclass

from ..core.ports import WORDS_A_MINUTE, Library, SettingsStore
from ..core.rules import CHAT_LEVELS, Backend, Coat, Liveliness, ModelKind, PetSize, Speed, Theme, Timing
from .about_learner import AboutLearner
from .views import SettingsView

SPEEDS = tuple(Speed)
TIMINGS = tuple(Timing)
COATS = tuple(Coat)
THEMES = tuple(Theme)
PET_SIZES = tuple(PetSize)
LIVELINESS = tuple(Liveliness)
PER_DAY = ("10", "20", "30")
OWN = "own"  # picked instead of one of a few numbers: the learner types their own
MOST_PER_DAY = 200
RATES = {Speed.SLOW: 130, Speed.NORMAL: WORDS_A_MINUTE, Speed.FAST: 195}  # words a minute
LEVELS = tuple(CHAT_LEVELS)
# Settings with a few values to choose from, saved as chosen
CHOICES = {"chat_level": LEVELS, "speed": SPEEDS, "correct": TIMINGS, "coat": COATS, "theme": THEMES,
           "pet_size": PET_SIZES, "liveliness": LIVELINESS}
VOICES = (False, True)
REMINDERS = (30, 10, 0)  # minutes between the pet's questions; 0: never
MOST_MINUTES = 240
LONGEST_NAME = 12


def _number(answer, most):
    return int(answer) if answer.isdigit() and 1 <= int(answer) <= most else None


@dataclass(frozen=True)
class Leaving:
    kind: str
    host: str


@dataclass(frozen=True)
class Switched:
    missing: tuple = ()
    leaving: Leaving | None = None


class ModelChoice:
    """A label of "" is the built-in model, which each interface names itself."""

    def __init__(self, config, settings, models):
        self.config, self.settings, self.models = config, settings, models

    def choices(self, kind):
        return self.config.choices[kind]

    def options(self, kind):
        return [(c.id, c.label) for c in self.choices(kind)]

    def current(self, kind):
        saved = getattr(self.settings.load(), f"{kind}_model")
        return next((c for c in self.choices(kind) if c.id == saved), self.config.default(kind))

    def missing(self, model):
        return tuple(str(p.relative_to(self.config.root) if p.is_relative_to(self.config.root) else p)
                     for p in (model.file, model.projector) if p and not p.exists())

    def leaving(self, kind, model=None):
        model = model or self.current(kind).model
        return Leaving(kind, model.host) if model.remote else None

    def switch(self, kind, id) -> Switched:
        choice = next(c for c in self.choices(kind) if c.id == id)
        if missing := self.missing(choice.model):
            return Switched(missing)
        self.settings.save(**{f"{kind}_model": id})
        self.models.use(kind, choice.model)
        return Switched(leaving=self.leaving(kind, choice.model))


@dataclass(frozen=True)
class AccelerationView:
    mode: Backend
    options: tuple
    running: dict
    overrides: dict
    remote: tuple
    device: str
    memory: int
    checked: str
    recommended: Backend | None
    busy: bool
    allocations: dict  # by the models that run together


class Acceleration:
    def __init__(self, runtime):
        self.runtime = runtime

    def view(self):
        runtime = self.runtime
        hw = runtime.hardware
        current = hw.selected.copy()
        device = current.get(ModelKind.LLM) or current.get(ModelKind.ASR)
        allocations = {frozenset(plan): {k: (d.id if d.id != "none" else Backend.CPU) if d else runtime.specs[k].device
                                         for k, d in plan.items()} for plan in hw.plans.values()}
        return AccelerationView(hw.mode, (Backend.AUTO, *hw.available),
                                {kind: d.backend for kind, d in current.items()},
                                {k: s.device for k, s in runtime.specs.items() if s.device},
                                tuple(k for k, s in runtime.specs.items() if not s.file),
                                device.name if device else "", device.memory if device else 0,
                                hw.checked, hw.recommended, runtime.busy, allocations)

    def apply(self, mode=None):
        yield from self.runtime.configure(mode)


class Setting:
    def __init__(self, settings: SettingsStore, library: Library, learner: AboutLearner, chosen=None):
        self.settings, self.library, self.learner, self.chosen = settings, library, learner, chosen

    def load(self):
        return self.settings.load()

    def save(self, **changes):
        self.settings.save(**changes)

    def view(self) -> SettingsView:
        s = self.load()
        deck = self.deck(s.deck)
        models = {kind: self.chosen.current(kind).label for kind in ModelKind} if self.chosen else {}
        return SettingsView(s, deck.title, deck.note, len(self.learner.facts()), models)

    def deck(self, deck_id):
        return next(d for d in self.library.decks() if d.id == deck_id)

    def decks(self):
        groups = {}
        for d in self.library.decks():
            groups.setdefault(d.shelf, []).append(d)
        return list(groups.items())

    def pick_deck(self, deck_id):
        if not any(d.id == deck_id for d in self.library.decks()):
            raise KeyError(deck_id)
        self.save(deck=deck_id)

    def per_day(self, answer):
        return _number(answer, MOST_PER_DAY)

    def remind_every(self, answer):
        return _number(answer, MOST_MINUTES)

    def pet_name(self, answer):
        """English letters: the cat says its name in an English chat."""
        name = " ".join(answer.split())
        return name if len(name) <= LONGEST_NAME and re.fullmatch(r"[A-Za-z]+([ '-][A-Za-z]+)*", name) else None

    def speech_rate(self):
        s = self.load()
        return RATES[CHAT_LEVELS[s.chat_level].speed if s.speed == Speed.AUTO else s.speed]

    def models(self, kind):
        return self.chosen.options(kind), self.chosen.current(kind).id

    def switch_model(self, kind, id) -> Switched:
        return self.chosen.switch(kind, id)

    def pet_at(self):
        """Where the desktop pet was left, or None."""
        x, _, y = self.load().pet_at.partition(",")
        return (int(x), int(y)) if x.lstrip("-").isdigit() and y.lstrip("-").isdigit() else None

    def place_pet(self, x, y):
        self.save(pet_at=f"{int(x)},{int(y)}")

    def leaving(self):
        if not self.chosen:
            return []
        return [w for kind in ModelKind if (w := self.chosen.leaving(kind))]

from ..agent.runtime import Runner
from ..core.agenda import Agenda
from ..core.ports import ModelFiles, Records
from ..core.rules import ModelKind
from . import today
from .about_learner import AboutLearner
from .articles import Reading
from .background import Background
from .backups import Keeping
from .chat import Chatting
from .desk import Desk
from .quiz import Quizzing
from .settings import Acceleration, Setting
from .stats import Stats
from .study import Studying
from .test import Testing
from .translate import Translating


class Sessions:
    """Where each session gets only the parts of the learning records it uses."""

    def __init__(self, records: Records, models=None, chosen=None, background=Background, hears=True, files=None,
                 about=None, acceleration=None):
        self.acceleration = Acceleration(acceleration) if acceleration else None
        self._records, self._chosen, self._background = records, chosen, background
        self._files = files
        self.about = about  # core.model.About
        self.hears = hears  # False: no microphone or speech here, the learner types
        self._desk, self._agenda = Desk.of(records), Agenda.of(records)
        self._models = Runner(models, records.calls, self._model) if models is not None else None
        self._stats = Stats.of(records)

    def _model(self):
        return self._chosen.current(ModelKind.LLM).id if self._chosen else ""

    def fetching(self) -> ModelFiles | None:
        """The models still to be fetched before anything else, if any."""
        return self._files if self._files and self._files.missing() else None

    def studying(self):
        return Studying(self._desk, self._agenda)

    def testing(self, silent):
        return Testing(self._desk, self._agenda, self._models, silent)

    def quizzing(self):
        return Quizzing(self._desk, self._agenda)

    def translating(self, to_english):
        return Translating(self._models, self._desk, self._agenda, to_english)

    def chatting(self):
        return Chatting(self._models, self._desk, self._agenda, self._records.settings, self._records.profile,
                        self._background())

    def reading(self):
        return Reading(self._records.articles, self._models, self._model(), self._background(),
                       self._records.library, self._records.progress)

    def keeping(self):
        return Keeping(self._records.backups, self._records.settings)

    def about_learner(self):
        return AboutLearner(self._records.profile, self._agenda)

    def setting(self):
        return Setting(self._records.settings, self._records.library, self.about_learner(), self._chosen)

    def today(self, items, silent):
        return today.today(self._agenda, self._records.library, self._records.articles, items, silent)

    def after(self, left, items, silent):
        return today.after(self.today(items, silent), left)

    def first_run(self):
        return today.first_run(self._records.settings, self._records.library)

    def silent(self):
        return not self.hears or self._records.settings.load().silent

    def summary(self):
        return self._stats.summary()

    def detail(self, entry_id):
        return self._stats.detail(entry_id)

    def too_easy(self):
        return self._records.progress.known()

    def bring_back(self, entry_id):
        self._records.progress.bring_back(entry_id)

    def tech(self):
        return self._stats.tech()

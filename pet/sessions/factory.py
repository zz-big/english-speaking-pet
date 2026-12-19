from ..agent.runtime import Runner
from ..core.ports import Records
from . import stats, today
from .articles import Reading
from .chat import Chatting
from .memory import Remembering
from .settings import Setting
from .study import Studying
from .test import Testing
from .translate import Translating


class Sessions:
    def __init__(self, records: Records, models=None, chosen=None):
        self._records, self._chosen = records, chosen
        self._models = Runner(models, records.calls, self._model) if models is not None else None

    def _model(self):
        return self._chosen.current("llm").id if self._chosen else ""

    def studying(self):
        return Studying(self._records)

    def testing(self, silent):
        return Testing(self._records, self._models, silent)

    def translating(self, to_english):
        return Translating(self._models, self._records, to_english)

    def chatting(self):
        return Chatting(self._models, self._records)

    def reading(self):
        return Reading(self._records, self._models, self._model())

    def remembering(self):
        return Remembering(self._records)

    def setting(self):
        return Setting(self._records, self._chosen)

    def today(self, items, silent):
        return today.today(self._records, items, silent)

    def first_run(self):
        return today.first_run(self._records)

    def silent(self):
        return today.silent(self._records)

    def summary(self):
        return stats.summary(self._records)

    def detail(self, entry_id):
        return stats.detail(self._records, entry_id)

    def too_easy(self):
        return self._records.progress.known()

    def bring_back(self, entry_id):
        self._records.progress.bring_back(entry_id)

    def tech(self):
        return stats.tech(self._records)

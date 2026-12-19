"""Every session, made over the same records and models: the one thing an interface is given.

app.py builds it once; an interface asks it for a session when the learner opens a page, and never holds the
records or models itself."""
from ..core.ports import Records
from . import phrases, stats, today
from .articles import Reading
from .chat import Chatting
from .settings import Setting
from .study import Studying
from .test import Testing
from .translate import Translating


class Sessions:
    def __init__(self, records: Records, models=None, chosen=None):
        """`chosen` (settings.ModelChoice) lets settings switch models; without it they cannot be."""
        self._records, self._models, self._chosen = records, models, chosen

    def studying(self):
        return Studying(self._records)

    def testing(self, silent):
        return Testing(self._records, self._models, silent)

    def translating(self, to_english):
        return Translating(self._models, self._records, to_english)

    def chatting(self):
        return Chatting(self._models, self._records)

    def reading(self):
        translator = self._chosen.current("llm").id if self._chosen else ""
        return Reading(self._records, self._models, translator)

    def setting(self):
        return Setting(self._records, self._chosen)

    def today(self, items, silent):
        return today.today(self._records, items, silent)

    def first_run(self):
        return today.first_run(self._records)

    def silent(self):
        """Whether the learner practises without speaking by default."""
        return today.silent(self._records)

    def add_phrase(self, en, zh, gap=""):
        return phrases.add(self._records, en, zh, gap)

    def summary(self):
        return stats.summary(self._records)

    def detail(self, entry_id):
        return stats.detail(self._records, entry_id)

    def tech(self):
        return stats.tech(self._records)

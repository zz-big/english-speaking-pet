"""Every session, made over the same records and models: the one thing an interface is given.

app.py builds it once; an interface asks it for a session when the learner opens a page, and never holds the
records or models itself."""
from ..core.ports import Records
from . import phrases, stats, today
from .chat import Chatting
from .settings import Setting
from .study import Studying
from .test import Testing
from .translate import Translating


class Sessions:
    def __init__(self, records: Records, models=None, chosen=None):
        """`chosen` (settings.ModelChoice) lets settings switch models; without it they cannot be."""
        self.records, self.models, self.chosen = records, models, chosen

    def studying(self):
        return Studying(self.records)

    def testing(self, silent):
        return Testing(self.records, self.models, silent)

    def translating(self, to_english):
        return Translating(self.models, self.records, to_english)

    def chatting(self):
        return Chatting(self.models, self.records)

    def setting(self):
        return Setting(self.records, self.chosen)

    def today(self, items, silent):
        return today.today(self.records, items, silent)

    def first_run(self):
        return today.first_run(self.records)

    def silent(self):
        """Whether the learner practises without speaking by default."""
        return today.silent(self.records)

    def add_phrase(self, en, zh, gap=""):
        return phrases.add(self.records, en, zh, gap)

    def summary(self):
        return stats.summary(self.records)

    def detail(self, entry_id):
        return stats.detail(self.records, entry_id)

    def tech(self):
        return stats.tech(self.records)

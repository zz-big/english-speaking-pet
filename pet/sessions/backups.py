from pathlib import Path

from ..core.model import Backup
from ..core.ports import Backups, SettingsStore

# Settings of this computer, not the learner's.
HERE = ("llm_model", "asr_model", "pet_hidden", "in_dock", "pet_at", "coat", "theme", "pet_size")


class Keeping:
    """Copies of the learning records, and going back to one."""

    def __init__(self, backups: Backups, settings: SettingsStore):
        self.backups, self.settings = backups, settings

    @property
    def folder(self) -> Path:
        return self.backups.folder

    def all(self) -> list[Backup]:
        return self.backups.all()

    def make(self) -> Backup:
        return self.backups.make()

    def restore(self, name):
        """What there is now is copied first, so going back can itself be undone."""
        self.backups.make()
        here = self.settings.load()
        self.backups.restore(name)
        self.settings.save(**{k: getattr(here, k) for k in HERE})

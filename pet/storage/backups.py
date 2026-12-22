import contextlib
import datetime as dt
import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING

from ..core.model import Backup
from ..core.ports import BackupError
from . import sql

if TYPE_CHECKING:
    from .store import Database

SUFFIX = ".db"
NAMED = "taotao-%Y-%m-%d-%H%M%S"  # the local time it was made, which moving the file does not change


class SqlBackups:
    """Whole copies of user.db in one folder, which the learner may take to another computer."""

    def __init__(self, db: "Database", folder):
        self.db, self.folder = db, Path(folder)

    def make(self):
        name = self.db.clock.now().astimezone(self.db.clock.zone()).strftime(NAMED)
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            path, n = self.folder / f"{name}{SUFFIX}", 1
            while path.exists():
                n += 1
                path = self.folder / f"{name}-{n}{SUFFIX}"
            part = path.with_suffix(".part")  # not listed until it is whole
            part.unlink(missing_ok=True)
            with self.db.lock, contextlib.closing(sqlite3.connect(part)) as target:
                self.db.conn.backup(target)
            part.replace(path)
        except (OSError, sqlite3.Error) as e:
            raise BackupError(str(e)) from e
        if not (made := self._read(path)):
            raise BackupError(path.name)
        return made

    def all(self):
        found = [b for p in self.folder.glob(f"*{SUFFIX}") if (b := self._read(p))]
        return sorted(found, key=lambda b: (b.at, len(b.name), b.name), reverse=True)

    def restore(self, name):
        path = self.folder / name
        if not self._read(path):
            raise BackupError(name)
        try:
            with contextlib.closing(_open(path)) as source, \
                    contextlib.closing(sqlite3.connect(":memory:", isolation_level=None)) as copy:
                source.backup(copy)
                self.db.prepare(copy)  # it may come from an older version; the records change only once it is ready
                with self.db.lock:
                    copy.backup(self.db.conn)
        except (OSError, sqlite3.Error) as e:
            raise BackupError(str(e)) from e

    def _read(self, path):
        """None for a file that is not a whole copy, or comes from a later version."""
        with contextlib.suppress(OSError, sqlite3.Error), contextlib.closing(_open(path)) as copy:
            if copy.execute(sql.CHECK).fetchone()[0] == "ok" \
                    and copy.execute(sql.VERSION).fetchone()[0] <= len(sql.MIGRATIONS):
                return Backup(path.name, self._made(path), copy.execute(sql.LEARNED_EVER).fetchone()[0])
        return None

    def _made(self, path):
        with contextlib.suppress(ValueError):
            return dt.datetime.strptime("-".join(path.stem.split("-")[:5]), NAMED).replace(tzinfo=self.db.clock.zone())
        return dt.datetime.fromtimestamp(path.stat().st_mtime, self.db.clock.zone())


def _open(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)

import contextlib
import sqlite3
import threading
from pathlib import Path

from ..core.clock import Clock
from ..core.ports import Records
from . import sql
from .articles import SqlArticles
from .fsrs import FsrsScheduler
from .learning import SqlLibrary, SqlProgress, SqlSettings
from .logs import SqlCallLog, SqlProfile, SqlStatistics, SqlTalkLog
from .rows import stamp


class LibraryMissing(FileNotFoundError): ...


class NewerDatabase(RuntimeError):
    """user.db was written by a later version of the app; it is left as it is."""


class Database:
    def __init__(self, path, content, clock: Clock | None = None):
        self.clock = clock or Clock()
        if not Path(content).exists():
            raise LibraryMissing(content)
        # Model calls are logged from the chat's background thread; the lock keeps them out of a transaction.
        self.conn = sqlite3.connect(Path(path), isolation_level=None, check_same_thread=False)
        self.lock = threading.RLock()
        self.conn.row_factory = sqlite3.Row
        migrate(self.conn, sql.MIGRATIONS, sql.USER_SCHEMA)
        self.conn.execute("ATTACH DATABASE ? AS content", (str(content),))
        self.conn.execute(sql.ITEMS_VIEW)

    def all(self, query, *args, **named):
        with self.lock:
            return self.conn.execute(query, named or args).fetchall()

    def one(self, query, *args, **named):
        with self.lock:
            return self.conn.execute(query, named or args).fetchone()

    def now(self):
        return stamp(self.clock.now())

    def run(self, query, *args, **named):
        with self.lock:
            return self.conn.execute(query, named or args)

    @contextlib.contextmanager
    def transaction(self):
        with self.lock:
            self.conn.execute("BEGIN")
            try:
                yield
                self.conn.execute("COMMIT")
            except BaseException:
                self.conn.execute("ROLLBACK")
                raise

    def records(self, scheduler=None):
        scheduler = scheduler or FsrsScheduler()
        return Records(library=SqlLibrary(self), progress=SqlProgress(self, scheduler), settings=SqlSettings(self),
                       talk=SqlTalkLog(self), stats=SqlStatistics(self), articles=SqlArticles(self),
                       calls=SqlCallLog(self), profile=SqlProfile(self), scheduler=scheduler, clock=self.clock)


def migrate(conn, steps, schema):
    """A new database gets the schema and the latest version; an older one takes each step it lacks, each in one
    transaction with its version, and then any new tables."""
    version = conn.execute(sql.VERSION).fetchone()[0]
    if version > len(steps):
        raise NewerDatabase(version)
    if not conn.execute(sql.ANY_TABLE).fetchone():
        version = len(steps)
    for n in range(version, len(steps)):
        try:
            conn.executescript(f"BEGIN;\n{steps[n]};\n{sql.SET_VERSION.format(n + 1)};\nCOMMIT;")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    conn.executescript(schema)
    conn.execute(sql.SET_VERSION.format(len(steps)))


def open_records(path, content):
    return Database(path, content).records()

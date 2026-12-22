import contextlib
import sqlite3
import threading
from pathlib import Path

from ..core.clock import Clock
from ..core.ports import Records
from . import sql
from .articles import SqlArticles
from .backups import SqlBackups
from .fsrs import FsrsScheduler
from .learning import SqlLibrary, SqlProgress, SqlSettings
from .logs import SqlCallLog, SqlProfile, SqlStatistics, SqlTurnLog
from .rows import stamp


class LibraryMissing(FileNotFoundError): ...


class NewerDatabase(RuntimeError):
    """user.db was written by a later version of the app; it is left as it is."""


class Database:
    def __init__(self, path, content, clock: Clock | None = None, backups=None):
        self.clock = clock or Clock()
        if not Path(content).exists():
            raise LibraryMissing(content)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        # Model calls are logged from the chat's background thread; the lock keeps them out of a transaction.
        self.conn = sqlite3.connect(Path(path), isolation_level=None, check_same_thread=False, uri=True)
        self.lock = threading.RLock()
        self.conn.row_factory = sqlite3.Row
        self.backups = backups or Path(path).parent / "backups"
        self.prepare(self.conn)
        self.conn.execute("ATTACH DATABASE ? AS content", (Path(content).resolve().as_uri() + "?mode=ro",))
        self.conn.execute(sql.ITEMS_VIEW)

    @staticmethod
    def prepare(conn):
        migrate(conn, sql.MIGRATIONS, sql.USER_SCHEMA)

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
                       turns=SqlTurnLog(self), stats=SqlStatistics(self), articles=SqlArticles(self),
                       calls=SqlCallLog(self), profile=SqlProfile(self),
                       backups=SqlBackups(self, self.backups), scheduler=scheduler, clock=self.clock)


def migrate(conn, steps, schema):
    """A new database gets the schema and the latest version; an older one takes each step it lacks, and then any
    new tables. Each goes in one transaction with its version, so a database is never left at a version that does
    not describe it: tables without a version would be taken for an old database and stepped again."""
    version = conn.execute(sql.VERSION).fetchone()[0]
    if version > len(steps):
        raise NewerDatabase(version)
    if not conn.execute(sql.ANY_TABLE).fetchone():
        version = len(steps)
    if version < len(steps):
        back_up(conn, version)
    for n in range(version, len(steps)):
        _at_once(conn, steps[n], n + 1)
    _at_once(conn, schema, len(steps))


def back_up(conn, version):
    """A step's transaction undoes a step that fails, not one that is wrong: before any runs, the records are copied
    as they were. Copies are never removed, and one already made for this version is kept as it is."""
    path = conn.execute(sql.MAIN_FILE).fetchone()[0]
    copy = Path(f"{path}.v{version}.bak")
    if path and not copy.exists():
        with contextlib.closing(sqlite3.connect(copy)) as target:
            conn.backup(target)


def _at_once(conn, script, version):
    try:
        conn.executescript(f"BEGIN;\n{script};\n{sql.SET_VERSION.format(version)};\nCOMMIT;")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def open_records(path, content, backups=None):
    return Database(path, content, backups=backups).records()

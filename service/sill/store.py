"""The store: one SQLite file, one writer, and the revision counter every response carries."""

from __future__ import annotations

import fcntl
import os
import sqlite3
from pathlib import Path

from . import migrations
from .errors import EXIT_RUNNING, EXIT_STORE, StartupError

FILE = "sill.db"
LOCK = "lock"
MAX_TOPICS = 16   # what one event may carry


class Store:
    """Open with `Store(directory, now)`. Every call goes through `run`, which is one transaction."""

    def __init__(self, directory: Path, now: str):
        self.directory = directory
        self._lock = _lock(directory)
        try:
            _private(directory / FILE)
            self.db = sqlite3.connect(directory / FILE, isolation_level=None)
        except (OSError, sqlite3.Error):
            os.close(self._lock)
            raise StartupError(EXIT_STORE, "refused: the store cannot be opened.")
        try:
            self.db.row_factory = sqlite3.Row
            self.db.execute("pragma journal_mode = wal")
            # The log is synced at each commit, so that what was answered, and a model call counted
            # before its launch, is still there after a power cut and not only after a kill.
            self.db.execute("pragma synchronous = full")
            self.db.execute("pragma foreign_keys = on")
            # What is removed is overwritten in the file, not left in a free page.
            self.db.execute("pragma secure_delete = on")
            self.db.execute("pragma cache_size = -2000")
            migrations.migrate(self.db, now)
            # A service that was killed left its write-ahead log, and in it the pages as they were
            # before what it last removed. A clean stop ends that, and so does `tidy`; this does at a start.
            # With no room for that on the disk the store is read as it stands, and the tidying
            # after the next call tries again.
            owed = None
            try:
                self.db.execute("pragma wal_checkpoint(truncate)").fetchall()
            except sqlite3.Error:
                owed = "truncate"
        except migrations.StoreTooNew:
            self.close()
            raise StartupError(EXIT_STORE, "refused: the store was written by a later version of Sill.")
        except sqlite3.Error:
            self.close()
            raise StartupError(EXIT_STORE, "refused: the store cannot be read.")
        self._topics: list[str] | None = None
        self._tidy: str | None = owed

    def close(self) -> None:
        if self.db is not None:
            self.db.close()
            self.db = None
        if self._lock is not None:
            os.close(self._lock)
            self._lock = None

    def rev(self) -> int:
        return self.db.execute("select value from meta where key = 'rev'").fetchone()[0]

    def note(self, key: str, default=None):
        """A single value the store keeps under a name, or `default`."""
        row = self.db.execute("select value from meta where key = ?", (key,)).fetchone()
        return default if row is None else row[0]

    def keep(self, key: str, value) -> None:
        """Set a named value. None removes it."""
        if value is None:
            self.db.execute("delete from meta where key = ?", (key,))
        else:
            self.db.execute(
                "insert into meta (key, value) values (?, ?)"
                " on conflict (key) do update set value = excluded.value", (key, value),
            )

    def touch(self, *topics: str) -> None:
        """Say that this transaction changed what these topics show."""
        for topic in topics:
            if topic not in self._topics:
                self._topics.append(topic)

    def tidy_later(self, shrink: bool = False) -> None:
        """Ask that what this transaction removes leave the files too, once it is stored.

        `shrink` also gives the freed space back, which rewrites the whole file.
        """
        self._tidy = "shrink" if shrink or self._tidy == "shrink" else "truncate"

    def tidy(self) -> None:
        """Do what `tidy_later` asked for. Call it outside `run`; it does nothing when nothing was asked.

        Removed rows are overwritten as they go, but the write-ahead log still holds the pages as they
        were before. Checkpointing it and cutting it to nothing ends that.
        """
        wanted, self._tidy = self._tidy, None
        if wanted is None:
            return
        self.db.execute("pragma wal_checkpoint(truncate)").fetchall()
        if wanted == "shrink":
            self.db.execute("vacuum")
            self.db.execute("pragma wal_checkpoint(truncate)").fetchall()

    def run(self, work):
        """Run `work()` in one transaction. Returns (its result, the revision, the event or None).

        If `work` raises, nothing it did is stored and the revision does not move.
        """
        self._topics = []
        self.db.execute("begin immediate")
        try:
            result = work()
            if self._topics:
                self.db.execute("update meta set value = value + 1 where key = 'rev'")
            rev = self.rev()
            self.db.execute("commit")
        except BaseException:
            self.db.execute("rollback")
            self._topics = None
            self._tidy = None
            raise
        topics, self._topics = self._topics, None
        event = None
        if topics:
            if len(topics) > MAX_TOPICS:
                # An article topic is the first to go when a change touches more than an event holds.
                topics.sort(key=lambda topic: topic.startswith("article:"))
                del topics[MAX_TOPICS:]
            event = {"v": 1, "event": "changed", "rev": rev, "topics": topics}
        return result, rev, event


_OPEN = os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW


def _private(path: Path) -> None:
    """Make `path` a file only the user can read, creating it if needed. A link is refused.

    SQLite gives its journal files the mode of the database file, so this covers them too,
    whatever umask the caller has.
    """
    fd = os.open(path, _OPEN, 0o600)
    try:
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)


def _lock(directory: Path) -> int:
    """Hold the data directory for this process. A second service on it would be a second writer."""
    try:
        fd = os.open(directory / LOCK, _OPEN, 0o600)
    except OSError:
        raise StartupError(EXIT_STORE, "refused: the data directory cannot be used.")
    os.fchmod(fd, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        raise StartupError(EXIT_RUNNING, "refused: another Sill service is using this data directory.")
    return fd
